"""Audio-only gates from Table II of the wearable study. All input times are seconds."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import isfinite
from statistics import mean

import numpy as np

from ams.benchmark.timeline import (
    clip_ranges,
    merge_ranges,
    overlap_duration,
    total_duration,
)

# +1 = higher risk at larger values. The manuscript reverses the conventional
# orientation of support and activity entropy in this particular population.
DIRECTIONS = {
    "seg": {
        "support_mean": 1,
        "support_median": 1,
        "support_q10": 1,
        "support_q25": 1,
        "below_50": -1,
        "below_70": -1,
        "entropy_mean": -1,
        "entropy_q90": -1,
    },
    "sep": {"nearest": -1, "mean_distance": -1, "max_similarity": 1, "margin": -1},
    "dis": {
        "duration_deviation": 1,
        "duration_std": 1,
        "pair_iou": -1,
        "outside_consensus": 1,
        "consensus_iou": -1,
    },
}
COMPONENTS = tuple(key for group in DIRECTIONS.values() for key in group)
SELECTORS = ("cam", "first")
AUXILIARIES = ("sortformer", "titanet", "3dspeaker")


def earliest(speakers):
    return min(
        ((start, str(s)) for s, intervals in speakers.items() for start, _ in intervals),
        default=(None, None),
    )[1]


def targets(row, speakers):
    """Select on full-file outputs, then clip both clocks at exactly the cached boundary."""
    start, end = row["opening_end_sec"], row["duration_sec"]
    if not 0 < start < end:
        raise ValueError("Expected a shared enrollment opening shorter than this file.")
    cam = row["selected_speaker"]
    natural = clip_ranges(row["primary_ranges"], start, end)
    if cam is not None and cam not in speakers:
        raise ValueError("Cached CAM++ cluster missing from turns")
    if natural != clip_ranges(speakers.get(cam, []), start, end):
        raise ValueError("Cached CAM++ target and speaker timelines disagree")
    first = earliest(speakers)
    return {"cam": natural, "first": clip_ranges(speakers.get(first, []), start, end)}


def support(times, probabilities, intervals):
    """Count each frame centre once, with intervals closed on the left."""
    times = np.asarray(times, dtype=float)
    probabilities = np.asarray(probabilities, dtype=float)
    if times.ndim != 1 or times.shape != probabilities.shape or np.any(np.diff(times) <= 0):
        raise ValueError("Expected one probability per increasing frame time")
    slices = [(np.searchsorted(times, a), np.searchsorted(times, b)) for a, b in merge_ranges(intervals)]
    if not slices:
        return {}
    p = np.concatenate([probabilities[i:j] for i, j in slices])
    if not len(p):
        return {}
    if not np.isfinite(p).all() or p.min() < -1e-5 or p.max() > 1.00001:
        raise ValueError("Invalid probability inside the target timeline")
    p = np.clip(p, 0, 1)
    q = np.clip(p, 1e-12, 1 - 1e-12)
    entropy = -(q * np.log(q) + (1 - q) * np.log1p(-q))
    return {
        "support_mean": float(p.mean()),
        "support_median": float(np.median(p)),
        "support_q10": float(np.quantile(p, 0.1)),
        "support_q25": float(np.quantile(p, 0.25)),
        "below_50": float(np.mean(p < 0.5)),
        "below_70": float(np.mean(p < 0.7)),
        "entropy_mean": float(entropy.mean()),
        "entropy_q90": float(np.quantile(entropy, 0.9)),
    }


def separation(centroids, target):
    """Use native full-dimensional Pyannote embeddings, excluding zero padding."""
    vectors = {}
    for name, v in centroids.items():
        v = np.asarray(v, dtype=float)
        norm = np.linalg.norm(v)
        if v.ndim == 1 and isfinite(norm) and norm > 0:
            vectors[name] = v / norm
    if target not in vectors or len(vectors) < 2:
        return {}
    sims = np.clip([v @ vectors[target] for k, v in vectors.items() if k != target], -1, 1)
    nearest = 1 - float(max(sims))
    return {
        "nearest": nearest,
        "mean_distance": float(np.mean(1 - sims)),
        "max_similarity": float(max(sims)),
        "margin": nearest,
    }


def iou(a, b):
    intersection = overlap_duration(a, b)
    union = total_duration(a) + total_duration(b) - intersection
    return min(1.0, intersection / union) if union else 1.0


def consensus(timelines, minimum=None):
    """Exact sweep, including tied votes when an even number of systems ran."""
    if not timelines:
        raise ValueError("No voting systems")
    threshold = (len(timelines) + 1) // 2 if minimum is None else minimum
    changes = defaultdict(int)
    for spans in timelines:
        for a, b in merge_ranges(spans):
            changes[a] += 1
            changes[b] -= 1
    result, count, start = [], 0, None
    for t, change in sorted(changes.items()):
        if count >= threshold and t > start:
            result.append((start, t))
        count += change
        start = t
    return merge_ranges(result)


def disagreement(primary, auxiliaries):
    """None means unavailable. [] means a successful model detected no target speech."""
    primary = merge_ranges(primary)
    others = [merge_ranges(x) for x in auxiliaries if x is not None]
    if not others:
        return {}
    all_models = [primary, *others]
    common = consensus(all_models)
    durations = [total_duration(x) for x in all_models]
    return {
        "duration_deviation": abs(durations[0] - float(np.median(durations))),
        "duration_std": float(np.std(durations)),
        "pair_iou": mean(iou(primary, x) for x in others),
        "outside_consensus": max(0.0, durations[0] - overlap_duration(primary, common)),
        "consensus_iou": iou(primary, common),
    }


def calibrate(features):
    features = list(features)
    calibration = {}
    for name in COMPONENTS:
        values = [r[name] for r in features if r.get(name) is not None]
        if values:
            if not np.isfinite(values).all():
                raise ValueError(f"Invalid development feature {name}")
            calibration[name] = np.quantile(values, [0.1, 0.9]).tolist()
    return calibration


def leave_participant_out(rows, selector):
    """Fit separately by selector, never using the test participant or timing labels."""
    return {
        pa: calibrate(r[selector] for r in rows if r["participant"] != pa)
        for pa in sorted({r["participant"] for r in rows})
    }


def risks(features, calibration):
    result = {}
    for gate, terms in DIRECTIONS.items():
        parts = []
        for name, direction in terms.items():
            x = features.get(name)
            if x is None or name not in calibration:
                continue
            lo, hi = calibration[name]
            if not all(isfinite(v) for v in (x, lo, hi)) or hi < lo:
                raise ValueError(f"Invalid measurement or percentile pair for {name}")
            delta = x - lo if direction > 0 else hi - x
            parts.append(max(0.0, min(1.0, delta / (hi - lo + 1e-8))))
        result[gate] = mean(parts) if parts else None
    result["combined"] = max((v for v in result.values() if v is not None), default=None)
    return result


def accepted(score, cutoff):
    return score is not None and score <= cutoff


def current_features(prediction, speakers, selection):
    """Reproduce the original two-stage comparator from archived detector outputs."""
    target = prediction["selected_speaker"]
    if selection["chosen"]["current"] != target:
        raise ValueError("Selection and baseline cache disagree")
    gap = prediction.get("model_timeline_gap")
    if not target or gap is None:
        return None
    candidates = selection["candidates"]
    c = candidates[target]
    den = c["considered_sec"] + sum(item["matched_sec"] for item in candidates.values())
    start, end = prediction["opening_end_sec"], prediction["duration_sec"]
    spans = [clip_ranges(t, start, end) for t in speakers.values()]
    speech = total_duration(consensus(spans, 1))
    if not speech or not den:
        return None
    return {
        "timeline": gap,
        "turn_mismatch": 1 - 2 * c["matched_sec"] / den,
        "overlap": total_duration(consensus(spans, 2)) / speech,
    }


def current_stages(features, reference):
    if features is None:
        return None

    def midrank(name):
        values = reference[name]
        x = features[name]
        return bisect_left(values, x) + bisect_right(values, x)

    if any(len(reference[k]) != 220 for k in features):
        raise ValueError("Expected original 220-file two-stage calibration.")
    a = (midrank("timeline") + midrank("turn_mismatch")) / 880
    b = (midrank("timeline") + midrank("overlap")) / 880
    failed = a > 188 / 220 or (a == 188 / 220 and features["timeline"] >= 0.9202402746210762)
    return {"stage1": a, "stage2": b, "failed1": failed}
