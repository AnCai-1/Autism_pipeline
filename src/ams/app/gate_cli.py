"""Commands for measuring, calibrating, applying, and evaluating recording gates."""

from __future__ import annotations

import csv
from math import isfinite
from pathlib import Path
from statistics import mean

import typer

from ams.benchmark import reliability
from ams.benchmark.metrics import score_main_timeline
from ams.benchmark.timeline import Range, clip_ranges, parse_main_timeline_csv
from ams.io.serialization import read_json, write_json

app = typer.Typer(help="Screen recordings from audio-only predictions and score decisions separately.")
INPUT_FIELDS = {"recording_id", "duration_sec", "primary", "vad", "secondary", "selected_speaker", "speaker_scores"}


def _read_rows(path: Path) -> list[dict]:
    rows = read_json(path)
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise typer.BadParameter(f"{path} must contain a nonempty JSON list of recording objects")
    ids = [row.get("recording_id") for row in rows]
    if any(not isinstance(name, str) or not name.strip() for name in ids) or len(set(ids)) != len(ids):
        raise typer.BadParameter(f"{path} requires a unique, nonempty recording_id for each row")
    return rows


def _prediction(path: Path, duration_sec: float) -> list[Range]:
    # Accept only elapsed-time prediction CSVs here. EDL/RTTM and reference
    # annotations are handled by the separate evaluation command.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"start_sec", "end_sec"}.issubset(reader.fieldnames or []):
            raise ValueError(f"{path} must have start_sec and end_sec columns")
        spans = [(float(row["start_sec"]), float(row["end_sec"])) for row in reader]
    if any(not isfinite(start) or not isfinite(end) or end <= start for start, end in spans):
        raise ValueError(f"{path} contains invalid time intervals")
    return clip_ranges(spans, 0, duration_sec)


@app.command()
def measure(manifest: Path, out: Path = typer.Option(..., "--out")):
    """Measure the three gates from a JSON manifest of audio-only model outputs."""
    measurements = []
    for entry in _read_rows(manifest):
        name = entry["recording_id"]
        try:
            if unknown := entry.keys() - INPUT_FIELDS:
                raise ValueError(f"Unsupported fields: {', '.join(sorted(unknown))}")
            duration = float(entry["duration_sec"])
            if not isfinite(duration) or duration <= 0:
                raise ValueError("duration_sec must be finite and positive")
            primary = _prediction(manifest.parent / entry["primary"], duration)
            vad = _prediction(manifest.parent / entry["vad"], duration) if entry.get("vad") else None
            secondary = _prediction(manifest.parent / entry["secondary"], duration) if entry.get("secondary") else None
            scores = entry.get("speaker_scores")
            if scores is not None and not isinstance(scores, dict):
                raise ValueError("speaker_scores must be a JSON object")
            signals = reliability.measure(primary, vad, secondary, entry.get("selected_speaker"), scores)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            raise typer.BadParameter(f"{name}: {exc}") from exc
        measurements.append({
            "recording_id": name,
            "duration_sec": duration,
            "primary_ranges": primary,
            **signals,
        })
    write_json(out, measurements)


@app.command()
def calibrate(
    measurements: Path,
    out: Path = typer.Option(..., "--out"),
    review_fraction: float = typer.Option(0.10, min=0.0, max=1.0),
):
    """Fit a cutoff on development measurements without labels."""
    try:
        config = reliability.calibrate(_read_rows(measurements), review_fraction)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    write_json(out, config)


@app.command("apply")
def apply_gate(
    measurements: Path,
    calibration: Path = typer.Option(..., "--calibration"),
    out: Path = typer.Option(..., "--out"),
):
    """Save decisions using a fixed calibration."""
    config = read_json(calibration)
    try:
        decisions = [reliability.decide(row, config) for row in _read_rows(measurements)]
    except (KeyError, TypeError, ValueError) as exc:
        raise typer.BadParameter(f"Invalid calibration or measurements: {exc}") from exc
    write_json(out, decisions)


def _metrics(rows: list[dict]) -> dict:
    f1_values = [row["f1"] for row in rows if row["f1"] is not None]
    accuracies = [row["duration_accuracy_pct"] for row in rows if row["duration_accuracy_pct"] is not None]
    return {
        "scored": len(rows),
        "f1_scored": len(f1_values),
        "mean_f1": mean(f1_values) if f1_values else None,
        "duration_accuracy_scored": len(accuracies),
        "mean_duration_accuracy_pct": mean(accuracies) if accuracies else None,
        "speaking_time_mae_sec": mean(row["abs_speaking_time_error_sec"] for row in rows) if rows else None,
    }


@app.command()
def evaluate(decisions: Path, references: Path, out: Path = typer.Option(..., "--out")):
    """Score saved decisions using a JSON mapping from recording IDs to reference CSV paths."""
    rows = _read_rows(decisions)
    if any(row.get("decision") not in {"accept", "review"} for row in rows):
        raise typer.BadParameter("Decisions must come from the apply command")
    labels = read_json(references)
    if not isinstance(labels, dict):
        raise typer.BadParameter("References must be a JSON mapping from recording IDs to paths")

    scored, unscored = [], {}
    for row in rows:
        name = row["recording_id"]
        if not labels.get(name):
            unscored[name] = "No reference"
            continue
        try:
            duration = row["duration_sec"]
            reference = clip_ranges(parse_main_timeline_csv(references.parent / labels[name]).ranges, 0, duration)
        except (OSError, TypeError, ValueError) as exc:
            unscored[name] = str(exc)
            continue
        metrics = score_main_timeline(reference, row["primary_ranges"], audio_duration_sec=duration)
        any_target_speech = metrics["ref_main_sec"] > 0 or metrics["hyp_main_sec"] > 0
        scored.append({
            "recording_id": name,
            "decision": row["decision"],
            "f1": (metrics["f1"] or 0.0) if any_target_speech else None,
            "duration_accuracy_pct": metrics["duration_accuracy_pct"],
            "abs_speaking_time_error_sec": metrics["abs_speaking_time_error_sec"],
        })

    accepted = sum(row["decision"] == "accept" for row in rows)
    write_json(out, {
        "recordings": len(rows),
        "accepted": accepted,
        "retention": accepted / len(rows),
        "ungated": _metrics(scored),
        "accepted_only": _metrics([row for row in scored if row["decision"] == "accept"]),
        "review_only": _metrics([row for row in scored if row["decision"] == "review"]),
        "unscored": unscored,
        "scores": scored,
    })
