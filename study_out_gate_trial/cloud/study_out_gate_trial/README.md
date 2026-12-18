# Can CAM++ edit scores identify inaccurate recordings?

This trial uses proposed CAM++ edits to rank risk while keeping every original target-speaker prediction unchanged. The [full results](gate_summary.csv) include 20 study-wide rows and 360 participant rows. The [trial script](../segment_gate_trial.py) uses Python 3.10 or later and the standard library.

[Replay with cached inputs in Codex Cloud](../study_intermediates/) using `python3 study_intermediates/replay.py` from the repository root.

## Main findings

At the 90% target, adding edit information to timeline disagreement caught **14 of 65 failures** and **11 of 17 severe failures**. Timeline disagreement alone caught 12 and 5 respectively. Both kept 198 recordings. The combined gate gained seven failures and lost five that timeline had previously caught.

At 80%, both gates caught 27 failures. They differed on nine failures in each direction. The combined gate kept one more reliable recording, flagged the unscored recording and reduced retained speaking-time MAE from 84.12 s to 74.07 s. Timeline alone caught one more severe failure.

At 75% both gates caught 35 failures. At 60%, timeline alone caught 47 compared with 46 for the combined gate. These comparisons are descriptive. The same participants contribute to multiple settings.

## Pooled results

The ungated baseline contains 221 recordings from 18 participants. Duration accuracy is 82.12% and speaking-time MAE is 100.00 s across 220 scored recordings. Mean F1 is 0.7478 across 179 timing references. The single recording without a risk rank is flagged at every target. The retention budget is the target fraction of 220 rankable recordings rounded up.

| Target | Gate | Kept | Caught | Missed | Severe caught | Reliable kept | Precision | Recall | Accuracy | MAE (s) | F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 90% | Timeline | 198 | 12 | 53 | 5 | 144 | 52.2% | 18.5% | 83.57% | 97.04 | 0.7600 |
| 90% | Timeline + edits | 198 | 14 | 51 | 11 | 146 | 60.9% | 21.5% | 84.95% | 83.31 | 0.7791 |
| 90% | Edits | 198 | 13 | 52 | 9 | 145 | 56.5% | 20.0% | 84.68% | 83.67 | 0.7805 |
| 90% | Recovery | 198 | 13 | 52 | 9 | 145 | 56.5% | 20.0% | 84.69% | 84.33 | 0.7791 |
| 90% | Removal | 198 | 14 | 51 | 2 | 146 | 60.9% | 21.5% | 83.06% | 94.50 | 0.7534 |
| 80% | Timeline | 176 | 27 | 38 | 12 | 137 | 60.0% | 41.5% | 85.81% | 84.12 | 0.7837 |
| 80% | Timeline + edits | 176 | 27 | 38 | 11 | 138 | 61.4% | 41.5% | 86.19% | 74.07 | 0.7933 |
| 80% | Edits | 176 | 20 | 45 | 10 | 131 | 45.5% | 30.8% | 84.95% | 79.33 | 0.7853 |
| 80% | Recovery | 176 | 19 | 46 | 9 | 130 | 43.2% | 29.2% | 84.57% | 79.62 | 0.7851 |
| 80% | Removal | 176 | 23 | 42 | 4 | 133 | 51.1% | 35.4% | 83.72% | 90.01 | 0.7635 |
| 75% | Timeline | 165 | 35 | 30 | 13 | 134 | 62.5% | 53.8% | 86.97% | 80.09 | 0.7938 |
| 75% | Timeline + edits | 165 | 35 | 30 | 12 | 135 | 63.6% | 53.8% | 87.24% | 69.05 | 0.8061 |
| 75% | Edits | 165 | 24 | 41 | 10 | 124 | 43.6% | 36.9% | 85.09% | 75.92 | 0.7902 |
| 75% | Recovery | 165 | 22 | 43 | 10 | 122 | 40.0% | 33.8% | 84.73% | 76.53 | 0.7910 |
| 75% | Removal | 165 | 28 | 37 | 5 | 127 | 50.0% | 43.1% | 84.03% | 89.89 | 0.7717 |
| 60% | Timeline | 132 | 47 | 18 | 16 | 114 | 53.4% | 72.3% | 88.67% | 68.56 | 0.8161 |
| 60% | Timeline + edits | 132 | 46 | 19 | 16 | 113 | 52.3% | 70.8% | 88.72% | 64.62 | 0.8219 |
| 60% | Edits | 132 | 38 | 27 | 13 | 105 | 43.2% | 58.5% | 86.63% | 66.33 | 0.8121 |
| 60% | Recovery | 132 | 32 | 33 | 12 | 99 | 36.4% | 49.2% | 85.35% | 70.50 | 0.8025 |
| 60% | Removal | 132 | 35 | 30 | 5 | 102 | 39.8% | 53.8% | 83.48% | 94.72 | 0.7773 |

Failures have duration accuracy below 80%. Severe failures have accuracy below 50% and are a subset of failures. Reliable recordings score at least 80%. Precision divides caught failures by flags with a duration score. Recall divides caught failures by all 65 failures. Accuracy, MAE and F1 describe retained recordings with the corresponding reference.

## How to interpret the scores

The study uses the [segment experiment](../study_out_segments/) at source commit 2311e25. Baseline duration is P. Recovery proposes A seconds of additions at cosine ≥0.41. Removal proposes D seconds of deletions at cosine ≤0.21. The risk scores are timeline disagreement, (A + D) / (P + A), A / (P + A), D / P and the mean of the timeline and total edit midrank percentiles. Lower scores are retained first. Ties use the original timeline rank.

The script freezes all rankings before reading the saved baseline evaluation. Duration accuracy and MAE use the comparison sheet’s new labelling totals. F1 uses timing scores from new_label. The exported summary separates unscored flags and records both gains and losses relative to the timeline gate.
