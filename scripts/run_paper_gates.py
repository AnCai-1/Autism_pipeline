"""Local GPU extraction, frozen screening, then a separate post-enrollment evaluation."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ams.benchmark import paper_gates as gates
from ams.benchmark import paper_models as models
from ams.benchmark.timeline import (
    clip_ranges,
    overlap_duration,
    parse_main_timeline_csv,
    total_duration,
)
from ams.io.hashing import sha256_file

MODELS = ("pyannote", *gates.AUXILIARIES)
CUTOFFS = (0.95, 0.90, 0.80, 0.75, 0.50, 0.25)
OLD_REFERENCE = "41b9d11b31179eabaf5546210b3330cf69698d9f6f2e0d5258bf3eb2a80edf98"
VERSION = 1


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, sort_keys=True, allow_nan=False), encoding="utf8")
    tmp.replace(p)


def table(p, rows):
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    tmp.replace(p)


def identity(r):
    return r["participant"], r["recording_id"]


def load_rows(args):
    rows = read(args.baseline / "decisions.json")["recordings"]
    if len({identity(r) for r in rows}) != len(rows):
        raise ValueError("Duplicate baseline recording")
    for r in rows:
        pa, rid = identity(r)
        if (
            not re.fullmatch(r"PA\d+", pa)
            or not rid
            or any(c in rid for c in "/\\:")
            or r["status"] not in {"ok", "no_target_cluster"}
        ):
            raise ValueError("Invalid or failed baseline recording. Check the original prediction log.")
    return rows


def eligible(rows):
    return [r for r in rows if r["participant"] not in {"PA6", "PA17"}]


def source(args, r):
    pa, rid = identity(r)
    base = args.baseline / "cache-v1" / pa
    p = read(base / (rid + ".prediction.json"))
    t = read(base / (rid + ".turns.json"))
    if (
        p["signature"][0] != t["fingerprint"]
        or t["duration_sec"] != r["duration_sec"]
        or any(
            r[k] != p["prediction"][k]
            for k in ["selected_speaker", "primary_ranges", "opening_end_sec", "duration_sec"]
        )
    ):
        raise ValueError(f"{pa} cached decision mismatch. Restore the original timeline cache.")
    return t, gates.targets(r, t["speakers"])


def files(root, folder, suffix):
    if not root.is_dir():
        raise FileNotFoundError(f"No data root at {root}")
    for d in root.rglob("*"):
        if d.name.lower() != folder or not d.is_dir():
            continue
        pa = d.parent.name.upper()
        if re.fullmatch(r"PA\d+", pa):
            for f in d.iterdir():
                if f.is_file() and f.suffix.lower() == suffix:
                    yield pa, f


def wavs(args, rows):
    audio = {}
    for pa, p in files(args.data_root, "audio", ".wav"):
        k = (pa, p.stem)
        if k in audio:
            raise ValueError(f"Duplicate WAV for {pa}")
        audio[k] = p
    missing = Counter(r["participant"] for r in rows if identity(r) not in audio)
    if missing:
        raise ValueError(f"Missing baseline WAVs by participant: {dict(missing)}")
    return audio


def inventory(args):
    rows = load_rows(args)
    cohort = eligible(rows)
    audio = wavs(args, cohort)
    for r in cohort:
        source(args, r)
    print(f"Baseline {len(rows)}, WAVs found {len(audio)}, after PA6/PA17 exclusion {len(cohort)}")
    print("Eligible:", dict(Counter(r["participant"] for r in cohort)))
    if args.expected and len(cohort) != args.expected:
        raise ValueError("Unexpected eligible recording count. Verify the baseline folder.")


def cache_key(r, t, model):
    # Sign all inputs that could change the model result. Invalidate after adapter edits.
    return digest(
        [
            VERSION,
            model,
            sha256_file(Path(models.__file__)),
            sha256_file(Path(gates.__file__)),
            t["fingerprint"],
            r["opening_end_sec"],
            r["duration_sec"],
            r["primary_ranges"],
            r["selected_speaker"],
            t["speakers"],
        ]
    )


def destination(args, r, model):
    pa, rid = identity(r)
    return args.out / "private" / model / pa / (rid + ".json")


def extract(args):
    from ams.benchmark.audio import load_mono

    cohort = sorted(eligible(load_rows(args)), key=lambda x: (x["duration_sec"], identity(x)))
    if args.limit:
        cohort = cohort[: args.limit]
    audio = wavs(args, cohort)
    worker = None
    failures = 0
    for i, r in enumerate(cohort, 1):
        pa, rid = identity(r)
        path = audio[pa, rid]
        t, windows = source(args, r)
        filename = destination(args, r, args.model)
        signature = cache_key(r, t, args.model)
        tag = f"{args.model} {i}/{len(cohort)} {pa}"
        if filename.is_file() and read(filename).get("signature") == signature:
            print(tag, "cached", flush=True)
            continue
        if sha256_file(path) != t["fingerprint"]:
            raise ValueError(f"{tag} WAV fingerprint changed. Check the original files.")
        if worker is None:
            worker = models.load_model(args.model)
        print(tag, "running", flush=True)
        try:
            models.seed_inference()
            y, sr = load_mono(path)
            b, d = r["opening_end_sec"], r["duration_sec"]
            if abs(len(y) / sr - d) > 1 / sr:
                raise ValueError("Audio clock mismatch")
            if args.model == "pyannote":
                result = worker(y, windows, b, d)
            else:
                result = models.auxiliary(worker, y, b, d)
            save(filename, {"signature": signature, "result": result})
            del y
        except Exception as exc:
            failures += 1
            print(tag, type(exc).__name__, str(exc)[:300], file=sys.stderr, flush=True)
            if args.limit or failures >= 3:
                raise
    if failures:
        raise RuntimeError(f"{failures} missing outputs. Re-run this extraction to resume.")


def legacy(args, rows):
    if not args.selection:
        return {}
    raw = {}
    for r in rows:
        t, _ = source(args, r)
        pa, rid = identity(r)
        s = read(args.selection / "selection-cache" / pa / (rid + ".json"))
        raw[pa, rid] = gates.current_features(r, t["speakers"], s)
    ref = {
        k: sorted(v[k] for v in raw.values() if v is not None)
        for k in ("timeline", "overlap", "turn_mismatch")
    }
    if digest({k: [round(x, 8) for x in v] for k, v in ref.items()}) != OLD_REFERENCE:
        raise ValueError(
            "The original gate calibration has changed. Check the 221-file cache or omit --selection."
        )
    stages = {k: gates.current_stages(v, ref) for k, v in raw.items()}
    for cutoff, expected in [(0.77, 176), (0.7, 157)]:
        n = sum(keep_old(s, cutoff) for s in stages.values())
        if n != expected:
            raise ValueError(f"Original screening mismatch at {cutoff}")
    return stages


def keep_old(s, cutoff):
    return s is not None and not s["failed1"] and s["stage2"] < cutoff


def features(args, r):
    pa, rid = identity(r)
    t, windows = source(args, r)
    result = {}
    for model in args.models:
        p = destination(args, r, model)
        if not p.exists():
            raise ValueError(f"Missing {model} extraction for {pa}. Resume extract before screening.")
        cached = read(p)
        if cached["signature"] != cache_key(r, t, model):
            raise ValueError(f"Stale {model} features for {pa}. Resume extract before screening.")
        result[model] = cached["result"]
    out = {
        "participant": pa,
        "recording_id": rid,
        "duration_sec": r["duration_sec"],
        "opening_end_sec": r["opening_end_sec"],
        "targets": windows,
    }
    for selector in gates.SELECTORS:
        terms = result.get("pyannote", {}).get(selector, {})
        others = [result[k] for k in args.models if k != "pyannote"]
        out[selector] = dict(terms, **gates.disagreement(windows[selector], others))
    return out


def decisions(row, selector, old):
    scores = row["risks"][selector]
    flags = {"ungated": True}
    if selector == "cam" and old:
        for cutoff in (0.77, 0.70):
            flags[f"current_{cutoff:.2f}"] = keep_old(row["current"], cutoff)
    for gate, val in scores.items():
        for c in CUTOFFS:
            flags[f"{gate}_{c:.2f}"] = gates.accepted(val, c)
    return flags


def rank_masks(rows, selector, old):
    """Compare coverage on the audio cohort. Never rank on reference availability."""
    ranked = []
    for r in rows:
        if old:
            v = r["current"]
            if v is None:
                continue
            key = (v["failed1"], v["stage1"] if v["failed1"] else v["stage2"])
        else:
            score = r["risks"][selector]["combined"]
            if score is None:
                continue
            key = (score,)
        ranked.append((key, digest(identity(r)), identity(r)))
    if not ranked:
        return
    ordered = [k for _, _, k in sorted(ranked)]
    for percent in (90, 80, 70, 60, 50):
        kept = set(ordered[: round(len(rows) * percent / 100)])
        tag = ("current" if old else "combined") + f"_keep_{percent}"
        for r in rows:
            r["keep"][selector][tag] = identity(r) in kept


def screen(args):
    if not args.models and not args.selection:
        raise ValueError("Supply models or --selection for baseline-only screening")
    if len(set(args.models)) != len(args.models):
        raise ValueError("A model cannot vote twice")
    rows = load_rows(args)
    old = legacy(args, rows)
    items = [features(args, r) for r in eligible(rows)]
    if len({r["participant"] for r in items}) < 2 and not args.calibration:
        raise ValueError("Leave-one-participant-out requires at least two participants")
    frozen = read(args.calibration) if args.calibration else {}
    if args.calibration and not frozen.keys() <= set(gates.SELECTORS):
        raise ValueError("Calibration must be keyed by first and/or cam")
    tables = {}
    for selector in gates.SELECTORS:
        if selector in frozen:
            values = frozen[selector]
            if set(values) != set(gates.COMPONENTS):
                raise ValueError("Supply q10/q90 pairs for all Table II components.")
            tables[selector] = {p: values for p in {r["participant"] for r in items}}
        else:
            tables[selector] = gates.leave_participant_out(items, selector)
    for r in items:
        r["current"] = old.get(identity(r))
        r["risks"] = {}
        r["keep"] = {}
        for selector in gates.SELECTORS:
            scores = gates.risks(r[selector], tables[selector][r["participant"]])
            if selector == "cam" and not r["targets"]["cam"]:
                # No estimated participant cluster. Never clear this on disagreement alone.
                scores = {k: None for k in scores}
            r["risks"][selector] = scores
            flags = decisions(r, selector, bool(old))
            r["keep"][selector] = {
                k: v
                for k, v in flags.items()
                if k == "ungated"
                or k.startswith("current")
                or (
                    args.models
                    and (
                        k.startswith("combined")
                        or (k.startswith(("seg_", "sep_")) and "pyannote" in args.models)
                        or (k.startswith("dis_") and any(m != "pyannote" for m in args.models))
                    )
                )
            }
    if args.models:
        for selector in gates.SELECTORS:
            if not any(r["risks"][selector]["combined"] is not None for r in items):
                raise ValueError(
                    f"No available risks for {selector}. Check model caches and calibration."
                )
    if old:
        rank_masks(items, "cam", True)
    if args.models:
        for sel in gates.SELECTORS:
            rank_masks(items, sel, False)
    payload = {
        "version": VERSION,
        "models": args.models,
        "calibration": tables,
        "supplied_calibration": sorted(frozen),
        "recordings": items,
    }
    stamp = digest(payload)
    save(args.out / "private" / "frozen.json", {"digest": stamp, "payload": payload})
    print("Frozen", len(items), "recordings. SHA-256", stamp)
    for sel in gates.SELECTORS:
        print(
            sel,
            {
                k: sum(r["risks"][sel][k] is not None for r in items)
                for k in ("seg", "sep", "dis", "combined")
            },
        )


def canonical(name):
    return re.sub(r"^(?:(?:timeline|vad)_)+", "", name.casefold().removesuffix(".wav").replace("-", "_"))


def reference(paths, rid):
    if not paths:
        return "missing", None
    try:
        parsed = [parse_main_timeline_csv(p) for p in sorted(paths, key=lambda p: len(p.name))]
    except (ValueError, UnicodeError, KeyError, IndexError):
        return "invalid", None
    if any(
        not x.ranges or not all(math.isfinite(a) and math.isfinite(b) for a, b in x.ranges)
        for x in parsed
    ):
        return "invalid", None
    reason = "unique"
    if len(parsed) > 1:
        if (
            len(parsed) != 2
            or parsed[0].fps != 0
            or parsed[1].fps <= 0
            or parsed[0].ranges != [(round(a, 1), round(b, 1)) for a, b in parsed[1].ranges]
        ):
            return "ambiguous", None
        reason = "duplicate_verified"
    elif paths[0].name.lower().startswith("timeline_timeline_"):
        reason = "prefix_verified"
    if reason != "unique":
        with max(paths, key=lambda p: len(p.name)).open(encoding="utf-8-sig", newline="") as h:
            if {canonical(r.get("Name") or "") for r in csv.DictReader(h)} != {canonical(rid)}:
                return "ambiguous", None
    return reason, parsed[-1].ranges


def metrics(pred, ref, seconds):
    p, t = total_duration(pred), total_duration(ref)
    if not p + t:
        return None
    err = abs(p - t)
    return {
        "f1": 2 * overlap_duration(pred, ref) / (p + t),
        "accuracy": 100 * min(p, t) / max(p, t),
        "mae": err,
        "minutes_per_hour": 60 * err / seconds,
    }


def report(group, pa, selector, method):
    kept = [r for r in group if r["keep"][selector][method]]
    scored = [r for r in group if r["metrics"][selector] is not None]
    selected = [r for r in scored if r["keep"][selector][method]]
    flagged = [r for r in scored if not r["keep"][selector][method]]

    def avg(k):
        return mean(r["metrics"][selector][k] for r in selected) if selected else None

    def low(part, key="accuracy"):
        return sum(r["metrics"][selector][key] < (80 if key == "accuracy" else 0.8) for r in part)

    return {
        "participant": pa,
        "selector": selector,
        "method": method,
        "all_files": len(group),
        "kept_all": len(kept),
        "labeled": len(scored),
        "kept_labeled": len(selected),
        "labeled_retention": len(selected) / len(scored) if scored else None,
        "hours_kept_labeled": sum(r["duration_sec"] - r["opening_end_sec"] for r in selected) / 3600,
        "mean_f1": avg("f1"),
        "mean_accuracy_pct": avg("accuracy"),
        "mae_s": avg("mae"),
        "error_min_per_hour": avg("minutes_per_hour"),
        "below80": low(scored),
        "caught": low(flagged),
        "missed": low(selected),
        "reliable_flagged": len(flagged) - low(flagged),
        "low_f1": low(scored, "f1"),
        "low_f1_caught": low(flagged, "f1"),
    }


def evaluate(args):
    private = args.out / "private"
    frozen = read(private / "frozen.json")
    payload = frozen["payload"]
    if digest(payload) != frozen["digest"] or payload["version"] != VERSION:
        raise ValueError("Invalid screen. Re-run screen before evaluation.")
    items = payload["recordings"]
    if len({(r["participant"], canonical(r["recording_id"])) for r in items}) != len(items):
        raise ValueError("Duplicate normalized recording keys")
    refs = defaultdict(list)
    for pa, p in files(args.data_root, "new_label", ".csv"):
        refs[pa, canonical(p.stem)].append(p)
    for r in items:
        pa, rid = identity(r)
        reason, ref = reference(refs[pa, canonical(rid)], rid)
        r["reference_status"] = reason
        b, d = r["opening_end_sec"], r["duration_sec"]
        r["metrics"] = {
            s: metrics(spans, clip_ranges(ref, b, d), d - b) if ref is not None else None
            for s, spans in r["targets"].items()
        }
    print("Timing references:", dict(Counter(r["reference_status"] for r in items)))
    if not any(r["metrics"]["cam"] for r in items):
        raise ValueError("No usable new_label CSVs.")
    people = sorted({r["participant"] for r in items}, key=lambda p: int(p[2:]))
    result, coverage = [], []
    for pa in ["All", *people]:
        part = [r for r in items if pa == "All" or r["participant"] == pa]
        for selector in gates.SELECTORS:
            coverage.append(
                dict(
                    participant=pa,
                    selector=selector,
                    files=len(part),
                    **{
                        f"available_{k}": sum(r["risks"][selector][k] is not None for r in part)
                        for k in ("seg", "sep", "dis", "combined")
                    },
                    weak_alignment=sum(r[selector].get("aligned") is False for r in part),
                    **{
                        k: sum(r["reference_status"] == k for r in part)
                        for k in (
                            "unique",
                            "duplicate_verified",
                            "prefix_verified",
                            "missing",
                            "ambiguous",
                            "invalid",
                        )
                    },
                )
            )
            for method in sorted(part[0]["keep"][selector]):
                result.append(report(part, pa, selector, method))
    pooled = [r for r in result if r["participant"] == "All"]
    for r in pooled:
        if r["method"] in ("ungated", "combined_0.50", "combined_0.75", "current_0.77"):
            print(
                r["selector"],
                r["method"],
                r["kept_labeled"],
                "/",
                r["labeled"],
                "F1",
                r["mean_f1"],
                "accuracy",
                r["mean_accuracy_pct"],
                "MAE",
                r["mae_s"],
            )
    table(args.out / "comparison.csv", pooled)
    table(args.out / "by_participant.csv", result)
    table(args.out / "coverage.csv", coverage)
    save(
        args.out / "run.json",
        {
            "frozen_sha256": frozen["digest"],
            "models": payload["models"],
            "calibration": "leave-one-participant-out unless listed under supplied",
            "supplied": payload["supplied_calibration"],
            "gate_version": VERSION,
            "pyannote_revision": models.REVISION,
            "sortformer": models.SORTFORMER,
            "titanet": models.TITANET,
            "threed_model": models.THREED,
            "scoring": "post-opening new_label only",
        },
    )
    tmp = args.out / "report.tmp"
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for filename in ("comparison.csv", "by_participant.csv", "coverage.csv", "run.json"):
            z.write(args.out / filename, filename)
    tmp.replace(args.out / "aggregate_report.zip")
    print("Aggregate report:", args.out / "aggregate_report.zip")


def main():
    os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "0")
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    for mode, fn in [
        ("inventory", inventory),
        ("extract", extract),
        ("screen", screen),
        ("evaluate", evaluate),
    ]:
        cmd = sub.add_parser(mode)
        if mode != "screen":
            cmd.add_argument("--data-root", type=Path, default=Path("data"))
        if mode != "evaluate":
            cmd.add_argument("--baseline", type=Path, default=Path("study_out_timeline_934da8a"))
        if mode != "inventory":
            cmd.add_argument("--out", type=Path, default=Path("study_out_paper"))
        if mode == "inventory":
            cmd.add_argument("--expected", type=int)
        if mode == "extract":
            cmd.add_argument("--model", choices=MODELS, required=True)
            cmd.add_argument("--limit", type=int, help="Smoke test on N shortest WAVs")
        if mode == "screen":
            cmd.add_argument("--models", choices=MODELS, nargs="*", default=list(MODELS))
            cmd.add_argument("--selection", type=Path, help="Use original two-stage comparator as well")
            cmd.add_argument("--calibration", type=Path, help="Optional fixed component q10/q90 pairs")
        cmd.set_defaults(fn=fn)
    args = p.parse_args()
    if getattr(args, "limit", None) is not None and args.limit < 1:
        p.error("--limit must be positive")
    args.fn(args)


if __name__ == "__main__":
    main()
