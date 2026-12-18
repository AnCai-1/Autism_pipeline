"""Produce a local, summary-only report from the verified segment experiment."""
from pathlib import Path
from csv import DictReader,DictWriter
from html import escape
import json,math,hashlib,zipfile
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,Alignment,PatternFill,Border,Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.dimensions import ColumnDimension
from openpyxl.worksheet.properties import PageSetupProperties

D=Path(__file__).resolve().parent
checks=json.loads((D/'evaluation_audit.json').read_text())
assert checks['comparison_sha256']==hashlib.sha256((D/'comparison.csv').read_bytes()).hexdigest()
with (D/'comparison.csv').open(encoding='utf-8-sig',newline='') as f:
    base=list(DictReader(f))
ps=['All']+sorted({r['participant'] for r in base}-{'All'},key=lambda p:int(p[2:]))
methods=['baseline','recovery','removal','combined']
settings={'ungated':'Ungated','keep_90':'90%','keep_80':'80%','keep_60':'60%'}
lookup={(r['participant'],r['variant'],r['setting']):r for r in base}
assert len(base)==len(lookup)==304 and len(ps)==19
def v(r,k):return float(r[k]) if r[k]!='' else None
def delta(r,b,k):
    return float(r[k])-float(b[k]) if r[k] and b[k] else None
def item(p,t,m):
    src=lookup[p,m,t]
    b=lookup[p,'baseline',t]
    return dict(**src,
        accuracy_change_pp=delta(src,b,'mean_duration_accuracy_pct'),
        mae_change_seconds=delta(src,b,'mae_seconds'),
        f1_change=delta(src,b,'mean_f1'),
        net_fewer_failures=int(src['fixed_retained'])-int(src['new_failures_retained']),
        duration_unscored_retained=int(src['retained'])-int(src['duration_scored']),
        timing_unscored_retained=int(src['retained'])-int(src['timing_scored']))
data={p:[item(p,t,m) for t in settings for m in methods] for p in ps}
for name,rr in [('overall',data['All']),('per_participant',[r for p in ps[1:] for r in data[p]])]:
    with (D/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=DictWriter(f,fieldnames=list(rr[0]));w.writeheader();w.writerows(rr)
headers=['Retention','Method','Kept','Flags','Dur. n','Accuracy','Δ pp','MAE (s)','F1 n','Mean F1','Below 80%','Fixed','New','Net fewer']
widths=[14,15,9,8,10,13,10,12,9,11,12,9,9,12]
def cells(r):
    return [settings[r['setting']],r['variant'].capitalize(),int(r['retained']),int(r['flagged']),int(r['duration_scored']),
        v(r,'mean_duration_accuracy_pct'),r['accuracy_change_pp'],v(r,'mae_seconds'),int(r['timing_scored']),v(r,'mean_f1'),
        int(r['below_80_retained']),int(r['fixed_retained']),int(r['new_failures_retained']),r['net_fewer_failures']]
def title(p):return 'All participants' if p=='All' else p
def subtitle(p):
    b=data[p][0]
    return f"{b['total']} recordings   /   {b['duration_scored']} workbook totals   /   {b['timing_scored']} timing references   /   {b['below_80_retained']} below 80% at baseline"
notes=[
    ('Retention','Each target applies to all 221 recordings together. All four methods keep exactly the same recordings at each setting.'),
    ('Methods','Baseline uses the original target. Recovery adds non-target windows at cosine ≥0.41. Removal drops target windows at ≤0.21. Combined applies both.'),
    ('Duration','Accuracy and speaking-time MAE use the retained workbook “new labelling” totals (Dur. n). Accuracy averages 100 × shorter / longer duration per recording.'),
    ('Timing','F1 uses retained, unambiguous new_label timing references (F1 n). The shared opening is included. Each mean excludes missing scores.'),
    ('Changes','Δ pp is the mean accuracy change in percentage points from the baseline at the same retention. Below 80% counts retained recordings under that cutoff.'),
    ('Failures','Fixed counts scores moving from below 80% to at least 80%. New counts the reverse. Net fewer equals fixed minus new. All three compare retained recordings only.')]
def celltext(j,x):
    if x is None:return '—'
    if j==6:return '0.00' if abs(x)<.005 else f'{x:+.2f}'
    if j==5:return f'{x:.2f}%'
    if j==7:return f'{x:.2f}'
    if j==9:return f'{x:.3f}'
    if j==13 and x>0:return f'+{x}'
    return str(x)
def mark(j,x):
    if x is None:return ''
    if j in (6,13) and abs(x)>.00499:return 'positive' if x>0 else 'negative'
    return ''
html=['''<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>CAM++ segment verification</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{color-scheme:light;--ink:#142f43;--accent:#006960}
body{font:15px/1.5 "Segoe UI",system-ui,sans-serif;color:var(--ink);margin:0;background:#f3f6f8}
main{max-width:1450px;margin:auto;padding:24px 3vw}
header{border-top:5px solid var(--accent);padding:18px 0}
h1{font-size:clamp(27px,3vw,37px);letter-spacing:-.02em;line-height:1.2;margin:5px 0 13px}
h2{font-size:22px;margin:0 0 4px}p{margin:0 0 12px} .label{font-size:12px;letter-spacing:.095em;color:var(--accent);font-weight:bold;text-transform:uppercase}
nav{display:flex;gap:12px;align-items:center;flex-wrap:wrap}nav label{font-weight:650}
select{font:inherit;color:inherit;border:1px solid #8ba3ad;padding:7px 12px;background:white;border-radius:4px}
a{color:#005c85}section,aside{margin-top:5px;padding:20px;background:white;border:1px solid #d7e0e5;border-radius:7px}
aside{margin-top:18px}aside p{margin:8px 0;color:#3e5565}aside b{color:var(--ink)}
.scroller{overflow-x:auto}
table{font-variant-numeric:tabular-nums;border-collapse:separate;border-spacing:0;width:100%;font-size:14px;white-space:nowrap}
td,th{text-align:right;padding:8px 10px;border-bottom:1px solid #e1e9ec}
td:first-child,td:nth-child(2),th:first-child,th:nth-child(2){text-align:left}
td:first-child{font-weight:650;color:var(--accent)}
th{background:var(--ink);color:white}tr:nth-child(8n+5),tr:nth-child(8n+6),tr:nth-child(8n+7),tr:nth-child(8n+8){background:#eef6f6}
tr:nth-child(4n+1) td{border-top:1px solid #b6c8d2}
td:nth-child(6),td:nth-child(11){font-weight:650}tbody tr:hover{background:#fff4df}
.positive{color:#086554;font-weight:bold}.negative{color:#aa382e;font-weight:bold}
footer{margin:18px 0;color:#426176;font-size:13px}
@media print{@page{size:landscape;margin:9mm}body{background:white;font-size:10px}main,section,aside{padding:0;border:none}nav,footer{display:none}header{padding:6px 0}table{font-size:9px}th,td{padding:4px 6px}th{color:black;background:#e1ebed}aside p{margin:4px 0}h1{font-size:20px}h2{font-size:15px}}
</style></head><body><main><header>
<div class="label">Segment verification &nbsp; / &nbsp; 2311e25 &nbsp; / &nbsp; RTX 2080</div>
<h1>CAM++ edits to target-speaker timelines</h1>
<nav><label for="pa">Show results for</label><select id="pa">''']
html.extend(f'<option value="{p}">{title(p)}</option>' for p in ps)
html.append('''</select><a href="segment_report.xlsx">Excel workbook</a><a href="overall.csv">Overall CSV</a><a href="per_participant.csv">Participant CSV</a></nav></header>''')
for p in ps:
    html.append(f'<section id="{p}"><h2>{title(p)}</h2><p>{subtitle(p)}</p><div class="scroller"><table><thead><tr>')
    html.extend(f'<th scope="col">{h}</th>' for h in headers)
    html.append('</tr></thead><tbody>')
    for r in data[p]:
        html.append('<tr>'+''.join(f'<td class="{mark(j,x)}">{celltext(j,x)}</td>' for j,x in enumerate(cells(r)))+'</tr>')
    html.append('</tbody></table></div></section>')
html.append('<aside><h2>Reading the results</h2>'+''.join(f'<p><b>{k}</b> &nbsp; {escape(vv)}</p>' for k,vv in notes)+'</aside>')
html.append('''<footer>Timeline-disagreement gates from the original study &nbsp; / &nbsp; Segment decisions frozen before evaluation</footer>
<script>
const pick=document.getElementById('pa');
function activate(){const id=location.hash.substring(1);pick.value=Array.from(pick.options).some(o=>o.value===id)?id:'All';
document.querySelectorAll('section').forEach(s=>s.hidden=(s.id!==pick.value))}
pick.addEventListener('change',()=>{history.replaceState(null,'','#'+pick.value);activate()});
window.addEventListener('hashchange',activate);activate()
</script></main></body></html>''')
(D/'report.html').write_text('\n'.join(html),encoding='utf-8')
book=Workbook()
book.remove(book.active)
ink='153347';teal='00695F';muted='405F70';light='EDF5F6';white='FFFFFF'
def style(c,bg=white,fg=ink,font=10,bold=False,align='left',wrap=False):
    c.font=Font(name='Calibri',size=font,bold=bold,color=fg)
    c.fill=PatternFill('solid',fgColor=bg)
    c.alignment=Alignment(horizontal=align,vertical='center',wrap_text=wrap,indent=1)
def span(ws,i,a,b,text,bg=white,fg=ink,fs=11,bold=False,height=25,wrap=False):
    if b>a:ws.merge_cells(start_row=i,end_row=i,start_column=a,end_column=b)
    c=ws.cell(row=i,column=a,value=text)
    style(c,bg,fg,fs,bold,wrap=wrap)
    ws.row_dimensions[i].height=height
    return c
def link(c,tab):
    c.hyperlink=Hyperlink(ref=c.coordinate,location="'"+tab+"'!A1",display=str(c.value))
def page(ws,end,cols):
    ws.sheet_view.showGridLines=False
    ws.sheet_view.zoomScale=85
    ws.sheet_properties.pageSetUpPr=PageSetupProperties(fitToPage=True)
    ws.page_setup.orientation='landscape'
    ws.page_setup.paperSize=ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=1
    ws.print_area=f'A1:{get_column_letter(cols)}{end}'
    ws.page_margins=PageMargins(left=.25,right=.25,top=.3,bottom=.3,header=.15,footer=.15)
    ws.sheet_properties.tabColor=teal if ws.title in ('Index','All') else '83A4B8'
    ws.oddFooter.left.text='CAM++ segment verification    /    2311e25'
    ws.oddFooter.right.text='&P'
ix=book.create_sheet('Index')
page(ix,25,10)
for j,w in enumerate([18,15,13,15,14,16,16,15,13,15],1):ix.column_dimensions[get_column_letter(j)].width=w
span(ix,1,1,10,'CAM++   /   SEGMENT VERIFICATION                                  STUDY RUN   2311e25',teal,white,11,True,25)
span(ix,2,1,10,'Ungated results by participant',ink,white,19,True,39)
span(ix,3,1,10,'Select a participant to see every method and retention target. Accuracy uses workbook totals. F1 uses timing references.',light,ink,11,False,26)
for col,h in enumerate(['Open report','Recordings','Dur. n','F1 n','Baseline','Recovery','Removal','Combined','Low before','Low combined'],1):
    style(ix.cell(5,col,h),ink,white,10,True,'left' if col==1 else 'right',True)
ix.row_dimensions[5].height=30
ix.freeze_panes='B6'
for idx,p in enumerate(ps):
    ws=book.create_sheet(p)
    page(ws,30,14)
    for col,width in enumerate(widths,1):ws.column_dimensions[get_column_letter(col)].width=width
    b=data[p][0]
    ixrow=[p,int(b['total']),int(b['duration_scored']),int(b['timing_scored']),*[v(r,'mean_duration_accuracy_pct') for r in data[p][:4]],int(b['below_80_retained']),int(data[p][3]['below_80_retained'])]
    for j,x in enumerate(ixrow,1):
        c=ix.cell(6+idx,j,x)
        style(c,light if idx%2==0 else white,teal if j==1 else ink,11,idx==0 or j==1,'left' if j==1 else 'right')
        if j==1:link(c,p)
        if 5<=j<=8:c.number_format='0.00"%"'
    ix.row_dimensions[6+idx].height=23
    span(ws,1,1,12,'CAM++   /   SEGMENT VERIFICATION                                  STUDY RUN   2311e25',teal,white,11,True,25)
    link(span(ws,1,13,14,'Back to index',ink,white,10,True,25),'Index')
    span(ws,2,1,14,title(p)+'    /    Retained recordings',ink,white,19,True,36)
    span(ws,3,1,14,subtitle(p),light,ink,12,False,26)
    for j,h in enumerate(headers,1):
        style(ws.cell(5,j,h),ink,white,10,True,'left' if j<=2 else 'right',True)
    ws.row_dimensions[5].height=30
    ws.freeze_panes='C6'
    for i,r in enumerate(data[p],6):
        ws.row_dimensions[i].height=23
        for j,x in enumerate(cells(r),1):
            c=ws.cell(i,j,x if x is not None else '—')
            fg={'positive':'087260','negative':'A3302D','':teal if j==1 else ink}[mark(j-1,x)]
            style(c,(light if (i-6)//4%2 else ('F7FAFC' if i%2 else white)),fg,11,j in (1,6,11,14),'left' if j<=2 else 'right')
            if (i-6)%4==0:c.border=Border(top=Side(style='thin',color='AEC2CE'))
            if j in (6,7,8,10,14):
                c.number_format={6:'0.00"%"',7:'+0.00;-0.00;0.00',8:'0.00',10:'0.000',14:'+0;-0;0'}[j]
    span(ws,23,1,14,'Reading this table',teal,white,11,True,22)
    for i,(k,desc) in enumerate(notes,24):
        span(ws,i,1,2,k,light,teal,10,True,26)
        span(ws,i,3,14,desc,'F7FAFC',muted,10,False,26,True)
span(ix,25,1,10,'Low counts duration accuracy below 80%. All four accuracy columns show means over the same available workbook references.',light,muted,10,False,27,True)
book.active=1
book.properties.title='CAM++ segment verification on the original study gates'
book.properties.creator='Study analysis'
path=D/'segment_report.xlsx'
book.save(path)
with zipfile.ZipFile(path) as f:assert f.testzip() is None
a=load_workbook(path,data_only=True)
assert a.sheetnames==['Index',*ps]
for p in ps:
    for i,r in enumerate(data[p],6):
        for j,x in enumerate(cells(r),1):
            got=a[p].cell(i,j).value
            if x is None:assert got=='—'
            elif isinstance(x,(int,float)):assert math.isclose(x,got,abs_tol=1e-9)
            else:assert got==x
a.close()
assert (D/'report.html').read_text(encoding='utf-8').count('<section id=')==19
print('Verified 304 rows across 19 HTML views and 19 Excel reports plus the index.')
