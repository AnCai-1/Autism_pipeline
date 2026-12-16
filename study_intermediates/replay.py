"""Restore the coded study caches and reproduce the frozen gate trial with Python 3.10+."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = HERE / "restored"
REPORT = ROOT / "study_out_gate_trial" / "gate_summary.csv"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def target(name):
    p = PurePosixPath(name)
    check(p.parts and p.parts[0].startswith("study_out_") and ".." not in p.parts
          and p.suffix in (".csv", ".json") and "\\" not in name and ":" not in name,
          f"Unexpected archive entry {name}")
    path = CACHE.joinpath(*p.parts)
    check(path.resolve().is_relative_to(CACHE.resolve()) and not path.is_symlink(), "Unexpected destination")
    return path


def store(name, data):
    path = target(name)
    if path.exists():
        check(path.read_bytes() == data, f"Local cache changed at {name}. Move your changes before restoring.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)


def restore(manifest, segments_only):
    check(not CACHE.is_symlink(), "Select a regular output directory")
    count = 0
    for name, meta in manifest["archives"].items():
        check(name in ("segments.tar.xz", "timeline.tar.xz", "selection.tar.xz"), "Unexpected archive")
        if segments_only and name != "segments.tar.xz":
            continue
        src = HERE / name
        check(sha(src.read_bytes()) == meta["sha256"], f"Archive checksum mismatch in {name}")
        stored = set()
        with tarfile.open(src, "r:xz") as archive:
            for member in archive:
                check(member.isfile() and member.name not in stored, "Invalid archive entry")
                store(member.name, archive.extractfile(member).read())
                stored.add(member.name)
        check(len(stored) == meta["stored_files"], f"Wrong number of files in {name}")
        for dest, origin in meta["copies"].items():
            check(origin in stored and dest not in stored, "Invalid file reference")
            store(dest, target(origin).read_bytes())
        count += len(stored) + len(meta["copies"])
    print(f"Verified {count} cached files under {CACHE}", flush=True)


def verify_windows(manifest, segments_only):
    source = CACHE / "study_out_segments"
    original = CACHE / "study_out_timeline_934da8a"
    selection = CACHE / "study_out_selection"
    segment = read(source / "segment_decisions.json")
    check((segment["recover_at"], segment["remove_at"]) == (.41, .21), "Changed CAM++ cutoffs")
    check(len(segment["recordings"]) == manifest["recordings"], "Wrong recording count")
    totals = dict(window_scores=0, candidate_summaries=0, candidate_turns_scored=0,
                  vad_intervals=0, diarization_turns=0)
    for r in segment["recordings"]:
        pa, rid = r["participant"], r["recording_id"]
        windows = read(source / "window-cache" / pa / (rid + ".json"))["scores"]
        check(len(windows) == r["windows_scored"], "Window count mismatch")
        totals["window_scores"] += len(windows)
        added = removed = 0.
        last = r["opening_end_sec"]
        for w in windows:
            a, b = w["start"], w["end"]
            check(a >= last - 1e-7 and 1.499999 <= b-a <= 5.000001 and w["vad_support"] >= .8,
                  "Invalid speech window")
            last = b
            if w["speaker"] == r["selected_speaker"]:
                if w["cosine"] <= .21:
                    removed += b-a
            elif w["cosine"] >= .41:
                added += b-a
        times = {k: math.fsum(b-a for a,b in spans) for k,spans in r["ranges"].items()}
        for k, diff in [("recovery", added), ("removal", -removed), ("combined", added-removed)]:
            check(math.isclose(times[k], times["baseline"] + diff, abs_tol=1e-6),
                  "Cached scores disagree with the segment timeline")
        if not segments_only:
            turns = read(original / "cache-v1" / pa / (rid + ".turns.json"))
            pred = read(original / "cache-v1" / pa / (rid + ".prediction.json"))
            check(turns["fingerprint"] == pred["signature"][0] == rid, "Mismatched cache links")
            check(pred["prediction"]["primary_ranges"] == r["ranges"]["baseline"], "Changed baseline")
            cand = read(selection / "selection-cache" / pa / (rid + ".json"))["candidates"]
            totals["candidate_summaries"] += len(cand)
            totals["candidate_turns_scored"] += sum(c["turns_scored"] for c in cand.values())
            totals["vad_intervals"] += len(turns["vad"])
            totals["diarization_turns"] += sum(map(len, turns["speakers"].values()))
    for k, n in totals.items():
        if not segments_only or k == "window_scores":
            check(n == manifest["counts"][k], "Unexpected " + k)
    print("Verified 46,747 CAM++ scores and four timeline durations per recording.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segments-only", action="store_true", help="Restore only the trial and its segment inputs.")
    parser.add_argument("--restore-only", action="store_true", help="Prepare caches for analysis and skip the trial.")
    args = parser.parse_args()
    manifest = read(HERE / "manifest.json")
    restore(manifest, args.segments_only)
    verify_windows(manifest, args.segments_only)
    if args.restore_only:
        return
    trial = ROOT / "segment_gate_trial.py"
    check(sha(trial.read_bytes().replace(b"\r\n", b"\n")) == manifest["trial_lf_sha256"],
          "Trial source changed. Use --restore-only for a modified experiment.")
    output = CACHE / "replay"
    subprocess.run([sys.executable, "-B", str(trial), "--study", str(CACHE / "study_out_segments"),
                    "--out", str(output)], check=True, cwd=ROOT)
    summary = rows(output / "gate_summary.csv")
    check(len(summary) == 380 and summary == rows(REPORT), "Gate summaries differ")
    check(rows(output / "private_ranks.csv") == rows(CACHE / "study_out_gate_trial" / "coded_ranks.csv"),
          "Recording rankings differ")
    print("Reproduced 221 rankings and all 380 gate summaries without audio or a GPU.")


if __name__ == "__main__":
    main()
