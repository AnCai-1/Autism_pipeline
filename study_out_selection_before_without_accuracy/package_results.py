"""Stage a fixed set of summary files in a separate directory for review."""
from pathlib import Path
import csv,json,re,hashlib,shutil
D=Path(__file__).resolve().parent
A=D/'publication'
A.mkdir(exist_ok=True)
def read(name):
    with (D/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def js(name):return json.loads((D/name).read_text(encoding='utf-8'))
def val(r,k,places=2,suffix=''):
    return '—' if r[k]=='' else f'{float(r[k]):.{places}f}'+suffix
verify=js('freeze_audit.json')
ev=js('evaluation_audit.json')
settings=js('study.json')
assert verify['git_commit']=='720c81fad35bf05e51f3d9b854b4e978b4f3c8a6'
assert ev['repository_summaries_verified']==384
assert all(hashlib.sha256((D/p).read_bytes()).hexdigest()==v for p,v in verify['frozen_sha256'].items())
cohorts={'full':'Full study','pilot':'Pilot'}
methods={'current':'Current','max_cosine':'Max cosine','weighted':'Weighted','matched_seconds':'Matched seconds'}
targets={'Ungated','90%','80%','60%'}
fields={'selection':set(methods),'cohort':set(cohorts),'participant':{'All',*settings['cohorts']['full']},'retention_target':targets|{'90','80','60'}}
assert all(re.fullmatch('PA[0-9]{1,2}',p) for p in settings['cohorts']['full'])
for f,n in [('overall.csv',32),('per_participant.csv',352),('speaker_changes.csv',96),('thresholds.csv',24)]:
    rows=read(f)
    assert len(rows)==n
    for r in rows:
        for k,v in r.items():
            if k in fields: assert v in fields[k]
            else: assert v=='' or re.fullmatch(r'-?\d+(?:\.\d+)?(?:e[+-]?\d+)?',v,re.I), (k,v)
    assert not set(rows[0]).intersection({'recording_id','selected_speaker','primary_ranges','time','path'})
    shutil.copyfile(D/f,A/f)
def check_text(s):
    assert not re.search(r'(?i)(?:(?<![a-z])[a-z]:[\\/]|Users[\\/]|\.wav\b|hf_[a-z0-9]{10,}|\.token\b|[a-z0-9_]+_20\d\d[-_]\d\d[-_]\d\d|SPEAKER_\d+|recording_id|primary_ranges|PRIVATE KEY)',s)
for f in ['report.html','selection_report.pdf']:
    src=D/f
    if f.endswith('html'):check_text(src.read_text(encoding='utf-8'))
    else:
        b=src.read_bytes()
        assert b.startswith(b'%PDF') and b.count(b'/Type /Page ')==26 and b.rstrip().endswith(b'%%EOF') and b'/EmbeddedFile' not in b
        check_text('\n'.join(js('figure_text.json')))
    shutil.copyfile(src,A/f)
overall=read('overall.csv')
switch=read('speaker_changes.csv')
md=['# Target-speaker selection comparison',
    'Performance on 221 original recordings from 18 participants and a separately ranked 51-recording pilot subset. The pilot consists of PA1, PA3, PA6 and PA9. The two cohorts overlap.',
    '[Printable report with per-participant results](selection_report.pdf) · [Offline HTML report](report.html) · [Overall CSV](overall.csv) · [Per-participant CSV](per_participant.csv) · [Speaker changes](speaker_changes.csv) · [Risk cutoffs](thresholds.csv)',
    '## Reading the tables',
    'All four rules reuse the same Pyannote turns, VAD and enrollment sources. Each rule ranks timeline disagreement separately for each cohort. The budget rounds up over rankable recordings. Missing ranks are flagged automatically. No evaluation labels enter speaker selection or risk ranking.',
    'Kept and flagged counts include unscored recordings. Scored counts retained recordings with valid references. F1 is the mean timeline F1. MAE is mean absolute speaking-time error in seconds. Duration accuracy averages the shorter duration divided by the longer, expressed as a percentage.',
    'A failure has duration accuracy strictly below 80%. Low is the pre-gating count for each rule. Missed is the number still retained. Precision is caught failures divided by scored flags. Recall is caught failures divided by all failures under that rule. A dash means the denominator is zero.']
md[3:3]=['## Findings at 80% retention',
    'Across the full study, Current kept 120 scored recordings at or above 80% duration accuracy and left 26 failures in the retained set. Weighted kept 118 reliable recordings and left 27 failures. Weighted had the lowest speaking-time MAE (68.78 s), while Current had the highest mean duration accuracy (87.25%).',
    'In the pilot, Weighted achieved 91.23% mean duration accuracy and 37.64 s MAE. Both of its speaker changes were flagged at this target. Its retained predictions therefore use the same speakers as Current on those recordings. The difference in the averages reflects which recordings were retained.',
    'The set of failures depends on the speaker rule. Max cosine caught 28 failures in the full study, compared with 19 for Current, but it started with 58 failures versus 45 and left 30 versus 26. Compare missed failures and reliable recordings kept alongside precision and recall.']
for co,label in cohorts.items():
    pooled=[r for r in overall if r['cohort']==co]
    first=pooled[0]
    policy='Ambiguous reference matches are excluded.' if co=='full' else f"Exact CSV stems take priority among duplicate exports. This recovers {ev['pilot_extra_references']} scores within these four participants compared with standard matching."
    md.extend(['## '+label,f"{first['total']} recordings across {len(settings['cohorts'][co])} participants. {first['scored_before']} scored and {first['unscored_before']} unscored before gating. {policy}"])
    table=['| Target | Selection | Kept | Flagged | Scored | F1 | MAE (s) | Accuracy | Low | Caught | Missed | ≥80% flagged | Unscored flags | Precision | Recall |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in pooled:
        table.append('| '+' | '.join([r['retention_target'],methods[r['selection']],r['retained'],r['flagged'],r['scored'],val(r,'mean_f1',3),val(r,'mae_seconds'),
            val(r,'mean_duration_accuracy_pct',2,'%'),r['below_80_before'],r['below_80_caught'],r['below_80_missed'],r['at_least_80_flagged'],
            r['unscored_flagged'],val(r,'precision_pct',1,'%'),val(r,'recall_pct',1,'%')])+' |')
    md.append('\n'.join(table))
    md.append('### Speaker changes compared with Current before gating')
    tbl=['| Selection | Changed | Scored changes | Unscored changes | Failures resolved | New failures | Net fewer failures |','|---|---:|---:|---:|---:|---:|---:|']
    for r in switch:
        if r['cohort']==co and r['participant']=='All':
            tbl.append('| '+' | '.join([methods[r['selection']]]+[r[k] for k in ('changes_vs_current','changes_scored','changes_unscored','below_80_to_at_least_80','at_least_80_to_below_80','net_fewer_failures')])+' |')
    md.append('\n'.join(tbl))
md.extend(['## Protocol',
    '- **Current** selects the longest post-opening speaker cluster within 0.10 of the best enrollment cosine.\n- **Max cosine** selects the highest centroid cosine.\n- **Weighted** maximizes cosine plus 0.10 times the cluster’s share of eligible speech.\n- **Matched seconds** sums durations of turns at least 0.5 s long with cosine at least 0.31. The selected cluster contributes all of its turns.',
    'The score excludes the shared opening while evaluation includes it. All eight decisions were frozen before reading the new_label references. The pilot was reranked independently. Each PA’s retention follows its cohort ranking.',
    f"Source commit [720c81f](https://github.com/AnCai-1/Autism_pipeline/commit/{verify['git_commit']}). Executed with Python 3.11, PyTorch 2.8.0+cu126 and an NVIDIA GeForce RTX 2080. Current selected a different speaker from the cached run in {settings['baseline_changed']} of 221 recordings.",
    'Only summary performance metrics are included. The source recordings, recording identifiers, annotations, predictions, model files and intermediate artifacts are excluded.'])
s='\n\n'.join(md)+'\n'
check_text(s)
(A/'README.md').write_text(s,encoding='utf-8')
expected={'README.md','overall.csv','per_participant.csv','speaker_changes.csv','thresholds.csv','selection_report.pdf','report.html'}
assert {p.name for p in A.iterdir()}==expected
digests={}
for f in sorted(expected):
    b=(A/f).read_bytes()
    digests[f]=dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest())
(D/'publication_manifest.json').write_text(json.dumps(digests,indent=2))
print('Checked summary files',[(k,v['bytes']) for k,v in digests.items()])


