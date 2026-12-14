"""Compare target speaker rules on a single set of diarization and enrollment inputs."""

from math import isfinite

from ams.benchmark.runner import _embedding_clip
from ams.benchmark.study_gating import COSINE_BAND, cluster_candidates, select_cluster
from ams.benchmark.timeline import clip_ranges
from ams.dsp.embedding import cosine_similarity

METHODS = ("current", "max_cosine", "weighted", "matched_seconds")
# CAM++ model configuration (iic/speech_campplus_sv_zh-cn_16k-common).
MATCH_THRESHOLD = 0.31
MIN_TURN_SEC = 0.5


def measure_candidates(cam, prototype, y, sr, speakers, vad, boundary):
    """Reuse baseline eligibility and score whole turns for those same speakers."""
    candidates = cluster_candidates(cam, prototype, y, sr, speakers, vad, boundary)
    for speaker, candidate in candidates.items():
        matched = considered = 0.0
        count = 0
        for start, end in clip_ranges(speakers[speaker], boundary, len(y) / sr):
            if end - start < MIN_TURN_SEC:
                continue
            clip = _embedding_clip(y, sr, start, end)
            score = cosine_similarity(cam.embed(clip, sr).vector, prototype)
            if not isfinite(score):
                raise ValueError("Non-finite CAM++ turn similarity")
            count += 1
            considered += end - start
            if score >= MATCH_THRESHOLD:
                matched += end - start
        candidate.update(matched_sec=matched, considered_sec=considered, turns_scored=count)
    return candidates


def selections(candidates):
    """Use cosine, then duration, then speaker ID to break ties in the alternatives."""
    if not candidates:
        return dict.fromkeys(METHODS)
    total = sum(c["natural_speech_sec"] for c in candidates.values())

    def best(score):
        return min(candidates, key=lambda s: (
            -score(candidates[s]), -candidates[s]["cosine"],
            -candidates[s]["natural_speech_sec"], s,
        ))

    return {
        "current": select_cluster(candidates),
        "max_cosine": best(lambda c: c["cosine"]),
        "weighted": best(lambda c: c["cosine"] + COSINE_BAND * c["natural_speech_sec"] / total),
        "matched_seconds": best(lambda c: c["matched_sec"]),
    }
