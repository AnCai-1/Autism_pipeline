"""Report the existing, frozen study against saved comparison!without_accuracy values.
Run with no arguments in the results directory or pass --source and --data-root.
This program never runs Excel, executes a formula, reads labels, or changes a decision.
"""
from pathlib import Path
from decimal import Decimal
from statistics import mean
from datetime import datetime, timezone
from collections import defaultdict, Counter
import re, csv, os, posixpath, json, zipfile, hashlib, argparse
import xml.etree.ElementTree as ET

D = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source',type=Path,default=D)
parser.add_argument('--data-root',type=Path,default=D.parent/'data')
args=parser.parse_args()
S=args.source.resolve()
data=args.data_root.resolve()
def rows(p):
    with p.open('r', encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(name,records):
    p=D/name
    p.parent.mkdir(exist_ok=True,parents=True)
    temp=p.with_suffix('.csv.tmp')
    with temp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)
    os.replace(temp,p)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def js(p):return json.loads(p.read_text(encoding='utf-8'))
def norm(stem):return str(stem).strip().casefold().removesuffix('.wav')
def key(r):return r['participant'],norm(r['recording_id'])
def pct(a,b):return a*100/b if b else None
def val(r,c):return r.get(c,'') or ''
def worksheets(p):
    """Read the saved numeric cell payload. Ignore formula text and other sheets."""
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    rid='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
    with zipfile.ZipFile(p) as f:
        rels={r.get('Id'):r.get('Target') for r in ET.fromstring(f.read('xl/_rels/workbook.xml.rels'))}
        strings=[]
        if 'xl/sharedStrings.xml' in f.namelist():
            strings=[''.join(t.text or '' for t in node.iter(ns+'t')) for node in ET.fromstring(f.read('xl/sharedStrings.xml'))]
        for sheet in ET.fromstring(f.read('xl/workbook.xml')).iter(ns+'sheet'):
            if sheet.get('name').strip().casefold()!='comparison':continue
            path=posixpath.normpath(posixpath.join('xl',rels[sheet.get(rid)])).lstrip('/')
            for row in ET.fromstring(f.read(path)).iter(ns+'row'):
                cells={}
                for cell in row.findall(ns+'c'):
                    kind=cell.get('t','n')
                    raw=cell.findtext(ns+'v')
                    if kind=='s':raw=strings[int(raw)]
                    if kind=='inlineStr':raw=''.join(t.text or '' for t in cell.iter(ns+'t'))
                    cells[re.sub(r'[0-9]','',cell.get('r'))]=(raw,kind)
                yield int(row.get('r')),cells

def workbook_map(pa,expected):
    found={}
    for path in sorted((data/pa).glob('*.xlsx')):
        if path.name.startswith('~$') or 'compar' not in path.name.casefold():continue
        col=None
        for number,cells in worksheets(path):
            headers=[k for k,(v,_) in cells.items() if str(v).strip().casefold()=='without_accuracy']
            if headers:
                if len(headers)!=1 or col is not None:raise ValueError(f'Ambiguous header in {path.name}')
                col=headers[0]
                continue
            if col is None:continue
            # Each PA workbook has its original WAV stem in B. Never match by row order.
            stem=norm(cells.get('B',('',))[0] or '')
            if not stem: continue
            k=pa,stem
            raw,kind=cells.get(col,(None,'n'))
            if k not in expected:
                if raw not in (None,''):raise ValueError(f'Unexpected recording at {path.name}!B{number}')
                continue
            if k in found:raise ValueError(f'Duplicate recording match in {pa}, row {number}')
            reason=''
            if kind=='e' or raw in ('',None):reason='Missing saved numeric value'
            elif kind!='n' or not Decimal(raw).is_finite() or not 0<=Decimal(raw)<=100:
                raise ValueError(f'Expected a saved percentage on the 0-100 scale in {path.name}!{col}{number}')
            found[k]=dict(workbook=path.name,sheet='comparison',cell=col+str(number),without_accuracy=raw if not reason else '',unscored_reason=reason)
        if col: files[str(path.relative_to(data))]=digest(path)
    return found

study=js(S/'study.json')
freeze=js(S/'freeze_audit.json')
assert all(digest(S/p)==h for p,h in freeze['frozen_sha256'].items())
methods=study['methods']
cohorts=['full','pilot']
targets=[0,90,80,60]
def method(t):return f'keep_{t}' if t else 'ungated'
def keep(r,t):return not t or r[method(t)]=='True'
def accuracy(r):return Decimal(r['without_accuracy']) if r['without_accuracy']!='' else None
def low(r):return accuracy(r) is not None and accuracy(r)<80
def high(r):return accuracy(r) is not None and accuracy(r)>=80
def change(r):return r['selected_speaker']!=r['current_speaker']
sel={key(r):r for r in rows(S/'selections.csv')}
assert len(sel)==221
files={}
values={}
sources=[]
for pa in sorted(study['cohorts']['full'],key=lambda s:int(s[2:])):
    values.update(workbook_map(pa,sel))
    for k in sorted(k for k in sel if k[0]==pa):
        value=values.setdefault(k,dict(workbook='',sheet='comparison',cell='',without_accuracy='',unscored_reason='No matching recording in comparison sheet'))
        sources.append(dict(participant=pa,recording_id=sel[k]['recording_id'],**value))
assert len(sources)==len(sel) and len(files)==18
assert {k for k in sel if not values[k]['without_accuracy']}=={('PA3','pa3_2024-04-01_11_44')}
original={(r['cohort'],r['selection'],r['participant'],r['method']):r for r in rows(S/'comparison.csv')}
assert len(original)==384
evaluated=[]
summaries=[]
screening=[]
results=[]
switches=[]
matched=[]
def group_stats(co,m,pa,t,group):
    kept=[r for r in group if keep(r,t)]
    flags=[r for r in group if not keep(r,t)]
    scored=[accuracy(r) for r in kept if accuracy(r) is not None]
    timings=[r for r in kept if r['f1']!='']
    b=original[co,m,pa,method(t)]
    assert b['gate_ranking']=='timeline-disagreement' and float(b['accuracy_floor'])==80
    assert int(b['retained'])==len(kept) and int(b['timing_labels_scored'])==len(timings)
    for col,record_key in [('mean_f1','f1'),('mean_abs_speaking_time_error_sec','abs_speaking_time_error_sec')]:
        if timings:assert abs(float(b[col])-mean(float(r[record_key]) for r in timings))<1e-8
        else:assert not b[col]
    baseline=sum(accuracy(r) is not None for r in group)
    total_low=sum(map(low,group))
    caught=sum(map(low,flags))
    fp=sum(map(high,flags))
    un=len(flags)-caught-fp
    good=sum(map(high,kept))
    missed=sum(map(low,kept))
    assert missed==total_low-caught and good+missed==len(scored)
    assert len(scored)+caught+fp==baseline and good+fp==baseline-total_low
    # Only the aggregation of the original percentage cells is performed.
    average=mean(scored) if scored else None
    record=dict(cohort=co,participant=pa,selection=m,retention_target=f'{t}%' if t else 'Ungated',
        total=len(group),retained=len(kept),flagged=len(flags),scored=len(scored),unscored_retained=len(kept)-len(scored),
        timing_labels_scored=len(timings),mean_f1=b['mean_f1'],mae_seconds=b['mean_abs_speaking_time_error_sec'],
        mean_without_accuracy=average,mean_duration_accuracy_pct=average,
        below_80_before=total_low,below_80_caught=caught,below_80_missed=missed,at_least_80_flagged=fp,
        unscored_flagged=un,precision_pct=pct(caught,caught+fp),recall_pct=pct(caught,total_low),
        changed_vs_current_total=sum(map(change,group)),changed_vs_current_retained=sum(map(change,kept)),
        changed_vs_archive_total=sum(r['selected_speaker']!=r['archive_speaker'] for r in group),
        scored_before=baseline,unscored_before=len(group)-baseline,
        at_least_80_retained=good,reliable_retention_pct=pct(good,baseline-total_low),filtered_pct=pct(len(flags),len(group)))
    results.append(record)
    s=dict(participant=pa,gate_ranking=b['gate_ranking'],method=method(t),accuracy_floor=80,total=len(group),accuracy_scored=baseline,
        flagged=len(flags),below_floor_total=total_low,below_floor_caught=caught,below_floor_missed=missed,
        at_or_above_floor_flagged=fp,unscored_flagged=un,precision_pct=record['precision_pct'],recall_pct=record['recall_pct'],
        accuracy_source='comparison!without_accuracy')
    c=dict(participant=pa,method=method(t),total=len(group),retained=len(kept),timing_labels_scored=len(timings),
        mean_f1=b['mean_f1'],mean_abs_speaking_time_error_sec=b['mean_abs_speaking_time_error_sec'],accuracy_scored_retained=len(scored),
        mean_without_accuracy=average,mean_duration_accuracy_pct=average,accuracy_source='comparison!without_accuracy')
    meta=dict(cohort=co,selection=m,labels=b['labels'])
    summaries.append({**meta,**c,**s})
    screening.append({**meta,**s})
    return c,s

for co in cohorts:
    pas=sorted(study['cohorts'][co],key=lambda s:int(s[2:]))
    for m in methods:
        folder=S/co/m
        frozen={key(r):r for r in rows(folder/'recordings.csv')}
        timing=rows(folder/'evaluated_recordings.csv')
        assert len(timing)==len(frozen)==(221 if co=='full' else 51)
        assert set(frozen)==set(map(key,timing))=={k for k in sel if k[0] in pas}
        prefix=Path(co)/m
        records=[]
        for r in timing:
            k=key(r)
            g=frozen[k]
            assert r['target_seconds']==g['target_seconds'] and all(r[method(t)]==g[method(t)] for t in targets[1:])
            v=values[k]
            # Drop the former label-derived percentage. Only saved F1 and MAE are retained.
            item={col:r[col] for col in ('participant','recording_id','status','target_seconds','keep_90','keep_80','keep_60','ref_main_sec','f1','abs_speaking_time_error_sec')}
            item.update(timing_unscored_reason=r.get('timing_unscored_reason',r['unscored_reason']),**v,
                duration_accuracy_pct=v['without_accuracy'],accuracy_source='comparison!without_accuracy')
            records.append(item)
            e=dict(cohort=co,selection=m,labels=original[co,m,'All','ungated']['labels'],**item)
            evaluated.append(e)
            matched.append(dict(**e,selected_speaker=g['selected_speaker'],current_speaker=sel[k]['current'],
                    archive_speaker=sel[k]['previous_speaker'],model_timeline_gap=g['model_timeline_gap'],risk_rank=g['risk_rank']))
        local=[r for r in matched if r['cohort']==co and r['selection']==m]
        cc,ss=[],[]
        for pa in ['All',*pas]:
            group=[r for r in local if pa=='All' or r['participant']==pa]
            diff=[r for r in group if change(r)]
            switches.append(dict(cohort=co,participant=pa,selection=m,total=len(group),changes_vs_current=len(diff),
                changes_vs_archive=sum(r['selected_speaker']!=r['archive_speaker'] for r in group),
                changes_scored=sum(accuracy(r) is not None for r in diff),changes_unscored=sum(accuracy(r) is None for r in diff),
                changed_below_80=sum(map(low,diff)),changed_at_least_80=sum(map(high,diff)),
                **{f'changes_retained_{t}':sum(keep(r,t) for r in diff) for t in targets[1:]}))
            for t in targets:
                c,s=group_stats(co,m,pa,t,group)
                cc.append(c)
                ss.append(s)
        write(prefix/'evaluated_recordings.csv',records)
        write(prefix/'comparison.csv',cc)
        write(prefix/'accuracy_screening.csv',ss)
assert len(results)==384 and len(evaluated)==1088
for r in evaluated:
    assert r['duration_accuracy_pct']==r['without_accuracy']==values[key(r)]['without_accuracy']
assert all(digest(data/k)==v for k,v in files.items())
assert all(digest(S/p)==h for p,h in freeze['frozen_sha256'].items())
results.sort(key=lambda r:(cohorts.index(r['cohort']),-1 if r['participant']=='All' else int(r['participant'][2:]),
    ['Ungated','90%','80%','60%'].index(r['retention_target']),methods.index(r['selection'])))
pool=[r for r in results if r['participant']=='All']
parts=[r for r in results if r['participant']!='All']
write('without_accuracy.csv',sources)
write('comparison.csv',summaries)
write('accuracy_screening.csv',screening)
write('evaluated_recordings.csv',evaluated)
write('matched_recordings.csv',matched)
write('changed_recordings.csv',[r for r in matched if change(r)])
write('unscored_recordings.csv',[r for r in sources if not r['without_accuracy']])
write('overall.csv',pool)
write('per_participant.csv',parts)
write('speaker_changes.csv',switches)
for co in cohorts:
    write(co+'/overall.csv',[r for r in pool if r['cohort']==co])
    write(co+'/per_participant.csv',[r for r in parts if r['cohort']==co])
    for r in pool:
        if r['cohort']==co:print(co,r['selection'],r['retention_target'],r['scored'],round(r['mean_without_accuracy'],2),r['below_80_caught'],r['below_80_missed'])
audit=dict(checked_utc=datetime.now(timezone.utc).isoformat(),accuracy_source='comparison!without_accuracy',
           workbook_sha256=files,matched_originals=sum(bool(r['without_accuracy']) for r in sources),
           workbook_gaps=sum(not r['without_accuracy'] for r in sources),unchanged_pre_evaluation_hashes=len(freeze['frozen_sha256']),
           repository_summaries_verified=len(results),primary_scores_or_exclusions_verified=len(evaluated),
           F1_MAE_source='Previously frozen selections scored against new_label, with pilot exact-stem preference',
           speaker_selection_changes=sum(int(r['changed_vs_current_total']) for r in pool if r['cohort']=='full' and r['retention_target']=='Ungated'))
(D/'evaluation_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
