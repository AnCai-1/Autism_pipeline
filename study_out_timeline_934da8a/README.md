# Pooled target-speaker duration study

Completed on 14 December 2026. Open [report.html](report.html) for all four tables and the figures at 90%, 80% and 60% retention. It works offline. The figures default to 80%.

## Data and run record

- GitHub remote `work`, branch `work`, commit `934da8ade99153a2f103afbc5327a63600d8c693`. The fast-forward pull found the same commit locally on `main`. The existing local change to `.gitignore` remains in place.
- The existing `.venv-study-gpu` used Python 3.11.18, PyTorch 2.8.0+cu126, CUDA 12.6 and the NVIDIA GeForce RTX 2080. The offline dry run of `scripts/setup_study_gpu.py` finished successfully in `setup_offline.log`. The earlier setup logs record temporary-directory and build isolation errors. Pyannote warned about its optional TorchCodec decoder. This run used the existing diarization and read waveforms via SoundFile. All eight study gating tests passed.
- [Inventory](inventory.csv) covers 221 original WAVs, 18 participants and 168.59 audio hours. The counts match the previous study. Seven processed PA10 copies were excluded. The 221 audio hashes in [audio_manifest.csv](audio_manifest.csv) come from the prior cache and were confirmed by signature matching on this run.
- The runner used `scripts/run_study_gating.py run --data-root data --out study_out_timeline_934da8a --gate-ranking timeline-disagreement` with absolute paths, offline Hugging Face access and the local ModelScope models directory as the working directory. The previous `study_out_gating/cache-v1` was copied into a separate output folder. All 221 Pyannote turn files, CAM++ selections and primary intervals matched. Resemblyzer regenerated 220 auxiliary timelines on CUDA. The runner saves the resulting disagreement scores in the prediction cache.
- [Decision audit](audit.json) records SHA-256 digests before evaluation. The three-gate 90% selection was reconstructed from the previous ranks using the repository's ceiling rule. All 57 previously reported summary rows and all 221 earlier scores or exclusions matched exactly. All 449 archived files were verified unchanged.
- The two evaluations used `scripts/run_study_gating.py evaluate --data-root data --out <method folder> --accuracy-floor 80` after the decisions were frozen. Only CSVs in `new_label` were used. No labels were used for ranking or tuning.

## Outputs

| File or directory | Contents |
|---|---|
| [recordings.csv](recordings.csv) and [thresholds.csv](thresholds.csv) | Audio-only risk scores, ranks, retention flags and pooled cutoffs |
| [evaluated_recordings.csv](evaluated_recordings.csv) and [unscored_recordings.csv](unscored_recordings.csv) | Standard evaluation and the separate 42-recording unscored subset |
| [comparison.csv](comparison.csv) and [accuracy_screening.csv](accuracy_screening.csv) | Repository summaries for the full study and each PA |
| [table1_overall.csv](table1_overall.csv), [table2_failure_detection.csv](table2_failure_detection.csv), [table3_participant_80.csv](table3_participant_80.csv) | Overall performance, scored failure detection and PA results |
| [previous_vs_updated.csv](previous_vs_updated.csv) and [method_differences.csv](method_differences.csv) | Table 4 and differences computed as timeline minus three-gate |
| [matched_recordings.csv](matched_recordings.csv) | Per-recording scores and both methods' decisions |
| [previous](previous/) | Re-evaluation from a copy of archived three-gate decisions |
| [plots](plots/) | Blue retained and orange flagged recordings in PNG and PDF for each retention target |
| [supplement](supplement/) | Additional check with six verified matches, separate from standard results. The reference audit lists all 42 standard exclusions. |

The main study includes 179 scored recordings. Unscored flags are excluded from precision and recall. The 80% retention target flags 45 of 221 recordings, including one PA2 recording with no target cluster. Three-gate caught 13 of 45 scored failures and retained 110 of 134 reliable recordings. Timeline disagreement caught 19 and retained 120. The results cover the full available dataset. The project supplied no roster of the 51 pilot recordings for an independent holdout analysis.

The reporting helpers live in this output directory. `verify_study.py` checks the inventory and frozen decisions and invokes the repository evaluator. `report.py` rebuilds the tables and figures from the saved scores. `reference_check.py` verifies duplicate marker exports and the repeated filename prefix for the supplementary check. The per-recording files and logs contain study identifiers and should be handled as study data.
