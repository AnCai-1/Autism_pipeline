"""Build coded study archives locally. Original names and the linkage table stay here."""
from pathlib import Path, PurePosixPath
from collections import Counter
import csv,json,hashlib,io,os,re,tarfile,secrets,random,shutil
D=Path(__file__).resolve().parent
R=D.parent
C=D/'cloud'
A=C/'study_intermediates'
A.mkdir(parents=True,exist_ok=True)
O=R/'study_out_segments'
B=R/'study_out_timeline_934da8a'
def sha(b):return hashlib.sha256(b).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
source=load(O/'segment_decisions.json')
trial=read(D/'private_ranks.csv')
assert len(source['recordings'])==len(trial)==221 and len(read(D/'gate_summary.csv'))==380
assert sha((R/'segment_gate_trial.py').read_bytes())=='dffb60f928e134aba6659ca042be77667d280a97da2a8d55fba6fdfc908b1ecd'
assert sha((O/'evaluated_recordings.csv').read_bytes())==load(O/'evaluation_audit.json')['evaluated_sha256']
assert sha((O/'segment_decisions.json').read_bytes())==load(O/'freeze_audit.json')['decisions_sha256']
oldids={r['recording_id']:r['participant'] for r in trial}
assert len(oldids)==221
local=D/'local_linkage.json'
if not local.exists():
    ids={k:'R'+secrets.token_hex(7) for k in oldids}
    local.write_text(json.dumps(ids,indent=2),encoding='utf-8')
ids=load(local)
assert set(ids)==set(oldids) and len(set(ids.values()))==221
assert all(re.fullmatch(r'R[a-f0-9]{14}',k) for k in ids.values())
case={k.casefold():v for k,v in ids.items()}
def code(k):return case[k.casefold()]
def normalized(s):
    return re.sub(r'[^a-z0-9]','',s.lower())
fingerprints={}
turn_ids={}
turn_bytes={}
counts=Counter()
for p in (B/'cache-v1').glob('*/*.turns.json'):
    rid=code(p.name[:-len('.turns.json')])
    blob=p.read_bytes()
    d=json.loads(blob.decode('utf-8-sig'))
    fingerprints[d['fingerprint']]=rid
    turn_ids[sha(blob)]=rid
    turn_bytes[rid]=blob
    counts['diarization_turns']+=sum(len(x) for x in d['speakers'].values())
    counts['vad_intervals']+=len(d['vad'])
assert len(fingerprints)==len(turn_ids)==221
original_keys={*fingerprints,*turn_ids}
sensitive=re.compile(r'(?i)(?:[a-z]:[\\/]|\\users\\|\.wav\b|hf_[a-z0-9]{10,}|\.token\b|20\d\d[-_]\d\d[-_]\d\d|PRIVATE KEY|@|\\\\|\.xlsx\b)')
unique_strings=set()
def scrub(x):
    if type(x) is str:
        if x in ids:return ids[x]
        if x in fingerprints:return fingerprints[x]
        if x in turn_ids:return turn_ids[x]
        if x.startswith('C:\\') and x.endswith('speech_campplus_sv_zh-cn_16k-common'):
            return 'iic/speech_campplus_sv_zh-cn_16k-common'
        unique_strings.add(x)
        return x
    if type(x) is list:return [scrub(v) for v in x]
    if type(x) is dict:return {k:scrub(v) for k,v in x.items()}
    return x
def clean_json(p):
    j=load(p)
    if 'key' in j and isinstance(j['key'],dict):
        rid=code(p.stem)
        assert j['key']['turns'] in turn_ids
        assert turn_ids[j['key']['turns']]==rid
        j['key']['prediction']=rid
        if 'scores' in j:
            counts['window_scores']+=len(j['scores'])
        if 'candidates' in j:
            counts['candidate_summaries']+=len(j['candidates'])
            counts['candidate_turns_scored']+=sum(c['turns_scored'] for c in j['candidates'].values())
    if 'signature' in j:
        assert j['signature'][0] in fingerprints and j['signature'][2] in fingerprints
    j=scrub(j)
    return json.dumps(j,allow_nan=False,separators=(',',':'),ensure_ascii=True).encode()
def clean_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f)
        headers=[x for x in rd.fieldnames if x not in ('sha256','bytes','mtime_ns','verified_label','workbook','cell','workbook_row','sheet')]
        buf=io.StringIO(newline='')
        out=csv.DictWriter(buf,fieldnames=headers)
        out.writeheader()
        for r in rd:
            row={c:r[c] for c in headers}
            if 'recording_id' in row:
                rid=row['recording_id']
                assert oldids[rid]==row['participant'],p.name
                row['recording_id']=code(rid)
            for field,x in row.items():
                if field=='recording_id' or not x:continue
                try:float(x)
                except ValueError:unique_strings.add(x)
            out.writerow(row)
    return buf.getvalue().encode('utf-8-sig')
def cloud_path(p):
    rel=p.relative_to(R)
    name=rel.name
    if 'cache-v1' in rel.parts or 'window-cache' in rel.parts or 'selection-cache' in rel.parts:
        stem,ext=name.split('.',1)
        name=code(stem)+'.'+ext
    fmt=rel.with_name(name).as_posix().replace('study_out_selection_before_without_accuracy/','study_out_selection_label_accuracy/')
    if 'private_ranks.csv' in fmt:fmt=fmt.replace('private_ranks.csv','coded_ranks.csv')
    return fmt
def select(folder,refs=False):
    root=R/folder
    for p in root.rglob('*'):
        if not p.is_file():continue
        if 'publication' in p.parts or 'cloud' in p.parts:continue
        if p.suffix=='.csv' and p.name!='audio_manifest.csv':yield p
        if p.name in ('measurements.json','decisions.json','segment_decisions.json','study.json'):yield p
        if p.suffix=='.json' and any(x in p.parts for x in ('cache-v1','window-cache','selection-cache')):
            yield p

sections={
    'segments':['study_out_segments','study_out_gate_trial'],
    'selection':['study_out_selection','study_out_selection_before_without_accuracy'],
    'timeline':['study_out_timeline_934da8a','study_out_gating','study_out_PA1_PA3_PA6_PA9_934da8a'],
}
archive_meta={}
digests={}
for section,dirs in sections.items():
    # Keep one archived copy of identical data and reconstruct duplicate files during restoration.
    index={}
    repeated={}
    for folder in dirs:
        for p in select(folder):
            name=cloud_path(p)
            assert re.fullmatch('[A-Za-z0-9/_.-]+',name) and '..' not in name
            assert not sensitive.search(name)
            if 'selection-cache' in p.parts and folder.endswith('before_without_accuracy'):
                primary=R/'study_out_selection'/p.relative_to(R/folder)
                assert primary.read_bytes()==p.read_bytes()
                repeated[name]=cloud_path(primary)
                continue
            if folder=='study_out_gating' and p.name.endswith('.turns.json'):
                target=B/p.relative_to(R/folder)
                assert p.read_bytes()==target.read_bytes()
                repeated[name]=cloud_path(target)
                continue
            blob=clean_csv(p) if p.suffix=='.csv' else clean_json(p)
            if sensitive.search(blob.decode('utf-8-sig')):
                raise ValueError(('Check data for local identifiers',name))
            assert name not in index
            index[name]=blob
    target=A/(section+'.tar.xz')
    entries=[]
    seen={}
    with tarfile.open(target,'w:xz',preset=5,format=tarfile.USTAR_FORMAT) as archive:
        for name,blob in sorted(index.items(),key=lambda x:(x[0].split('.')[-2].split('/')[-1] if x[0].endswith(('.turns.json','.prediction.json')) else '',x[0])):
            h=sha(blob)
            if h in seen:
                repeated[name]=seen[h]
                continue
            # USTAR splits path at a directory separator.
            info=tarfile.TarInfo(name)
            info.size=len(blob)
            info.mtime=0
            info.mode=0o644
            archive.addfile(info,io.BytesIO(blob))
            seen[h]=name
            entries.append(name)
    copies={}
    for name,reference in sorted(repeated.items()):
        if reference not in entries:reference=seen[sha(index[reference])]
        assert reference in entries
        copies[name]=reference
    archive_meta[target.name]=dict(sha256=sha(target.read_bytes()),size=target.stat().st_size,stored_files=len(entries),copies=copies)
    print(section,target.stat().st_size,'bytes',len(entries),'files',len(copies),'aliases',flush=True)
assert counts['window_scores']==46747 and counts['candidate_summaries']==766,counts
assert not original_keys.intersection(unique_strings)
assert not set(oldids).intersection(unique_strings)
for item in unique_strings:
    assert not sensitive.search(item)
    assert not any(k.lower() in item.lower() for k in ids)
print('Categories',len(unique_strings),'metrics',counts)
(D/'inspect_strings.json').write_text(json.dumps(sorted(unique_strings),indent=2),encoding='utf-8')
h=sha((D/'gate_summary.csv').read_bytes())
meta=dict(version=1,recordings=221,participants=18,counts=dict(counts),source_commit='2311e251c3db6d74bc2352e51fca306e6f5ea290',trial_sha256=sha((R/'segment_gate_trial.py').read_bytes()),summary_sha256=h,archives=archive_meta)
(A/'manifest.json').write_text(json.dumps(meta,indent=2,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
for p in [R/'segment_gate_trial.py',D/'gate_summary.csv',D/'README.md']:
    dst=C/p.relative_to(R)
    dst.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(p,dst)
print('OK')
