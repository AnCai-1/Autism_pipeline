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
    by_id = {key(r):r for r in scores}
    require(len(scores)==len(pool) and set(by_id)==set(map(key,pool)), "Evaluation inventory mismatch")
    for r in pool:
        s = by_id[key(r)]
        p = r["predicted_seconds"]
        require(math.isclose(float(s["target_seconds"]),p,abs_tol=1e-6), "Baseline changed")
        ref = float(s["reference_seconds"]) if s["reference_seconds"] else None
        acc = 100*min(ref,p)/max(ref,p) if ref is not None else None
        if acc is not None:
            require(math.isclose(acc,float(s["duration_accuracy_pct"]),abs_tol=1e-7),
                    "Workbook duration score mismatch")
        r.update(accuracy=acc, error=abs(ref-p) if ref is not None else None,
                 f1=float(s["f1"]) if s["f1"] else None,
                 low=acc is not None and acc<80, good=acc is not None and acc>=80,
                 severe=acc is not None and acc<50)
    def avg(rows, metric):
        values=[r[metric] for r in rows if r[metric] is not None]
        return round(mean(values),6) if values else None
    result=[]
    for pa in ["All",*sorted({r["participant"] for r in pool},key=lambda s:int(s[2:]))]:
        rows=[r for r in pool if pa=="All" or r["participant"]==pa]
        for budget in BUDGETS:
            for method in METHODS:
                accepted=[r for r in rows if keep(r,method,budget)]
                flags=[r for r in rows if not keep(r,method,budget)]
                result.append(dict(participant=pa,method=method,retention_pct=budget,
                    kept=len(accepted),flagged=len(flags),
                    duration_n=sum(r["accuracy"] is not None for r in accepted),
                    failures_total=sum(r["low"] for r in rows),
                    failures_caught=sum(r["low"] for r in flags),
                    failures_left=sum(r["low"] for r in accepted),
                    reliable_lost=sum(r["good"] for r in flags),
                    reliable_kept=sum(r["good"] for r in accepted),
                    severe_caught=sum(r["severe"] for r in flags),
                    unscored_flags=sum(r["accuracy"] is None for r in flags),
                    extra_failures_caught=sum(r["low"] and keep(r,"timeline",budget) for r in flags),
                    previously_caught_now_missed=sum(r["low"] and not keep(r,"timeline",budget)
                                                     for r in accepted),
                    mean_accuracy_pct=avg(accepted,"accuracy"),mae_sec=avg(accepted,"error"),
                    f1_n=sum(r["f1"] is not None for r in accepted),mean_f1=avg(accepted,"f1")))
    b=next(r for r in result if r["method"]=="timeline" and r["retention_pct"]==80)
    require([b[k] for k in ("kept","duration_n","failures_total","failures_caught","reliable_kept",
                            "f1_n","severe_caught")]==[176,175,65,27,137,146,12],
            "Baseline counts differ. Check that evaluated_recordings.csv is from the same run.")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study",type=Path,default=Path("study_out_segments"))
    parser.add_argument("--out",type=Path,default=Path("study_out_gate_trial"))
    args=parser.parse_args()
    study=json.loads((args.study/"segment_decisions.json").read_text(encoding="utf-8-sig"))
    pool=rank_inputs(study)
    args.out.mkdir(exist_ok=True,parents=True)
    frozen=args.out/"private_ranks.csv"
    save(frozen,pool)
    digest=hashlib.sha256(frozen.read_bytes()).hexdigest()
    print("Frozen audio-only rankings, SHA-256",digest,flush=True)
    result=evaluate(pool,args.study/"evaluated_recordings.csv")
    save(args.out/"gate_summary.csv",result)
    print("80% retention        caught   missed   reliable kept   severe caught   mean accuracy")
    for r in result:
        if r["participant"]=="All" and r["retention_pct"]==80:
            print(f"{r['method']:<21}{r['failures_caught']:>3}{r['failures_left']:>9}"
                  f"{r['reliable_kept']:>13}{r['severe_caught']:>16}{r['mean_accuracy_pct']:>17.2f}%")
    print("Summary:",args.out/"gate_summary.csv")
    print("Keep private_ranks.csv local. It includes recording identifiers.")


if __name__=="__main__":
    main()
