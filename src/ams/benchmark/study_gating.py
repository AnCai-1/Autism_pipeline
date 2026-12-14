"""Audio-only participant identification and the three pooled pilot risk measurements."""
from bisect import bisect_left, bisect_right
from contextlib import ExitStack
from hashlib import sha256
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
import soundfile as sf

from ams.benchmark.runner import _centroid, _embedding_clip
from ams.benchmark.timeline import clip_ranges, merge_ranges, overlap_duration, total_duration
from ams.config.schema import load_resolved_config
from ams.dsp.embedding import cosine_similarity
from ams.io.serialization import read_json
from ams.stages.stage_b_speech_detect import run_stage_b

MIN_CLIPS = 3
MAX_CLIPS = 24
CLIP_SEC = 1.5
MIN_VAD_SUPPORT = 0.8
COSINE_BAND = 0.10

RISKS = ("vad_unsupported_fraction", "plausible_cluster_duration_gap_sec", "model_duration_gap_sec")
RELATIVE_GAP = "relative_model_duration_gap"
TIMELINE_GAP = "model_timeline_gap"
RETENTION_TARGETS = (90, 80, 60)


def common_prefix(wavs):
    """Duration of the sample-identical participant enrollment shared by every WAV."""
    if len(wavs) < 2:
        raise ValueError("At least two recordings are needed to identify a shared opening")
    with ExitStack() as stack:
        files = [stack.enter_context(sf.SoundFile(wav)) for wav in wavs]
        sr = files[0].samplerate
        if any(f.samplerate != sr or f.channels != files[0].channels for f in files):
            raise ValueError("Inconsistent sample rates or channel counts across the shared opening")
        offset = 0
        while True:
            blocks = [f.read(sr, dtype="float64", always_2d=True) for f in files]
            n = min(map(len, blocks))
            if not n:
                raise ValueError("An entire recording matches the shared opening")
            equal = np.ones(n, dtype=bool)
            for block in blocks[1:]:
                equal &= (block[:n] == blocks[0][:n]).all(axis=1)
            if not equal.all():
                return round((offset + int(np.flatnonzero(~equal)[0])) / sr, 2)
            offset += n


def opening_cluster(speakers, vad, boundary):
    speech = clip_ranges(vad, 0, boundary)
    overlap_by_speaker = {
        speaker: overlap_duration(turns, speech)
        for speaker, turns in speakers.items()
    }
    best = max(sorted(overlap_by_speaker), key=overlap_by_speaker.get, default=None)
    return best if best is not None and overlap_by_speaker[best] > 0 else None


def clean_clips(turns, competing, vad):
    # Both VAD and competing ranges are merged, so their ends are ordered.
    competing = merge_ranges(competing)
    competing_ends = [end for _, end in competing]
    vad_ends = [end for _, end in vad]
    qualifying = []
    for start, end in turns:
        for index in range(int((end - start + 1e-8) // CLIP_SEC)):
            left = start + index * CLIP_SEC
            right = left + CLIP_SEC
            other = bisect_right(competing_ends, left)
            if other < len(competing) and competing[other][0] < right:
                continue
            vad_index = bisect_right(vad_ends, left)
            support = 0.0
            while vad_index < len(vad) and vad[vad_index][0] < right:
                low, high = vad[vad_index]
                support += min(right, high) - max(left, low)
                vad_index += 1
            if support >= CLIP_SEC * MIN_VAD_SUPPORT:
                qualifying.append((left, right))
    return qualifying


def sample_clips(clips):
    if len(clips) <= MAX_CLIPS:
        return clips
    indices = np.linspace(0, len(clips) - 1, MAX_CLIPS, dtype=int)
    return [clips[index] for index in indices]


def centroid(model, waveform, sr, clips):
    vectors = [
        model.embed(_embedding_clip(waveform, sr, start, end), sr).vector
        for start, end in clips
    ]
    return np.mean(vectors, axis=0)


def select_cluster(candidates):
    if not candidates:
        return None
    best_score = max(row["cosine"] for row in candidates.values())
    similar = [
        speaker for speaker, row in candidates.items()
        if best_score - row["cosine"] <= COSINE_BAND + 1e-12
    ]
    return min(
        similar,
        key=lambda speaker: (
            -candidates[speaker]["natural_speech_sec"],
            -candidates[speaker]["cosine"],
            speaker,
        ),
    )


def enrollment_vector(model, y, sr, speakers, vad, boundary):
    name = opening_cluster(speakers, vad, boundary)
    prefix = clip_ranges(speakers.get(name, []), 0, boundary)
    competing = [r for speaker, turns in speakers.items() if speaker != name for r in turns]
    clips = sample_clips(clean_clips(prefix, competing, vad))
    if len(clips) < MIN_CLIPS:
        raise ValueError("Shared opening has fewer than three clean 1.5-second target clips")
    vector = centroid(model, y, sr, clips)
    if not np.isfinite(vector).all() or np.linalg.norm(vector) == 0:
        raise ValueError("Invalid CAM++ enrollment vector")
    return vector


def cluster_candidates(model, prototype, y, sr, speakers, vad, boundary):
    duration = len(y) / sr
    natural = {s: clip_ranges(turns, boundary, duration) for s, turns in speakers.items()}
    candidates = {}
    for name, turns in natural.items():
        other = [r for speaker, rs in natural.items() if speaker != name for r in rs]
        clips = sample_clips(clean_clips(turns, other, vad))
        if len(clips) >= MIN_CLIPS:
            cosine = cosine_similarity(centroid(model, y, sr, clips), prototype)
            if not np.isfinite(cosine):
                raise ValueError("Invalid CAM++ candidate similarity")
            candidates[name] = {"cosine": cosine, "natural_speech_sec": total_duration(turns)}
    return candidates


def target_ranges(speakers, vad, boundary, duration, selected):
    """Include the common opening and the entire selected post-opening cluster."""
    opening = opening_cluster(speakers, vad, boundary)
    prefix = clip_ranges(speakers.get(opening, []), 0, boundary)
    return merge_ranges(prefix + clip_ranges(speakers.get(selected, []), boundary, duration))


def target_prediction(model, prototype, y, sr, speakers, vad, boundary):
    candidates = cluster_candidates(model, prototype, y, sr, speakers, vad, boundary)
    selected = select_cluster(candidates)
    return selected, target_ranges(speakers, vad, boundary, len(y) / sr, selected), candidates


def external_enrollment(wav, vad, cam, aux):
    """Make both reference vectors from a separate target-only enrollment recording."""
    from ams.benchmark.audio import load_mono

    y, sr = load_mono(wav)
    clips = sample_clips(clean_clips(vad, [], vad))
    if len(clips) < MIN_CLIPS:
        raise ValueError("Separate enrollment needs at least three clean 1.5-second clips")
    return centroid(cam, y, sr, clips), _centroid(aux, y, sr, clips)


def auxiliary_timeline(wav, y, sr, vad, model, prototype=None):
    if prototype is None:
        cfg = load_resolved_config(preset=None, config_path=None, set_overrides=[])
        with TemporaryDirectory() as scratch:
            energy = read_json(run_stage_b(input_path=wav, out_root=Path(scratch), cfg=cfg))["segments"]
        enrollment = clip_ranges([(r["start_sec"], r["end_sec"]) for r in energy], 0, 30)
        if not enrollment:
            return None
        prototype = _centroid(model, y, sr, enrollment)
    clips = [(float(s), min(float(s + 1.5), b)) for a, b in vad for s in np.arange(a, b, 1.5)
             if min(s + 1.5, b) - s >= 0.5]
    hits = []
    for i in range(0, len(clips), 32):
        batch = clips[i:i + 32]
        vectors = model.embed_many([_embedding_clip(y, sr, a, b) for a, b in batch], sr)
        hits.extend(r for r, v in zip(batch, vectors) if np.dot(v.vector, prototype) >= 0.62)
    return merge_ranges(hits)


def model_duration_gaps(primary_seconds, auxiliary, boundary, duration):
    if auxiliary is None:
        return None, None
    secondary_seconds = total_duration(clip_ranges(auxiliary, boundary, duration))
    absolute_gap = abs(primary_seconds - secondary_seconds)
    longer_duration = max(primary_seconds, secondary_seconds)
    return absolute_gap, absolute_gap / longer_duration if longer_duration else None


def model_timeline_gap(primary, auxiliary, boundary, duration):
    """Fraction of the longer target timeline the models do not share."""
    if auxiliary is None:
        return None
    primary = clip_ranges(primary, boundary, duration)
    secondary = clip_ranges(auxiliary, boundary, duration)
    longer_duration = max(total_duration(primary), total_duration(secondary))
    if not longer_duration:
        return None
    return max(0.0, 1 - overlap_duration(primary, secondary) / longer_duration)


def measure_risks(selected, candidates, prediction, vad, auxiliary, boundary, duration):
    natural = clip_ranges(prediction, boundary, duration)
    seconds = total_duration(natural)
    gap = None
    if selected is not None:
        best = max(c["cosine"] for c in candidates.values())
        chosen = candidates[selected]["natural_speech_sec"]
        gap = max(abs(chosen - c["natural_speech_sec"]) for c in candidates.values()
                  if best - c["cosine"] <= COSINE_BAND + 1e-12)
    absolute_gap, relative_gap = model_duration_gaps(seconds, auxiliary, boundary, duration)
    return {
        RISKS[0]: 1 - overlap_duration(natural, vad) / seconds if seconds else None,
        RISKS[1]: gap,
        RISKS[2]: absolute_gap,
        RELATIVE_GAP: relative_gap,
        TIMELINE_GAP: model_timeline_gap(natural, auxiliary, boundary, duration),
    }


def rank_recordings(rows, calibration=None, *, risk_field=RELATIVE_GAP):
    """Rank pooled recordings by a disagreement score or by calibrated pilot percentiles."""
    ranked = []
    for row in rows:
        row["risk_rank"] = None
        row.update({f"keep_{target}": False for target in RETENTION_TARGETS})
        if row["status"] != "ok":
            continue
        if calibration is None:
            gap = row.get(risk_field)
            scores = (gap,) if gap is not None else ()
        else:
            scores = percentile_rank_key(row, calibration)
        if not scores:
            row["status"] = "incomplete_gates"
            continue
        tie = sha256(row["recording_id"].encode()).hexdigest()
        ranked.append(((*scores, tie, row.get("participant", "")), row))
    ranked.sort(key=lambda item: item[0])
    for rank, (_, row) in enumerate(ranked, 1):
        row["risk_rank"] = rank
        row.update({f"keep_{target}": rank <= (len(ranked) * target + 99) // 100
                    for target in RETENTION_TARGETS})


def percentile_rank_key(row, calibration):
    percentiles = []
    for key in RISKS:
        value, distribution = row[key], calibration[key]
        if value is None or not distribution:
            return ()
        rank_sum = bisect_left(distribution, value) + bisect_right(distribution, value)
        percentiles.append(rank_sum / (2 * len(distribution)))
    high, second, low = sorted(percentiles, reverse=True)
    return second, high, low
