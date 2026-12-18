"""Stage the reviewed segment summaries only. Leave the local experiment intact."""
import csv,hashlib,json,math,re,shutil,zipfile
from pathlib import Path
from openpyxl import load_workbook
D=Path(__file__).resolve().parent
P=D/'publication'
P.mkdir(exist_ok=True)
files={'README.md','comparison.csv','overall.csv','per_participant.csv','report.html','segment_report.xlsx','analyze.py'}
def obj(p):return json.loads((D/p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def csvrows(name):
    with (D/name).open(encoding='utf-8-sig',newline='') as fp:return list(csv.DictReader(fp))
def safe(s):
    assert not re.search(r'(?i)(?:(?<![a-z])[a-z]:[\\/]|users[\\/]|\.wav\b|hf_[a-z0-9]{10,}|\.token\b|[a-z0-9_]+_20\d\d[-_]\d\d[-_]\d\d|SPEAKER_\d+|recording_id|primary_ranges|PRIVATE KEY|evaluated_recordings\.csv|reference_gaps\.csv|evaluation_audit\.json|freeze_audit\.json)',s)
a=obj('evaluation_audit.json')
f=obj('freeze_audit.json')
assert sha(D/'comparison.csv')==a['comparison_sha256'] and a['expected_baseline_reproduced']
assert f['source_commit']=='2311e251c3db6d74bc2352e51fca306e6f5ea290'
assert f['decisions_sha256']==a['decisions_sha256'] and a['summaries_verified']==304
assert f['windows']==46747 and a['duration_scored']==220 and a['timing_scored']==179
pas=['PA'+str(i) for i in [*range(17),18]]
allowed={'participant':set(pas)|{'All'},'variant':{'baseline','recovery','removal','combined'},'setting':{'ungated','keep_90','keep_80','keep_60'},'gate_ranking':{'timeline-disagreement'},'baseline_sha256':{f['baseline_sha256']}}
for name,n in [('comparison.csv',304),('overall.csv',16),('per_participant.csv',288)]:
    rr=csvrows(name)
    assert len(rr)==n
    for r in rr:
        for k,v in r.items():
            if k in allowed:assert v in allowed[k]
            else:assert v=='' or math.isfinite(float(v))
    shutil.copyfile(D/name,P/name)
html=(D/'report.html').read_text(encoding='utf-8')
assert html.count('<section id=')==19 and html.count('<tr>')==323
assert all(x in files for x in re.findall(r'href="([^"]+)"',html))
assert not re.search(r'(?i)https?://|<iframe|fetch\(|XMLHttpRequest|<script\s+src',html)
shutil.copyfile(D/'report.html',P/'report.html')
wb=D/'segment_report.xlsx'
with zipfile.ZipFile(wb) as z:
    assert z.testzip() is None
    for name in z.namelist():
        assert name.endswith(('.xml','.rels')) and 'externalLinks' not in name
        s=z.read(name).decode('utf-8')
        assert 'TargetMode="External"' not in s and '<f>' not in s
        safe(s)
book=load_workbook(wb,read_only=True)
assert book.sheetnames==['Index','All',*pas] and all(s.sheet_state=='visible' for s in book)
for sheet in book:
    assert sheet.max_row<=30 and sheet.max_column<=14
    for row in sheet.values:
        for x in row:
            if isinstance(x,str):safe(x)
book.close()
shutil.copyfile(wb,P/wb.name)
(P/'analyze.py').write_text((D/'analyze.py').read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
guide=(D/'cloud_intro.md').read_text(encoding='utf-8-sig').strip()
md=(D/'README.md').read_text(encoding='utf-8-sig')
md=md.replace('[Interactive participant tables](report.html)','[Offline HTML report](report.html)').replace('## Findings',guide+'\n\n## Findings')
md=re.sub(r'\[(PA\d+)\]\(report\.html#PA\d+\)',r'\1',md)
md=md.replace(' [Local reference gaps](reference_gaps.csv) lists the affected recordings.','')
md=md.split(' The helper audit skipped')[0].rstrip()+'\n'
md=md.replace('new labelling column','~new labelling~ column').replace('The old without_accuracy percentages','The old ~without_accuracy~ percentages').replace('F1 uses 179 new_label timing exports','F1 uses 179 ~new_label~ timing exports').replace('~',chr(96))
assert md.count('| Ungated |')==4 and len(re.findall(r'^\| PA\d+ \|',md,re.M))==18
assert 'Codex Cloud' in md and '304 summary rows' in md
for url in re.findall(r'\]\(([^)]+)\)',md):
    assert url in files or url in ('../study_out_selection/','../study_out_selection_label_accuracy/','../scripts/compare_study_segments.py') or url=='https://github.com/AnCai-1/Autism_pipeline/commit/'+f['source_commit'],url
(P/'README.md').write_text(md,encoding='utf-8',newline='\n')
assert set(x.name for x in P.iterdir())==files
result={}
for name in sorted(files):
    p=P/name
    if name!=wb.name:safe(p.read_text(encoding='utf-8-sig'))
    b=p.read_bytes()
    result[name]=dict(bytes=len(b),sha256=sha(p),git_sha=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest())
(D/'publication_manifest.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('Checked public files',[(k,v['bytes']) for k,v in result.items()])
