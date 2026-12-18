"""Read the two reference types only after the frozen experiment has been evaluated."""
from pathlib import Path
import csv,json,math,re,statistics,collections,hashlib
from datetime import datetime,timezone
from openpyxl import load_workbook
from ams.benchmark.timeline import parse_main_timeline_csv
from verify_freeze import D,B,sha,load,index,key,sec,close
data=D.parent/'data'
methods=['baseline','recovery','removal','combined']
gates=['ungated','keep_90','keep_80','keep_60']
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as fp:return list(csv.DictReader(fp))
def number(x):return float(x) if x not in (None,'') else None
def same(a,b):
    if b is None:return a in (None,'')
    return a not in (None,'') and math.isclose(float(a),b,abs_tol=1e-8,rel_tol=1e-10)
def norm(s):return re.sub('[^a-z0-9]','',str(s).strip().lower().removesuffix('.wav'))
def tname(s):return re.sub('^(timeline_|vad_)','',s.lower()).removesuffix('.wav').replace('-','_')
def overlap(pred,ref):
    j=0
    accum=0
    for a,b in pred:
        while j<len(ref) and ref[j][1]<=a:j+=1
        i=j
        while i<len(ref) and ref[i][0]<b:
            left,right=ref[i]
            accum+=max(0,min(b,right)-max(a,left))
            i+=1
    return accum
def average(x):
    vals=[v for v in x if v is not None]
    return statistics.fmean(vals) if vals else None
def check():
    freeze=load(D/'freeze_audit.json')
    assert freeze['decisions_sha256']==sha(D/'segment_decisions.json')
    assert freeze['baseline_sha256']==sha(B/'decisions.json')
    assert (D/'segment_decisions.json').stat().st_mtime_ns<=(D/'evaluated_recordings.csv').stat().st_mtime_ns
    rec=index(load(D/'segment_decisions.json')['recordings'])
    orig=index(load(B/'decisions.json')['recordings'])
    assert set(rec)==set(orig)
    participants=sorted({x['participant'] for x in rec.values()},key=lambda s:int(s[2:]))
    assert len(participants)==18
    durations={}
    labels=collections.defaultdict(list)
    booksha={}
    for pa in participants:
        book=data/pa/(pa+('_comparison_2.xlsx' if pa=='PA7' else '_comparison.xlsx'))
        booksha[book.name]=sha(book)
        wb=load_workbook(book,read_only=True,data_only=True)
        sheet=next(x for x in wb if x.title.strip().lower()=='comparison')
        sheetrows=sheet.iter_rows(values_only=True)
        hdr=[str(x).lower().strip() for x in next(sheetrows)]
        assert hdr.count('new labelling')==1
        col=hdr.index('new labelling')
        for i,r in enumerate(sheetrows,2):
            if len(r)<=1 or r[1] is None:continue
            if not str(r[1]).strip():
                assert col>=len(r) or r[col] is None
                continue
            identifier=pa,norm(r[1])
            assert identifier not in durations
            durations[identifier]=(r[col],book.name,i)
        wb.close()
        for p in (data/pa/'new_label').glob('*.csv'):
            labels[pa,tname(p.stem)].append(p)
    evaluated=rows(D/'evaluated_recordings.csv')
    table={(key(r),r['variant']):r for r in evaluated}
    assert len(evaluated)==len(table)==884
    no_duration=[]
    reasons=collections.Counter()
    timing_count=0
    issues=[]
    values={}
    for k,r in rec.items():
        pa,rid=r['participant'],r['recording_id']
        ref,bookname,num=durations.get((pa,norm(rid)),(None,'',''))
        if ref is None:no_duration.append(k)
        else:assert math.isfinite(ref) and ref>=0
        matches=labels[pa,tname(rid)]
        timeissue=''
        spans=None
        if len(matches)==0:timeissue='No matching new_label'
        elif len(matches)>1:timeissue='Ambiguous new_label'
        else:
            try:
                end=r['duration_sec']
                spans=[(max(0,a),min(end,b)) for a,b in parse_main_timeline_csv(matches[0]).ranges if b>0 and a<end and b>a]
            except (ValueError,TypeError,OSError,KeyError) as err:
                timeissue=str(err)
        if spans is not None:timing_count+=1
        else:reasons[timeissue]+=1
        if ref is None or timeissue:
            issues.append(dict(participant=pa,recording_id=rid,missing_duration=ref is None,timing_issue=timeissue))
        for m in methods:
            row=table[k,m]
            assert row['workbook']==bookname and row['workbook_row']==str(num) and same(row['reference_seconds'],ref)
            assert row['baseline_rank']==('' if orig[k]['risk_rank'] is None else str(orig[k]['risk_rank']))
            assert all(row[col]==str(orig[k][col]) for col in gates[1:])
            assert row['timing_issue']==timeissue
            pred=r['ranges'][m]
            duration=sec(pred)
            f1=None
            if spans is not None:
                length=sec(spans)
                f1=2*overlap(pred,spans)/(duration+length) if duration+length>0 else None
                assert same(row['timing_reference_sec'],length)
            else:assert not row['timing_reference_sec']
            assert same(row['f1'],f1) and same(row['target_seconds'],duration)
            mae=abs(ref-duration) if ref is not None else None
            acc=100*min(duration,ref)/max(duration,ref) if ref is not None and max(duration,ref)>0 else None
            assert same(row['duration_accuracy_pct'],acc) and same(row['abs_error_sec'],mae)
            if m=='baseline':base=acc
            assert same(row['baseline_accuracy_pct'],base)
            fixed=(acc is not None and base is not None and base<80<=acc)
            newfail=(acc is not None and base is not None and acc<80<=base)
            assert row['fixed']==str(fixed) and row['new_failure']==str(newfail)
            values[k,m]=dict(acc=acc,error=mae,f1=f1,fixed=fixed,new=newfail)
    assert len(no_duration)==1 and timing_count==179,(len(no_duration),timing_count)
    summary=rows(D/'comparison.csv')
    by={(r['participant'],r['variant'],r['setting']):r for r in summary}
    assert len(by)==len(summary)==304
    for pa in ['All',*participants]:
        pop={k for k,r in rec.items() if pa=='All' or r['participant']==pa}
        for g in gates:
            kept={k for k in pop if g=='ungated' or orig[k][g]}
            flags=pop-kept
            for m in methods:
                row=by[pa,m,g]
                assert row['baseline_sha256']==freeze['baseline_sha256']
                assert row['gate_ranking']=='timeline-disagreement' and float(row['remove_at'])==.21 and float(row['recover_at'])==.41
                v={k:values[k,m] for k in pop}
                known={k for k in pop if v[k]['acc'] is not None}
                timing={k for k in pop if v[k]['f1'] is not None}
                low={k for k in known if v[k]['acc']<80}
                checkfields=dict(total=len(pop),retained=len(kept),flagged=len(flags),duration_scored=len(known&kept),
                    timing_scored=len(timing&kept),mean_duration_accuracy_pct=average(v[k]['acc'] for k in kept),
                    mae_seconds=average(v[k]['error'] for k in kept),mean_f1=average(v[k]['f1'] for k in kept),
                    below_80_total=len(low),below_80_caught=len(low&flags),below_80_retained=len(low&kept),
                    above_or_at_80_flagged=len((known-low)&flags),unscored_flagged=len(flags-known),
                    fixed_retained=sum(v[k]['fixed'] for k in kept),new_failures_retained=sum(v[k]['new'] for k in kept))
                for name,expected in checkfields.items():
                    assert same(row[name],expected),(pa,m,g,name,row[name],expected)
                assert len(low&kept)==int(by[pa,'baseline',g]['below_80_retained'])-int(row['fixed_retained'])+int(row['new_failures_retained'])
    baseline=by['All','baseline','ungated']
    assert all(by['All',m,'ungated']['duration_scored']=='220' and by['All',m,'ungated']['timing_scored']=='179' for m in methods)
    accuracy=float(baseline['mean_duration_accuracy_pct'])
    mae=float(baseline['mae_seconds'])
    failures=int(baseline['below_80_retained'])
    baseline_ok=abs(accuracy-82.12)<.01 and abs(mae-100)<.1 and failures==65
    with (D/'reference_gaps.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(issues[0]))
        w.writeheader()
        w.writerows(issues)
    result=dict(verified_utc=datetime.now(timezone.utc).isoformat(),recordings=len(rec),participants=len(participants),decisions_sha256=freeze['decisions_sha256'],
       duration_source='comparison / new labelling (seconds)',duration_scored=len(rec)-len(no_duration),no_duration=no_duration,
       timing_source='new_label with single matches',timing_scored=timing_count,timing_exclusions=reasons,
       individual_results_verified=len(evaluated),summaries_verified=len(summary),gates_checked=len(evaluated)*3,
       baseline_accuracy=accuracy,baseline_mae=mae,baseline_failures=failures,expected_baseline_reproduced=baseline_ok,
       comparison_sha256=sha(D/'comparison.csv'),evaluated_sha256=sha(D/'evaluated_recordings.csv'))
    print(json.dumps(result,indent=2))
    result['workbook_sha256']=booksha
    (D/'evaluation_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
if __name__=='__main__':check()
