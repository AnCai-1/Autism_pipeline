"""Conservative CAM++ edits to a frozen target timeline, without reference labels."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from math import ceil, isfinite

import numpy as np

from ams.benchmark.runner import _embedding_clip
from ams.benchmark.study_gating import CLIP_SEC, MIN_VAD_SUPPORT
from ams.benchmark.timeline import clip_ranges, merge_ranges, overlap_duration
from ams.dsp.embedding import cosine_similarity

METHODS = ("baseline", "recovery", "removal", "combined")
# Experimental abstention band around the CAM++ operating point of 0.31.
RECOVER_AT = 0.41
REMOVE_AT = 0.21
MAX_WINDOW_SEC = 5.0


def solo_spans(speakers, boundary, duration):
    """Keep only uninterrupted, single-speaker portions after the opening."""
    events = defaultdict(list)
    for speaker, turns in speakers.items():
        for start, end in clip_ranges(turns, boundary, duration):
            events[start].append((speaker, True))
            events[end].append((speaker, False))
    active = set()
    previous = boundary
    for t, changes in sorted(events.items()):
        if len(active) == 1 and previous < t:
            yield next(iter(active)), previous, t
        for speaker, entering in changes:
            if entering:
                active.add(speaker)
            else:
                active.remove(speaker)
        previous = t


def windows(speakers, vad, boundary, duration):
    """Split long solo spans evenly. Never pad a short fragment to make it eligible."""
    voice = clip_ranges(vad, boundary, duration)
    ends = [end for _, end in voice]
    for speaker, start, end in solo_spans(speakers, boundary, duration):
        if end - start < CLIP_SEC:
            continue
        count = ceil((end - start) / MAX_WINDOW_SEC)
        step = (end - start) / count
        for i in range(count):
            left = start + i * step
            right = end if i + 1 == count else start + (i + 1) * step
            first = bisect_right(ends, left)
            last = bisect_right(ends, right, lo=first)
            support = overlap_duration([(left, right)], voice[first:last+1]) / (right - left)
            if support >= MIN_VAD_SUPPORT:
                yield speaker, left, right, support


def measure(cam, prototype, y, sr, source, boundary):
    """One embedding per eligible window, including clusters too small for selection."""
    result = []
    for speaker, start, end, support in windows(
        source["speakers"], source["vad"], boundary, source["duration_sec"]
    ):
        vector = cam.embed(_embedding_clip(y, sr, start, end), sr).vector
        score = cosine_similarity(vector, prototype)
        if not isfinite(score) or np.linalg.norm(vector) <= 1e-12:
            raise ValueError(f"Invalid CAM++ embedding for {speaker} at {start:.3f}s")
        result.append(dict(speaker=speaker, start=start, end=end, vad_support=support, cosine=score))
    return result


def subtract_windows(baseline, removals):
    """Remove disjoint subintervals, retaining both sides of a partially edited turn."""
    result = []
    remaining = iter(merge_ranges(removals))
    cut = next(remaining, None)
    for start, end in baseline:
        while cut and cut[0] < end:
            left, right = cut
            if left < start or right > end:
                raise ValueError("Removal falls outside the baseline target")
            if start < left:
                result.append((start, left))
            start = right
            cut = next(remaining, None)
        if start < end:
            result.append((start, end))
    if cut:
        raise ValueError("Removal falls outside the baseline target")
    return result


def predictions(baseline, selected, scores, *, recover_at=RECOVER_AT, remove_at=REMOVE_AT):
    """Apply edits independently to the original selection, never to the opening."""
    if not -1 <= remove_at < recover_at <= 1:
        raise ValueError("Expected -1 <= remove_at < recover_at <= 1")
    keep = merge_ranges(baseline)
    additions, removals = [], []
    for row in scores:
        interval = (row["start"], row["end"])
        if row["speaker"] == selected:
            if row["cosine"] <= remove_at:
                removals.append(interval)
        elif row["cosine"] >= recover_at:
            additions.append(interval)
    if overlap_duration(keep, additions) > 0:
        raise ValueError("Recovery overlaps the baseline target")
    trimmed = subtract_windows(keep, removals)
    return dict(baseline=keep, recovery=merge_ranges(keep + additions),
                removal=trimmed, combined=merge_ranges(trimmed + additions))
