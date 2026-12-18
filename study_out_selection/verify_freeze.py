"""Check the saved model inputs and every audio-only selection and rank before evaluation."""
import csv,hashlib,json,subprocess,sys,math
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
D=Path(__file__).resolve().parent
ROOT=D.parent
B=ROOT/'study_out_timeline_934da8a'
sys.path.insert(0,str(ROOT))
from ams.benchmark.selection_study import METHODS,selections
from ams.benchmark.study_gating import RETENTION_TARGETS,target_ranges
from ams.benchmark.timeline import total_duration

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def key(r):return r['participant'],r['recording_id']
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def verify():
    study=read(D/'study.json')
    src=read(D/'original_files.json')
    pas=study['cohorts']
    assert (study['cosine_band'],study['match_threshold'],study['min_turn_sec'])==(.1,.31,.5)
    assert tuple(study['methods'])==METHODS
    assert pas['pilot']==['PA1','PA3','PA6','PA9'] and len(pas['full'])==18
    assert digest(Path(study['model'])/'campplus_cn_common.bin')==src['weights_sha256']
    assert all(digest(ROOT/p)==sha for p,sha in src['cache'].items())
    changes={}
    for section in ['previous','wavs']:
        changes[section]=[p for p,stats in src[section].items() if not (ROOT/p).is_file() or
            [(ROOT/p).stat().st_size,(ROOT/p).stat().st_mtime_ns]!=stats]
    assert not changes['wavs'],changes['wavs']
    before={key(r):r for r in read(B/'decisions.json')['recordings']}
    all_ids=set(before)
    pilot={k for k in all_ids if k[0] in pas['pilot']}
    assert len(all_ids)==221 and len(pilot)==51
    candidates=csvrows(D/'candidates.csv')
    aud=csvrows(D/'selections.csv')
    assert len(aud)==221 and set(map(key,aud))==all_ids
    assert len(list((D/'selection-cache').glob('*/*.json')))==221
    current={key(r):r for r in aud}
    recompute={}
    counts=Counter()
    for k in sorted(all_ids):
        pa,rid=k
        cache=read(D/'selection-cache'/pa/(rid+'.json'))
        assert selections(cache['candidates'])==cache['chosen']
        assert cache['previous_speaker']==before[k]['selected_speaker']
        assert all((cache['chosen'][m] or '')==current[k][m] for m in METHODS)
        b=B/'cache-v1'/pa
        for name in ['turns','prediction']:
            f=b/f'{rid}.{name}.json'
            assert src['cache'][str(f.relative_to(ROOT))]==cache['key'][name]
        turns=read(b/f'{rid}.turns.json')
        assert turns['duration_sec']==before[k]['duration_sec']
        dur=turns['duration_sec']
        opening=before[k]['opening_end_sec']
        for sp in set(cache['chosen'].values()):
            pred=target_ranges(turns['speakers'],turns['vad'],opening,dur,sp)
            recompute[k,sp]=(pred,cache['gaps'].get(sp))
        assert bool(cache['reused_gap'])==(set(cache['chosen'].values())=={cache['previous_speaker']} and cache['previous_gap'] is not None)
        counts['reuse']+=int(cache['reused_gap'])
        counts['rebuild']+=int(bool(cache['candidates']) and not cache['reused_gap'])
        counts['no_candidates']+=int(not cache['candidates'])
        counts['baseline_changed']+=int(cache['chosen']['current']!=cache['previous_speaker'])
    assert study['baseline_changed']==counts['baseline_changed']
    paths=['study.json','candidates.csv','selections.csv']
    thresholds=[]
    counts['turns_scored']=sum(int(r['turns_scored']) for r in candidates)
    counts['candidate_speakers']=len(candidates)
    matched={}
    for cohort,wanted in [('full',all_ids),('pilot',pilot)]:
        for method in METHODS:
            sub=D/cohort/method
            paths.extend(f'{cohort}/{method}/{name}' for name in ['decisions.json','recordings.csv'])
            gate=read(sub/'decisions.json')
            assert gate['selection']==method and gate['gate_ranking']=='timeline-disagreement'
            rr=gate['recordings']
            assert len(rr)==len(wanted) and set(map(key,rr))==wanted
            ranked=sorted((r for r in rr if r['status']=='ok' and r['model_timeline_gap'] is not None),
                key=lambda r:(r['model_timeline_gap'],hashlib.sha256(r['recording_id'].encode()).hexdigest(),r['participant']))
            ranks={key(r):i for i,r in enumerate(ranked,1)}
            csvrows_by_id={key(r):r for r in csvrows(sub/'recordings.csv')}
            assert set(csvrows_by_id)==wanted
            for r in rr:
                k=key(r)
                sp=r['selected_speaker']
                assert (sp or '')==current[k][method]
                pred,gap=recompute[k,sp]
                assert r['primary_ranges']==[list(x) for x in pred] and r['model_timeline_gap']==gap
                assert math.isclose(r['target_seconds'],total_duration(pred),abs_tol=1e-8)
                assert gap is None or 0<=gap<=1
                assert r['risk_rank']==ranks.get(k)
                if cohort=='full':
                    matched[k,method]=(sp,gap,r['target_seconds'])
                else:
                    assert matched[k,method]==(sp,gap,r['target_seconds'])
                for t in RETENTION_TARGETS:
                    keep=k in ranks and ranks[k]<=math.ceil(t*len(ranked)/100)
                    assert r[f'keep_{t}']==keep and csvrows_by_id[k][f'keep_{t}']==str(keep)
            for t in RETENTION_TARGETS:
                n=math.ceil(t*len(ranked)/100)
                thresholds.append(dict(cohort=cohort,selection=method,retention_target=t,total=len(rr),ranked=len(ranked),
                    retained=n,flagged=len(rr)-n,automatic_flags=len(rr)-len(ranked),max_kept_risk=ranked[n-1]['model_timeline_gap'],
                    min_ranked_flagged_risk=ranked[n]['model_timeline_gap']))
    write(D/'thresholds.csv',thresholds)
    frozen={p:digest(D/p) for p in paths+['thresholds.csv']}
    audit=dict(verified_utc=datetime.now(timezone.utc).isoformat(),git_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        baseline=B.name,full=len(all_ids),pilot=len(pilot),cache_files_checked=len(src['cache']),
        previous_files_checked=len(src['previous']),wav_files_checked=len(src['wavs']),input_metadata_changes=changes,
        weights_sha256=src['weights_sha256'],summary=dict(counts),frozen_sha256=frozen)
    if (D/'freeze_audit.json').is_file():
        assert frozen==read(D/'freeze_audit.json')['frozen_sha256']
    else:
        (D/'freeze_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    print('All eight decision sets checked and frozen.',dict(counts))
    print('Prior files with changed metadata',len(changes['previous']))
    print('Cutoffs and counts',[(r['cohort'],r['selection'],r['ranked']) for r in thresholds if r['retention_target']==80])
if __name__=='__main__':verify()
