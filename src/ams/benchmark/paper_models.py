"""Lazy model adapters. Load exactly one model family per process."""

from __future__ import annotations

import os
from collections import defaultdict

import numpy as np

from ams.benchmark.paper_gates import earliest, iou, separation, support
from ams.benchmark.timeline import clip_ranges, merge_ranges

PYANNOTE = "pyannote/speaker-diarization-community-1"
REVISION = "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee"
SORTFORMER = "nvidia/diar_streaming_sortformer_4spk-v2.1"
TITANET = "nvidia/speakerverification_en_titanet_large"
THREED = "iic/speech_campplus_speaker-diarization_common"
SR = 16000


def match_centroid(native, target):
    """Rerunning diarization can permute labels. Never join on the label string."""
    if not target or not native:
        return None, None
    ranking = sorted(((iou(spans, target), name) for name, spans in native.items()), reverse=True)
    best, label = ranking[0]
    # Reject a majority mismatch or tied match rather than attach the wrong centroid.
    if best <= 0.5 or (len(ranking) > 1 and best == ranking[1][0]):
        return None, best
    return label, best


class NativePyannote:
    def __init__(self, device="cuda"):
        import torch
        from pyannote.audio import Pipeline

        self.pipe = Pipeline.from_pretrained(PYANNOTE, revision=REVISION)
        if self.pipe is None:
            raise RuntimeError("Log into Hugging Face locally and accept the Community-1 terms.")
        self.pipe.to(torch.device(device))
        self.pipe.segmentation_batch_size = self.pipe.embedding_batch_size = 1

    def __call__(self, y, windows, boundary, end):
        import torch
        from pyannote.audio import Inference
        from pyannote.core import SlidingWindowFeature

        # Community-1's ordinary segmentation hook contains hard decisions.
        # Observe soft posteriors before powerset conversion without changing clustering.
        infer = self.pipe._segmentation
        activity = []

        def capture(module, inputs):
            local = module.to_multilabel(inputs[0], soft=True)
            activity.append(local.amax(dim=-1, keepdim=True).cpu().numpy())

        grids = []

        def hook(step, artifact, **kwargs):
            if step == "segmentation" and hasattr(artifact, "sliding_window"):
                grids.append((artifact.sliding_window, artifact.data.shape[:2]))

        handle = infer.conversion.register_forward_pre_hook(capture)
        try:
            with torch.inference_mode():
                result = self.pipe({"waveform": torch.from_numpy(y)[None], "sample_rate": SR}, hook=hook)
        finally:
            handle.remove()
        if not grids or not activity:
            raise RuntimeError("Expected pyannote.audio 4.0.4 powerset outputs")
        chunks = np.concatenate(activity)
        grid, shape = grids[-1]
        if chunks.shape[:2] != shape:
            raise ValueError("Pyannote frame count mismatch")
        track = Inference.aggregate(
            SlidingWindowFeature(chunks, grid), frames=infer.model.receptive_field, hamming=False
        )
        times = track.sliding_window[0].middle + np.arange(len(track.data)) * track.sliding_window.step
        ann = result.speaker_diarization
        centroids = {}
        if result.speaker_embeddings is not None:
            centroids = dict(zip(ann.labels(), result.speaker_embeddings, strict=True))
        native = {
            s: clip_ranges([(x.start, x.end) for x in ann.label_timeline(s)], boundary, end)
            for s in ann.labels()
        }
        out = {}
        for selector, spans in windows.items():
            name, score = match_centroid(native, spans)
            out[selector] = dict(
                alignment_iou=score,
                aligned=name is not None,
                **support(times, track.data[:, 0], spans),
                **separation(centroids, name),
            )
        return out


def binarize_sortformer(scores, step, duration):
    if (
        scores.ndim != 2
        or scores.shape[1] != 4
        or not np.isfinite(scores).all()
        or abs(len(scores) * step - duration) > max(1.0, 3 * step)
    ):
        raise ValueError("Sortformer output has an unexpected time base or number of speakers")
    if np.min(scores) < 0 or np.max(scores) > 1:
        raise ValueError("Expected Sortformer posterior probabilities")
    speakers = {}
    for col in range(4):
        changes = np.diff(np.r_[0, scores[:, col] >= 0.7, 0])
        starts, ends = np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)
        spans = [
            (i * step, min(j * step, duration)) for i, j in zip(starts, ends) if (j - i) * step >= 0.1
        ]
        speakers[str(col)] = merge_ranges(spans, gap=0.099999)
    return speakers


def nemo_checkpoint(model_id):
    from huggingface_hub import hf_hub_download

    revisions = {
        SORTFORMER: "cd03eee90fbec18297ac31b8c21546e596b7f71c",
        TITANET: "0dc382f40121a5fbd34db10a2bb04d826c2be6a8",
    }
    return hf_hub_download(model_id, model_id.split("/")[-1] + ".nemo", revision=revisions[model_id])


class Sortformer:
    def __init__(self, device="cuda"):
        self.device = device
        from ams.benchmark.compat import patch_nemo_windows_compat

        patch_nemo_windows_compat()
        from nemo.collections.asr.models import SortformerEncLabelModel

        self.model = (
            SortformerEncLabelModel.restore_from(nemo_checkpoint(SORTFORMER), map_location="cpu")
            .to(device)
            .eval()
        )
        if not self.model.streaming_mode:
            raise RuntimeError("A streaming four-speaker model is needed for long recordings")
        self.step = (
            float(self.model.cfg.preprocessor.window_stride) * self.model.cfg.encoder.subsampling_factor
        )

    def __call__(self, y):
        import torch

        # Keep one speaker state for the entire recording. Bound GPU memory used
        # by the acoustic frontend by processing the waveform in 60-second blocks.
        features = []
        with torch.inference_mode():
            for start in range(0, len(y), 60 * SR):
                # A short final block needs enough samples for the STFT.
                chunk = torch.from_numpy(y[start : start + 60 * SR])[None].to(self.device)
                n = chunk.shape[1]
                if n < 1024:
                    chunk = torch.nn.functional.pad(chunk, (0, 1024 - n))
                feat, length = self.model.preprocessor(
                    input_signal=chunk, length=torch.tensor([chunk.shape[1]], device=self.device)
                )
                frames = min(
                    int(length.item()),
                    int(np.ceil(n / (SR * self.model.cfg.preprocessor.window_stride))),
                )
                features.append(feat[:, :, :frames].cpu())
            signal = torch.cat(features, dim=2).to(self.device)
            scores = self.model.forward_streaming(
                signal, torch.tensor([signal.shape[2]], device=self.device)
            )
        return binarize_sortformer(scores[0].cpu().numpy(), self.step, len(y) / SR)


def vad_windows(regions, width=24000):
    """Partition each Silero region exactly, centering the embedding crop in each piece."""
    for region in regions:
        a, b = int(region["start"]), int(region["end"])
        if b <= a:
            continue
        steps = (b - a + width - 1) // width
        for i in range(steps):
            left = a + (b - a) * i // steps
            right = a + (b - a) * (i + 1) // steps
            offset = max(a, min(b - width, (left + right - width) // 2))
            yield left, right, offset, min(b, offset + width)


def cluster_titanet(segments, vectors):
    from scipy.cluster.hierarchy import fcluster, linkage

    if not segments:
        return {}
    if (
        len(segments) != len(vectors)
        or not np.isfinite(vectors).all()
        or (np.linalg.norm(vectors, axis=1) == 0).any()
    ):
        raise ValueError("Invalid TitaNet embeddings")
    labels = [1]
    if len(segments) > 1:
        tree = linkage(vectors, method="average", metric="cosine")
        labels = fcluster(tree, t=0.65, criterion="distance")
    speakers = defaultdict(list)
    for label, (a, b, _, _) in zip(labels, segments):
        speakers[str(label)].append((a / SR, b / SR))
    return {s: merge_ranges(v) for s, v in speakers.items()}


class SileroTitanet:
    def __init__(self, device="cuda"):
        self.device = device
        from ams.benchmark.compat import patch_nemo_windows_compat

        patch_nemo_windows_compat()
        from nemo.collections.asr.models import EncDecSpeakerLabelModel
        from silero_vad import load_silero_vad

        self.vad = load_silero_vad()
        self.model = (
            EncDecSpeakerLabelModel.restore_from(nemo_checkpoint(TITANET), map_location="cpu")
            .to(device)
            .eval()
        )

    def __call__(self, y):
        import torch
        from silero_vad import get_speech_timestamps

        regions = get_speech_timestamps(torch.from_numpy(y), self.vad, sampling_rate=SR)
        windows = list(vad_windows(regions))
        vectors = []
        with torch.inference_mode():
            for start in range(0, len(windows), 16):
                clips = [torch.from_numpy(y[i:j]) for _, _, i, j in windows[start : start + 16]]
                lengths = torch.tensor([len(x) for x in clips], device=self.device)
                batch = torch.nn.utils.rnn.pad_sequence(clips, batch_first=True).to(self.device)
                _, emb = self.model(input_signal=batch, input_signal_length=lengths)
                vectors.extend(emb.cpu().numpy())
        return cluster_titanet(windows, vectors)


class ThreeDSpeaker:
    def __init__(self, device="gpu"):
        from modelscope.hub.snapshot_download import snapshot_download
        from modelscope.pipelines import pipeline
        from modelscope.utils.constant import Tasks

        # This repository also contains unrelated video models. Only the
        # clustering configuration is used. It names the three audio submodels.
        config = snapshot_download(THREED, allow_patterns=["configuration.json"])
        self.pipe = pipeline(task=Tasks.speaker_diarization, model=config, device=device)

    def __call__(self, y):
        # A model exception is never treated as an empty successful prediction.
        output = self.pipe(y)
        speakers = defaultdict(list)
        for a, b, who in output["text"]:
            speakers[str(who)].append((float(a), float(b)))
        return speakers


def seed_inference():
    import random

    import torch

    random.seed(1729)
    np.random.seed(1729)
    torch.manual_seed(1729)


def load_model(name):
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required for extraction. Check the selected Python and nvidia-smi.")
    os.environ.setdefault("WANDB_MODE", "disabled")
    print("GPU:", torch.cuda.get_device_name(0), flush=True)
    return {
        "pyannote": NativePyannote,
        "sortformer": Sortformer,
        "titanet": SileroTitanet,
        "3dspeaker": ThreeDSpeaker,
    }[name]()


def auxiliary(model, y, boundary, duration):
    speakers = model(y)
    if any(
        not np.isfinite([a, b]).all() or a < 0 or b <= a or b > duration + 1
        for spans in speakers.values()
        for a, b in spans
    ):
        raise ValueError("Invalid auxiliary model intervals")
    selected = earliest(speakers)
    return clip_ranges(speakers.get(selected, []), boundary, duration)
