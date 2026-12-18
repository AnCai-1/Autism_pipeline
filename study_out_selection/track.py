from pathlib import Path
from collections import Counter
from datetime import datetime
import json,time,sys
D=Path(__file__).resolve().parent
B=D.parent/'study_out_timeline_934da8a'
if not (D/'workload.json').exists():
    from ams.benchmark.study_gating import clean_clips,sample_clips,clip_ranges,MIN_CLIPS
    work={}
    for p in (B/'cache-v1').glob('*/*.turns.json'):
        turns=json.loads(p.read_text())
        q=p.with_name(p.name.replace('.turns.json','.prediction.json'))
        boundary=json.loads(q.read_text())['signature'][1]
        natural={s:clip_ranges(rs,boundary,turns['duration_sec']) for s,rs in turns['speakers'].items()}
        count=0
        for s,rs in natural.items():
            clips=sample_clips(clean_clips(rs,[x for n,other in natural.items() if n!=s for x in other],turns['vad']))
            if len(clips)>=MIN_CLIPS:
                count+=len(clips)+sum(b-a>=.5 for a,b in rs)
        work[p.parent.name+'/'+p.name[:-len('.turns.json')]]=count
    assert len(work)==221
    (D/'workload.json').write_text(json.dumps(work))
work=json.loads((D/'workload.json').read_text())
cache=list((D/'selection-cache').glob('*/*.json'))
finished=sum(work[p.parent.name+'/'+p.stem] for p in cache)
now=time.time()
t0=(D/'original_files.json').stat().st_mtime
print(datetime.now().strftime('%H:%M:%S'),f'{len(cache)}/221 saved.',f'{finished}/{sum(work.values())} CAM++ clips.', 'Last save',round(now-max([p.stat().st_mtime for p in cache]+[t0])),'s ago.')
if finished>0: print('Minutes remaining at average pace',round((now-t0)/60*(sum(work.values())/finished-1)))
print('Completed by PA',dict(Counter(p.parent.name for p in cache)))
lines=max([D/'run.log',*D.glob('resume*.log')], key=lambda f: f.stat().st_mtime if 'stderr' not in f.name else 0).read_text(encoding='utf-16',errors='ignore').splitlines()
print('Last task',next((' '.join(line.split()[:2]) for line in reversed(lines) if line.startswith('PA')),'-'))
if cache:
    rows=[json.loads(p.read_text()) for p in cache]
    print('Changed current vs archive',sum(r['chosen']['current']!=r['previous_speaker'] for r in rows),
          'Reused scores',sum(r['reused_gap'] for r in rows),'New auxiliary timelines',sum(bool(r['candidates']) and not r['reused_gap'] for r in rows))
    print('Invalid risk values',sum(v is None or not 0<=v<=1 for r in rows for v in r['gaps'].values()))

