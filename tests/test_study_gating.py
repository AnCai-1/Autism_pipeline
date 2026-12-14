import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

from ams.benchmark.study_gating import (
    RELATIVE_GAP, RISKS, TIMELINE_GAP, common_prefix, measure_risks, model_duration_gaps,
    model_timeline_gap, rank_recordings,
)
from ams.io.serialization import read_json, write_json
from scripts.run_study_gating import accuracy_screening, discover, predict


class StudyGatingTests(unittest.TestCase):
    def test_discover_originals_and_identify_enrollment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "PA10" / "Audio"
            audio.mkdir(parents=True)
            copies = root / "PA10" / "vad_edl" / "cleaned_audio"
            copies.mkdir(parents=True)
            (copies / "copy.wav").touch()
            data = np.full(3000, 0.25)
            sf.write(audio / "a.wav", data, 1000)
            data[1630:] = -0.25
            sf.write(audio / "b.wav", data, 1000)
            groups = discover(root)
            self.assertEqual([p.name for p in groups["PA10"]], ["a.wav", "b.wav"])
            self.assertEqual(common_prefix(groups["PA10"]), 1.63)

    def test_measurements_exclude_enrollment(self):
        candidates = {"A": dict(cosine=0.78, natural_speech_sec=4),
                      "B": dict(cosine=0.85, natural_speech_sec=2)}
        values = measure_risks("A", candidates, [(0, 6)], [(0, 4)], [(0, 3)], 2, 20)
        self.assertEqual([values[k] for k in RISKS], [0.5, 2, 3])
        self.assertEqual(values[RELATIVE_GAP], 0.75)

    def test_relative_disagreement_distinguishes_missing_from_empty_timelines(self):
        self.assertEqual(model_duration_gaps(4, None, 0, 20), (None, None))
        self.assertEqual(model_duration_gaps(4, [], 0, 20), (4, 1.0))
        self.assertEqual(model_duration_gaps(0, [], 0, 20), (0, None))

    def test_timeline_disagreement_catches_equal_totals_at_different_times(self):
        primary, auxiliary = [(0, 2), (3, 7)], [(0, 2), (5, 9)]
        self.assertEqual(model_duration_gaps(4, auxiliary, 2, 20), (0, 0))
        self.assertEqual(model_timeline_gap(primary, auxiliary, 2, 20), 0.5)
        self.assertEqual(model_timeline_gap(primary, [], 2, 20), 1.0)
        self.assertIsNone(model_timeline_gap(primary, None, 2, 20))
        self.assertIsNone(model_timeline_gap([(0, 2)], [], 2, 20))
        rows = [
            dict(recording_id="partial", status="ok", **{TIMELINE_GAP: 0.5, RELATIVE_GAP: 0.0}),
            dict(recording_id="mostly-shared", status="ok", **{TIMELINE_GAP: 0.2, RELATIVE_GAP: 0.2}),
        ]
        rank_recordings(rows, risk_field=TIMELINE_GAP)
        self.assertEqual([row["risk_rank"] for row in rows], [2, 1])

    def test_relative_ranking_uses_a_shared_budget_and_flags_missing_scores(self):
        rows = [dict(recording_id=str(i), status="ok", relative_model_duration_gap=i / 10)
                for i in reversed(range(10))]
        rows.append(dict(recording_id="missing", status="ok"))
        rank_recordings(rows)
        self.assertEqual([r["recording_id"] for r in rows if not r["keep_80"]], ["9", "8", "missing"])
        self.assertEqual([r["recording_id"] for r in rows if not r["keep_90"]], ["9", "missing"])
        self.assertEqual(rows[-1]["status"], "incomplete_gates")

    def test_accuracy_screening_treats_floor_as_inclusive_and_missing_as_unscored(self):
        rows = [{"duration_accuracy_pct": 79}, {"duration_accuracy_pct": 80}, {},
                {"duration_accuracy_pct": 70}]
        counts = accuracy_screening(rows, [False, False, False, True], 80)
        self.assertEqual(counts["below_floor_caught"], 1)
        self.assertEqual(counts["below_floor_missed"], 1)
        self.assertEqual(counts["at_or_above_floor_flagged"], 1)
        self.assertEqual(counts["unscored_flagged"], 1)

    def test_legacy_prediction_cache_adds_timeline_gap_without_selecting_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cache = folder / "recording.prediction.json"
            prediction = dict(status="ok", primary_ranges=[[0, 2], [2, 8]], duration_sec=20,
                              relative_model_duration_gap=1 / 3)
            write_json(cache, dict(signature=["audio", 2, "enrollment"], prediction=prediction))
            with (
                patch("scripts.run_study_gating.cached_turns", return_value={"vad": []}),
                patch("scripts.run_study_gating.load_mono", return_value=(None, 16000)),
                patch("scripts.run_study_gating.auxiliary_timeline", return_value=[(6, 10)]),
                patch("scripts.run_study_gating.target_prediction") as select,
            ):
                row = predict(folder / "recording.wav", folder, None, None, None, "audio",
                              2, None, "enrollment", required_risk=TIMELINE_GAP)
                select.assert_not_called()
            self.assertAlmostEqual(row[RELATIVE_GAP], 1 / 3)
            self.assertAlmostEqual(row[TIMELINE_GAP], 2 / 3)
            self.assertEqual(read_json(cache)["prediction"], row)
            self.assertEqual(row["primary_ranges"], prediction["primary_ranges"])

    def test_pooled_ranking_reports_missing_targets(self):
        rows = [dict(participant=f"PA{i%2}", recording_id=str(i), status="ok",
                     **dict.fromkeys(RISKS, i)) for i in range(5)]
        rows.append(dict(participant="PA3", recording_id="6", status="no_target_cluster"))
        rank_recordings(rows, {k: list(range(5)) for k in RISKS})
        self.assertEqual([r["risk_rank"] for r in rows], [1, 2, 3, 4, 5, None])
        self.assertEqual(sum(r["keep_80"] for r in rows), 4)
        self.assertEqual(sum(r["keep_60"] for r in rows), 3)
