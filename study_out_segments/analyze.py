"""Validate and inspect the published CAM++ study summaries using only Python 3."""
import argparse
import csv
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
METHODS = ("baseline", "recovery", "removal", "combined")
GATES = {"ungated": "ungated", "90": "keep_90", "80": "keep_80", "60": "keep_60"}


def read(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key(r):
    return r["participant"], r["variant"], r["setting"]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate():
    source = read("comparison.csv")
    rows = read("overall.csv") + read("per_participant.csv")
    table = {key(r): r for r in rows}
    check(len(source) == len(rows) == len(table) == 304, "Unexpected study dimensions")
    check({key(r) for r in source} == set(table), "Mismatched study rows")
    for raw in source:
        check(raw.items() <= table[key(raw)].items(), f"CSV disagreement in {key(raw)}")
    participants = sorted({k[0] for k in table} - {"All"}, key=lambda p: int(p[2:]))
    check(len(participants) == 18, "Participant count mismatch")
    for gate in GATES.values():
        for method in METHODS:
            g = table["All", method, gate]
            parts = [table[p, method, gate] for p in participants]
            for r in [g] + parts:
                b = table[r["participant"], "baseline", gate]
                for col in ("total", "retained", "flagged", "duration_scored", "timing_scored"):
                    check(r[col] == b[col], f"Unexpected {col} in {key(r)}")
                low = int(b["below_80_retained"]) - int(r["fixed_retained"]) + int(r["new_failures_retained"])
                check(low == int(r["below_80_retained"]), f"Transition mismatch in {key(r)}")
            for col in ("total", "retained", "flagged", "duration_scored", "timing_scored",
                        "below_80_retained", "fixed_retained", "new_failures_retained"):
                check(sum(int(r[col]) for r in parts) == int(g[col]), f"Participant sum mismatch for {col}")
            for metric, count in (("mean_duration_accuracy_pct", "duration_scored"),
                                  ("mae_seconds", "duration_scored"), ("mean_f1", "timing_scored")):
                pooled = sum(float(r[metric]) * int(r[count]) for r in parts if int(r[count])) / int(g[count])
                check(isclose(pooled, float(g[metric]), abs_tol=1e-9), f"Pooled mean mismatch for {metric}")
    return table, participants


def fmt(row, col, decimals):
    return f"{float(row[col]):.{decimals}f}" if row[col] else "-"


def main():
    table, participants = validate()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pa", default="All", choices=["All", "each"] + participants)
    parser.add_argument("--retention", choices=GATES)
    parser.add_argument("--method", choices=METHODS)
    args = parser.parse_args()
    print("Checked 304 summary rows across 18 participants.")
    print("PA    Target   Method     Kept Dur.n  Acc.%   MAE.s  F1.n     F1  Low Fixed New")
    for p in participants if args.pa == "each" else [args.pa]:
        for t, gate in GATES.items():
            if args.retention and t != args.retention:
                continue
            for m in METHODS:
                if args.method and m != args.method:
                    continue
                r = table[p, m, gate]
                print(f"{p:<5} {t:<8} {m:<9} {r['retained']:>5} {r['duration_scored']:>5} "
                      f"{fmt(r,'mean_duration_accuracy_pct',2):>6} {fmt(r,'mae_seconds',2):>7} "
                      f"{r['timing_scored']:>5} {fmt(r,'mean_f1',4):>6} {r['below_80_retained']:>4} "
                      f"{r['fixed_retained']:>5} {r['new_failures_retained']:>3}")


if __name__ == "__main__":
    main()
