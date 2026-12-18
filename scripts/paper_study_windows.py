"""Run from the repository root in VS Code with py -3.11 scripts/paper_study_windows.py."""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
import venv
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "run_paper_gates.py"
REQUIREMENTS = ROOT / "scripts" / "paper_aux_requirements.txt"
LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home()))
GPU = LOCAL / "pyannote-gpu" / "Scripts" / "python.exe"
AUX = LOCAL / "paper-aux-311"
STAGES = ["pyannote", "sortformer", "titanet", "3dspeaker"]
CUDA = """import torch
assert torch.cuda.is_available(), 'CUDA is unavailable. Verify nvidia-smi and the Python path.'
print(torch.cuda.get_device_name(0), torch.__version__, torch.ones(1,device='cuda'))
"""


def run(*cmd):
    subprocess.run(list(map(str, cmd)), cwd=ROOT, check=True)


def auxiliary_python():
    py = AUX / "Scripts" / "python.exe"
    marker = AUX / ".paper_setup"
    key = sha256(REQUIREMENTS.read_bytes() + Path(__file__).read_bytes()).hexdigest()
    if not py.is_file():
        venv.create(AUX, with_pip=True)
    if not marker.exists() or marker.read_text() != key:
        print("Installing auxiliary dependencies into", AUX, flush=True)
        run(py, "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools>=79,<81")
        run(
            py,
            "-m",
            "pip",
            "install",
            "torch==2.8.0+cu126",
            "torchaudio==2.8.0+cu126",
            "--index-url",
            "https://download.pytorch.org/whl/cu126",
        )
        run(
            py,
            "-m",
            "pip",
            "install",
            "-r",
            REQUIREMENTS,
            "torch==2.8.0+cu126",
            "torchaudio==2.8.0+cu126",
        )
        run(py, "-m", "pip", "install", "--no-deps", "funasr==1.3.1")
    run(
        py,
        "-c",
        CUDA
        + """
import sys
sys.path.insert(0,'src')
from ams.benchmark.compat import patch_nemo_windows_compat
patch_nemo_windows_compat()
from nemo.collections.asr.models import SortformerEncLabelModel, EncDecSpeakerLabelModel
from silero_vad import load_silero_vad
""",
    )
    run(
        py,
        "-c",
        """from modelscope.pipelines.audio.segmentation_clustering_pipeline import SegmentationClusteringPipeline
from modelscope.models.audio.sv.cluster_backend import SpectralCluster
from funasr import AutoModel""",
    )
    marker.write_text(key)
    return py


def evaluate(py, data, out):
    run(py, RUNNER, "evaluate", *data, "--out", out)
    with (out / "comparison.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = {r["method"]: r for r in csv.DictReader(f) if r["selector"] == "cam"}
    if (rows["ungated"]["labeled"], rows["current_0.77"]["kept_labeled"]) != ("181", "147"):
        print(
            "Timing export counts differ from 181/147. Inspect coverage.csv before interpreting results."
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study-python", type=Path, default=GPU)
    p.add_argument("--data-root", type=Path, default=ROOT / "data")
    p.add_argument("--baseline", type=Path, default=ROOT / "study_out_timeline_934da8a")
    p.add_argument("--selection", type=Path, default=ROOT / "study_out_selection")
    p.add_argument("--out", type=Path, default=ROOT / "study_out_paper")
    p.add_argument("--calibration", type=Path)
    p.add_argument("--mode", choices=("verify", "smoke", "native", "full"), default="smoke")
    a = p.parse_args()
    if sys.version_info[:2] != (3, 11) or sys.platform != "win32":
        p.error("Use the Windows Python 3.11 launcher, py -3.11")
    py = a.study_python.resolve()
    if not py.is_file():
        p.error("Use --study-python with the existing study venv's python.exe. See PAPER_GATES.md.")
    os.environ.update(
        PYANNOTE_METRICS_ENABLED="0",
        HF_HUB_DISABLE_TELEMETRY="1",
        WANDB_MODE="disabled",
        PYTHONUTF8="1",
        PYTHONUNBUFFERED="1",
    )
    data = ["--data-root", a.data_root.resolve()]
    base = ["--baseline", a.baseline.resolve()]
    select = ["--selection", a.selection.resolve()]
    out = a.out.resolve()
    run(py, RUNNER, "inventory", *base, *data, "--expected", 217)
    # First validate historical data and duration clocks. No model weights needed.
    check = out / "check"
    run(py, RUNNER, "screen", *base, *select, "--models", "--out", check)
    if a.mode == "verify":
        evaluate(py, data, check)
        return
    run(py, "-c", CUDA + "import pyannote.audio; print('pyannote.audio',pyannote.audio.__version__)")
    stages = STAGES[:1] if a.mode == "native" else STAGES
    interpreters = {"pyannote": py}
    for stage in stages:
        if stage != "pyannote" and "sortformer" not in interpreters:
            aux = auxiliary_python()
            interpreters.update({s: aux for s in STAGES[1:]})
        print("Smoke test:", stage, flush=True)
        run(
            interpreters[stage],
            RUNNER,
            "extract",
            *base,
            *data,
            "--model",
            stage,
            "--limit",
            "1",
            "--out",
            out,
        )
    if a.mode == "smoke":
        print("All four smoke tests passed. Use --mode full to resume on all 217 files.")
        return
    for stage in stages:
        print("Processing:", stage, flush=True)
        run(interpreters[stage], RUNNER, "extract", *base, *data, "--model", stage, "--out", out)
    options = ["--calibration", a.calibration.resolve()] if a.calibration else []
    run(py, RUNNER, "screen", *base, *select, "--models", *stages, *options, "--out", out)
    evaluate(py, data, out)
    print("Completed", a.mode, "study. Only the new aggregate_report.zip is intended for sharing.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(
            f"Study stopped at exit code {e.returncode}. Fix the error above and repeat the command to resume."
        )
