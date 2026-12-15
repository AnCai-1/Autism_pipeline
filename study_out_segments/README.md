# CAM++ segment verification

The study covers 221 original recordings from 18 participants. All four methods use the same recordings at each retention target. The thresholds were fixed before evaluation.

[Offline HTML report](report.html) | [Excel workbook](segment_report.xlsx) | [Overall results](overall.csv) | [Participant results](per_participant.csv) | [Original comparison output](comparison.csv)

## Continue the analysis in Codex Cloud

Use the `study-results-2311e25` branch of `AnCai-1/Autism_pipeline`. It contains the [experiment script](../scripts/compare_study_segments.py) at [2311e25](https://github.com/AnCai-1/Autism_pipeline/commit/2311e251c3db6d74bc2352e51fca306e6f5ea290), the summaries below and two earlier selection studies.

Run these commands from the repository root with Python 3. The [analysis script](analyze.py) uses the standard library and the CSV files in this folder. It checks the 304 summary rows, participant totals, weighted means and transitions across 80% before printing results.

```sh
python3 study_out_segments/analyze.py
python3 study_out_segments/analyze.py --pa each --retention 80
python3 study_out_segments/analyze.py --pa PA3 --method combined
```

Use [overall.csv](overall.csv) for the 16 pooled results and [per_participant.csv](per_participant.csv) for the 288 participant results. [comparison.csv](comparison.csv) contains the same 304 rows from the original evaluation. Avoid counting the pooled rows again when grouping participants. For overall averages, weight each participant by `duration_scored` for accuracy and MAE, and by `timing_scored` for F1. Blank means indicate no score. A positive `net_fewer_failures` means more failures were corrected than introduced.

**Research question.** At the same retention target, do any of the three segment edits reduce the number of retained recordings below 80% accuracy? Compare `fixed_retained`, `new_failures_retained` and `below_80_retained` against the baseline at that target. The thresholds and gate masks were fixed before scoring.

The [earlier workbook selection study](../study_out_selection/) uses one saved `without_accuracy` value per recording. The [earlier label-based selection study](../study_out_selection_label_accuracy/) uses timing-label durations. This segment study compares each prediction to the workbook’s `new labelling` total. The three accuracy definitions and scoring denominators differ.

These files support analysis of study and participant summaries. Recording-level analysis, new threshold experiments and inference require the original local data or caches, which are excluded from this public results folder.

## Findings

The combined edits had the highest ungated mean accuracy (82.89%) and F1 (0.7544). Removal had the lowest ungated speaking-time MAE (97.69 s). The baseline had the fewest ungated failures (65). Combined fixed 9 and introduced 11, for 67 failures. Eight of the 11 new failures were in PA3, PA12 and PA14.

No edit policy reduced the number of retained failures relative to baseline at any tested target. At 80% retention, removal had the highest mean accuracy and lowest MAE. It fixed one failure and introduced another, leaving the same count of 38. These are descriptive comparisons with the original settings.

## All participants

Dur. n and F1 n count retained recordings scored for each metric. Accuracy is the mean of 100 times the shorter of predicted and reference seconds divided by the longer. MAE averages the absolute differences in seconds. Below 80% counts failures among retained recordings. Fixed counts those that reached 80% from below under the same gate. New counts changes in the opposite direction.

| Retention | Method | Kept | Dur. n | Accuracy | MAE (s) | F1 n | Mean F1 | Below 80% | Fixed | New |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ungated | Baseline | 221 | 220 | 82.12% | 100.00 | 179 | 0.7478 | 65 | 0 | 0 |
| Ungated | Recovery | 221 | 220 | 82.51% | 101.01 | 179 | 0.7540 | 71 | 7 | 13 |
| Ungated | Removal | 221 | 220 | 82.35% | 97.69 | 179 | 0.7482 | 66 | 2 | 3 |
| Ungated | Combined | 221 | 220 | 82.89% | 97.97 | 179 | 0.7544 | 67 | 9 | 11 |
| 90% | Baseline | 198 | 197 | 83.57% | 97.04 | 162 | 0.7600 | 53 | 0 | 0 |
| 90% | Recovery | 198 | 197 | 83.83% | 99.25 | 162 | 0.7635 | 59 | 7 | 13 |
| 90% | Removal | 198 | 197 | 83.64% | 95.65 | 162 | 0.7605 | 54 | 1 | 2 |
| 90% | Combined | 198 | 197 | 84.03% | 97.09 | 162 | 0.7641 | 56 | 8 | 11 |
| 80% | Baseline | 176 | 175 | 85.81% | 84.12 | 146 | 0.7837 | 38 | 0 | 0 |
| 80% | Recovery | 176 | 175 | 85.45% | 91.76 | 146 | 0.7813 | 44 | 6 | 12 |
| 80% | Removal | 176 | 175 | 85.93% | 82.66 | 146 | 0.7844 | 38 | 1 | 1 |
| 80% | Combined | 176 | 175 | 85.65% | 89.83 | 146 | 0.7819 | 41 | 7 | 10 |
| 60% | Baseline | 132 | 132 | 88.67% | 68.56 | 112 | 0.8161 | 18 | 0 | 0 |
| 60% | Recovery | 132 | 132 | 87.98% | 78.05 | 112 | 0.8082 | 22 | 5 | 9 |
| 60% | Removal | 132 | 132 | 88.80% | 67.66 | 112 | 0.8168 | 19 | 0 | 1 |
| 60% | Combined | 132 | 132 | 88.18% | 76.72 | 112 | 0.8089 | 21 | 5 | 8 |

## Ungated results by participant

The four method columns show mean duration accuracy. The last columns compare the counts below 80% before and after combined edits. Open a participant to see every metric at all four settings. The full study averages recordings directly, so participants contribute in proportion to their scored counts.

| PA | Total | Dur. n | F1 n | Baseline | Recovery | Removal | Combined | Low baseline | Low combined |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PA0 | 9 | 9 | 2 | 82.13% | 80.03% | 82.54% | 80.41% | 2 | 2 |
| PA1 | 22 | 22 | 14 | 89.11% | 89.58% | 89.01% | 89.47% | 4 | 4 |
| PA2 | 16 | 16 | 5 | 79.01% | 81.50% | 79.39% | 82.07% | 6 | 5 |
| PA3 | 19 | 18 | 16 | 74.38% | 71.86% | 73.48% | 70.95% | 8 | 11 |
| PA4 | 11 | 11 | 11 | 92.58% | 92.64% | 92.82% | 92.86% | 0 | 0 |
| PA5 | 11 | 11 | 2 | 69.95% | 70.05% | 72.26% | 72.28% | 7 | 6 |
| PA6 | 4 | 4 | 4 | 82.40% | 80.63% | 82.73% | 80.92% | 1 | 1 |
| PA7 | 11 | 11 | 8 | 76.08% | 76.81% | 76.73% | 77.53% | 6 | 5 |
| PA8 | 14 | 14 | 14 | 82.32% | 83.05% | 83.72% | 84.51% | 4 | 3 |
| PA9 | 6 | 6 | 6 | 89.01% | 88.86% | 89.01% | 88.86% | 0 | 0 |
| PA10 | 7 | 7 | 7 | 80.92% | 86.16% | 79.83% | 86.89% | 2 | 3 |
| PA11 | 23 | 23 | 22 | 93.52% | 92.92% | 93.36% | 93.11% | 2 | 1 |
| PA12 | 10 | 10 | 10 | 82.93% | 80.21% | 83.37% | 80.61% | 2 | 4 |
| PA13 | 12 | 12 | 12 | 85.57% | 86.05% | 85.94% | 86.57% | 5 | 3 |
| PA14 | 9 | 9 | 9 | 82.03% | 78.86% | 82.00% | 78.76% | 2 | 4 |
| PA15 | 9 | 9 | 9 | 77.95% | 83.44% | 77.97% | 83.46% | 3 | 3 |
| PA16 | 19 | 19 | 19 | 73.21% | 75.42% | 73.51% | 76.11% | 8 | 9 |
| PA18 | 9 | 9 | 9 | 79.75% | 82.46% | 79.88% | 82.58% | 3 | 3 |

## Reference coverage and protocol

Duration accuracy and MAE use 220 matching comparison worksheet totals in the `new labelling` column, including the second PA7 workbook. One PA3 recording lacks a matching total. The old `without_accuracy` percentages play no role in this experiment. F1 uses 179 `new_label` timing exports. Of 42 exclusions, 35 lacked a matching file, 5 had ambiguous matches and 2 had unpaired markers. Missing scores were excluded separately for each metric.

The work branch was checked out at 2311e251c3db6d74bc2352e51fca306e6f5ea290. The run used the existing Python 3.11 environment, PyTorch 2.8.0 with CUDA 12.6, the NVIDIA GeForce RTX 2080 and the cached CAM++ weights. All 7 segment tests passed. The original Pyannote turns, WebRTC VAD, shared enrollment sources, selected clusters and timeline-disagreement masks came from study_out_timeline_934da8a.

Baseline preserves the original timeline. Recovery adds non-target speech with cosine at least 0.41. Removal drops target speech with cosine at most 0.21. Combined applies both edits. The shared opening stays fixed and contributes to scoring. Single-speaker spans after the opening must last at least 1.5 seconds. Each window lasts at most 5 seconds and requires at least 80% VAD support.

CAM++ scored 46,747 windows once. Recovery added 2,567 windows across 167 recordings. Removal dropped 629 across 117 recordings. Combined edited 189 recordings. The PA2 recording without a target cluster had no eligible windows and remains flagged at every gated setting. The 90%, 80% and 60% budgets apply to the 220 ranked recordings. Retention varies by participant.

All four sets of predictions were frozen before the study references were read. Checks verified 442 unchanged cache files, the original decision hash, opening intervals, all 663 retention decisions, all 884 recording results and all 304 summary rows.
