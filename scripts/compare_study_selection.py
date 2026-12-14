"""Replay four CAM++ selection rules using the same saved study diarization."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from ams.benchmark.audio import load_mono
from ams.benchmark.selection_study import (
    MATCH_THRESHOLD, METHODS, MIN_TURN_SEC, measure_candidates, selections,
)
from ams.benchmark.study_gating import (
    COSINE_BAND, RETENTION_TARGETS, TIMELINE_GAP, auxiliary_timeline, enrollment_vector,
    model_timeline_gap, rank_recordings, target_ranges,
)
from ams.benchmark.timeline import total_duration
from ams.io.hashing import sha256_file
from ams.io.serialization import read_json

if __package__:
    from . import run_study_gating as study
else:
    import run_study_gating as study


CAM_MODEL = "iic/speech_campplus_sv_zh-cn_16k-common"
GATE = "timeline-disagreement"


def load_models(model_id):
    import torch
    from ams.benchmark.embeddings import FunASRCAMPPEmbedding, ResemblyzerEmbedding

    if not torch.cuda.is_available():
        raise RuntimeError("Use the existing CUDA study environment on the lab computer.")
    print(f"Using {torch.cuda.get_device_name(0)}", flush=True)
    return FunASRCAMPPEmbedding(model_id), ResemblyzerEmbedding()


def participant_inputs(files, folder):
    """Bind the comparison to the original WAV, enrollment source and cached turns."""
    checksums = {}
    inputs = []
    for wav in files:
        fingerprint = sha256_file(wav)
        checksums[fingerprint] = wav
        turns = folder / f"{wav.stem}.turns.json"
        prediction = folder / f"{wav.stem}.prediction.json"
        saved = read_json(prediction)
        expected, boundary, enrollment = saved["signature"]
        if expected != fingerprint or read_json(turns)["fingerprint"] != fingerprint:
            raise ValueError(f"Audio and cached predictions do not match for {wav.name}")
        inputs.append((wav, turns, saved, sha256_file(prediction)))
    sources = {(s["signature"][1], s["signature"][2]) for _, _, s, _ in inputs}
    if len(sources) != 1:
        raise ValueError(f"Inconsistent enrollment in {folder}")
    boundary, enrollment = sources.pop()
    if boundary <= 0 or enrollment not in checksums:
        raise ValueError(f"Expected a shared opening from a study WAV in {folder}")
    source = checksums[enrollment]
    return inputs, source, folder / f"{source.stem}.turns.json", boundary


def measure(wav, source, previous, boundary, cam, aux, prototype):
    """Score every candidate once. Rebuild the auxiliary only for changed targets."""
    y, sr = load_mono(wav)
    speakers, vad, duration = source["speakers"], source["vad"], source["duration_sec"]
    if abs(len(y) / sr - duration) > 1 / sr:
        raise ValueError(f"Unexpected audio duration for {wav.name}")
    candidates = measure_candidates(cam, prototype, y, sr, speakers, vad, boundary)
    chosen = selections(candidates)
    old = previous["selected_speaker"]
    # The original cache contains the disagreement score but no auxiliary intervals.
    # A changed selection needs the actual auxiliary timeline for a fair comparison.
    reuse = set(chosen.values()) == {old} and previous.get(TIMELINE_GAP) is not None
    auxiliary = None
    if candidates and not reuse:
        auxiliary = auxiliary_timeline(wav, y, sr, vad, aux)
    gaps = {}
    for speaker in set(chosen.values()):
        ranges = target_ranges(speakers, vad, boundary, duration, speaker)
        if speaker == old and [list(t) for t in ranges] != previous["primary_ranges"]:
            raise ValueError(f"Cached turns disagree with the previous target for {wav.name}")
        if speaker is not None:
            gaps[speaker] = (previous[TIMELINE_GAP] if reuse else
                             model_timeline_gap(ranges, auxiliary, boundary, duration))
    return dict(candidates=candidates, chosen=chosen, gaps=gaps, previous_speaker=old,
                previous_gap=previous.get(TIMELINE_GAP), reused_gap=reuse)


def collect(groups, baseline, out, model_id):
    settings = dict(version=1, model=model_id, match_threshold=MATCH_THRESHOLD,
                    min_turn_sec=MIN_TURN_SEC, cosine_band=COSINE_BAND)
    models = None
    for pa, files in groups.items():
        folder = baseline / "cache-v1" / pa
        inputs, enrollment, en_turns, boundary = participant_inputs(files, folder)
        en_hash = sha256_file(en_turns)
        prototype = None
        for i, (wav, turns, saved, pred_hash) in enumerate(inputs, 1):
            key = dict(**settings, prediction=pred_hash, turns=sha256_file(turns),
                       enrollment_turns=en_hash)
            dest = out / "selection-cache" / pa / f"{wav.stem}.json"
            record = read_json(dest) if dest.exists() else {}
            cached = record.get("key") == key
            print(f"{pa} {i}/{len(files)} {wav.name} {'cached' if cached else 'measuring'}", flush=True)
            source = read_json(turns)
            if not cached:
                if models is None:
                    models = load_models(model_id)
                cam, aux = models
                if prototype is None:
                    en = read_json(en_turns)
                    prototype = enrollment_vector(cam, *load_mono(enrollment), en["speakers"],
                                                  en["vad"], boundary)
                record = measure(wav, source, saved["prediction"], boundary, cam, aux, prototype)
                record["key"] = key
                study.save_json(dest, record)
            yield pa, wav.stem, source, boundary, record


def freeze(groups, baseline, out, model_id, pilot):
    """Only audio inputs and the baseline model cache are accessed in this phase."""
    rows = {method: [] for method in METHODS}
    audits, candidates = [], []
    for pa, rid, source, boundary, record in collect(groups, baseline, out, model_id):
        identity = dict(participant=pa, recording_id=rid)
        for speaker, stats in record["candidates"].items():
            candidates.append(dict(**identity, speaker=speaker, **stats))
        chosen = record["chosen"]
        audits.append(dict(**identity, previous_speaker=record["previous_speaker"], **chosen,
                           baseline_changed=chosen["current"] != record["previous_speaker"],
                           previous_gap=record["previous_gap"],
                           current_gap=record["gaps"].get(chosen["current"]),
                           reused_gap=record["reused_gap"]))
        duration = source["duration_sec"]
        for method, speaker in chosen.items():
            pred = target_ranges(source["speakers"], source["vad"], boundary, duration, speaker)
            rows[method].append(dict(**identity, duration_sec=duration, opening_end_sec=boundary,
                status="ok" if speaker is not None else "no_target_cluster",
                selected_speaker=speaker, primary_ranges=pred, target_seconds=total_duration(pred),
                model_timeline_gap=record["gaps"].get(speaker)))
    study.save_csv(out / "candidates.csv", candidates, [
        "participant", "recording_id", "speaker", "cosine", "natural_speech_sec",
        "matched_sec", "considered_sec", "turns_scored",
    ])
    study.save_csv(out / "selections.csv", audits, list(audits[0]))
    drift = sum(r["baseline_changed"] for r in audits)
    print(f"Recomputed baseline selections differing from previous run: {drift}/{len(audits)}")
    cohorts = {"full": sorted(groups)}
    if pilot:
        cohorts["pilot"] = sorted(pilot)
    for cohort, participants in cohorts.items():
        for method, records in rows.items():
            subset = [row.copy() for row in records if row["participant"] in participants]
            rank_recordings(subset, risk_field=TIMELINE_GAP)
            folder = out / cohort / method
            study.save_json(folder / "decisions.json", dict(
                gate_ranking=GATE, selection=method, recordings=subset))
            study.save_csv(folder / "recordings.csv", subset, [
                "participant", "recording_id", "status", "selected_speaker", "target_seconds",
                TIMELINE_GAP, "risk_rank", *(f"keep_{t}" for t in RETENTION_TARGETS)])
    study.save_json(out / "study.json", dict(cohorts=cohorts, methods=list(METHODS),
                    model=model_id, match_threshold=MATCH_THRESHOLD, min_turn_sec=MIN_TURN_SEC,
                    cosine_band=COSINE_BAND, baseline_changed=drift))


def evaluate(groups, out, accuracy_floor, pilot_exact=False):
    settings = read_json(out / "study.json")
    if sorted(groups) != settings["cohorts"]["full"]:
        raise ValueError("Participant inventory changed. Run the comparison again.")
    summaries, scores = [], []
    for cohort, participants in settings["cohorts"].items():
        subset = {name: groups[name] for name in participants}
        for method in settings["methods"]:
            folder = out / cohort / method
            exact = cohort == "pilot" and pilot_exact
            study.evaluate(subset, folder, accuracy_floor, prefer_exact=exact)
            prefix = dict(cohort=cohort, selection=method,
                          labels="prefer_exact" if exact else "standard")
            with (folder / "comparison.csv").open(encoding="utf-8-sig", newline="") as f:
                metrics = {(r["participant"], r["method"]): r for r in csv.DictReader(f)}
            with (folder / "accuracy_screening.csv").open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    key = row["participant"], row["method"]
                    summary = {**prefix, **metrics[key], **row}
                    summaries.append(summary)
                    if row["participant"] == "All":
                        print(cohort, method, row["method"], "kept", summary["retained"],
                              "scored", summary["timing_labels_scored"], "accuracy %",
                              summary["mean_duration_accuracy_pct"], "caught",
                              row["below_floor_caught"], "/", row["below_floor_total"])
            with (folder / "evaluated_recordings.csv").open(encoding="utf-8-sig", newline="") as f:
                scores.extend({**prefix, **r} for r in csv.DictReader(f))
    study.save_csv(out / "comparison.csv", summaries, list(summaries[0]))
    study.save_csv(out / "evaluated_recordings.csv", scores, list(scores[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "evaluate"])
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--baseline", type=Path, help="Existing study output containing cache-v1")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cam-model", default=CAM_MODEL, help="ModelScope model ID or local CAM++ folder")
    parser.add_argument("--pilot", nargs="+", help="Also rerank these PAs as a separate cohort")
    parser.add_argument("--pilot-prefer-exact", action="store_true",
                        help="During pilot evaluation, prefer exact WAV stem for ambiguous CSVs")
    parser.add_argument("--accuracy-floor", type=float, default=80.0)
    args = parser.parse_args()
    groups = study.discover(args.data_root.resolve())
    out = args.out.resolve()
    if args.action == "run":
        if not args.baseline or not (args.baseline / "cache-v1").is_dir():
            parser.error("Supply --baseline pointing to the existing study output folder.")
        if out.is_relative_to(args.baseline.resolve()) or (out / "cache-v1").exists():
            parser.error("Use a separate comparison output folder outside the baseline.")
        if args.pilot and not set(args.pilot) <= groups.keys():
            parser.error("Unknown participant in --pilot")
    if not 0 <= args.accuracy_floor <= 100:
        parser.error("Invalid accuracy floor")
    from filelock import FileLock
    out.mkdir(exist_ok=True, parents=True)
    with FileLock(str(out / ".run.lock"), timeout=0):
        if args.action == "run":
            freeze(groups, args.baseline.resolve(), out, args.cam_model, args.pilot)
        else:
            evaluate(groups, out, args.accuracy_floor, args.pilot_prefer_exact)


if __name__ == "__main__":
    main()
