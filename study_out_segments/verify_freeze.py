"""Check segment predictions and the baseline archive without reading any study labels."""
from pathlib import Path
import json,hashlib,math,sys,time
from datetime import datetime, timezone
from collections import Counter
D=Path(__file__).resolve().parent
B=D.parent/'study_out_timeline_934da8a'
def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def key(r):return r['participant']+'/'+r['recording_id']
def index(rows):
    x={key(r):r for r in rows}
    assert len(x)==len(rows)==221
    return x
def sec(ranges):return math.fsum(b-a for a,b in ranges)
def close(a,b):return math.isclose(a,b,abs_tol=1e-6,rel_tol=1e-10)
def opening(ranges,until):return [[a,min(b,until)] for a,b in ranges if a<until]
def check():
    before=load(D/'inputs.json')
    assert len(before['baseline_hashes'])==443
    assert all(sha(B/p)==v for p,v in before['baseline_hashes'].items()),'Original cache changed'
    wavs={str(p.relative_to(D.parent)):[p.stat().st_size,p.stat().st_mtime_ns] for p in (D.parent/'data').glob('PA*/Audio/*.wav')}
    assert wavs==before['wavs'] and len(wavs)==221
    original=load(B/'decisions.json')
    path=D/'segment_decisions.json'
    frozen=load(path)
    assert frozen['gate_ranking']==original['gate_ranking']=='timeline-disagreement'
    assert frozen['baseline_sha256']==sha(B/'decisions.json')
    assert frozen['recover_at']==0.41 and frozen['remove_at']==0.21
    settings=frozen['settings']
    assert (settings['min_sec'],settings['max_sec'],settings['min_vad'])==(1.5,5.,.8)
    assert sha(Path(settings['model'])/'campplus_cn_common.bin')==before['weight_sha256']
    old=index(original['recordings'])
    new=index(frozen['recordings'])
    assert set(new)==set(old)==set(before['windows'])
    assert len(list((D/'window-cache').glob('*/*.json')))==221
    counts=Counter()
    masks=['keep_90','keep_80','keep_60']
    for k,r in new.items():
        o=old[k]
        assert all(o[f]==r[f] for f in ['selected_speaker','duration_sec','status','opening_end_sec','risk_rank',*masks]),k
        assert r['baseline_gap']==o.get('model_timeline_gap')
        vs=r['ranges']
        assert set(vs)=={'baseline','recovery','removal','combined'}
        assert vs['baseline']==o['primary_ranges'] and close(sec(vs['baseline']),o['target_seconds'])
        for method,spans in vs.items():
            assert opening(spans,o['opening_end_sec'])==opening(o['primary_ranges'],o['opening_end_sec'])
            assert all(0<=a<b<=o['duration_sec']+1e-6 for a,b in spans)
            assert all(a[1]<=b[0] for a,b in zip(spans,spans[1:]))
        f=load(D/'window-cache'/(k+'.json'))
        assert all(f['key'][t]==settings[t] for t in settings)
        for suffix,label in [('prediction','prediction'),('turns','turns')]:
            assert f['key'][label]==before['baseline_hashes'][str(Path('cache-v1')/(k+'.'+suffix+'.json'))]
        scores=f['scores']
        assert len(scores)==before['windows'][k]==r['windows_scored']
        counts['windows']+=len(scores)
        last=o['opening_end_sec']
        add=remove=0.
        for s in scores:
            start,end=s['start'],s['end']
            assert start>=last-1e-7 and end<=o['duration_sec']+1e-7
            assert 1.5-1e-6<=end-start<=5+1e-6 and .8<=s['vad_support']<=1.000001
            last=end
            c=s['cosine']
            assert math.isfinite(c) and abs(c)<=1.000001
            if s['speaker']==r['selected_speaker'] and c<=.21:
                remove+=end-start
                counts['removal_windows']+=1
            if s['speaker']!=r['selected_speaker'] and c>=.41:
                add+=end-start
                counts['recovery_windows']+=1
        for m,delta in [('combined',add-remove),('recovery',add),('removal',-remove)]:
            assert close(sec(vs[m]),o['target_seconds']+delta),(k,m)
        counts['with_additions']+=int(add>0)
        counts['with_removals']+=int(remove>0)
        counts['with_any_edit']+=int(remove>0 or add>0)
    budgets=[sum(r[c] for r in new.values()) for c in masks]
    assert budgets==[198,176,132] and counts['windows']==46747
    result=dict(source_commit='2311e251c3db6d74bc2352e51fca306e6f5ea290',verified_utc=datetime.now(timezone.utc).isoformat(),
                recordings=len(new),participants=len(set(x['participant'] for x in new.values())),
                variants=4,retained=dict(zip(masks,budgets)),recording_masks_checked=3*len(new),original_cache_files_unchanged=442,
                wav_metadata_unchanged=len(wavs),opening_unchanged=True,baseline_sha256=frozen['baseline_sha256'],
                decisions_sha256=sha(path),weights_sha256=before['weight_sha256'],recover_at=.41,remove_at=.21,**counts)
    print(json.dumps(result))
    a=D/'freeze_audit.json'
    if a.exists():assert load(a)['decisions_sha256']==result['decisions_sha256']
    else:a.write_text(json.dumps(result,indent=2),encoding='utf-8')
if __name__=='__main__':check()
