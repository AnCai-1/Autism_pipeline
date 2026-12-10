import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from ams.benchmark.study_gating import RISKS, common_prefix, measure_risks, rank_recordings
from scripts.run_study_gating import discover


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
        self.assertEqual(list(values.values()), [0.5, 2, 3])

    def test_pooled_ranking_reports_missing_targets(self):
        rows = [dict(participant=f"PA{i%2}", recording_id=str(i), status="ok",
                     **dict.fromkeys(RISKS, i)) for i in range(5)]
        rows.append(dict(participant="PA3", recording_id="6", status="no_target_cluster"))
        rank_recordings(rows, {k: list(range(5)) for k in RISKS})
        self.assertEqual([r["risk_rank"] for r in rows], [1, 2, 3, 4, 5, None])
        self.assertEqual(sum(r["keep_80"] for r in rows), 4)
        self.assertEqual(sum(r["keep_60"] for r in rows), 3)
