"""Recording-level reliability scores computed from model outputs."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from math import ceil, isfinite

from ams.benchmark.timeline import Range, merge_ranges, overlap_duration, total_duration

SIGNALS = ("segmentation_support", "speaker_separation", "timeline_disagreement")
REQUIRED = ("segmentation_support", "timeline_disagreement")


def measure(
    primary: list[Range],
    vad: list[Range] | None,
    secondary: list[Range] | None,
    selected_speaker: str | None,
    speaker_scores: Mapping[str, float] | None,
) -> dict[str, float | None]:
    primary = merge_ranges(primary)
    primary_sec = total_duration(primary)
    support = overlap_duration(primary, vad) / primary_sec if vad is not None and primary_sec else None

    separation = None
    if selected_speaker is not None and speaker_scores is not None:
        if selected_speaker not in speaker_scores:
            raise ValueError("selected_speaker must have a matching score")
        if not all(isfinite(score) and -1 <= score <= 1 for score in speaker_scores.values()):
            raise ValueError("speaker_scores must contain finite cosine scores between -1 and 1")
        other = [score for speaker, score in speaker_scores.items() if speaker != selected_speaker]
        if other:
            separation = speaker_scores[selected_speaker] - max(other)

    disagreement = None
    if secondary is not None:
        secondary = merge_ranges(secondary)
        overlap = overlap_duration(primary, secondary)
        union = primary_sec + total_duration(secondary) - overlap
        if union:
            disagreement = 1 - overlap / union

    return dict(segmentation_support=support, speaker_separation=separation, timeline_disagreement=disagreement)


def _risks(row: Mapping) -> dict[str, float]:
    adverse = {}
    for name in SIGNALS:
        score = row.get(name)
        if score is not None:
            lo, hi = (-2, 2) if name == "speaker_separation" else (0, 1)
            if not isfinite(score) or not lo - 1e-9 <= score <= hi + 1e-9:
                raise ValueError(f"Invalid {name} in {row.get('recording_id', 'recording')}")
            adverse[name] = score if name == "timeline_disagreement" else -score
    return adverse


def _percentiles(row: Mapping, distributions: Mapping[str, Sequence[float]]) -> dict[str, float]:
    percentiles = {}
    for name, risk in _risks(row).items():
        samples = distributions[name]
        if samples:
            # Equal values share the midpoint rank, so ties make the same decision.
            percentiles[name] = (bisect_left(samples, risk) + bisect_right(samples, risk)) / (2 * len(samples))
    return percentiles


def calibrate(rows: list[dict], review_fraction: float) -> dict:
    if not 0 <= review_fraction < 1:
        raise ValueError("review_fraction must be in [0, 1)")
    usable = [row for row in rows if all(row.get(name) is not None for name in REQUIRED)]
    if not usable:
        raise ValueError("Calibration needs recordings with both VAD support and model agreement")
    risks = [_risks(row) for row in usable]
    distributions = {name: sorted(row[name] for row in risks if name in row) for name in SIGNALS}
    combined = sorted(max(_percentiles(row, distributions).values()) for row in usable)
    index = ceil((1 - review_fraction) * len(combined)) - 1
    return {
        "review_fraction_requested": review_fraction,
        "cutoff": combined[index],
        "development_inputs": len(rows),
        "development_usable": len(usable),
        "risk_distributions": distributions,
    }


def decide(row: dict, calibration: Mapping) -> dict:
    percentiles = _percentiles(row, calibration["risk_distributions"])
    missing = [name for name in SIGNALS if name not in percentiles]
    missing_required = [name for name in REQUIRED if name in missing]
    risk = max(percentiles.values(), default=None)
    reason = None
    if missing_required:
        reason = "Unavailable: " + ", ".join(missing_required)
    elif risk is not None and risk > calibration["cutoff"]:
        drivers = [name for name, value in percentiles.items() if value == risk]
        reason = "Above cutoff: " + ", ".join(drivers)
    return {
        **row,
        "risk_percentiles": percentiles,
        "unavailable_signals": missing,
        "combined_risk": risk,
        "decision": "review" if reason else "accept",
        "review_reason": reason,
    }
