"""Post-inference comparison of four segment policies on identical recording sets."""
from __future__ import annotations

import re
from math import isfinite
from statistics import mean

from ams.benchmark.segment_verification import METHODS
from ams.benchmark.study_gating import RETENTION_TARGETS
from ams.benchmark.timeline import total_duration

KEEP = [f"keep_{t}" for t in RETENTION_TARGETS]


def recording_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).strip().casefold().removesuffix(".wav"))


def duration_references(root, groups):
    """Read workbook totals only. Never copy per-recording prediction accuracy."""
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Install openpyxl in the study environment to evaluate.") from exc

    expected = {(pa, recording_key(wav.stem)): wav.stem
                for pa, files in groups.items() for wav in files}
    if len(expected) != sum(map(len, groups.values())):
        raise ValueError("Ambiguous normalized recording IDs within a participant")
    totals = {}
    for path in sorted(root.rglob("*")):
        match = re.fullmatch(r"(PA\d+)_comparison(?:_2)?\.xlsx", path.name, re.I)
        if not match or match[1].upper() not in groups:
            continue
        pa = match[1].upper()
        # PA7's older workbook has a different reference series.
        if pa == "PA7" and path.stem.lower() == "pa7_comparison":
            continue
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = next((s for s in book if s.title.strip().casefold() == "comparison"), None)
            if sheet is None:
                raise ValueError(f"No comparison sheet in {path}")
            data = sheet.iter_rows(values_only=True)
            header = [str(v).strip().casefold() for v in next(data)]
            if header.count("new labelling") != 1:
                raise ValueError(f"Expected one new labelling column in {path}")
            col = header.index("new labelling")
            for number, row in enumerate(data, 2):
                if len(row) < 2 or row[1] is None:
                    continue
                rid = expected.get((pa, recording_key(row[1])))
                if rid is None:
                    continue
                if (pa, rid) in totals:
                    raise ValueError(f"Duplicate reference for {pa}/{rid} at {path} row {number}")
                value = row[col] if col < len(row) else None
                if (type(value) not in (int, float) or not isfinite(value) or value < 0):
                    raise ValueError(f"Expected numeric seconds in {path} row {number}. "
                                     "Check the new labelling column and cached formula results.")
                totals[pa, rid] = (float(value), path.name, number)
        finally:
            book.close()
    if not totals:
        raise ValueError("No workbook totals matched. Check --reference-root and PA comparison files.")
    print(f"Matched {len(totals)}/{len(expected)} workbook totals.")
    for (pa, _), rid in expected.items():
        if (pa, rid) not in totals:
            print(f"No workbook total: {pa}/{rid}")
    return totals


def accuracy(seconds, reference):
    if reference is None or max(seconds, reference) == 0:
        return None
    return 100 * min(seconds, reference) / max(seconds, reference)


def score_variant(row, method, totals, timing):
    pa, rid = row["participant"], row["recording_id"]
    ref, workbook, number = totals.get((pa, rid), (None, None, None))
    ranges = row["ranges"]
    baseline = total_duration(ranges["baseline"])
    seconds = total_duration(ranges[method])
    before, after = accuracy(baseline, ref), accuracy(seconds, ref)
    paired = before is not None and after is not None
    added = total_duration(ranges["recovery"]) - baseline if method in ("recovery", "combined") else 0
    removed = baseline - total_duration(ranges["removal"]) if method in ("removal", "combined") else 0
    return dict(participant=pa, recording_id=rid, variant=method, status=row["status"],
                selected_speaker=row["selected_speaker"], windows_scored=row["windows_scored"],
                added_sec=added, removed_sec=removed, target_seconds=seconds,
                workbook=workbook, workbook_row=number, reference_seconds=ref,
                duration_accuracy_pct=after, abs_error_sec=abs(seconds-ref) if ref is not None else None,
                baseline_accuracy_pct=before,
                fixed=paired and before < 80 <= after, new_failure=paired and after < 80 <= before,
                f1=timing.get("f1"), timing_reference_sec=timing.get("ref_main_sec"),
                timing_issue=timing.get("unscored_reason"), baseline_rank=row["risk_rank"],
                **{k: row[k] for k in KEEP})


def average(rows, field):
    values = [r[field] for r in rows if r[field] is not None]
    return mean(values) if values else None


def summarize(scores, groups):
    result = []
    for pa in ["All", *sorted(groups)]:
        for method in METHODS:
            rows = [r for r in scores if r["variant"] == method
                    and (pa == "All" or r["participant"] == pa)]
            for setting in ["ungated", *KEEP]:
                kept = [r for r in rows if r.get(setting, True)]
                flags = [r for r in rows if not r.get(setting, True)]
                low = [r for r in rows if r["duration_accuracy_pct"] is not None
                       and r["duration_accuracy_pct"] < 80]
                caught = sum(not r.get(setting, True) for r in low)
                result.append(dict(
                    participant=pa, variant=method, setting=setting, total=len(rows),
                    retained=len(kept), flagged=len(flags),
                    duration_scored=sum(r["duration_accuracy_pct"] is not None for r in kept),
                    mean_duration_accuracy_pct=average(kept, "duration_accuracy_pct"),
                    mae_seconds=average(kept, "abs_error_sec"),
                    timing_scored=sum(r["f1"] is not None for r in kept),
                    mean_f1=average(kept, "f1"),
                    below_80_total=len(low), below_80_caught=caught,
                    below_80_retained=len(low)-caught,
                    above_or_at_80_flagged=sum(r["duration_accuracy_pct"] is not None
                                               and r["duration_accuracy_pct"] >= 80 for r in flags),
                    unscored_flagged=sum(r["duration_accuracy_pct"] is None for r in flags),
                    edited_retained=sum(r["added_sec"] > 0 or r["removed_sec"] > 0 for r in kept),
                    fixed_retained=sum(r["fixed"] for r in kept),
                    new_failures_retained=sum(r["new_failure"] for r in kept),
                    added_seconds_retained=sum(r["added_sec"] for r in kept),
                    removed_seconds_retained=sum(r["removed_sec"] for r in kept)))
    return result
