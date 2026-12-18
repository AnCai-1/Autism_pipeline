from pathlib import Path
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json,time,sys
D=Path(__file__).resolve().parent
B=D.parent/'study_out_timeline_934da8a'
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(f):
    return sha256(f.read_bytes()).hexdigest()
def key(r):
    return r['participant']+'/'+r['recording_id']
if not (D/'inputs.json').exists():
    from ams.benchmark.segment_verification import windows
    study=read(B/'decisions.json')
    records=study['recordings']
    assert len(records)==len({key(r) for r in records})==221
    assert len({r['participant'] for r in records})==18
    assert study['gate_ranking']=='timeline-disagreement'
    cache=list((B/'cache-v1').glob('*/*.json'))
    assert len(cache)==442
    work={}
    for r in records:
        t=read(B/'cache-v1'/(key(r)+'.turns.json'))
        work[key(r)]=sum(1 for w in windows(t['speakers'],t['vad'],r['opening_end_sec'],r['duration_sec']))
    def metadata(p):return [p.stat().st_size,p.stat().st_mtime_ns]
    stats={str(p.relative_to(D.parent)):metadata(p) for p in (D.parent/'data').glob('PA*/Audio/*.wav')}
    assert len(stats)==221
    model=Path(read(D.parent/'study_out_selection'/'study.json')['model'])
    weights=digest(model/'campplus_cn_common.bin')
    assert weights==read(D.parent/'study_out_selection'/'freeze_audit.json')['weights_sha256']
    hashes={str(p.relative_to(B)):digest(p) for p in [*cache,B/'decisions.json']}
    manifest=dict(windows=work,baseline_hashes=hashes,wavs=stats,weight_sha256=weights)
    (D/'inputs.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('Verified original CAM++ weight hash and recorded baseline inventory',flush=True)
work=read(D/'inputs.json')['windows']
total=sum(work.values())
saved=sorted((D/'window-cache').glob('*/*.json'),key=lambda p:p.stat().st_mtime)
done=sum(work[p.parent.name+'/'+p.stem] for p in saved)
now=time.time()
print(datetime.now().strftime('%H:%M:%S'),f'{len(saved)}/221 cached, {done}/{total} windows ({100*done/total:.1f}%).')
if saved:
    print('Last saved',int(now-saved[-1].stat().st_mtime),'seconds ago.', 'Completed by PA',dict(Counter(p.parent.name for p in saved)))
    sample=saved[-35:]
    if len(sample)>1:
        cost=sum(work[p.parent.name+'/'+p.stem] for p in sample[1:])
        if cost:
            speed=(sample[-1].stat().st_mtime-sample[0].stat().st_mtime)/cost
            print('Recent seconds/window',round(speed,4),'estimated minutes left',round((total-done)*speed/60,1))
logs=sorted([p for p in D.glob('*.log') if 'stderr' not in p.name and ('run' in p.name or 'resume' in p.name)],key=lambda p:p.stat().st_mtime)
if logs:
    data=logs[-1].read_bytes()
    lines=data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8',errors='replace').splitlines()
    print('GPU',next((x for x in lines if x.startswith('CAM++ on ')),'pending'))
    print('Stage', ' '.join(lines[-1].split()[:2]) if lines else 'starting')
