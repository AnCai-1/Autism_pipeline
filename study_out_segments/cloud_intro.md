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
