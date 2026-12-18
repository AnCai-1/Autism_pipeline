"""Create the offline participant explorer and printable study tables."""
from pathlib import Path
from collections import Counter
from html import escape
import csv,json,os
D=Path(__file__).resolve().parent
os.environ['MPLCONFIGDIR']=str(D.parent/'.tmp'/'mpl-study')
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle

def read(name):
    with (D/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
methods={'current':'Current','max_cosine':'Max cosine','weighted':'Weighted','matched_seconds':'Matched seconds'}
names={'pilot':'Pilot','full':'Full study'}
C=['full','pilot']
ts=['Ungated','90%','80%','60%']
pool=read('overall.csv')
participants=read('per_participant.csv')
allrows=pool+participants
switches=read('speaker_changes.csv')
idx={(r['cohort'],r['participant'],r['retention_target'],r['selection']):r for r in allrows}
study=json.loads((D/'study.json').read_text())
audit=json.loads((D/'freeze_audit.json').read_text())
ev=json.loads((D/'evaluation_audit.json').read_text())
order={c:sorted(study['cohorts'][c],key=lambda n:int(n[2:])) for c in C}
def fmt(r,k,n=2,pct=''):
    return f"{float(r[k]):.{n}f}"+pct if r[k]!='' else '—'
def labs(c):return 'Standard new_label matching' if c=='full' else 'Exact filenames preferred for ambiguous new_label matches'
heads=['Target','Selection','Kept','Flagged','Scored','F1','MAE (s)','Accuracy','Low','Caught','Missed','≥80%','No score','Precision','Recall','Changes']
def line(r):
    return [r['retention_target'],methods[r['selection']],r['retained'],r['flagged'],r['scored'],fmt(r,'mean_f1',3),
            fmt(r,'mae_seconds'),fmt(r,'mean_duration_accuracy_pct',2,'%'),r['below_80_before'],r['below_80_caught'],
            r['below_80_missed'],r['at_least_80_flagged'],r['unscored_flagged'],fmt(r,'precision_pct',1,'%'),
            fmt(r,'recall_pct',1,'%'),r['changed_vs_current_total']]
def metrics(co,pa):
    return [line(idx[co,pa,t,m]) for t in ts for m in methods]
def description(co,pa):
    z=idx[co,pa,'Ungated','current']
    return f"{z['total']} recordings   /   {z['scored_before']} scored   /   {z['unscored_before']} unscored   /   {labs(co)}"
def title(co,pa):
    return names[co]+('   /   All participants' if pa=='All' else '   /   '+pa)
switchheads=['Selection','Changed','Scored','Unscored','Improved','Worsened','Low → ≥80%','≥80% → low','Net fewer failures']
def switchdata(c,pa):
    return [[methods[r['selection']]]+[r[k] for k in ['changes_vs_current','changes_scored','changes_unscored','improved',
        'worsened','below_80_to_at_least_80','at_least_80_to_below_80','net_fewer_failures']] for r in switches if r['cohort']==c and r['participant']==pa]
foot=[
    'Kept and flagged count all recordings. Scored counts retained recordings with a usable reference. F1, MAE and accuracy average those scores.',
    'Low counts scores below 80% before gating. Missed counts those still retained. ≥80% and No score count flags in those two groups.',
    'Precision uses scored flags. Recall uses all low scores for the same selection method. A dash marks an undefined value.',
    'Changes count all speaker switches against Current before gating. Each method and cohort has its own pooled risk ranks.']
ink='#142e41'; muted='#445f72'; accent='#00636b'; light='#deeff1'; blue='#154e7c'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'text.color':ink,'pdf.fonttype':42})
figure_strings=[]
def tx(fig,x,y,text,sz=10,col=ink,bold=False,ha='left'):
    figure_strings.append(str(text))
    return fig.text(x,y,text,ha=ha,va='center',fontsize=sz,color=col,fontweight='bold' if bold else 'normal')
def rect(fig,x,y,w,h,color):fig.add_artist(Rectangle((x,y),w,h,fc=color,ec='none',zorder=-2))
def chart(fig,top,h,labels,body,widths,left,bands=4,font=9.2):
    ww=[.924*n/sum(widths) for n in widths]
    for i,row in enumerate([labels]+body):
        y=top-i*h
        tinted=((i-1)//bands)%2==1
        color=ink if not i else (('#e3f1f3' if i%2 else '#edf7f7') if tinted else ('#eff4f8' if i%2 else '#f8fafc'))
        rect(fig,.038,y-h/2,.924,h-.0008,color)
        x=.038
        for j,(value,w) in enumerate(zip(row,ww)):
            align='left' if j in left else 'right'
            tx(fig,x+.006 if align=='left' else x+w-.006,y,value,font-.6 if not i else font,
               'white' if not i else (accent if j==0 else ink),not i or j==0,align)
            x+=w
def mast(subtitle,title_text,subtitle2):
    fig=plt.figure(figsize=(15.5,10.2))
    rect(fig,.038,.963,.924,.004,accent)
    tx(fig,.038,.932,'TARGET-SPEAKER SELECTION    /    '+subtitle.upper(),10,accent,True)
    tx(fig,.038,.882,title_text,21,ink,True)
    tx(fig,.038,.839,subtitle2,11,muted)
    return fig
def finish(f,pdf,no,img=False):
    tx(f,.038,.032,'Audio-only timeline disagreement     /     Commit 720c81f     /     Duration accuracy floor 80%',8.9,muted)
    tx(f,.962,.032,str(no),9,muted,True,'right')
    if img:f.savefig(D/img,dpi=115)
    pdf.savefig(f)
    plt.close(f)
def mainpage(pdf,co,pa,no):
    f=mast('Pooled performance' if pa=='All' else 'Participant results',title(co,pa),description(co,pa))
    chart(f,.785,.0336,heads,metrics(co,pa),[56,113,41,55,51,45,62,69,38,51,50,47,60,65,52,61],[0,1])
    for j,s in enumerate(foot):tx(f,.039,.182-j*.031,s,9.6,muted)
    if pa!='All':tx(f,.039,.060,'The retention target applies to the cohort. Each PA’s review share can differ from that target.',9.2,accent,True)
    finish(f,pdf,no,(co+'/summary.png') if pa=='All' else False)
def changespage(pdf,no):
    f=mast('Paired analysis','What changed when the selected speaker changed?',
           'Every comparison uses the same recordings before filtering. A switch means the selected Pyannote speaker differs from Current.')
    for c,top in [('full',.73),('pilot',.477)]:
        tx(f,.038,top+.048,names[c],13,blue,True)
        chart(f,top,.039,switchheads,switchdata(c,'All'),[130,65,70,74,84,84,95,93,118],[0],2,10)
    for j,s in enumerate([
        'Scored and Unscored refer to changed selections. Improved and Worsened compare duration accuracy for the same scored recordings.',
        'Low → ≥80% counts failures resolved by a switch. The reverse counts new failures. Net fewer failures subtracts new from resolved.',
        f"The full study includes the pilot participants. The pilot preference for exact filenames adds {ev['pilot_extra_references']} scores for the four PAs.",
        f"Recomputing Current changed {study['baseline_changed']} of 221 archived speaker selections. No evaluation scores were used for ranking or parameter selection."]):
        tx(f,.038,.235-.036*j,s,10.3,muted)
    finish(f,pdf,no)
def notes(pdf,no):
    f=mast('Method and verification','How to read the comparison','The four rules select a single speaker from the same eligible Pyannote clusters.')
    paragraphs=[
        ('Current','Among clusters within 0.10 of the highest enrollment cosine, select the one with the longest post-opening speech.'),
        ('Maximum cosine','Select the cluster with the highest centroid cosine to the enrollment voice.'),
        ('Continuous weighted score','Add 0.10 times the cluster’s share of eligible speaking seconds to its enrollment cosine. Select the largest score.'),
        ('Matched speaking duration','Sum the lengths of turns lasting at least 0.5 s whose CAM++ cosine is at least 0.31. The winning cluster contributes all of its turns.'),
        ('Gating','Rank by one minus the overlap between primary and auxiliary speech divided by the longer speech duration, excluding the opening.'),
        ('Two cohorts','Rank the full study and the four pilot PAs separately for each method. Round each budget up among rankable recordings. Automatically flag missing ranks.'),
        ('Evaluation','Include the opening. Duration accuracy is 100 times the shorter of predicted and reference duration divided by the longer. Average over scored recordings.'),
        ('Coverage','The full study skips ambiguous references. The pilot prefers a single exact WAV stem when several CSVs match. Unscored flags do not enter precision.'),
        ('Verification',f"Checked {audit['cache_files_checked']} source cache files and all eight frozen decision sets. Reused {audit['summary']['reuse']} prior risk scores and recomputed {audit['summary']['rebuild']} auxiliary timelines.")
    ]
    for i,(k,v) in enumerate(paragraphs):
        tx(f,.038,.769-i*.079,k,11,accent,True)
        tx(f,.038,.738-i*.079,v,9.7,ink)
    finish(f,pdf,no)
with PdfPages(D/'selection_report.pdf',metadata={'Title':'Target-speaker selection | Full study and pilot'}) as pdf:
    mainpage(pdf,'full','All',1)
    mainpage(pdf,'pilot','All',2)
    changespage(pdf,3)
    notes(pdf,4)
    page=5
    for co in C:
        for pa in order[co]:
            mainpage(pdf,co,pa,page)
            page+=1
assert page==27
(D/'figure_text.json').write_text(json.dumps(figure_strings,ensure_ascii=False),encoding='utf-8')
print('Wrote 26 PDF pages, including all 22 participant views.')

def htmltable(cols,body,band=4):
    rows=['<table><thead><tr>']+['<th scope="col">'+escape(c)+'</th>' for c in cols]+['</tr></thead><tbody>']
    for i,row in enumerate(body):
        rows.append('<tr class="group%d">'%((i//band)%2))
        rows.append('<th scope="row">'+escape(row[0])+'</th>')
        rows.extend('<td>'+escape(v)+'</td>' for v in row[1:])
        rows.append('</tr>')
    return '<div class="wide">'+''.join(rows)+'</tbody></table></div>'
sections=[]
for c in C:
    for pa in ['All',*order[c]]:
        section=f'''<section data-group="{c}" data-pa="{pa}"><h2>{title(c,pa)}</h2>
        <p class="sub">{description(c,pa)}</p>
        {htmltable(heads,metrics(c,pa))}
        <div class="fine">{" ".join(foot)}</div>
        <h3>Speaker changes before gating</h3>{htmltable(switchheads,switchdata(c,pa),2)}
        <div class="fine">Scored and unscored counts refer to recordings where the selected speaker changed. Improved and worsened refer to duration accuracy. Net fewer failures equals failures resolved minus new failures.</div></section>'''
        sections.append(section)
html='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Study results | Target-speaker selection</title><style>
*{box-sizing:border-box}body{margin:0;color:#142e41;font:16px/1.48 "Segoe UI",Arial,sans-serif}main{max-width:1650px;margin:auto;padding:30px 3.5% 60px}
header{padding-top:18px;border-top:5px solid #00636b}header small{font-weight:700;color:#00636b;letter-spacing:.1em}
h1,h2,h3{line-height:1.18}h1{font-size:clamp(28px,3.8vw,44px);letter-spacing:-.035em;margin:9px 0}h2{font-size:25px;margin:28px 0 6px}
h3{font-size:20px;margin:30px 0 12px}p{margin:10px 0}.sub,.fine{color:#445f72}.fine{font-size:14px;max-width:1110px;margin:12px 0}
#controls{display:flex;flex-wrap:wrap;gap:12px;align-items:center;background:#eff5f8;padding:12px 18px;margin:22px 0}label{font-weight:600}
select{font:inherit;cursor:pointer;color:#123c51;background:white;padding:5px 7px;border:1px solid #84a4b2;border-radius:4px;margin-right:9px}
.wide{overflow:auto}table{font-variant-numeric:tabular-nums;font-size:14px;width:100%;border-collapse:collapse}
td,th{white-space:nowrap;text-align:right;padding:8px 9px;border-bottom:1px solid #d9e4e9}
th:first-child,td:nth-child(2),th:nth-child(2){text-align:left}thead{background:#142e41;color:white}tbody th{color:#00636b}tr.group0{background:#f6f9fc}tr.group1{background:#eaf5f5}tbody tr:hover{background:#fff1d6}
a{color:#154e7c;font-weight:600}details{margin:20px 0;border-top:1px solid #b7ced8;padding-top:12px}summary{font-weight:600;cursor:pointer}
footer{border-top:1px solid #b7ced8;padding-top:12px;color:#445f72;font-size:14px}
@media print{@page{size:A4 landscape;margin:8mm}#controls,header,details,footer{display:none}td,th{font-size:8pt;padding:2px 4px}.fine{font-size:8pt}.wide{overflow:visible}h2,h3{margin-top:10px}*{print-color-adjust:exact}}
</style></head><body><main><header><small>AUDIO STUDY &nbsp; / &nbsp; TIMELINE DISAGREEMENT &nbsp; / &nbsp; 720c81f</small>
<h1>Target-speaker selection</h1><p>Four rules on the same cached speaker turns. Select the full study or the separately ranked pilot, then choose a participant.</p></header>
<nav id="controls"><label for="cohort">Cohort</label><select id="cohort"><option value="full">Full study · 18 PAs</option><option value="pilot">Pilot · 4 PAs</option></select>
<label for="person">Participant</label><select id="person"></select></nav>'''
html+=''.join(sections)
html+='''<details><summary>Selection rules and scoring</summary>
<p>Current chooses the longest eligible cluster within 0.10 of the best centroid cosine. Max cosine chooses the closest voice. Weighted adds 0.10 times a cluster’s fraction of eligible speech to its cosine. Matched seconds sums the duration of turns lasting at least 0.5 seconds with CAM++ cosine at least 0.31. Each selected cluster contributes its full timeline.</p>
<p>Each method independently ranks audio-only disagreement after the opening. The pilot includes PA1, PA3, PA6 and PA9, which also belong to the full study. Retention targets are rounded up over rankable recordings. Missing ranks are automatically flagged. Each PA’s retention reflects its cohort’s risk distribution.</p>
<p>Evaluation includes the opening. F1 describes timeline overlap. MAE is mean absolute speaking-time error in seconds. Accuracy is the mean ratio of shorter to longer target duration expressed as a percentage. Exactly 80% qualifies as reliable. References came only from new_label after freezing selections and gates.</p></details>'''
html+=f'''<footer>All {ev['repository_summaries_verified']} aggregate rows checked against the repository evaluator. Recomputed Current differed from the archived speaker on {study['baseline_changed']} of 221 recordings. The pilot's exact-match rule recovered {ev['pilot_extra_references']} references.</footer></main>'''
html+='''<script>
const sections=Array.from(document.querySelectorAll('section')), c=document.querySelector('#cohort'), pa=document.querySelector('#person')
function show(){for(const x of sections)x.hidden=(x.dataset.group!==c.value||x.dataset.pa!==pa.value)}
function list(){const prior=pa.value;pa.replaceChildren();for(const x of sections.filter(y=>y.dataset.group===c.value)){const id=x.dataset.pa;pa.add(new Option(id==='All'?'All participants':id,id))}pa.value=Array.from(pa.options).some(o=>o.value===prior)?prior:'All';show()}
c.onchange=list;pa.onchange=show;list()
</script></body></html>'''
(D/'report.html').write_text(html,encoding='utf-8')
assert len(sections)==24 and html.count('<table>')==48
print('Wrote offline report with 24 cohort/participant views.')

