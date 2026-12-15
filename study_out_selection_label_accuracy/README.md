# Target-speaker selection with label-based duration accuracy

[View the saved workbook accuracy results](../study_out_selection/) · [Original snapshot](https://github.com/AnCai-1/Autism_pipeline/tree/1726c114fcdbb33a46c1d4ac960615553e11cf52/study_out_selection)

| Accuracy source | Full study scored | Pilot scored | What the score measures |
| --- | ---: | ---: | --- |
| [Workbook](../study_out_selection/) | 220 / 221 | 50 / 51 | Each matched recording has one saved `comparison!without_accuracy` value shared across speaker choices. |
| **Label-based (this report)** | 179 / 221 | 45 / 51 | Each method’s predicted speaking time is compared with its `new_label` reference using the shorter duration divided by the longer. |

Both reports use the same speaker choices, risk rankings, retention decisions, F1 and speaking-time MAE. The accuracy definitions and the recordings with scores differ, so compare accuracy and failure counts within each report.

Performance on 221 original recordings from 18 participants and a separately ranked 51-recording pilot subset. The pilot consists of PA1, PA3, PA6 and PA9. The two cohorts overlap.

[Printable report with per-participant results](selection_report.pdf) · [Offline HTML report](report.html) · [Overall CSV](overall.csv) · [Per-participant CSV](per_participant.csv) · [Speaker changes](speaker_changes.csv) · [Risk cutoffs](thresholds.csv)

## Findings at 80% retention

Across the full study, Current kept 120 scored recordings at or above 80% duration accuracy and left 26 failures in the retained set. Weighted kept 118 reliable recordings and left 27 failures. Weighted had the lowest speaking-time MAE (68.78 s), while Current had the highest mean duration accuracy (87.25%).

In the pilot, Weighted achieved 91.23% mean duration accuracy and 37.64 s MAE. Both of its speaker changes were flagged at this target. Its retained predictions therefore use the same speakers as Current on those recordings. The difference in the averages reflects which recordings were retained.

The set of failures depends on the speaker rule. Max cosine caught 28 failures in the full study, compared with 19 for Current, but it started with 58 failures versus 45 and left 30 versus 26. Compare missed failures and reliable recordings kept alongside precision and recall.

## Reading the tables

All four rules reuse the same Pyannote turns, VAD and enrollment sources. Each rule ranks timeline disagreement separately for each cohort. The budget rounds up over rankable recordings. Missing ranks are flagged automatically. No evaluation labels enter speaker selection or risk ranking.

Kept and flagged counts include unscored recordings. Scored counts retained recordings with valid references. F1 is the mean timeline F1. MAE is mean absolute speaking-time error in seconds. Duration accuracy averages the shorter duration divided by the longer, expressed as a percentage.

A failure has duration accuracy strictly below 80%. Low is the pre-gating count for each rule. Missed is the number still retained. Precision is caught failures divided by scored flags. Recall is caught failures divided by all failures under that rule. A dash means the denominator is zero.

## Full study

221 recordings across 18 participants. 179 scored and 42 unscored before gating. Ambiguous reference matches are excluded.

| Target | Selection | Kept | Flagged | Scored | F1 | MAE (s) | Accuracy | Low | Caught | Missed | ≥80% flagged | Unscored flags | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ungated | Current | 221 | 0 | 179 | 0.748 | 93.48 | 83.51% | 45 | 0 | 45 | 0 | 0 | — | 0.0% |
| Ungated | Max cosine | 221 | 0 | 179 | 0.724 | 114.93 | 80.25% | 58 | 0 | 58 | 0 | 0 | — | 0.0% |
| Ungated | Weighted | 221 | 0 | 179 | 0.737 | 108.19 | 81.46% | 52 | 0 | 52 | 0 | 0 | — | 0.0% |
| Ungated | Matched seconds | 221 | 0 | 179 | 0.721 | 126.20 | 82.51% | 55 | 0 | 55 | 0 | 0 | — | 0.0% |
| 90% | Current | 198 | 23 | 162 | 0.760 | 88.73 | 85.21% | 45 | 9 | 36 | 8 | 6 | 52.9% | 20.0% |
| 90% | Max cosine | 198 | 23 | 160 | 0.748 | 89.54 | 83.85% | 58 | 15 | 43 | 4 | 4 | 78.9% | 25.9% |
| 90% | Weighted | 198 | 23 | 161 | 0.757 | 85.37 | 84.39% | 52 | 13 | 39 | 5 | 5 | 72.2% | 25.0% |
| 90% | Matched seconds | 198 | 23 | 164 | 0.740 | 95.81 | 84.41% | 55 | 10 | 45 | 5 | 8 | 66.7% | 18.2% |
| 80% | Current | 176 | 45 | 146 | 0.784 | 73.41 | 87.25% | 45 | 19 | 26 | 14 | 12 | 57.6% | 42.2% |
| 80% | Max cosine | 176 | 45 | 143 | 0.771 | 72.03 | 86.58% | 58 | 28 | 30 | 8 | 9 | 77.8% | 48.3% |
| 80% | Weighted | 176 | 45 | 145 | 0.779 | 68.78 | 87.00% | 52 | 25 | 27 | 9 | 11 | 73.5% | 48.1% |
| 80% | Matched seconds | 176 | 45 | 147 | 0.762 | 87.73 | 85.83% | 55 | 21 | 34 | 11 | 13 | 65.6% | 38.2% |
| 60% | Current | 132 | 89 | 112 | 0.816 | 60.51 | 89.67% | 45 | 32 | 13 | 35 | 22 | 47.8% | 71.1% |
| 60% | Max cosine | 132 | 89 | 111 | 0.820 | 52.48 | 90.05% | 58 | 46 | 12 | 22 | 21 | 67.6% | 79.3% |
| 60% | Weighted | 132 | 89 | 111 | 0.819 | 52.28 | 90.17% | 52 | 40 | 12 | 28 | 21 | 58.8% | 76.9% |
| 60% | Matched seconds | 132 | 89 | 111 | 0.800 | 72.57 | 88.44% | 55 | 38 | 17 | 30 | 21 | 55.9% | 69.1% |

### Speaker changes compared with Current before gating

| Selection | Changed | Scored changes | Unscored changes | Failures resolved | New failures | Net fewer failures |
|---|---:|---:|---:|---:|---:|---:|
| Current | 0 | 0 | 0 | 0 | 0 | 0 |
| Max cosine | 23 | 19 | 4 | 0 | 13 | -13 |
| Weighted | 16 | 14 | 2 | 0 | 7 | -7 |
| Matched seconds | 41 | 34 | 7 | 6 | 16 | -10 |

## Pilot

51 recordings across 4 participants. 45 scored and 6 unscored before gating. Exact CSV stems take priority among duplicate exports. This recovers 5 scores within these four participants compared with standard matching.

| Target | Selection | Kept | Flagged | Scored | F1 | MAE (s) | Accuracy | Low | Caught | Missed | ≥80% flagged | Unscored flags | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ungated | Current | 51 | 0 | 45 | 0.784 | 92.09 | 84.27% | 9 | 0 | 9 | 0 | 0 | — | 0.0% |
| Ungated | Max cosine | 51 | 0 | 45 | 0.768 | 99.45 | 81.77% | 11 | 0 | 11 | 0 | 0 | — | 0.0% |
| Ungated | Weighted | 51 | 0 | 45 | 0.782 | 91.07 | 83.34% | 10 | 0 | 10 | 0 | 0 | — | 0.0% |
| Ungated | Matched seconds | 51 | 0 | 45 | 0.737 | 188.54 | 80.43% | 13 | 0 | 13 | 0 | 0 | — | 0.0% |
| 90% | Current | 46 | 5 | 40 | 0.825 | 50.96 | 89.29% | 9 | 4 | 5 | 1 | 0 | 80.0% | 44.4% |
| 90% | Max cosine | 46 | 5 | 40 | 0.801 | 79.23 | 85.84% | 11 | 4 | 7 | 1 | 0 | 80.0% | 36.4% |
| 90% | Weighted | 46 | 5 | 40 | 0.813 | 75.32 | 87.02% | 10 | 4 | 6 | 1 | 0 | 80.0% | 40.0% |
| 90% | Matched seconds | 46 | 5 | 41 | 0.781 | 119.89 | 85.22% | 13 | 4 | 9 | 0 | 1 | 100.0% | 30.8% |
| 80% | Current | 41 | 10 | 37 | 0.839 | 45.53 | 90.08% | 9 | 6 | 3 | 2 | 2 | 75.0% | 66.7% |
| 80% | Max cosine | 41 | 10 | 35 | 0.845 | 37.70 | 90.93% | 11 | 8 | 3 | 2 | 0 | 80.0% | 72.7% |
| 80% | Weighted | 41 | 10 | 35 | 0.854 | 37.64 | 91.23% | 10 | 8 | 2 | 2 | 0 | 80.0% | 80.0% |
| 80% | Matched seconds | 41 | 10 | 36 | 0.819 | 72.92 | 87.63% | 13 | 7 | 6 | 2 | 1 | 77.8% | 53.8% |
| 60% | Current | 31 | 20 | 29 | 0.873 | 33.33 | 92.40% | 9 | 8 | 1 | 8 | 4 | 50.0% | 88.9% |
| 60% | Max cosine | 31 | 20 | 29 | 0.874 | 32.02 | 92.64% | 11 | 10 | 1 | 6 | 4 | 62.5% | 90.9% |
| 60% | Weighted | 31 | 20 | 29 | 0.874 | 34.13 | 92.25% | 10 | 9 | 1 | 7 | 4 | 56.2% | 90.0% |
| 60% | Matched seconds | 31 | 20 | 29 | 0.869 | 36.03 | 91.90% | 13 | 12 | 1 | 4 | 4 | 75.0% | 92.3% |

### Speaker changes compared with Current before gating

| Selection | Changed | Scored changes | Unscored changes | Failures resolved | New failures | Net fewer failures |
|---|---:|---:|---:|---:|---:|---:|
| Current | 0 | 0 | 0 | 0 | 0 | 0 |
| Max cosine | 3 | 3 | 0 | 0 | 2 | -2 |
| Weighted | 2 | 2 | 0 | 0 | 1 | -1 |
| Matched seconds | 9 | 8 | 1 | 1 | 5 | -4 |

## Protocol

- **Current** selects the longest post-opening speaker cluster within 0.10 of the best enrollment cosine.
- **Max cosine** selects the highest centroid cosine.
- **Weighted** maximizes cosine plus 0.10 times the cluster’s share of eligible speech.
- **Matched seconds** sums durations of turns at least 0.5 s long with cosine at least 0.31. The selected cluster contributes all of its turns.

The score excludes the shared opening while evaluation includes it. All eight decisions were frozen before reading the new_label references. The pilot was reranked independently. Each PA’s retention follows its cohort ranking.

Source commit [720c81f](https://github.com/AnCai-1/Autism_pipeline/commit/720c81fad35bf05e51f3d9b854b4e978b4f3c8a6). Executed with Python 3.11, PyTorch 2.8.0+cu126 and an NVIDIA GeForce RTX 2080. Current selected a different speaker from the cached run in 0 of 221 recordings.

Only summary performance metrics are included. The source recordings, recording identifiers, annotations, predictions, model files and intermediate artifacts are excluded.
