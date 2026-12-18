"""Build the pooled and per-participant tables from frozen decisions and repository scores."""
from collections import Counter,defaultdict
from pathlib import Path
from statistics import mean
from datetime import datetime,timezone
import math,hashlib,json,csv
D=Path(__file__).resolve().parent

def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def csvout(name,data):
    with (D/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)
def js(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def key(r):return r['participant'],r['recording_id']
def num(v):return float(v) if v is not None and v!='' else None
def ratio(a,b):return 100*a/b if b else None
def close(a,b):
    if a is None or b is None:return a is b
    return math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-8)
def tag(t):return 'ungated' if not t else f'keep_{t}'
def is_kept(r,t):return not t or r[tag(t)]=='True'
def avg(rr,c):
    vals=[num(r[c]) for r in rr if r[c]!='']
    return mean(vals) if vals else None
def acc(r):return num(r['duration_accuracy_pct'])
def fail(r):return acc(r) is not None and acc(r)<80
def good(r):return acc(r) is not None and acc(r)>=80
def changed(r):return r['selected_speaker']!=r['current_speaker']
C=['full','pilot']
T=[0,90,80,60]
settings=js(D/'study.json')
M=settings['methods']
archive=js(D/'freeze_audit.json')
assert all(sha(D/k)==v for k,v in archive['frozen_sha256'].items())
sel={key(r):r for r in rows(D/'selections.csv')}
scored=rows(D/'evaluated_recordings.csv')
summaries=rows(D/'comparison.csv')
index={(r['cohort'],r['selection'],r['participant'],r['method']):r for r in summaries}
assert len(index)==len(summaries)==384 and len(scored)==1088
data={}
for co in C:
    for m in M:
        rr=[r for r in scored if r['cohort']==co and r['selection']==m]
        g={key(r):r for r in rows(D/co/m/'recordings.csv')}
        assert len(g)==len(rr)==(221 if co=='full' else 51) and set(map(key,rr))==set(g)
        for r in rr:
            k=key(r)
            assert r['labels']==('standard' if co=='full' else 'prefer_exact')
            assert all(r[f'keep_{t}']==g[k][f'keep_{t}'] for t in T[1:])
            r.update(selected_speaker=sel[k][m],current_speaker=sel[k]['current'],archive_speaker=sel[k]['previous_speaker'],
                model_timeline_gap=g[k]['model_timeline_gap'],risk_rank=g[k]['risk_rank'])
            if acc(r) is not None:
                pred,ref=num(r['target_seconds']),num(r['ref_main_sec'])
                assert close(acc(r),100*min(pred,ref)/max(pred,ref)) and close(abs(pred-ref),num(r['abs_speaking_time_error_sec']))
                assert 0<=num(r['f1'])<=1+1e-9
            else: assert r['unscored_reason']
        data[co,m]={key(r):r for r in rr}
        cur=data[co,'current']
        for k,r in data[co,m].items():
            assert all(r[c]==cur[k][c] for c in ('ref_main_sec','unscored_reason'))
            if not changed(r):
                assert all(r[c]==cur[k][c] for c in ('target_seconds','f1','abs_speaking_time_error_sec','duration_accuracy_pct'))
            if co=='pilot':
                f=data['full',m][k]
                assert f['selected_speaker']==r['selected_speaker'] and f['model_timeline_gap']==r['model_timeline_gap']
                if acc(f) is not None:
                    assert all(r[c]==f[c] for c in ('ref_main_sec','f1','abs_speaking_time_error_sec','duration_accuracy_pct'))
                elif acc(r) is not None:assert f['unscored_reason']=='Ambiguous new_label'
def calc(co,m,pa,t):
    pool=[r for r in data[co,m].values() if pa=='All' or r['participant']==pa]
    kept=[r for r in pool if is_kept(r,t)]
    flagged=[r for r in pool if not is_kept(r,t)]
    retained_scores=[r for r in kept if acc(r) is not None]
    scored_n=sum(acc(r) is not None for r in pool)
    low=sum(map(fail,pool))
    caught=sum(map(fail,flagged))
    fp=sum(map(good,flagged))
    un=len(flagged)-caught-fp
    q=dict(cohort=co,participant=pa,selection=m,retention_target=f'{t}%' if t else 'Ungated',total=len(pool),
           retained=len(kept),flagged=len(flagged),scored=len(retained_scores),unscored_retained=len(kept)-len(retained_scores),
           mean_f1=avg(retained_scores,'f1'),mae_seconds=avg(retained_scores,'abs_speaking_time_error_sec'),
           mean_duration_accuracy_pct=avg(retained_scores,'duration_accuracy_pct'),below_80_before=low,below_80_caught=caught,
           below_80_missed=low-caught,at_least_80_flagged=fp,unscored_flagged=un,
           precision_pct=ratio(caught,caught+fp),recall_pct=ratio(caught,low),
           changed_vs_current_total=sum(map(changed,pool)),changed_vs_current_retained=sum(map(changed,kept)),
           changed_vs_archive_total=sum(r['selected_speaker']!=r['archive_speaker'] for r in pool),
           scored_before=scored_n,unscored_before=len(pool)-scored_n,at_least_80_retained=sum(map(good,kept)),
           reliable_retention_pct=ratio(sum(map(good,kept)),scored_n-low),filtered_pct=ratio(len(flagged),len(pool)))
    assert q['below_80_missed']==sum(map(fail,kept)) and q['at_least_80_retained']+q['below_80_missed']==q['scored']
    raw=index[co,m,pa,tag(t)]
    assert float(raw['accuracy_floor'])==80 and raw['gate_ranking']=='timeline-disagreement'
    for a,b in dict(total='total',retained='retained',flagged='flagged',scored='timing_labels_scored',scored_before='accuracy_scored',
                   mean_f1='mean_f1',mae_seconds='mean_abs_speaking_time_error_sec',mean_duration_accuracy_pct='mean_duration_accuracy_pct',
                   below_80_before='below_floor_total',below_80_caught='below_floor_caught',below_80_missed='below_floor_missed',
                   at_least_80_flagged='at_or_above_floor_flagged',unscored_flagged='unscored_flagged').items():
        assert close(q[a],num(raw[b])),(co,m,pa,t,a,q[a],raw[b])
    return q

allrows=[]
switches=[]
for co in C:
    names=sorted(settings['cohorts'][co],key=lambda s:int(s[2:]))
    for pa in ['All',*names]:
        for t in T:
            for m in M:allrows.append(calc(co,m,pa,t))
        cur=data[co,'current']
        for m in M:
            pool=[r for r in data[co,m].values() if pa=='All' or r['participant']==pa]
            diff=[r for r in pool if changed(r)]
            seen=[r for r in diff if acc(r) is not None]
            fixed=sum(fail(cur[key(r)]) and good(r) for r in seen)
            introduced=sum(good(cur[key(r)]) and fail(r) for r in seen)
            assert sum(map(fail,pool))==sum(fail(cur[key(r)]) for r in pool)-fixed+introduced
            switches.append(dict(cohort=co,participant=pa,selection=m,total=len(pool),changes_vs_current=len(diff),
               changes_vs_archive=sum(r['selected_speaker']!=r['archive_speaker'] for r in pool),
               changes_scored=len(seen),changes_unscored=len(diff)-len(seen),below_80_to_at_least_80=fixed,
               at_least_80_to_below_80=introduced,net_fewer_failures=fixed-introduced,
               improved=sum(acc(r)>acc(cur[key(r)]) for r in seen),worsened=sum(acc(r)<acc(cur[key(r)]) for r in seen)))
pool=[r for r in allrows if r['participant']=='All']
parts=[r for r in allrows if r['participant']!='All']
csvout('overall.csv',pool)
csvout('per_participant.csv',parts)
csvout('speaker_changes.csv',switches)
csvout('matched_recordings.csv',scored)
csvout('unscored_recordings.csv',[r for r in scored if r['selection']=='current' and acc(r) is None])
if any(changed(r) for r in scored):
    csvout('changed_recordings.csv',[dict(**r,current_duration_accuracy_pct=acc(data[r['cohort'],'current'][key(r)])) for r in scored if changed(r)])
for co in C:
    csvout(co+'/overall.csv',[r for r in pool if r['cohort']==co])
    csvout(co+'/per_participant.csv',[r for r in parts if r['cohort']==co])
    print(co,Counter(r['unscored_reason'] for r in data[co,'current'].values() if acc(r) is None))
    print('Selection | target | kept | scored | F1 | MAE | accuracy | below 80 | caught | missed | reliable flags | unscored flags | precision | recall | retained changes')
    for r in pool:
        if r['cohort']==co:
            print(' | '.join('—' if r[k] is None else f'{r[k]:.3f}' if isinstance(r[k],float) else str(r[k]) for k in ('selection','retention_target','retained','scored','mean_f1','mae_seconds','mean_duration_accuracy_pct','below_80_before','below_80_caught','below_80_missed','at_least_80_flagged','unscored_flagged','precision_pct','recall_pct','changed_vs_current_retained')))
previous={key(r):r for r in rows(D.parent/archive['baseline']/'evaluated_recordings.csv')}
prevmetrics=['target_seconds','f1','abs_speaking_time_error_sec','duration_accuracy_pct','unscored_reason']
result=dict(checked_utc=datetime.now(timezone.utc).isoformat(),repository_summaries_verified=len(allrows),
            primary_scores_or_exclusions_verified=len(scored),unchanged_pre_evaluation_hashes=len(archive['frozen_sha256']),
            current_full_recordings_with_scores_different_from_archive=sum(any(previous[k][c]!=r[c] for c in prevmetrics) for k,r in data['full','current'].items()),
            current_full_recordings_with_any_gate_change_vs_archive=sum(any(previous[k][f'keep_{t}']!=r[f'keep_{t}'] for t in T[1:]) for k,r in data['full','current'].items()),
            pilot_extra_references=sum(acc(r) is not None and acc(data['full','current'][k]) is None for k,r in data['pilot','current'].items()))
(D/'evaluation_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(result)
