"""Run the pooled participant pilot on all PA*/Audio folders, then optionally evaluate."""
from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

from ams.benchmark.audio import load_mono
from ams.benchmark.metrics import score_main_timeline
from ams.benchmark.segmentation import PyannoteDiarizationSegmenter, WebRtcVadSegmenter
from ams.benchmark.study_gating import (
    RELATIVE_GAP, RETENTION_TARGETS, RISKS, TIMELINE_GAP, auxiliary_timeline, common_prefix,
    enrollment_vector, external_enrollment, measure_risks, model_duration_gaps, model_timeline_gap,
    rank_recordings, target_prediction,
)
from ams.benchmark.timeline import clip_ranges, parse_main_timeline_csv, total_duration
from ams.io.hashing import sha256_file
from ams.io.serialization import read_json, write_json

PYANNOTE = "pyannote/speaker-diarization-community-1"
REVISION = "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee"
DEV_COUNTS = {"PA1": 11, "PA3": 10}
DEFAULT_GATE_RANKING = "pooled-percentiles"
DISAGREEMENT_RANKINGS = {
    "relative-disagreement": RELATIVE_GAP,
    "timeline-disagreement": TIMELINE_GAP,
}


def discover(root):
    if not root.is_dir():
        raise ValueError(f"Missing data directory: {root}")
    groups = {}
    for folder in sorted(root.rglob("*")):
        if folder.name.casefold() != "audio" or not folder.is_dir():
            continue
        name = folder.parent.name.upper()
        if not re.fullmatch(r"PA\d+", name):
            continue
        files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".wav")
        if name in groups or not files:
            raise ValueError(f"Duplicate or empty participant Audio folder: {folder}")
        groups[name] = files
    if not groups:
        raise ValueError("No PA<number>/Audio folders containing WAVs found")
    return groups


def save_json(path, data):
    temp = path.with_suffix(".tmp")
    write_json(temp, data)
    temp.replace(path)


def save_csv(path, rows, columns):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, newline="",
                            encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    Path(f.name).replace(path)


def load_models():
    import torch
    from pyannote.audio import Pipeline
    from ams.benchmark.embeddings import FunASRCAMPPEmbedding, ResemblyzerEmbedding

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA-capable PyTorch is required. Check nvidia-smi and your Python environment.")
    print(f"Running pyannote on {torch.cuda.get_device_name(0)}", flush=True)
    pipe = Pipeline.from_pretrained(PYANNOTE, revision=REVISION)
    if pipe is None:
        raise RuntimeError(f"Check Hugging Face login and model access for {PYANNOTE}")
    pipe.to(torch.device("cuda"))
    pipe.segmentation_batch_size = pipe.embedding_batch_size = 1
    return pipe, FunASRCAMPPEmbedding(), ResemblyzerEmbedding()


def cached_turns(path, cache, fingerprint, pipe):
    import torch
    if cache.exists():
        item = read_json(cache)
        if item["fingerprint"] == fingerprint:
            return item
    y, sr = load_mono(path)
    duration = len(y) / sr
    with torch.inference_mode():
        result = pipe({"waveform": torch.from_numpy(y).unsqueeze(0), "sample_rate": sr})
    turns = defaultdict(list)
    for turn, speaker in PyannoteDiarizationSegmenter._iter_pyannote_tracks(result):
        turns[str(speaker)].append((turn.start, turn.end))
    item = dict(fingerprint=fingerprint, duration_sec=duration,
                speakers={s: clip_ranges(rs, 0, duration) for s, rs in turns.items()},
                vad=WebRtcVadSegmenter().run(path).speech_ranges)
    save_json(cache, item)
    return item


def enrollment(files, folder, pipe, cam, hashes, boundary):
    issues = []
    for path in files:
        source = cached_turns(path, folder / (path.stem + ".turns.json"), hashes[path], pipe)
        y, sr = load_mono(path)
        try:
            vector = enrollment_vector(cam, y, sr, source["speakers"], source["vad"], boundary)
        except ValueError as exc:
            issues.append(str(exc))
            continue
        return vector, hashes[path]
    raise ValueError(f"Could not enroll participant from the shared opening: {issues[0]}")


def predict(path, folder, pipe, cam, aux, fingerprint, boundary, prototype, enrollment_hash,
            auxiliary_prototype=None, required_risk=None):
    cache = folder / (path.stem + ".prediction.json")
    signature = [fingerprint, boundary, enrollment_hash]
    if cache.exists():
        saved = read_json(cache)
        if saved["signature"] == signature:
            row = saved["prediction"]
            if required_risk and required_risk not in row and row["status"] == "ok":
                source = cached_turns(path, folder / (path.stem + ".turns.json"), fingerprint, pipe)
                y, sr = load_mono(path)
                auxiliary = auxiliary_timeline(path, y, sr, source["vad"], aux, auxiliary_prototype)
                duration = row["duration_sec"]
                natural = clip_ranges(row["primary_ranges"], boundary, duration)
                _, row[RELATIVE_GAP] = model_duration_gaps(
                    total_duration(natural), auxiliary, boundary, duration
                )
                row[TIMELINE_GAP] = model_timeline_gap(natural, auxiliary, boundary, duration)
                save_json(cache, saved)
            return row
    source = cached_turns(path, folder / (path.stem + ".turns.json"), fingerprint, pipe)
    y, sr = load_mono(path)
    vad, duration = source["vad"], source["duration_sec"]
    selected, primary, candidates = target_prediction(cam, prototype, y, sr, source["speakers"], vad, boundary)
    auxiliary = auxiliary_timeline(path, y, sr, vad, aux, auxiliary_prototype)
    risks = measure_risks(selected, candidates, primary, vad, auxiliary, boundary, duration)
    row = dict(status="ok" if selected else "no_target_cluster", duration_sec=duration,
               opening_end_sec=boundary, selected_speaker=selected, primary_ranges=primary,
               target_seconds=total_duration(primary), **risks)
    save_json(cache, dict(signature=signature, prediction=row))
    return row


def run(groups, out, enrollments=None, gate_ranking=DEFAULT_GATE_RANKING):
    risk_field = DISAGREEMENT_RANKINGS.get(gate_ranking)
    development_counts = DEV_COUNTS if gate_ranking == DEFAULT_GATE_RANKING else {}
    for name, count in development_counts.items():
        if len(groups.get(name, [])) < count:
            raise ValueError(f"The study calibration needs the first {count} sorted {name} recordings")
    models = load_models()
    rows = []
    for name, files in groups.items():
        folder = out / "cache-v1" / name
        folder.mkdir(parents=True, exist_ok=True)
        try:
            hashes = {path: sha256_file(path) for path in files}
            reference = enrollments / (name + ".wav") if enrollments else None
            auxiliary_prototype = None
            if reference is not None and reference.is_file():
                boundary = 0.0
                vad = WebRtcVadSegmenter().run(reference).speech_ranges
                prototype, auxiliary_prototype = external_enrollment(reference, vad, *models[1:])
                enrollment_hash = sha256_file(reference)
            else:
                boundary = common_prefix(files)
                if boundary < 4.5:
                    raise ValueError(f"Only {boundary:.2f} seconds of sample-identical enrollment audio")
                prototype, enrollment_hash = enrollment(files, folder, *models[:2], hashes, boundary)
        except (ValueError, OSError) as exc:
            print(f"{name}: {exc}", flush=True)
            rows.extend(dict(participant=name, recording_id=p.stem, status="enrollment_failed",
                             error=str(exc)) for p in files)
            continue
        for i, path in enumerate(files, 1):
            print(f"{name} {i}/{len(files)}  {path.name}", flush=True)
            try:
                result = predict(path, folder, *models, hashes[path], boundary, prototype,
                                 enrollment_hash, auxiliary_prototype,
                                 required_risk=risk_field)
            except (OSError, ValueError) as exc:
                result = dict(status="recording_failed", error=str(exc))
                print(f"{name} {path.name}: {exc}", flush=True)
            rows.append(dict(participant=name, recording_id=path.stem, **result))

    save_json(out / "measurements.json", rows)
    calibration = None
    if development_counts:
        development = []
        for name, count in development_counts.items():
            cohort = [r for r in rows if r["participant"] == name]
            development.extend(cohort[:count])
        calibration = {key: sorted(r[key] for r in development if r.get(key) is not None) for key in RISKS}
        if any(not values for values in calibration.values()):
            raise ValueError("No usable development values for one or more gates. Check PA1/PA3 enrollment.")
    rank_recordings(rows, calibration, risk_field=risk_field)
    save_json(out / "decisions.json", dict(gate_ranking=gate_ranking, calibration=calibration, recordings=rows))
    save_csv(out / "recordings.csv", rows, [
        "participant", "recording_id", "status", "error", "duration_sec", "opening_end_sec",
        "selected_speaker", "target_seconds", *RISKS, RELATIVE_GAP, TIMELINE_GAP, "risk_rank",
        *(f"keep_{target}" for target in RETENTION_TARGETS),
    ])
    print(f"Saved {len(rows)} recordings, {sum(r['risk_rank'] is not None for r in rows)} ranked", flush=True)


def canonical(stem):
    return re.sub(r"^(vad_|timeline_)", "", stem.casefold()).removesuffix(".wav").replace("-", "_")


def accuracy_screening(rows, kept, accuracy_floor):
    flagged = [r for r, keep in zip(rows, kept) if not keep]
    flagged_scores = [r["duration_accuracy_pct"] for r in flagged
                      if r.get("duration_accuracy_pct") is not None]
    scores = [r["duration_accuracy_pct"] for r in rows if r.get("duration_accuracy_pct") is not None]
    low = sum(score < accuracy_floor for score in scores)
    caught = sum(score < accuracy_floor for score in flagged_scores)
    return dict(total=len(rows), accuracy_scored=len(scores), flagged=len(flagged),
                below_floor_total=low, below_floor_caught=caught, below_floor_missed=low - caught,
                at_or_above_floor_flagged=len(flagged_scores) - caught,
                unscored_flagged=len(flagged) - len(flagged_scores))


def timing_labels(groups):
    labels = defaultdict(list)
    for name, files in groups.items():
        folder = files[0].parent.parent / "new_label"
        if folder.is_dir():
            for path in folder.iterdir():
                if path.suffix.lower() == ".csv":
                    labels[name, canonical(path.stem)].append(path)
    return labels


def score_timing(row, labels, *, prefer_exact=False):
    matches = labels[row["participant"], canonical(row["recording_id"])]
    if prefer_exact and len(matches) > 1:
        exact = [p for p in matches if p.stem.casefold() == row["recording_id"].casefold()]
        if len(exact) == 1:
            matches = exact
    if "primary_ranges" not in row or len(matches) != 1:
        row["unscored_reason"] = ("No prediction" if "primary_ranges" not in row else
                                  "No matching new_label" if not matches else "Ambiguous new_label")
        return
    try:
        duration = row["duration_sec"]
        reference = clip_ranges(parse_main_timeline_csv(matches[0]).ranges, 0, duration)
        scores = score_main_timeline(reference, row["primary_ranges"], audio_duration_sec=duration)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        row["unscored_reason"] = str(exc)
        return
    if scores["f1"] is None and (scores["ref_main_sec"] or scores["hyp_main_sec"]):
        scores["f1"] = 0.
    row.update(scores)


def evaluate(groups, out, accuracy_floor=80.0, *, prefer_exact=False):
    decisions = read_json(out / "decisions.json")
    rows = decisions["recordings"]
    expected = {(name, p.stem) for name, files in groups.items() for p in files}
    if expected != {(r["participant"], r["recording_id"]) for r in rows}:
        raise ValueError("Audio inventory changed since inference. Rerun the batch before evaluation.")
    keep_90_count = (90 * sum(r["risk_rank"] is not None for r in rows) + 99) // 100
    for row in rows:
        rank = row["risk_rank"]
        row.setdefault("keep_90", rank is not None and rank <= keep_90_count)
    labels = timing_labels(groups)
    metrics = ["f1", "abs_speaking_time_error_sec", "duration_accuracy_pct"]
    for row in rows:
        score_timing(row, labels, prefer_exact=prefer_exact)
    save_csv(out / "evaluated_recordings.csv", rows, [
        "participant", "recording_id", "status", "target_seconds", "keep_90", "keep_80", "keep_60",
        "ref_main_sec", *metrics, "unscored_reason",
    ])
    summary, screening = [], []
    for name in ["All", *sorted(groups)]:
        group = [r for r in rows if name == "All" or r["participant"] == name]
        for method in ("ungated", *(f"keep_{target}" for target in RETENTION_TARGETS)):
            keep_flags = [method == "ungated" or r[method] for r in group]
            kept = [r for r, keep in zip(group, keep_flags) if keep]
            entry = dict(participant=name, method=method, total=len(group), retained=len(kept),
                         timing_labels_scored=sum("ref_main_sec" in r for r in kept))
            for key in metrics:
                values = [r[key] for r in kept if r.get(key) is not None]
                entry["mean_" + key] = mean(values) if values else None
            summary.append(entry)
            screening.append(dict(participant=name, gate_ranking=decisions.get("gate_ranking", DEFAULT_GATE_RANKING),
                                  method=method, accuracy_floor=accuracy_floor,
                                  **accuracy_screening(group, keep_flags, accuracy_floor)))
    save_csv(out / "comparison.csv", summary, list(summary[0]))
    save_csv(out / "accuracy_screening.csv", screening, list(screening[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "run", "evaluate"))
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--enrollments", type=Path,
                        help="Optional target-only PA<number>.wav files for participants without shared openings")
    parser.add_argument("--gate-ranking", choices=(DEFAULT_GATE_RANKING, *DISAGREEMENT_RANKINGS),
                        default=DEFAULT_GATE_RANKING,
                        help="Audio-only ranking used by run")
    parser.add_argument("--accuracy-floor", type=float, default=80.0,
                        help="During evaluation, count predictions below this duration accuracy percentage")
    args = parser.parse_args()
    if not 0 <= args.accuracy_floor <= 100:
        parser.error("--accuracy-floor must be from 0 to 100")
    groups = discover(args.data_root.resolve())
    for name, files in groups.items():
        print(f"{name}: {len(files)} WAVs")
    print(f"Total: {sum(map(len, groups.values()))} recordings, {len(groups)} participants", flush=True)
    if args.action == "inventory":
        return
    if not args.out:
        parser.error("--out is required for run and evaluate")
    from filelock import FileLock
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    with FileLock(str(out / ".run.lock"), timeout=0):
        if args.action == "run":
            if args.enrollments is not None and not args.enrollments.is_dir():
                parser.error("Enrollment directory does not exist")
            run(groups, out, args.enrollments, args.gate_ranking)
        else:
            evaluate(groups, out, args.accuracy_floor)


if __name__ == "__main__":
    main()
