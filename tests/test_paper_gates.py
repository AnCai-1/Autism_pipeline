import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import soundfile as sf

from ams.benchmark import paper_gates as g
from ams.benchmark import paper_models as models
from ams.io.hashing import sha256_file
from scripts import run_paper_gates as cli


class FeatureTests(unittest.TestCase):
    def test_first_is_chosen_before_excluding_enrollment(self):
        row = {
            "selected_speaker": "B",
            "opening_end_sec": 5,
            "duration_sec": 10,
            "primary_ranges": [[0, 3], [5, 9]],
        }
        speakers = {"B": [[4, 9]], "A": [[0, 3], [8, 10]]}
        self.assertEqual(g.targets(row, speakers), {"first": [(8, 10)], "cam": [(5, 9)]})
        self.assertEqual(models.auxiliary(lambda _: speakers, None, 5, 10), [(8, 10)])
        self.assertEqual(models.auxiliary(lambda _: {"A": [(0, 4)], "B": [(6, 9)]}, None, 5, 10), [])

    def test_segmentation_frames_and_orientation(self):
        v = g.support(np.arange(5), [0, 0.25, 0.5, 0.7, 1], [(1, 3), (2, 4)])
        self.assertAlmostEqual(v["below_50"], 1 / 3)
        self.assertAlmostEqual(v["below_70"], 2 / 3)
        self.assertAlmostEqual(v["support_median"], 0.5)
        self.assertGreater(v["entropy_mean"], 0)
        bounds = {"support_mean": [0, 1], "below_50": [0, 1], "entropy_mean": [0, 1]}
        self.assertAlmostEqual(
            g.risks({"support_mean": 0.8, "below_50": 0.2, "entropy_mean": 0.2}, bounds)["seg"], 0.8
        )
        self.assertEqual(g.support([0], [1], []), {})

    def test_centroids_and_alignment(self):
        self.assertEqual(g.separation({"a": [1, 0], "b": [0, 0]}, "a"), {})
        d = g.separation({"t": [1, 0], "a": [0, 4], "b": [3, 4]}, "t")
        self.assertAlmostEqual(d["nearest"], 0.4)
        self.assertEqual(d["margin"], d["nearest"])
        self.assertAlmostEqual(d["mean_distance"], 0.7)
        self.assertAlmostEqual(d["max_similarity"], 0.6)
        self.assertEqual(models.match_centroid({"B": [(0, 6)], "A": [(0, 1)]}, [(0, 6)]), ("B", 1))
        self.assertIsNone(models.match_centroid({"A": [(0, 2)], "B": [(1, 3)]}, [(0, 3)])[0])

    def test_consensus_counts_empty_models_and_merges_same_voter(self):
        x = [[(0, 2), (1, 4)], [(1, 5)], [(4, 7)], []]
        self.assertEqual(g.consensus(x), [(1, 5)])
        self.assertEqual(g.consensus([[(0, 1)], [(2, 3)]]), [(0, 1), (2, 3)])
        self.assertEqual(g.disagreement([(0, 1)], [None]), {})
        d = g.disagreement(x[0], x[1:])
        self.assertAlmostEqual(d["consensus_iou"], 3 / 5)
        self.assertEqual(d["outside_consensus"], 1)
        self.assertAlmostEqual(d["duration_deviation"], 0.5)
        self.assertAlmostEqual(d["pair_iou"], 0.2)
        self.assertEqual(g.disagreement([], [[], []])["consensus_iou"], 1)

    def test_normalization_clipping_mean_and_max(self):
        ref = {"support_mean": [0, 1], "below_70": [0, 1], "nearest": [0, 1]}
        result = g.risks({"support_mean": 1.5, "below_70": 1, "nearest": -1}, ref)
        self.assertEqual(result, {"seg": 0.5, "sep": 1.0, "dis": None, "combined": 1.0})
        self.assertIsNone(g.risks({}, ref)["combined"])
        self.assertFalse(g.accepted(None, 1))
        self.assertTrue(g.accepted(0.75, 0.75))
        with self.assertRaises(ValueError):
            g.risks({"nearest": 0.8}, {"nearest": [2, 1]})

    def test_holdout_does_not_affect_own_calibration(self):
        rows = [
            {"participant": p, "cam": {"nearest": v}}
            for p, v in [("PA1", 0.1), ("PA1", 0.4), ("PA2", 0.8)]
        ]
        a = g.leave_participant_out(rows, "cam")
        rows[2]["cam"]["nearest"] = 0
        self.assertEqual(g.leave_participant_out(rows, "cam")["PA2"], a["PA2"])
        self.assertAlmostEqual(a["PA2"]["nearest"][1], 0.37)

    def test_sortformer_and_clustering(self):
        scores = np.zeros((10, 4))
        scores[2:4, 1] = 0.95
        self.assertEqual(models.binarize_sortformer(scores, 0.08, 0.8)["1"], [(0.16, 0.32)])
        regions = [{"start": 16000, "end": 65000}]
        spans = list(models.vad_windows(regions))
        self.assertEqual(sum(b - a for a, b, *_ in spans), 49000)
        result = models.cluster_titanet(spans, [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
        self.assertEqual(len(result), 2)

    def test_audio_ranking_breaks_ties_stably_and_withholds_missing(self):
        rows = [
            {
                "participant": "PA1",
                "recording_id": str(i),
                "risks": {"cam": {"combined": 0.3 if i else None}},
                "keep": {"cam": {}},
            }
            for i in range(10)
        ]
        cli.rank_masks(rows, "cam", False)
        chosen = [r["recording_id"] for r in rows if r["keep"]["cam"]["combined_keep_80"]]
        self.assertEqual(len(chosen), 8)
        self.assertNotIn("0", chosen)
        cli.rank_masks(list(reversed(rows)), "cam", False)
        self.assertEqual(
            chosen, [r["recording_id"] for r in rows if r["keep"]["cam"]["combined_keep_80"]]
        )

    def test_applicable_current_gate_and_clock(self):
        pred = {
            "selected_speaker": "a",
            "model_timeline_gap": 0.6,
            "opening_end_sec": 3,
            "duration_sec": 12,
        }
        selection = {
            "chosen": {"current": "a"},
            "candidates": {"a": {"considered_sec": 4, "matched_sec": 3}, "b": {"matched_sec": 1}},
        }
        d = g.current_features(pred, {"a": [(0, 7)], "b": [(0, 1), (6, 8)]}, selection)
        self.assertAlmostEqual(d["turn_mismatch"], 0.25)
        self.assertAlmostEqual(d["overlap"], 0.2)
        self.assertFalse(cli.keep_old({"failed1": False, "stage2": 0.77}, 0.77))
        self.assertTrue(g.accepted(0.77, 0.77))

    def test_metric_clock_and_failures(self):
        score = cli.metrics([(0, 60)], [(0, 100)], 150)
        self.assertEqual(score, {"f1": 0.75, "accuracy": 60.0, "mae": 40.0, "minutes_per_hour": 16.0})
        self.assertEqual(cli.metrics([], [(0, 50)], 60)["accuracy"], 0)
        self.assertIsNone(cli.metrics([], [], 60))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        seeding = patch.object(models, "seed_inference")
        seeding.start()
        self.addCleanup(seeding.stop)
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        root = Path(self.scratch.name)
        self.args = a = SimpleNamespace(
            data_root=root / "data",
            baseline=root / "base",
            out=root / "out",
            models=list(cli.MODELS),
            selection=None,
            calibration=None,
            expected=2,
            limit=None,
        )
        rows = []
        for i in (1, 3, 6, 17):
            pa = f"PA{i}"
            rid = "private_stem"
            row = {
                "participant": pa,
                "recording_id": rid,
                "status": "ok",
                "opening_end_sec": 1.0,
                "duration_sec": 4.0,
                "primary_ranges": [[0, 1], [2, 3]],
                "selected_speaker": "T",
            }
            rows.append(row)
            if i in (6, 17):
                continue
            folder = a.data_root / pa / "Audio"
            folder.mkdir(parents=True)
            wav = folder / (rid + ".wav")
            sf.write(wav, np.zeros(64000), 16000)
            fp = sha256_file(wav)
            cache = a.baseline / "cache-v1" / pa
            cli.save(cache / (rid + ".prediction.json"), {"prediction": row, "signature": [fp, 1.0, fp]})
            cli.save(
                cache / (rid + ".turns.json"),
                {
                    "fingerprint": fp,
                    "duration_sec": 4.0,
                    "speakers": {"T": [[0, 1], [2, 3]], "R": [[1, 2]]},
                },
            )
        cli.save(a.baseline / "decisions.json", {"recordings": rows})

    def test_freeze_before_labels_resume_and_share_only_aggregates(self):
        a = self.args
        cli.inventory(a)
        with self.assertRaisesRegex(ValueError, "Missing pyannote"):
            cli.screen(a)

        def load(name):
            if name == "pyannote":
                return lambda *args: {
                    s: {"support_mean": 0.2, "margin": 0.8, "aligned": True} for s in g.SELECTORS
                }
            return lambda _: {"a": [(0, 0.1), (2, 3)]}

        with patch.object(models, "load_model", side_effect=load) as loader:
            for model_name in a.models:
                a.model = model_name
                cli.extract(a)
                cli.extract(a)
            self.assertEqual(loader.call_count, 4)
        with patch.object(cli, "reference", side_effect=AssertionError("labels consulted")):
            cli.screen(a)
        frozen = a.out / "private/frozen.json"
        before = frozen.read_bytes()
        for pa in ("PA1", "PA3"):
            folder = a.data_root / pa / "new_label"
            folder.mkdir()
            (folder / "Timeline_Timeline_private_stem.csv").write_text(
                "Name,Source In,Source FPS\nprivate_stem,00:00:00:00,24\nprivate_stem,00:00:03:00,24\n"
            )
        cli.evaluate(a)
        self.assertEqual(frozen.read_bytes(), before)
        with (a.out / "comparison.csv").open(encoding="utf-8-sig") as f:
            result = next(
                r for r in csv.DictReader(f) if r["method"] == "ungated" and r["selector"] == "cam"
            )
            self.assertEqual(result["labeled"], "2")
            self.assertEqual(float(result["mean_accuracy_pct"]), 50.0)
        with ZipFile(a.out / "aggregate_report.zip") as z:
            self.assertEqual(
                set(z.namelist()), {"coverage.csv", "by_participant.csv", "comparison.csv", "run.json"}
            )
            for f in z.namelist():
                self.assertNotIn(b"private_stem", z.read(f))
        obj = cli.read(frozen)
        obj["payload"]["recordings"][0]["participant"] = "PA77"
        cli.save(frozen, obj)
        with self.assertRaisesRegex(ValueError, "Invalid screen"):
            cli.evaluate(a)

    def test_failed_model_must_not_turn_into_empty_vote(self):
        a = self.args
        a.limit = 1
        a.model = "sortformer"
        with (
            patch.object(models, "load_model", return_value=lambda _: 1 / 0),
            self.assertRaises(ZeroDivisionError),
        ):
            cli.extract(a)
        self.assertFalse(list(a.out.rglob("*.json")))

    def test_odd_marker_count_skipped(self):
        path = self.args.data_root / "odd.csv"
        path.write_text("Source In,Source FPS\n00:00:01:00,24\n")
        self.assertEqual(cli.reference([path], "odd"), ("invalid", None))


class LauncherTests(unittest.TestCase):
    def test_full_launch_orders_models_and_evaluation(self):
        import os
        import sys

        from scripts import paper_study_windows as win

        with TemporaryDirectory() as folder:
            py = Path(folder) / "python.exe"
            py.touch()
            args = ["launcher", "--mode", "full", "--out", folder, "--study-python", str(py)]
            calls = []
            with (
                patch.object(sys, "argv", args),
                patch.object(sys, "version_info", (3, 11)),
                patch.object(sys, "platform", "win32"),
                patch.dict(os.environ, {}),
                patch.object(win, "run", side_effect=lambda *args: calls.append(args)),
                patch.object(win, "auxiliary_python", return_value=Path("aux.exe")) as aux,
                patch.object(win, "evaluate", side_effect=lambda *args: calls.append(("evaluation",))),
            ):
                win.main()
            aux.assert_called_once()
            self.assertEqual(calls[-1], ("evaluation",))
            self.assertEqual(calls[-2][2], "screen")
            self.assertNotIn("--data-root", calls[-2])
            steps = [cmd for cmd in calls if "extract" in cmd]
            self.assertEqual(len(steps), 8)
            for idx, cmd in enumerate(steps):
                name = win.STAGES[idx % 4]
                self.assertEqual(cmd[cmd.index("--model") + 1], name)
                self.assertEqual(cmd[0], py if name == "pyannote" else Path("aux.exe"))
                self.assertEqual("--limit" in cmd, idx < 4)
