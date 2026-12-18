from pathlib import Path
import zipfile,xml.etree.ElementTree as E,collections,re,csv,posixpath
ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def sheets(p):
 with zipfile.ZipFile(p) as f:
  rels={el.attrib['Id']:el.attrib['Target'] for el in E.fromstring(f.read('xl/_rels/workbook.xml.rels'))}
  names={s.get('name'):posixpath.normpath(posixpath.join('xl',rels[s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')])).lstrip('/') for s in E.fromstring(f.read('xl/workbook.xml')).iter(ns+'sheet')}
  ss=[''.join(k.itertext()) for k in E.fromstring(f.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in f.namelist() else []
  def v(k):
   x=k.findtext(ns+'v')
   return ss[int(x)] if k.get('t')=='s' else ''.join(k.itertext()) if k.get('t')=='inlineStr' else x
  for name,file in names.items():
   if name.lower().strip()!='comparison':continue
   root=E.fromstring(f.read(file))
   yield name,[(row.get('r'),{re.sub(r'\d','',k.get('r')):(v(k),k.findtext(ns+'f'),k.get('t'),k.get('s')) for k in row.findall(ns+'c')}) for row in root.findall('.//'+ns+'row')]
def xlpaths():
 return sorted([p for p in Path('data').rglob('*.xlsx') if 'compar' in p.stem.lower() and not p.name.startswith('~$')],key=lambda p:int(p.parent.name[2:]))
def rows(p):
 with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))

import json,hashlib,math,statistics
D=Path(__file__).resolve().parent
B=D.parent/'study_out_selection_before_without_accuracy'
F=D.parent/'study_out_selection'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def readj(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def key(r):return (r['participant'],r['recording_id'].strip().lower())
def subkey(r):return (r['cohort'],r['selection'],*key(r))
def gkey(r):return (r['cohort'],r['selection'],r['participant'],r['retention_target'])
def same(a,b):return (a=='' and b=='') or (a!='' and b!='' and math.isclose(float(a),float(b),abs_tol=1e-11,rel_tol=1e-12))
frozen=readj(B/'freeze_audit.json')['frozen_sha256']
assert len(frozen)==20 and all(sha(B/p)==sha(F/p)==h for p,h in frozen.items())
audit=readj(D/'evaluation_audit.json')
values={}
for file in xlpaths():
    for tab,content in sheets(file):
        field=[k for k,v in content[0][1].items() if str(v[0]).strip().lower()=='without_accuracy']
        if not field:continue
        assert len(field)==1 and sha(file)==audit['workbook_sha256'][str(file.relative_to('data'))]
        col=field[0]
        for n,c in content[1:]:
            v=c.get(col,('',))[0]
            if v is None or v=='':continue
            k=(file.parent.name,Path(c['B'][0].strip()).stem.lower())
            assert k not in values
            values[k]=(file.name,tab.lower(),col+n,v)
trace=rows(D/'without_accuracy.csv')
assert len(trace)==len(set(map(key,trace)))==221 and len(values)==220
assert set(map(key,trace))-set(values)=={('PA3','pa3_2024-04-01_11_44')}
assert len(set(x[0] for x in values))==18
for r in trace:
    assert (r['workbook'],r['sheet'],r['cell'],r['without_accuracy'])==values.get(key(r),('','comparison','',''))
prev={subkey(r):r for r in rows(B/'evaluated_recordings.csv')}
for path in ['evaluated_recordings.csv','matched_recordings.csv']:
    items=rows(D/path)
    assert len(prev)==len(items)==len(set(map(subkey,items)))==1088
    for r in items:
        old=prev[subkey(r)]
        assert all(r[c]==old[c] for c in old if c not in ('duration_accuracy_pct','unscored_reason'))
        assert r['duration_accuracy_pct']==r['without_accuracy']==values.get(key(r),('',))[-1]
        assert r['timing_unscored_reason']==old['unscored_reason']
        assert r['accuracy_source']=='comparison!without_accuracy'
scores={k:float(x[-1]) for k,x in values.items()}
ref={gkey(r):r for f in ['overall.csv','per_participant.csv'] for r in rows(B/f)}
new=rows(D/'overall.csv')+rows(D/'per_participant.csv')
assert len(ref)==len(new)==len(set(map(gkey,new)))==384
bygroup={}
for r in new:
    co,m,pa,t=gkey(r)
    base=ref[gkey(r)]
    assert all(r[c]==base[c] for c in ['flagged','retained','changed_vs_current_total','changed_vs_current_retained','changed_vs_archive_total'])
    assert same(r['mean_f1'],base['mean_f1']) and same(r['mae_seconds'],base['mae_seconds']) and r['timing_labels_scored']==base['scored']
    if (co,m) not in bygroup:bygroup[co,m]=rows(B/co/m/'recordings.csv')
    pop=[s for s in bygroup[co,m] if pa=='All' or s['participant']==pa]
    allkeys=set(map(key,pop))
    kept={key(s) for s in pop if t=='Ungated' or s['keep_'+t[:-1]]=='True'}
    flagged=allkeys-kept
    low={k for k in allkeys if k in scores and scores[k]<80}
    high=(allkeys&scores.keys())-low
    known=kept&scores.keys()
    tp=len(low&flagged)
    fp=len(high&flagged)
    for field,expect in dict(scored=len(known),unscored_retained=len(kept-known),below_80_before=len(low),
        below_80_missed=len(low&kept),below_80_caught=tp,at_least_80_flagged=fp,unscored_flagged=len(flagged-scores.keys()),
        at_least_80_retained=len(high&kept),flagged=len(flagged),retained=len(kept),scored_before=len(high|low),
        mean_without_accuracy=statistics.fmean(scores[k] for k in known) if known else '',
        precision_pct=100*tp/(tp+fp) if tp+fp else '',recall_pct=100*tp/len(low) if low else '').items():
        assert same(r[field],expect),(gkey(r),field,r[field],expect)
    assert r['mean_without_accuracy']==r['mean_duration_accuracy_pct']
assert len(bygroup)==8
for co in ['full','pilot']:
    assert len({r['mean_without_accuracy'] for r in new if r['cohort']==co and r['participant']=='All' and r['retention_target']=='Ungated'})==1
for f in ['figure_text.json','report.html']:
    s=(D/f).read_text(encoding='utf-8')
    assert '?80%' not in s and 'without_accuracy' in s and 'Failures resolved' not in s
summary=dict(unique_saved_cells=len(values),unscored=1,checked_evaluation_rows=len(prev),checked_summary_rows=len(ref),unchanged_frozen_hashes=len(frozen),cohort_method_sets=len(bygroup),agreement='All original saved cells, timing scores, retained sets and screening totals verified')
(D/'without_accuracy_audit.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(summary)
