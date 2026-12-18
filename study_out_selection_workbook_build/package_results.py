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
assert ev['repository_summaries_verified']==384 and ev['accuracy_source']=='comparison!without_accuracy'
assert js('without_accuracy_audit.json')['unique_saved_cells']==220
source=D if (D/'selections.csv').exists() else D.parent/'study_out_selection'
assert all(hashlib.sha256((source/p).read_bytes()).hexdigest()==v for p,v in verify['frozen_sha256'].items())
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

def table(headers,body):
    def row(items):return '| '+' | '.join(items)+' |'
    return '\n'.join([row(headers),row(['---' if h in ['Target','Selection'] else '---:' for h in headers]),*map(row,body)])
md=['# Target-speaker selection and screening',
    'The full study covers 221 original recordings across 18 participants. The 51-recording pilot includes PA1, PA3, PA6 and PA9. These participants also appear in the full study. Each selection rule ranks the pilot and full study independently.',
    '[PDF with participant tables](selection_report.pdf) · [Offline HTML](report.html) · [Overall results](overall.csv) · [Participant results](per_participant.csv) · [Speaker changes](speaker_changes.csv) · [Risk thresholds](thresholds.csv)',
    '## Accuracy source',
    'All accuracy figures use the saved **~without_accuracy~** percentage from the **~comparison~** worksheet for each recording. The match uses participant and recording name. One PA3 recording has no matching row and remains unscored in both cohorts. The reporting step reads the saved values directly and leaves spreadsheet formulas untouched.',
    'Each recording has the same workbook value under every selection rule. The ungated means are therefore identical across rules. Differences after gating reflect which recordings each rule keeps. F1 and speaking-time error provide the method-specific comparison of the predictions.',
    '## Findings at 80% retention',
    'In the full study, Current, Weighted and Matched seconds each caught **20 of 77** recordings below 80% and missed 57. Max cosine caught 17. Current retained 118 of 143 recordings at or above 80%. Matched seconds retained 119 and flagged the one unscored recording.',
    'In the pilot, Current, Max cosine and Weighted each caught **3 of 11** and missed 8. Matched seconds caught 2 and missed 9. All four rules kept 32 of the 39 recordings at or above 80%.',
    '## Reading the tables',
    '- **Sheet accuracy** is the mean of the saved percentages among retained recordings with a workbook value (Sheet n). Each recording has equal weight. In the CSVs, ~mean_without_accuracy~ and ~mean_duration_accuracy_pct~ contain the same mean.\n- **F1 and MAE** use retained recordings with timing references (Time n). These metrics are unchanged from the original ~new_label~ evaluation. MAE is the mean absolute speaking-time error in seconds.\n- **Low** counts all workbook values strictly below 80% before gating. Caught counts those flagged. Missed counts those retained. Exactly 80% is in the higher group.\n- **Precision** divides caught by flagged recordings with a workbook value. **Recall** divides caught by all low scores. A dash indicates a zero denominator. Kept and flagged counts include unscored recordings.']
for co,label in cohorts.items():
    pooled=[r for r in overall if r['cohort']==co]
    first=pooled[0]
    policy='Ambiguous timing references were excluded.' if co=='full' else 'The pilot used ~--pilot-prefer-exact~ to prefer exact filenames among duplicate timing exports.'
    md.extend(['## '+label,f"{first['total']} recordings across {len(settings['cohorts'][co])} participants. Before gating, {first['scored_before']} had a workbook score, {first['below_80_before']} were below 80% and {first['timing_labels_scored']} had a timing reference. {policy}"])
    performance=[]
    screening=[]
    for r in pooled:
        keys=[r['retention_target'],methods[r['selection']]]
        performance.append(keys+[r['retained'],r['flagged'],r['scored'],val(r,'mean_without_accuracy',2,'%'),r['timing_labels_scored'],val(r,'mean_f1',3),val(r,'mae_seconds')])
        screening.append(keys+[r['below_80_before'],r['below_80_caught'],r['below_80_missed'],r['at_least_80_flagged'],r['unscored_flagged'],val(r,'precision_pct',1,'%'),val(r,'recall_pct',1,'%')])
    md+=['### Retained recordings',table(['Target','Selection','Kept','Flagged','Sheet n','Sheet accuracy','Time n','F1','MAE (s)'],performance)]
    md+=['### Detecting low accuracy',table(['Target','Selection','Low','Caught','Missed','≥80% flagged','Unscored flags','Precision','Recall'],screening)]
    md.append('### Speaker choices that differ from Current')
    changes=[[methods[r['selection']]]+[r[k] for k in ('changes_vs_current','changed_below_80','changed_at_least_80','changes_unscored','changes_retained_90','changes_retained_80','changes_retained_60')] for r in switch if r['cohort']==co and r['participant']=='All']
    md.append(table(['Selection','Changed','Below 80%','≥80%','Unscored','Kept at 90%','Kept at 80%','Kept at 60%'],changes))
md.extend(['## Protocol',
    '- **Current** selects the cluster with the longest post-opening speech among those within 0.10 of the best enrollment cosine.\n- **Max cosine** selects the cluster with the highest centroid cosine.\n- **Weighted** maximizes cosine plus 0.10 times the cluster’s share of eligible speech.\n- **Matched seconds** sums durations of turns at least 0.5 seconds long with CAM++ cosine at least 0.31. The selected cluster contributes all its turns.',
    'All four rules reuse the same Pyannote diarization. For each cohort and selection rule, the gate ranks recordings across participants by timeline disagreement, excluding the opening. The retention budget rounds up among recordings with a risk score. At gated settings, one full-study recording without a rank is automatically flagged. Participant counts follow the pooled decisions.',
    'All speaker choices and gate decisions were frozen before evaluation. The workbook correction preserves those decisions, the thresholds and the original timing metrics. No labels or workbook percentages were used for selection, ranking or tuning.',
    f"Source commit [720c81f](https://github.com/AnCai-1/Autism_pipeline/commit/{verify['git_commit']}). The original run used an NVIDIA GeForce RTX 2080. The Current rule reproduced the archived speaker choices across all 221 recordings.",
    'Only aggregate study and participant summaries are included here. Source recordings, workbooks, individual matches, annotations and model artifacts remain local.'])
s='\n\n'.join(md).replace('~',chr(96))+'\n'
check_text(s)
(D/'README.md').write_text(s,encoding='utf-8')
(A/'README.md').write_text(s,encoding='utf-8')
expected={'README.md','overall.csv','per_participant.csv','speaker_changes.csv','thresholds.csv','selection_report.pdf','report.html'}
assert {p.name for p in A.iterdir()}==expected
digests={}
for f in sorted(expected):
    b=(A/f).read_bytes()
    digests[f]=dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest())
(D/'publication_manifest.json').write_text(json.dumps(digests,indent=2))
print('Checked summary files',[(k,v['bytes']) for k,v in digests.items()])
