from pathlib import Path
import csv,json,hashlib
O=Path('study_out_gate_trial')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(f):return list(csv.DictReader(f.open(encoding='utf-8-sig')))
s=read(O/'gate_summary.csv')
assert len(s)==380 and digest(Path('segment_gate_trial.py'))=='dffb60f928e134aba6659ca042be77667d280a97da2a8d55fba6fdfc908b1ecd'
assert len(read(O/'private_ranks.csv'))==221
allrows=[r for r in s if r['participant']=='All']
assert len(allrows)==20
methods={'timeline':'Timeline','timeline_plus_edits':'Timeline + edits','edits':'Edits','recovery':'Recovery','removal':'Removal'}
def pct(a,b):return f"{100*a/b:.1f}%" if b else '—'
table=['| Target | Gate | Kept | Caught | Missed | Severe caught | Reliable kept | Precision | Recall | Accuracy | MAE (s) | F1 |','|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
for r in allrows:
    k=int(r['failures_caught'])
    table.append('| '+' | '.join([r['retention_pct']+'%',methods[r['method']],r['kept'],str(k),r['failures_left'],r['severe_caught'],r['reliable_kept'],pct(k,k+int(r['reliable_lost'])),pct(k,int(r['failures_total'])),f"{float(r['mean_accuracy_pct']):.2f}%",f"{float(r['mae_sec']):.2f}",f"{float(r['mean_f1']):.4f}"])+' |')
md=['# Can CAM++ edit scores identify inaccurate recordings?',
'This trial uses proposed CAM++ edits to rank risk while keeping every original target-speaker prediction unchanged. The [full results](gate_summary.csv) include 20 study-wide rows and 360 participant rows. The [trial script](../segment_gate_trial.py) uses Python 3.10 or later and the standard library.',
'## Main findings',
'At the 90% target, adding edit information to timeline disagreement caught **14 of 65 failures** and **11 of 17 severe failures**. Timeline disagreement alone caught 12 and 5 respectively. Both kept 198 recordings. The combined gate gained seven failures and lost five that timeline had previously caught.',
'At 80%, both gates caught 27 failures. They differed on nine failures in each direction. The combined gate kept one more reliable recording, flagged the unscored recording and reduced retained speaking-time MAE from 84.12 s to 74.07 s. Timeline alone caught one more severe failure.',
'At 75% both gates caught 35 failures. At 60%, timeline alone caught 47 compared with 46 for the combined gate. These comparisons are descriptive. The same participants contribute to multiple settings.',
'## Pooled results',
'The ungated baseline contains 221 recordings from 18 participants. Duration accuracy is 82.12% and speaking-time MAE is 100.00 s across 220 scored recordings. Mean F1 is 0.7478 across 179 timing references. The single recording without a risk rank is flagged at every target. The retention budget is the target fraction of 220 rankable recordings rounded up.',
'\\n'.join(table),
'Failures have duration accuracy below 80%. Severe failures have accuracy below 50% and are a subset of failures. Reliable recordings score at least 80%. Precision divides caught failures by flags with a duration score. Recall divides caught failures by all 65 failures. Accuracy, MAE and F1 describe retained recordings with the corresponding reference.',
'## How to interpret the scores',
'The study uses the [segment experiment](../study_out_segments/) at source commit 2311e25. Baseline duration is P. Recovery proposes A seconds of additions at cosine ≥0.41. Removal proposes D seconds of deletions at cosine ≤0.21. The risk scores are timeline disagreement, (A + D) / (P + A), A / (P + A), D / P and the mean of the timeline and total edit midrank percentiles. Lower scores are retained first. Ties use the original timeline rank.',
'The script freezes all rankings before reading the saved baseline evaluation. Duration accuracy and MAE use the comparison sheet’s new labelling totals. F1 uses timing scores from new_label. The exported summary separates unscored flags and records both gains and losses relative to the timeline gate.']
(O/'README.md').write_text(('\n\n'.join(md)+'\n').replace('\\n','\n'),encoding='utf-8',newline='\n')
assert len((O/'README.md').read_text(encoding='utf-8').splitlines())>=40
print('Trial report rows',len(allrows),'published script hash',digest(Path('segment_gate_trial.py')))
