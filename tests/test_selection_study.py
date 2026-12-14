import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf

from ams.benchmark.selection_study import METHODS, measure_candidates, selections
from ams.benchmark.study_gating import target_ranges
from ams.io.hashing import sha256_file
from ams.io.serialization import read_json, write_json
from scripts import compare_study_selection as compare


class SelectionStudyTests(unittest.TestCase):
    def test_rules_and_no_target(self):
        candidates = {
            "a": dict(cosine=0.60, natural_speech_sec=10, matched_sec=8),
            "b": dict(cosine=0.51, natural_speech_sec=60, matched_sec=5),
            "c": dict(cosine=0.40, natural_speech_sec=30, matched_sec=20),
        }
        self.assertEqual(selections(candidates), dict(
            current="b", max_cosine="a", weighted="a", matched_seconds="c"))
        candidates["b"]["cosine"] = 0.56
        candidates["c"]["matched_sec"] = candidates["a"]["matched_sec"] = 0
        candidates["b"]["matched_sec"] = 0
        self.assertEqual(selections(candidates)["weighted"], "b")
        self.assertEqual(selections(candidates)["matched_seconds"], "a")
        self.assertEqual(selections({}), dict.fromkeys(METHODS))

    def test_matching_uses_actual_seconds_after_opening_only(self):
        # The first turn straddles the opening. Its last half second is eligible.
        sp = {"x": [(0, 5.5), (6, 6.25), (7, 9), (10, 11)]}
        vectors = iter([[1., 0.], [0., 1.], [1., 0.]])
        cam = SimpleNamespace(embed=lambda *_: SimpleNamespace(vector=np.array(next(vectors))))
        with patch("ams.benchmark.selection_study.cluster_candidates", return_value={"x": {}}):
            c = measure_candidates(cam, np.array([1., 0.]), np.zeros(12000), 1000, sp, [], 5)
        self.assertEqual(c["x"], dict(matched_sec=1.5, considered_sec=3.5, turns_scored=3))
        self.assertEqual(target_ranges(sp, [(0, 5)], 5, 12, "x"), sp["x"])

    def test_shared_auxiliary_for_changed_selection(self):
        turns = dict(speakers={"a": [[0, 5], [7, 9]], "b": [[10, 14]]},
                     duration_sec=15, vad=[[0, 5]])
        prev = dict(selected_speaker="b", primary_ranges=[[0, 5], [10, 14]],
                    model_timeline_gap=1.0)
        candidates = {"a": dict(cosine=.6, natural_speech_sec=2, matched_sec=2),
                      "b": dict(cosine=.51, natural_speech_sec=4, matched_sec=1)}
        with (patch.object(compare, "load_mono", return_value=(np.zeros(1500), 100)),
              patch.object(compare, "measure_candidates", return_value=candidates),
              patch.object(compare, "auxiliary_timeline", return_value=[(7, 9)]) as aux):
            rec = compare.measure(Path("x.wav"), turns, prev, 5, None, None, None)
        aux.assert_called_once()
        self.assertEqual(rec["gaps"], {"a": 0, "b": 1})
        self.assertEqual(rec["chosen"]["current"], "b")
        self.assertFalse(rec["reused_gap"])

    def test_cache_only_resume_independent_ranking_and_label_policy(self):
        # No model downloads. An artificial encoder returns the same voice for every clip.
        cam = SimpleNamespace(embed=lambda *_: SimpleNamespace(vector=np.array([1., 0.])))
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            data, baseline, out = root / "data", root / "old", root / "new"
            for pa, count in [("PA1", 5), ("PA2", 2)]:
                audio = data / pa / "Audio"
                audio.mkdir(parents=True)
                for i in range(count):
                    wav = audio / f"{i}.wav"
                    sf.write(wav, np.full(160000, i / 10), 16000)
                    fp = sha256_file(wav)
                    if i == 0:
                        enrollment = fp
                    folder = baseline / "cache-v1" / pa
                    write_json(folder / f"{i}.turns.json", dict(fingerprint=fp, duration_sec=10,
                               speakers={"A": [[0, 10]]}, vad=[[0, 10]]))
                    write_json(folder / f"{i}.prediction.json", dict(signature=[fp, 5, enrollment],
                               prediction=dict(selected_speaker="A", primary_ranges=[[0, 10]],
                                               model_timeline_gap=i / 10 if pa == "PA1" else .9)))
            groups = compare.study.discover(data)
            with (patch.object(compare, "load_models", return_value=(cam, None)),
                  patch.object(compare, "auxiliary_timeline") as aux):
                compare.freeze(groups, baseline, out, "fake", ["PA1"])
                aux.assert_not_called()
            full_path = out / "full/current/decisions.json"
            full_hash = sha256_file(full_path)
            with patch.object(compare, "load_models", side_effect=AssertionError("Cache miss")):
                compare.freeze(groups, baseline, out, "fake", ["PA1"])
            self.assertEqual(sha256_file(full_path), full_hash)
            for method in METHODS:
                full = read_json(out / "full" / method / "decisions.json")["recordings"]
                pilot = read_json(out / "pilot" / method / "decisions.json")["recordings"]
                self.assertEqual(sum(x["keep_80"] for x in full), 6)
                self.assertEqual(sum(x["keep_80"] for x in pilot), 4)
                self.assertTrue(full[4]["keep_80"])
                self.assertFalse(pilot[4]["keep_80"])

            # Add labels only after decisions are frozen.
            folder = data / "PA1/new_label"
            folder.mkdir()
            (folder / "0.csv").write_text("start_sec,end_sec\n0,10\n")
            (folder / "Timeline_0.csv").write_text("start_sec,end_sec\n0,2\n")
            compare.evaluate(groups, out, 80, pilot_exact=True)
            self.assertEqual(sha256_file(full_path), full_hash)
            with (out / "comparison.csv").open(encoding="utf-8-sig") as f:
                rows = [r for r in csv.DictReader(f) if r["participant"] == "All"
                        and r["method"] == "ungated"]
            self.assertEqual(len(rows), 8)
            for r in rows:
                if r["cohort"] == "full":
                    self.assertEqual(r["timing_labels_scored"], "0")
                else:
                    self.assertEqual(float(r["mean_duration_accuracy_pct"]), 100)
            groups["PA1"][0].write_bytes(b"modified synthetic recording")
            with self.assertRaisesRegex(ValueError, "do not match"):
                compare.freeze(groups, baseline, out, "fake", ["PA1"])
