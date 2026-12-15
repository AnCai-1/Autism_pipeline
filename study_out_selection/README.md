# Target-speaker selection with workbook accuracy

[View the label-based duration accuracy results](../study_out_selection_label_accuracy/) · [Original snapshot](https://github.com/AnCai-1/Autism_pipeline/tree/f76cd53df65db60e6b78b7644557b2a4178b2a82/study_out_selection)

| Accuracy source | Full study scored | Pilot scored | What the score measures |
| --- | ---: | ---: | --- |
| **Workbook (this report)** | 220 / 221 | 50 / 51 | Each matched recording has one saved `comparison!without_accuracy` value shared across speaker choices. |
| [Label-based](../study_out_selection_label_accuracy/) | 179 / 221 | 45 / 51 | Each method’s predicted speaking time is compared with its `new_label` reference using the shorter duration divided by the longer. |

Both reports use the same speaker choices, risk rankings, retention decisions, F1 and speaking-time MAE. The accuracy definitions and the recordings with scores differ, so compare accuracy and failure counts within each report.

The full study covers 221 original recordings across 18 participants. The 51-recording pilot includes PA1, PA3, PA6 and PA9. These participants also appear in the full study. Each selection rule ranks the pilot and full study independently.

[PDF with participant tables](selection_report.pdf) · [Offline HTML](report.html) · [Overall results](overall.csv) · [Participant results](per_participant.csv) · [Speaker changes](speaker_changes.csv) · [Risk thresholds](thresholds.csv)

## Accuracy source

All accuracy figures use the saved **`without_accuracy`** percentage from the **`comparison`** worksheet for each recording. The match uses participant and recording name. One PA3 recording has no matching row and remains unscored in both cohorts. The reporting step reads the saved values directly and leaves spreadsheet formulas untouched.

Each recording has the same workbook value under every selection rule. The ungated means are therefore identical across rules. Differences after gating reflect which recordings each rule keeps. F1 and speaking-time error provide the method-specific comparison of the predictions.

## Findings at 80% retention

In the full study, Current, Weighted and Matched seconds each caught **20 of 77** recordings below 80% and missed 57. Max cosine caught 17. Current retained 118 of 143 recordings at or above 80%. Matched seconds retained 119 and flagged the one unscored recording.

In the pilot, Current, Max cosine and Weighted each caught **3 of 11** and missed 8. Matched seconds caught 2 and missed 9. All four rules kept 32 of the 39 recordings at or above 80%.

## Reading the tables

- **Sheet accuracy** is the mean of the saved percentages among retained recordings with a workbook value (Sheet n). Each recording has equal weight. In the CSVs, `mean_without_accuracy` and `mean_duration_accuracy_pct` contain the same mean.
- **F1 and MAE** use retained recordings with timing references (Time n). These metrics are unchanged from the original `new_label` evaluation. MAE is the mean absolute speaking-time error in seconds.
- **Low** counts all workbook values strictly below 80% before gating. Caught counts those flagged. Missed counts those retained. Exactly 80% is in the higher group.
- **Precision** divides caught by flagged recordings with a workbook value. **Recall** divides caught by all low scores. A dash indicates a zero denominator. Kept and flagged counts include unscored recordings.

## Full study

221 recordings across 18 participants. Before gating, 220 had a workbook score, 77 were below 80% and 179 had a timing reference. Ambiguous timing references were excluded.

### Retained recordings

| Target | Selection | Kept | Flagged | Sheet n | Sheet accuracy | Time n | F1 | MAE (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ungated | Current | 221 | 0 | 220 | 81.20% | 179 | 0.748 | 93.48 |
| Ungated | Max cosine | 221 | 0 | 220 | 81.20% | 179 | 0.724 | 114.93 |
| Ungated | Weighted | 221 | 0 | 220 | 81.20% | 179 | 0.737 | 108.19 |
| Ungated | Matched seconds | 221 | 0 | 220 | 81.20% | 179 | 0.721 | 126.20 |
| 90% | Current | 198 | 23 | 197 | 81.87% | 162 | 0.760 | 88.73 |
| 90% | Max cosine | 198 | 23 | 197 | 81.42% | 160 | 0.748 | 89.54 |
| 90% | Weighted | 198 | 23 | 197 | 81.77% | 161 | 0.757 | 85.37 |
| 90% | Matched seconds | 198 | 23 | 198 | 81.45% | 164 | 0.740 | 95.81 |
| 80% | Current | 176 | 45 | 175 | 82.63% | 146 | 0.784 | 73.41 |
| 80% | Max cosine | 176 | 45 | 175 | 82.21% | 143 | 0.771 | 72.03 |
| 80% | Weighted | 176 | 45 | 175 | 82.60% | 145 | 0.779 | 68.78 |
| 80% | Matched seconds | 176 | 45 | 176 | 82.72% | 147 | 0.762 | 87.73 |
| 60% | Current | 132 | 89 | 132 | 85.86% | 112 | 0.816 | 60.51 |
| 60% | Max cosine | 132 | 89 | 132 | 85.20% | 111 | 0.820 | 52.48 |
| 60% | Weighted | 132 | 89 | 132 | 85.33% | 111 | 0.819 | 52.28 |
| 60% | Matched seconds | 132 | 89 | 132 | 83.82% | 111 | 0.800 | 72.57 |

### Detecting low accuracy

| Target | Selection | Low | Caught | Missed | ≥80% flagged | Unscored flags | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ungated | Current | 77 | 0 | 77 | 0 | 0 | — | 0.0% |
| Ungated | Max cosine | 77 | 0 | 77 | 0 | 0 | — | 0.0% |
| Ungated | Weighted | 77 | 0 | 77 | 0 | 0 | — | 0.0% |
| Ungated | Matched seconds | 77 | 0 | 77 | 0 | 0 | — | 0.0% |
| 90% | Current | 77 | 9 | 68 | 14 | 0 | 39.1% | 11.7% |
| 90% | Max cosine | 77 | 8 | 69 | 15 | 0 | 34.8% | 10.4% |
| 90% | Weighted | 77 | 10 | 67 | 13 | 0 | 43.5% | 13.0% |
| 90% | Matched seconds | 77 | 8 | 69 | 14 | 1 | 36.4% | 10.4% |
| 80% | Current | 77 | 20 | 57 | 25 | 0 | 44.4% | 26.0% |
| 80% | Max cosine | 77 | 17 | 60 | 28 | 0 | 37.8% | 22.1% |
| 80% | Weighted | 77 | 20 | 57 | 25 | 0 | 44.4% | 26.0% |
| 80% | Matched seconds | 77 | 20 | 57 | 24 | 1 | 45.5% | 26.0% |
| 60% | Current | 77 | 47 | 30 | 41 | 1 | 53.4% | 61.0% |
| 60% | Max cosine | 77 | 45 | 32 | 43 | 1 | 51.1% | 58.4% |
| 60% | Weighted | 77 | 46 | 31 | 42 | 1 | 52.3% | 59.7% |
| 60% | Matched seconds | 77 | 40 | 37 | 48 | 1 | 45.5% | 51.9% |

### Speaker choices that differ from Current

| Selection | Changed | Below 80% | ≥80% | Unscored | Kept at 90% | Kept at 80% | Kept at 60% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Max cosine | 23 | 11 | 12 | 0 | 15 | 9 | 1 |
| Weighted | 16 | 7 | 9 | 0 | 11 | 6 | 1 |
| Matched seconds | 41 | 17 | 23 | 1 | 29 | 21 | 9 |

## Pilot

51 recordings across 4 participants. Before gating, 50 had a workbook score, 11 were below 80% and 45 had a timing reference. The pilot used `--pilot-prefer-exact` to prefer exact filenames among duplicate timing exports.

### Retained recordings

| Target | Selection | Kept | Flagged | Sheet n | Sheet accuracy | Time n | F1 | MAE (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ungated | Current | 51 | 0 | 50 | 87.43% | 45 | 0.784 | 92.09 |
| Ungated | Max cosine | 51 | 0 | 50 | 87.43% | 45 | 0.768 | 99.45 |
| Ungated | Weighted | 51 | 0 | 50 | 87.43% | 45 | 0.782 | 91.07 |
| Ungated | Matched seconds | 51 | 0 | 50 | 87.43% | 45 | 0.737 | 188.54 |
| 90% | Current | 46 | 5 | 45 | 87.56% | 40 | 0.825 | 50.96 |
| 90% | Max cosine | 46 | 5 | 45 | 87.36% | 40 | 0.801 | 79.23 |
| 90% | Weighted | 46 | 5 | 45 | 87.49% | 40 | 0.813 | 75.32 |
| 90% | Matched seconds | 46 | 5 | 46 | 87.86% | 41 | 0.781 | 119.89 |
| 80% | Current | 41 | 10 | 40 | 88.74% | 37 | 0.839 | 45.53 |
| 80% | Max cosine | 41 | 10 | 40 | 88.52% | 35 | 0.845 | 37.70 |
| 80% | Weighted | 41 | 10 | 40 | 88.79% | 35 | 0.854 | 37.64 |
| 80% | Matched seconds | 41 | 10 | 41 | 88.31% | 36 | 0.819 | 72.92 |
| 60% | Current | 31 | 20 | 31 | 90.27% | 29 | 0.873 | 33.33 |
| 60% | Max cosine | 31 | 20 | 31 | 90.24% | 29 | 0.874 | 32.02 |
| 60% | Weighted | 31 | 20 | 31 | 90.18% | 29 | 0.874 | 34.13 |
| 60% | Matched seconds | 31 | 20 | 31 | 90.43% | 29 | 0.869 | 36.03 |

### Detecting low accuracy

| Target | Selection | Low | Caught | Missed | ≥80% flagged | Unscored flags | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ungated | Current | 11 | 0 | 11 | 0 | 0 | — | 0.0% |
| Ungated | Max cosine | 11 | 0 | 11 | 0 | 0 | — | 0.0% |
| Ungated | Weighted | 11 | 0 | 11 | 0 | 0 | — | 0.0% |
| Ungated | Matched seconds | 11 | 0 | 11 | 0 | 0 | — | 0.0% |
| 90% | Current | 11 | 1 | 10 | 4 | 0 | 20.0% | 9.1% |
| 90% | Max cosine | 11 | 1 | 10 | 4 | 0 | 20.0% | 9.1% |
| 90% | Weighted | 11 | 1 | 10 | 4 | 0 | 20.0% | 9.1% |
| 90% | Matched seconds | 11 | 1 | 10 | 3 | 1 | 25.0% | 9.1% |
| 80% | Current | 11 | 3 | 8 | 7 | 0 | 30.0% | 27.3% |
| 80% | Max cosine | 11 | 3 | 8 | 7 | 0 | 30.0% | 27.3% |
| 80% | Weighted | 11 | 3 | 8 | 7 | 0 | 30.0% | 27.3% |
| 80% | Matched seconds | 11 | 2 | 9 | 7 | 1 | 22.2% | 18.2% |
| 60% | Current | 11 | 6 | 5 | 13 | 1 | 31.6% | 54.5% |
| 60% | Max cosine | 11 | 6 | 5 | 13 | 1 | 31.6% | 54.5% |
| 60% | Weighted | 11 | 6 | 5 | 13 | 1 | 31.6% | 54.5% |
| 60% | Matched seconds | 11 | 7 | 4 | 12 | 1 | 36.8% | 63.6% |

### Speaker choices that differ from Current

| Selection | Changed | Below 80% | ≥80% | Unscored | Kept at 90% | Kept at 80% | Kept at 60% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Max cosine | 3 | 1 | 2 | 0 | 1 | 0 | 0 |
| Weighted | 2 | 1 | 1 | 0 | 1 | 0 | 0 |
| Matched seconds | 9 | 2 | 6 | 1 | 5 | 3 | 0 |

## Protocol

- **Current** selects the cluster with the longest post-opening speech among those within 0.10 of the best enrollment cosine.
- **Max cosine** selects the cluster with the highest centroid cosine.
- **Weighted** maximizes cosine plus 0.10 times the cluster’s share of eligible speech.
- **Matched seconds** sums durations of turns at least 0.5 seconds long with CAM++ cosine at least 0.31. The selected cluster contributes all its turns.

All four rules reuse the same Pyannote diarization. For each cohort and selection rule, the gate ranks recordings across participants by timeline disagreement, excluding the opening. The retention budget rounds up among recordings with a risk score. At gated settings, one full-study recording without a rank is automatically flagged. Participant counts follow the pooled decisions.

All speaker choices and gate decisions were frozen before evaluation. The workbook correction preserves those decisions, the thresholds and the original timing metrics. No labels or workbook percentages were used for selection, ranking or tuning.

Source commit [720c81f](https://github.com/AnCai-1/Autism_pipeline/commit/720c81fad35bf05e51f3d9b854b4e978b4f3c8a6). The original run used an NVIDIA GeForce RTX 2080. The Current rule reproduced the archived speaker choices across all 221 recordings.

Only aggregate study and participant summaries are included here. Source recordings, workbooks, individual matches, annotations and model artifacts remain local.
