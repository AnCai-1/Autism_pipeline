"""Compare CAM++ segment edits with the original study's exact gate decisions."""
from __future__ import annotations

import argparse
from math import isclose
from pathlib import Path

from ams.benchmark import segment_verification as segments
from ams.benchmark.audio import load_mono
from ams.benchmark.study_gating import (
    RETENTION_TARGETS, TIMELINE_GAP, enrollment_vector, rank_recordings, target_ranges,
)
from ams.benchmark.timeline import total_duration
from ams.io.hashing import sha256_file
from ams.io.serialization import read_json

if __package__:
    from . import run_study_gating as study
    from .compare_study_selection import CAM_MODEL, GATE, participant_inputs
else:
    import run_study_gating as study
    from compare_study_selection import CAM_MODEL, GATE, participant_inputs

KEEP = [f"keep_{t}" for t in RETENTION_TARGETS]
DECISIONS = "segment_decisions.json"


def load_cam(model_id):
    import torch
    from ams.benchmark.embeddings import FunASRCAMPPEmbedding

    if not torch.cuda.is_available():
        raise RuntimeError("Use the lab computer's CUDA study environment.")
    cam = FunASRCAMPPEmbedding(model_id)
    device = next(cam.model.model.parameters()).device
    if device.type != "cuda":
        raise RuntimeError(f"CAM++ loaded on {device}. Check the CUDA installation.")
    print(f"CAM++ on {torch.cuda.get_device_name(device)}", flush=True)
    return cam


def inventory(groups, rows):
    expected = {(pa, wav.stem) for pa, files in groups.items() for wav in files}
    by_id = {(r["participant"], r["recording_id"]): r for r in rows}
    if set(by_id) != expected or len(by_id) != len(rows):
        raise ValueError("The study inventory and frozen recording IDs do not match.")
    return by_id


def check(groups, baseline):
    """Check the whole batch before loading a GPU model or writing outputs."""
    archive = read_json(baseline / "decisions.json")
    if archive.get("gate_ranking") != GATE:
        raise ValueError(f"Expected the completed {GATE} study in --baseline")
    by_id = inventory(groups, archive["recordings"])
    # Verify the archived masks against their original risks. Never rank edited predictions.
    check_rows = [r.copy() for r in by_id.values()]
    rank_recordings(check_rows, risk_field=TIMELINE_GAP)
    for old, computed in zip(by_id.values(), check_rows):
        if any(old[k] != computed[k] for k in ["risk_rank", *KEEP]):
            raise ValueError(f"Archived gate does not match the timeline rank for {old['recording_id']}")
    batches = {}
    for pa, files in groups.items():
        print(f"Checking {pa} ({len(files)} WAVs)", flush=True)
        folder = baseline / "cache-v1" / pa
        batch = participant_inputs(files, folder)
        for wav, path, cached, _ in batch[0]:
            old = by_id[pa, wav.stem]
            turns = read_json(path)
            fields = ["duration_sec", "opening_end_sec", "selected_speaker", "primary_ranges",
                      "target_seconds", "status", TIMELINE_GAP]
            if (any(old.get(k) != cached["prediction"].get(k) for k in fields)
                    or turns["duration_sec"] != old["duration_sec"]
                    or old["opening_end_sec"] != batch[3]):
                raise ValueError(f"Baseline cache disagrees with decisions for {wav.name}")
            ranges = target_ranges(turns["speakers"], turns["vad"], batch[3],
                                   turns["duration_sec"], old["selected_speaker"])
            if ([list(r) for r in ranges] != old["primary_ranges"]
                    or not isclose(total_duration(ranges), old["target_seconds"], abs_tol=1e-7)):
                raise ValueError(f"Cannot reproduce the frozen target for {wav.name}")
        batches[pa] = batch
    print(f"Verified {len(by_id)} recordings, {len(groups)} participants and frozen gate masks.")
    return batches, by_id


def freeze(groups, baseline, out, model_id=CAM_MODEL, *,
           recover_at=segments.RECOVER_AT, remove_at=segments.REMOVE_AT):
    """Score eligible windows once. This stage reads no labels or comparison sheets."""
    if not -1 <= remove_at < recover_at <= 1:
        raise ValueError("Expected -1 <= remove_at < recover_at <= 1")
    if out.resolve().is_relative_to(baseline.resolve()) or (out / "decisions.json").exists():
        raise ValueError("Use a separate output folder outside the baseline")
    settings = dict(version=1, model=model_id, min_sec=segments.CLIP_SEC,
                    max_sec=segments.MAX_WINDOW_SEC, min_vad=segments.MIN_VAD_SUPPORT)
    batches, by_id = check(groups, baseline)
    cam = None
    records = []
    for pa, (inputs, enrollment, en_turns, boundary) in batches.items():
        prototype = None
        en_hash = sha256_file(en_turns)
        for i, (wav, path, _, pred_hash) in enumerate(inputs, 1):
            old = by_id[pa, wav.stem]
            key = dict(**settings, prediction=pred_hash, turns=sha256_file(path),
                       enrollment_turns=en_hash)
            dest = out / "window-cache" / pa / f"{wav.stem}.json"
            cached = read_json(dest) if dest.exists() else {}
            hit = cached.get("key") == key
            print(f"{pa} {i}/{len(inputs)} {wav.name} {'cached' if hit else 'scoring'}", flush=True)
            if hit:
                scores = cached["scores"]
            else:
                if cam is None:
                    cam = load_cam(model_id)
                if prototype is None:
                    en = read_json(en_turns)
                    prototype = enrollment_vector(cam, *load_mono(enrollment), en["speakers"],
                                                  en["vad"], boundary)
                y, sr = load_mono(wav)
                if abs(len(y) / sr - old["duration_sec"]) > 1 / sr:
                    raise ValueError(f"Unexpected duration for {wav.name}")
                scores = segments.measure(cam, prototype, y, sr, read_json(path), boundary)
                study.save_json(dest, dict(key=key, scores=scores))
                del y
            variants = segments.predictions(old["primary_ranges"], old["selected_speaker"],
                                            scores, recover_at=recover_at, remove_at=remove_at)
            fields = ["participant", "recording_id", "duration_sec", "opening_end_sec",
                      "status", "selected_speaker", "risk_rank", *KEEP]
            records.append(dict(**{k: old[k] for k in fields}, windows_scored=len(scores),
                                baseline_gap=old.get(TIMELINE_GAP), ranges=variants))
    study.save_json(out / DECISIONS, dict(
        settings=settings, recover_at=recover_at, remove_at=remove_at,
        baseline_sha256=sha256_file(baseline / "decisions.json"), gate_ranking=GATE,
        recordings=records))
    print(f"Frozen {len(records)} recordings for all four variants. Run evaluate next.")


def evaluate(groups, out, reference_root):
    from ams.benchmark.segment_report import duration_references, score_variant, summarize

    frozen = read_json(out / DECISIONS)
    rows = frozen["recordings"]
    inventory(groups, rows)
    totals = duration_references(reference_root, groups)
    labels = study.timing_labels(groups)
    scores = []
    for row in rows:
        for method in segments.METHODS:
            timing = dict(participant=row["participant"], recording_id=row["recording_id"],
                          duration_sec=row["duration_sec"], primary_ranges=row["ranges"][method])
            study.score_timing(timing, labels)
            scores.append(score_variant(row, method, totals, timing))
    summary = summarize(scores, groups)
    for entry in summary:
        entry.update(recover_at=frozen["recover_at"], remove_at=frozen["remove_at"],
                     gate_ranking=frozen["gate_ranking"], baseline_sha256=frozen["baseline_sha256"])
    study.save_csv(out / "evaluated_recordings.csv", scores, list(scores[0]))
    study.save_csv(out / "comparison.csv", summary, list(summary[0]))
    for r in summary:
        if r["participant"] == "All":
            print(r["variant"], r["setting"], "kept", r["retained"], "duration N",
                  r["duration_scored"], "accuracy %", r["mean_duration_accuracy_pct"],
                  "MAE (s)", r["mae_seconds"], "F1 N", r["timing_scored"], "F1", r["mean_f1"],
                  "below 80% kept", r["below_80_retained"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "run", "evaluate"))
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--baseline", type=Path, default=Path("study_out_timeline_934da8a"))
    parser.add_argument("--out", type=Path, default=Path("study_out_segments"))
    parser.add_argument("--cam-model", default=CAM_MODEL, help="ModelScope ID or local CAM++ directory")
    parser.add_argument("--recover-at", type=float, default=segments.RECOVER_AT)
    parser.add_argument("--remove-at", type=float, default=segments.REMOVE_AT)
    parser.add_argument("--reference-root", type=Path, help="Comparison workbook tree, evaluation only")
    args = parser.parse_args()
    groups = study.discover(args.data_root.resolve())
    baseline, out = args.baseline.resolve(), args.out.resolve()
    if args.action == "check":
        check(groups, baseline)
        return
    if out.is_relative_to(baseline) or (out / "decisions.json").exists():
        parser.error("Choose an output directory separate from the original study")
    from filelock import FileLock
    out.mkdir(exist_ok=True, parents=True)
    with FileLock(str(out / ".run.lock"), timeout=0):
        if args.action == "run":
            freeze(groups, baseline, out, args.cam_model,
                   recover_at=args.recover_at, remove_at=args.remove_at)
        else:
            evaluate(groups, out, (args.reference_root or args.data_root).resolve())


if __name__ == "__main__":
    main()
