import csv
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf
from openpyxl import Workbook

from ams.benchmark.segment_report import duration_references
from ams.benchmark.segment_verification import METHODS, measure, predictions, windows
from ams.benchmark.study_gating import TIMELINE_GAP, rank_recordings
from ams.io.hashing import sha256_file
from ams.io.serialization import read_json, write_json
from scripts import compare_study_segments as compare


class WindowTests(unittest.TestCase):
    def test_opening_overlap_short_turns_low_support_and_long_solo_turns(self):
        speakers = {"T": [(0, 15), (16, 17)], "B": [(9, 11), (18, 30)], "C": [(30, 32)]}
        vad = [(0, 15), (16, 17), (18, 30), (30, 31)]
        clips = list(windows(speakers, vad, 5, 32))
        self.assertEqual([(s, a, b) for s, a, b, _ in clips],
                         [("T", 5, 9), ("T", 11, 15), ("B", 18, 22),
                          ("B", 22, 26), ("B", 26, 30)])
        scores = [dict(speaker=s, start=a, end=b, cosine=0 if s == "T" else 1)
                  for s, a, b, _ in clips]
        m = predictions(speakers["T"], "T", scores)
        self.assertEqual(m["baseline"], speakers["T"])
        self.assertEqual(m["recovery"], [(0, 15), (16, 17), (18, 30)])
        self.assertEqual(m["removal"], [(0, 5), (9, 11), (16, 17)])
        self.assertEqual(m["combined"], m["removal"] + [(18, 30)])

    def test_threshold_edges_abstention_and_no_target(self):
        scores = [dict(speaker=s, start=a, end=a+2, cosine=c) for s, a, c in
                  [("T", 5, .21), ("T", 7, .22), ("X", 9, .40), ("X", 11, .41)]]
        m = predictions([(0, 9)], "T", scores)
        self.assertEqual(m["combined"], [(0, 5), (7, 9), (11, 13)])
        self.assertEqual(predictions([(0, 5)], None, scores)["recovery"], [(0, 5), (11, 13)])
        self.assertEqual(predictions([], None, []), {k: [] for k in METHODS})
        with self.assertRaises(ValueError):
            predictions([], None, [], remove_at=.5, recover_at=.4)

    def test_zero_embedding_does_not_trigger_removal(self):
        cam = SimpleNamespace(embed=lambda *_: SimpleNamespace(vector=np.zeros(2)))
        source = dict(duration_sec=7, speakers={"T": [(0, 7)]}, vad=[(0, 7)])
        with self.assertRaisesRegex(ValueError, "Invalid CAM"):
            measure(cam, np.ones(2), np.zeros(700), 100, source, 5)


def workbook(path, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Comparison"
    sheet.append(["", "", "new labelling", "without_accuracy"])
    for rid, total in rows:
        sheet.append([None, rid, total, 99.99])  # Deliberately irrelevant saved percentages.
    book.save(path)


class SegmentStudyTests(unittest.TestCase):
    def setUp(self):
        output = patch("sys.stdout", new_callable=io.StringIO)
        output.start()
        self.addCleanup(output.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.baseline = self.root / "previous"
        self.out = self.root / "new"
        folder = self.baseline / "cache-v1" / "PA1"
        self.audio = self.data / "PA1" / "Audio"
        self.audio.mkdir(parents=True)
        rows = []
        for i in range(5):
            wav = self.audio / f"Test-{i}.wav"
            # Enrollment voice matches a short B turn. A mismatching T turn is removed.
            y = np.full(16 * 16000, .25, dtype=np.float32)
            y[6*16000:9*16000] = -.25
            y[-1] = i / 10
            sf.write(wav, y, 16000)
            fp = sha256_file(wav)
            if i == 0:
                enrollment = fp
            turns = dict(fingerprint=fp, duration_sec=16, vad=[[0, 16]],
                         speakers={"T": [[0, 9], [11, 16]], "B": [[9, 11]]})
            prediction = dict(duration_sec=16, selected_speaker="T", opening_end_sec=6,
                              primary_ranges=[[0, 9], [11, 16]], target_seconds=14,
                              status="ok", model_timeline_gap=i / 10)
            write_json(folder / f"{wav.stem}.turns.json", turns)
            write_json(folder / f"{wav.stem}.prediction.json",
                       dict(signature=[fp, 6, enrollment], prediction=prediction))
            rows.append(dict(participant="PA1", recording_id=wav.stem, **prediction))
        rank_recordings(rows, risk_field=TIMELINE_GAP)
        write_json(self.baseline / "decisions.json", dict(gate_ranking=compare.GATE, recordings=rows))
        self.groups = compare.study.discover(self.data)

    def test_freeze_resume_and_independent_reference_coverage(self):
        calls = []

        def embed(y, sr):
            calls.append(len(y))
            return SimpleNamespace(vector=np.array([1., 0.] if y.mean() > 0 else [0., 1.]))

        baseline_hash = sha256_file(self.baseline / "decisions.json")
        args = self.groups, self.baseline, self.out
        with (patch.object(compare, "load_cam", return_value=SimpleNamespace(embed=embed)),
              patch.object(compare.study, "timing_labels", side_effect=AssertionError),
              patch("openpyxl.load_workbook", side_effect=AssertionError)):
            compare.freeze(*args)
        self.assertEqual(len(calls), 4 + 3*5)  # One enrollment, three windows per file.
        path = self.out / compare.DECISIONS
        original = sha256_file(path)
        with patch.object(compare, "load_cam", side_effect=AssertionError("Cache miss")):
            compare.freeze(*args)
        self.assertEqual(sha256_file(path), original)
        self.assertEqual(sha256_file(self.baseline / "decisions.json"), baseline_hash)
        self.assertEqual(sum(r["keep_80"] for r in read_json(path)["recordings"]), 4)
        labels = self.audio.parent / "new_label"
        labels.mkdir()
        (labels / "Test-0.csv").write_text("start_sec,end_sec\n0,6\n9,16\n")
        (labels / "Test-1.csv").write_text("start_sec,end_sec\n0,1\n")
        (labels / "Timeline_Test-1.csv").write_text("start_sec,end_sec\n0,3\n")
        workbook(self.audio.parent / "PA1_comparison.xlsx",
                 [("Test_0.wav", 16), ("Test_1", 11), ("Test_4", 13)])
        compare.evaluate(self.groups, self.out, self.data)
        self.assertEqual(sha256_file(path), original)
        with (self.out / "comparison.csv").open(encoding="utf-8-sig") as f:
            rows = {(r["variant"], r["setting"]): r for r in csv.DictReader(f)
                    if r["participant"] == "All"}
        for variant in METHODS:
            kept = rows[variant, "keep_80"]
            self.assertEqual((kept["retained"], kept["duration_scored"], kept["timing_scored"]),
                             ("4", "2", "1"))
        self.assertEqual(float(rows["combined", "ungated"]["mean_f1"]), 1)
        self.assertEqual(float(rows["combined", "ungated"]["mae_seconds"]), 5/3)
        self.assertEqual(rows["removal", "ungated"]["fixed_retained"], "1")
        self.assertEqual(rows["removal", "ungated"]["new_failures_retained"], "1")
        self.assertEqual(rows["recovery", "ungated"]["below_80_retained"], "1")
        with (self.out / "evaluated_recordings.csv").open(encoding="utf-8-sig") as f:
            details = list(csv.DictReader(f))
        self.assertEqual(len(details), 20)
        self.assertEqual([float(r["target_seconds"]) for r in details[:4]], [14, 16, 11, 13])
        self.assertEqual(details[0]["duration_accuracy_pct"], "87.5")
        self.assertEqual(details[4]["timing_issue"], "Ambiguous new_label")
        self.assertEqual(details[8]["duration_accuracy_pct"], "")
        self.assertEqual({r["keep_80"] for r in details[-4:]}, {"False"})

    def test_input_mismatch_fails_before_gpu(self):
        (self.audio / "Test-4.wav").write_bytes(b"changed")
        with (patch.object(compare, "load_cam", side_effect=AssertionError),
              self.assertRaisesRegex(ValueError, "do not match")):
            compare.freeze(self.groups, self.baseline, self.out)

    def test_wrong_archive_and_changed_gate_rejected(self):
        path = self.baseline / "decisions.json"
        obj = read_json(path)
        obj["gate_ranking"] = "pooled-percentiles"
        write_json(path, obj)
        with self.assertRaisesRegex(ValueError, "timeline-disagreement"):
            compare.check(self.groups, self.baseline)
        obj["gate_ranking"] = compare.GATE
        obj["recordings"][0]["keep_80"] = False
        write_json(path, obj)
        with self.assertRaisesRegex(ValueError, "Archived gate"):
            compare.check(self.groups, self.baseline)
        with self.assertRaisesRegex(ValueError, "separate output"):
            compare.freeze(self.groups, self.baseline, self.baseline)

    def test_pa7_reference_priority_and_ambiguous_totals(self):
        groups = {"PA7": [Path("a.wav")]}
        workbook(self.root / "PA7_comparison.xlsx", [("a", 30)])
        path = self.root / "PA7_comparison_2.xlsx"
        workbook(path, [("a", 20)])
        self.assertEqual(duration_references(self.root, groups)["PA7", "a"][0], 20)
        workbook(path, [("a", 20), ("A.WAV", 30)])
        with self.assertRaisesRegex(ValueError, "Duplicate reference"):
            duration_references(self.root, groups)
