# Reproduce the CAM++ gate trial without audio

Select `AnCai-1/Autism_pipeline` and branch `study-results-2311e25` in Codex Cloud. Run this command from the repository root with Python 3.10 or later.

```sh
python3 study_intermediates/replay.py
```

This command uses the standard library, including LZMA support. It verifies the three archives, restores 1,715 coded files under `study_intermediates/restored/`, checks the segment durations against the cached window scores and runs the [updated trial](../segment_gate_trial.py). Success means that all 221 recording rankings and all 380 [published summary rows](../study_out_gate_trial/gate_summary.csv) match. The replay reads no audio and requires no model downloads, GPU, package installation or network access.

## Work with the results

- [Gate trial findings](../study_out_gate_trial/) cover five gates at 90%, 80%, 75% and 60% retention. Filter `participant` to `All` for 20 overall rows. The other 360 rows are participant summaries. Each gate ranks the same unchanged baseline predictions.
- [Segment comparison](../study_out_segments/) applies proposed edits to the predictions. Its four variants use identical retention masks. This is a different experiment from using edits to rank risk.
- [Workbook selection study](../study_out_selection/) and [label-based selection study](../study_out_selection_label_accuracy/) compare speaker choices with different accuracy definitions. Check the score source and denominator before comparing studies.

To restore only the current trial and its segment inputs, use `python3 study_intermediates/replay.py --segments-only`. To run a new analysis, use `--restore-only` and write experimental outputs to a separate folder. For example, after restoring the caches, the original command with explicit paths is

```sh
python3 segment_gate_trial.py --study study_intermediates/restored/study_out_segments --out study_intermediates/restored/my_trial
```

The restored tree is self-contained. The same coded recording key joins every stage. Filenames in the cache use that code as the stem. For files containing multiple participants, join by `participant` and `recording_id`. Speaker numbers identify clusters within each recording. They do not assign a global identity across sessions. The windows contain times in seconds, VAD support and cosine similarity to enrollment. The trial freezes the rankings before it opens baseline evaluation scores. Keep the same separation in any new experiments.

## Archive contents

| Archive | Restored inputs and outputs |
| --- | --- |
| `segments.tar.xz` | `study_out_segments` contains 221 window caches with 46,747 scores, the four timelines in `segment_decisions.json`, 884 evaluation rows, reference coverage and summaries. `study_out_gate_trial` contains the original gate summary and the coded version of the frozen ranks. |
| `selection.tar.xz` | `study_out_selection` and `study_out_selection_label_accuracy` include the selection caches, 766 cluster summaries covering 103,333 scored turns, selection decisions, full and pilot masks, both accuracy series and evaluations. |
| `timeline.tar.xz` | `study_out_gating`, `study_out_timeline_934da8a` and `study_out_PA1_PA3_PA6_PA9_934da8a` contain the original gating and pilot results, Pyannote turns, WebRTC VAD, target predictions, risk measurements, decisions, thresholds and evaluation tables. The 221 unique diarization caches contain 183,680 turns and 142,158 VAD intervals. |

The [manifest](manifest.json) records checksums and resolves duplicate files stored once. The original participant codes remain available for grouping. The exports replace recording filenames, audio fingerprints and cache links with consistent recording codes. They omit the local linkage key, machine paths, raw workbooks, source annotation files, model files, logs and recordings. The baseline archive digest retained in the script identifies the original experimental run. The coded files have their own checksums.

## Embeddings and limits

The earlier CAM++ runs computed enrollment and speech embeddings in memory and persisted cosine similarities, candidate statistics and edit windows. Raw embedding vectors and individual candidate-turn scores were never written to the study cache. The stored values support rescoring window thresholds against the same enrollment, reconstructing proposed edits, ranking risk and analyzing existing evaluations. A new embedding model or a new enrollment comparison requires the source recordings. Recomputing F1 for new timelines would require the original timing references.

The final validation was performed on a clean local copy containing only the files in this package. It reproduced the original gate summary. Recording codes differ from those on the study machine, so the coded ranks file has a different checksum from the original file.
