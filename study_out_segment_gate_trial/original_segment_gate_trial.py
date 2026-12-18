"""Test whether proposed CAM++ edits predict errors in the unchanged baseline.

From the repository root on the study machine, run
    python segment_gate_trial.py
Python 3.10+ standard library only. Reads the original local study_out_segments
folder from experiment 2311e25. All rankings are frozen before evaluation.
Only gate_summary.csv contains aggregated output suitable for sharing.
"""
import argparse
import csv
import hashlib
import json
import math
from bisect import bisect_left, bisect_right
from pathlib import Path
from statistics import mean

METHODS = ("timeline", "timeline_plus_edits", "edits", "recovery", "removal")
BUDGETS = (90, 80, 75, 60)
SOURCE = "508f3f4850b238440f8c3a28a37a4f7349a18e93b7ace44102464b732b3a9ee1"


def require(ok, what):
    if not ok:
        raise ValueError(what)


def key(row):
    return row["participant"], row["recording_id"]


def duration(ranges):
    previous = total = 0.0
    for a, b in ranges:
        require(previous <= a < b and math.isfinite(b), "Invalid or overlapping timeline")
        total += b - a
        previous = b
    return total


def rank_inputs(study):
    require(study["gate_ranking"] == "timeline-disagreement", "Wrong baseline gate")
    require(study["baseline_sha256"] == SOURCE, "Expected the original 221-recording study")
    require((study["recover_at"], study["remove_at"]) == (.41, .21), "Use original segment cutoffs")
    records = study["recordings"]
    require(len(records) == len(set(map(key, records))) == 221, "Changed recording inventory")
    pool = []
    for r in records:
        t = {m: duration(r["ranges"][m]) for m in ("baseline","recovery","removal","combined")}
        p = t["baseline"]
        add, drop = t["recovery"] - p, p - t["removal"]
        require(min(add, drop) >= -1e-6 and math.isclose(t["combined"], p+add-drop, abs_tol=1e-6),
                "Inconsistent proposed edit durations")
        add, drop = max(0,add), max(0,drop)
        f = dict(participant=r["participant"], recording_id=r["recording_id"],
                 predicted_seconds=p, added_seconds=add, removed_seconds=drop,
                 original_rank=r["risk_rank"])
        if r["risk_rank"] is not None:
            require(p > 0 and 0 <= r["baseline_gap"] <= 1, "Invalid baseline")
            f.update(timeline=r["baseline_gap"], recovery=add/(p+add), removal=drop/p,
                     edits=(add+drop)/(p+add))
        pool.append(f)
    ranked = [r for r in pool if r["original_rank"] is not None]
    n = len(ranked)
    require(n == 220, "Expected 220 rankable recordings")
    for metric in ("timeline", "edits"):
        values = sorted(r[metric] for r in ranked)
        for r in ranked:
            r[metric+"_pct"] = (bisect_left(values, r[metric])+bisect_right(values,r[metric]))/(2*n)
    for r in ranked:
        r["timeline_plus_edits"] = (r["timeline_pct"] + r["edits_pct"])/2
    for method in METHODS:
        for j, r in enumerate(sorted(ranked, key=lambda x:(x[method],x["original_rank"])),1):
            r[method+"_rank"] = j
    for r, source in zip(pool,records):
        require(r.get("timeline_rank") == r["original_rank"], "Timeline rank mismatch")
        for t in (90,80,60):
            require(keep(r, "timeline", t)==source[f"keep_{t}"], "Baseline mask mismatch")
    return pool


def keep(r, method, t):
    return r.get(method+"_rank", math.inf) <= math.ceil(t*220/100)


def save(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        fields = sorted(set().union(*(r.keys() for r in rows)))
        csv.DictWriter(f,fieldnames=fields).writeheader()
        csv.DictWriter(f,fieldnames=fields).writerows(rows)


def evaluate(pool, path):
    # Called only after the audio-only rankings have been frozen.
    with path.open(encoding="utf-8-sig",newline="") as f:
        scores = [r for r in csv.DictReader(f) if r["variant"]=="baseline"]