"""Install the Windows RTX 2080 study environment into the active Python 3.11 venv."""
import subprocess
import sys
from pathlib import Path


def install(*packages):
    subprocess.run([sys.executable, "-m", "pip", "install", *packages], check=True)


if __name__ == "__main__":
    if sys.prefix == sys.base_prefix or sys.version_info[:2] != (3, 11):
        sys.exit("Run this with Python 3.11 in your study virtual environment.")
    install("torch==2.8.0+cu126", "torchaudio==2.8.0+cu126",
            "--index-url", "https://download.pytorch.org/whl/cu126")
    subprocess.run([sys.executable, "-c", "import torch; torch.ones(1, device='cuda'); "
                    "print(torch.cuda.get_device_name(0), torch.__version__)"], check=True)
    repo = Path(__file__).resolve().parents[1]
    install("-e", str(repo), "pyannote.audio==4.0.4", "torchcodec==0.7.0",
            "pytorch-metric-learning==2.9.0", "huggingface-hub==0.36.2",
            "setuptools<81", "modelscope==1.30.0", "librosa", "webrtcvad-wheels",
            "hydra-core", "tensorboardX", "kaldiio", "torch-complex", "addict",
            "simplejson", "yapf", "openpyxl>=3.1,<4", "sentencepiece", "jieba", "jaconv", "jamo", "editdistance")
    # Use the Windows WebRTC wheel and the CAM++ inference dependencies above.
    install("--no-deps", "Resemblyzer==0.1.4", "funasr==1.3.1")
    subprocess.run([sys.executable, "-c",
                    "from pyannote.audio import Pipeline; from resemblyzer import VoiceEncoder; "
                    "from funasr import AutoModel; from funasr.models.campplus.model import CAMPPlus; "
                    "import webrtcvad"], check=True)
