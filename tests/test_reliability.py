import json
import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner

from ams.app.cli import app
from ams.benchmark.reliability import calibrate, decide, measure


class ReliabilityTest(unittest.TestCase):
    def test_interval_scores_and_missing_comparison(self):
        signals = measure(
            [(0, 6), (4, 10)],
            [(0, 8)],
            [(4, 12)],
            "target",
            {"target": 0.9, "other": 0.7},
        )
        self.assertAlmostEqual(signals["segmentation_support"], 0.8)
        self.assertAlmostEqual(signals["speaker_separation"], 0.2)
        self.assertAlmostEqual(signals["timeline_disagreement"], 0.5)
        self.assertIsNone(measure([(0, 10)], [], None, None, None)["timeline_disagreement"])
        self.assertEqual(measure([(0, 10)], [], [], None, None)["timeline_disagreement"], 1.0)

    def test_calibration_and_missing_signals(self):
        rows = [
            dict(segmentation_support=level, speaker_separation=None, timeline_disagreement=1 - level)
            for level in (0.5, 0.6, 0.7, 0.8, 0.9)
        ]
        config = calibrate(rows, 0.2)
        self.assertEqual([decide(row, config)["decision"] for row in rows], ["review"] + ["accept"] * 4)
        missing_vad = decide(dict(rows[-1], segmentation_support=None), config)
        self.assertEqual(missing_vad["decision"], "review")
        self.assertIn("speaker_separation", missing_vad["unavailable_signals"])

    def test_cli_scores_saved_decisions_with_separate_references(self):
        cli = CliRunner()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            primary = root / "primary.csv"
            primary.write_text("start_sec,end_sec\n0,2\n")
            manifest = root / "manifest.json"
            entry = {
                "recording_id": "test",
                "duration_sec": 4,
                "primary": primary.name,
                "vad": primary.name,
                "secondary": primary.name,
            }
            manifest.write_text(json.dumps([entry]))
            signals = root / "signals.json"
            config = root / "gate.json"
            decisions = root / "decisions.json"
            for args in (
                ["measure", str(manifest), "--out", str(signals)],
                ["calibrate", str(signals), "--out", str(config)],
                ["apply", str(signals), "--calibration", str(config), "--out", str(decisions)],
            ):
                result = cli.invoke(app, ["gate", *args])
                self.assertEqual(result.exit_code, 0, result.output)

            # The reference is created only after the decision exists.
            label = root / "label.csv"
            label.write_text("Start_Sec,End_Sec\n1,3\n")
            reference = root / "ref.json"
            reference.write_text(json.dumps({"test": label.name}))
            report = root / "evaluation.json"
            result = cli.invoke(app, ["gate", "evaluate", str(decisions), str(reference), "--out", str(report)])
            self.assertEqual(result.exit_code, 0, result.output)
            scored = json.loads(report.read_text())
            self.assertEqual(scored["accepted"], 1)
            self.assertEqual(scored["accepted_only"]["mean_f1"], 0.5)
            self.assertEqual(scored["accepted_only"]["mean_duration_accuracy_pct"], 100.0)
            self.assertEqual(scored["accepted_only"]["speaking_time_mae_sec"], 0.0)

            manifest.write_text(json.dumps([dict(entry, reference=label.name)]))
            result = cli.invoke(app, ["gate", "measure", str(manifest), "--out", str(signals)])
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("Unsupported fields", result.output)
