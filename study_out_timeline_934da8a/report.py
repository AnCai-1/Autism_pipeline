"""Tabulate frozen results. Run with the existing study venv after verify_study.py evaluate."""
import base64, csv, html, json, math, statistics, hashlib, os, sys
from pathlib import Path
from collections import Counter

D=Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR",str(D.parent / ".tmp" / "mpl-study"))
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import PercentFormatter

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def dump(file, rows, cols=None):
    with (D/file).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols or list(rows[0]),extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

def key(r): return (r["participant"],r["recording_id"])
def idx(rows):
    data={key(r):r for r in rows}
    assert len(data)==len(rows)==221
    return data

def num(x):
    if x is None or x=="": return None
    v=float(x)
    assert math.isfinite(v)
    return v

def same(a,b):
    if a is None or b is None: return a is b
    return math.isclose(float(a),float(b),abs_tol=1e-10,rel_tol=1e-10)

def avg(rows,k):
    vals=[r[k] for r in rows if r[k] is not None]
    return statistics.mean(vals) if vals else None

def pct(a,b): return 100*a/b if b else None
def diff(a,b): return a-b if a is not None and b is not None else None
def setting(t): return f"{t}%" if t else "Ungated"
def method(t): return f"keep_{t}" if t else "ungated"
def kept(r,t): return not t or r[method(t)]
def pa_num(name): return int(name[2:])
def islow(r): return r["acc"] is not None and r["acc"]<80
def isgood(r): return r["acc"] is not None and r["acc"]>=80

times=(90,80,60)
methods=("Three-gate","Timeline disagreement")
pa_names=[r["participant"] for r in read(D/"inventory.csv")]
assert len(pa_names)==18
cuts={int(r["target_pct"]):r for r in read(D/"thresholds.csv")}
audit=json.loads((D/"audit.json").read_text())
assert all(hashlib.sha256((D/k).read_bytes()).hexdigest()==v for k,v in audit["decision_sha256"].items())
def load(folder):
    pred=idx(read(folder/"recordings.csv"))
    ev=idx(read(folder/"evaluated_recordings.csv"))
    assert pred.keys()==ev.keys()
    rows=[]
    for k,e in ev.items():
        p=pred[k]
        r=dict(participant=k[0],recording_id=k[1],status=p["status"],
               risk=num(p.get("model_timeline_gap")),rank=num(p["risk_rank"]),
               target=num(e["target_seconds"]),ref=num(e["ref_main_sec"]),f1=num(e["f1"]),
               mae=num(e["abs_speaking_time_error_sec"]),acc=num(e["duration_accuracy_pct"]),
               unscored_reason=e["unscored_reason"])
        for t in times:
            col=method(t)
            assert p[col]==e[col] and e[col] in ("True","False")
            r[col]=e[col]=="True"
        assert r["keep_90"]>=r["keep_80"]>=r["keep_60"]
        if r["acc"] is not None:
            assert r["ref"] is not None and r["target"] is not None
            assert same(r["acc"],100*min(r["ref"],r["target"])/max(r["ref"],r["target"]))
            assert same(r["mae"],abs(r["ref"]-r["target"]))
            assert r["f1"] is not None and 0<=r["f1"]<=1+1e-9
        else:
            r["unscored_reason"]=r["unscored_reason"] or "Undefined duration accuracy"
        rows.append(r)
    return sorted(rows,key=lambda r:(pa_num(r["participant"]),r["recording_id"]))

def summarize(rows,t):
    chosen=[r for r in rows if kept(r,t)]
    flagged=[r for r in rows if not kept(r,t)]
    sc=[r for r in chosen if r["acc"] is not None]
    low=sum(map(islow,rows))
    caught=sum(map(islow,flagged))
    fp=sum(map(isgood,flagged))
    good=sum(map(isgood,rows))
    entry=dict(setting=setting(t),total=len(rows),retained=len(chosen),flagged=len(flagged),scored=len(sc),
               mean_f1=avg(sc,"f1"),speaking_time_mae_s=avg(sc,"mae"),mean_duration_accuracy_pct=avg(sc,"acc"),
               below_80_total=low,caught=caught,missed=low-caught,at_least_80_flagged=fp,
               unscored_flagged=len(flagged)-caught-fp,precision_pct=pct(caught,caught+fp),recall_pct=pct(caught,low),
               unscored_retained=len(chosen)-len(sc),at_least_80_retained=good-fp,
               reliable_retention_pct=pct(good-fp,good),filtered_pct=pct(len(flagged),len(rows)),
               below_80_share_retained_pct=pct(low-caught,len(sc)),actual_retention_pct=pct(len(chosen),len(rows)))
    assert entry["missed"]+entry["at_least_80_retained"]==entry["scored"]
    return entry

def validate(rows,folder):
    summary={(r["participant"],r["method"]):r for r in read(folder/"comparison.csv")}
    failure={(r["participant"],r["method"]):r for r in read(folder/"accuracy_screening.csv")}
    result={}
    for pa in ["All"]+pa_names:
        g=[r for r in rows if pa=="All" or r["participant"]==pa]
        for t in (0,*times):
            a=summarize(g,t)
            result[pa,t]=a
            s,f=summary[pa,method(t)],failure[pa,method(t)]
            assert num(f["accuracy_floor"])==80 and int(f["accuracy_scored"])==sum(r["acc"] is not None for r in g)
            for k,col in dict(total="total",retained="retained",scored="timing_labels_scored",mean_f1="mean_f1",
                              speaking_time_mae_s="mean_abs_speaking_time_error_sec",
                              mean_duration_accuracy_pct="mean_duration_accuracy_pct").items():
                assert same(a[k],num(s[col])),(pa,t,k,a[k],s[col])
            for k,col in dict(flagged="flagged",below_80_total="below_floor_total",caught="below_floor_caught",
                              missed="below_floor_missed",at_least_80_flagged="at_or_above_floor_flagged",
                              unscored_flagged="unscored_flagged").items():
                assert a[k]==int(f[col])
    return result

old=load(D/"previous")
new=load(D)
for a,b in zip(old,new):
    assert key(a)==key(b) and all(a[k]==b[k] for k in ("status","f1","mae","target","ref","acc","unscored_reason"))
    assert (a["rank"] is None)==(b["rank"] is None)==(b["risk"] is None)
stats=[validate(data,d) for data,d in [(old,D/"previous"),(new,D)]]
overall=[stats[1]["All",t] for t in (0,*times)]
failures=overall
assert stats[0]["All",0]==overall[0]
per_pa=[]
for pa in pa_names:
    a,b=stats[1][pa,0],stats[1][pa,80]
    per_pa.append(dict(PA=pa,total=a["total"],retained=b["retained"],flagged=b["flagged"],filtered_pct=b["filtered_pct"],
            below_80_before=a["below_80_total"],below_80_caught=b["caught"],
            f1_before=a["mean_f1"],f1_after=b["mean_f1"],mae_before_s=a["speaking_time_mae_s"],
            mae_after_s=b["speaking_time_mae_s"],accuracy_before_pct=a["mean_duration_accuracy_pct"],
            accuracy_after_pct=b["mean_duration_accuracy_pct"],scored_before=a["scored"],scored_after=b["scored"],
            unscored_before=a["unscored_retained"],unscored_retained=b["unscored_retained"],unscored_flagged=b["unscored_flagged"]))
paired=[]
deltas=[]
for t in times:
    x,y=(s["All",t] for s in stats)
    assert x["retained"]==y["retained"] and x["flagged"]==y["flagged"]
    for name,z in zip(methods,(x,y)):
        paired.append(dict(method=name,**z))
    newly=[b for a,b in zip(old,new) if kept(a,t) and not kept(b,t)]
    released=[b for a,b in zip(old,new) if not kept(a,t) and kept(b,t)]
    assert len(newly)==len(released)
    delta=dict(setting=setting(t),flagged_by_both=y["flagged"]-len(newly),
               only_timeline=len(newly),only_three_gate=len(released),
               below_80_only_timeline=sum(map(islow,newly)),below_80_only_three_gate=sum(map(islow,released)))
    delta.update({"delta_"+k:diff(y[k],x[k]) for k in ("caught","missed","at_least_80_flagged","unscored_flagged",
                "scored","mean_f1","speaking_time_mae_s","mean_duration_accuracy_pct","precision_pct","recall_pct")})
    deltas.append(delta)
dump("table1_overall.csv",overall)
dump("table2_failure_detection.csv",failures,"setting flagged caught missed at_least_80_flagged unscored_flagged precision_pct recall_pct below_80_total".split())
dump("table3_participant_80.csv",per_pa)
dump("previous_vs_updated.csv",paired)
dump("method_differences.csv",deltas)
dump("participant_all_targets.csv",[dict(participant=pa,**stats[1][pa,t]) for pa in pa_names for t in (0,*times)])
joined=[]
for a,b in zip(old,new):
    r=dict(participant=b["participant"],recording_id=b["recording_id"],status=b["status"],model_timeline_gap=b["risk"],
           timeline_rank=b["rank"],three_gate_rank=a["rank"],duration_accuracy_pct=b["acc"],f1=b["f1"],
           speaking_time_abs_error_s=b["mae"],target_seconds=b["target"],ref_main_sec=b["ref"],
           accuracy_group="Below 80%" if islow(b) else "At least 80%" if isgood(b) else "Unscored",
           unscored_reason=b["unscored_reason"])
    for t in times:
        for name,src in [("three_gate",a),("timeline",b)]:
            r[f"{name}_keep_{t}"]=kept(src,t)
    joined.append(r)
dump("matched_recordings.csv",joined)
dump("unscored_recordings.csv",[r for r in joined if r["accuracy_group"]=="Unscored"],list(joined[0]))
print("All summary cells and 221 matched rows verified.")
print("Unscored",Counter((r["participant"],r["unscored_reason"]) for r in new if r["acc"] is None))
for x in overall: print(x)
for x in paired[::2]: print(x)

BLUE="#146ABB"
ORANGE="#E5721A"
INK="#112E45"
SUB="#4C6576"
GRID="#DFE8EB"
ACC="#723E76"
mpl.rcParams.update({"font.family":"DejaVu Sans","font.size":11,"axes.spines.top":False,"axes.spines.right":False,
                     "text.color":INK,"axes.labelcolor":INK,"axes.edgecolor":GRID,"xtick.color":SUB,"ytick.color":SUB,
                     "axes.titleweight":"bold","axes.titlecolor":INK,"figure.facecolor":"white","savefig.facecolor":"white",
                     "xtick.major.size":0,"ytick.major.size":0})
plots=D/"plots"
plots.mkdir(exist_ok=True)
def heading(fig,t,label,sub,y=.955):
    fig.text(.065,y,"TARGET-SPEAKER DURATION     /     POOLED RANKING     /     "+str(t)+"% RETENTION TARGET",
             color=BLUE,weight="bold",size=10,va="top")
    fig.text(.065,y-.043,label,weight="bold",size=21,va="top")
    fig.text(.065,y-.101,sub,fontsize=11.5,color=SUB,va="top")

def finish(fig,stem):
    fig.savefig(plots/(stem+".png"),dpi=165)
    fig.savefig(plots/(stem+".pdf"),metadata={"Title":stem.replace("_"," ").title()})
    plt.close(fig)

def riskplot(t):
    f=stats[1]["All",t]
    cutoff=float(cuts[t]["max_retained_risk"])
    thresh=f"{cutoff:.4f}"
    fig=plt.figure(figsize=(12.1,8.25))
    heading(fig,t,"Timeline disagreement and duration accuracy",
            f"{len(new)} recordings   /   {sum(x['acc'] is not None for x in new)} scored   /   {sum(x['acc'] is None for x in new)} unscored")
    ax=fig.add_axes([.126,.163,.823,.562])
    x0=max(0,math.floor(min(r["risk"] for r in new if r["risk"] is not None)*10)/10-.035)
    xw=1-x0
    na_risk=1+.092*xw
    na_y=-10
    ax.set_xlim(x0,1+.16*xw)
    ax.set_ylim(-16,104)
    ax.set_yticks([na_y]+list(range(0,101,20)),["Unscored"]+[f"{i}%" for i in range(0,101,20)])
    step=.1 if xw<.88 else .2
    ticks=[x for x in np.arange(0,1.001,step) if x>=x0]
    ax.set_xticks(ticks+[na_risk],[f"{x:.1f}" for x in ticks]+["No rank"])
    ax.set_axisbelow(True)
    ax.grid(True,color=GRID,lw=.75)
    ax.axhspan(-16,-4,facecolor="#F3F6F7",zorder=1.5)
    ax.axvspan(1+.026*xw,1+.16*xw,facecolor="#F3F6F7",zorder=1.5)
    ax.axhline(80,color=ACC,ls=(0,(5,3)),lw=1.55,zorder=2)
    ax.axvline(cutoff,color=INK,ls=(0,(3,2)),lw=1.45,zorder=2)
    ax.set_ylabel("Duration accuracy",labelpad=10,fontsize=12)
    ax.set_xlabel("Timeline disagreement score     /     Higher scores indicate greater risk",labelpad=12)
    ax.tick_params(pad=7)
    for keep,clr in [(True,BLUE),(False,ORANGE)]:
        group=[r for r in new if kept(r,t)==keep]
        xs=[r["risk"] if r["risk"] is not None else na_risk for r in group]
        ys=[r["acc"] if r["acc"] is not None else na_y for r in group]
        ax.scatter(xs,ys,s=48,c=clr,alpha=.83,edgecolor="white",lw=.65,zorder=4)
    handles=[Line2D([],[],marker="o",markersize=8,ls="",color=c,label=f"{lab}  {n}") for c,lab,n in
             [(BLUE,"Retained",f["retained"]),(ORANGE,"Flagged",f["flagged"])]]
    handles.extend([Line2D([],[],lw=1.5,ls="--",color=ACC,label="80% accuracy"),
                    Line2D([],[],lw=1.5,ls="--",color=INK,label=f"Last retained risk  {thresh}")])
    fig.legend(handles=handles,loc="upper left",bbox_to_anchor=(.06,.795),ncols=4,fontsize=11,frameon=False,columnspacing=2.5,handletextpad=.65)
    fig.text(.065,.036,"The shaded margins show missing scores and the automatic flag. Their positions on the missing axis have no numeric value.",
             va="bottom",color=SUB,fontsize=9.5)
    finish(fig,f"risk_vs_accuracy_{t}")

def paplot(t):
    fig=plt.figure(figsize=(10.6,10))
    f=stats[1]["All",t]
    heading(fig,t,"Share flagged by participant",
            f"{f['flagged']} of {f['total']} recordings flagged ({f['filtered_pct']:.1f}%) across all participants. The budget is shared across PAs.",y=.966)
    rows=[stats[1][p,t] for p in pa_names]
    flagged=np.array([z["filtered_pct"] for z in rows])
    ypos=np.arange(len(pa_names))
    ax=fig.add_axes([.131,.106,.657,.665])
    ax.set_axisbelow(True)
    ax.grid(axis="x",color=GRID,linewidth=.75)
    ax.barh(ypos,flagged,height=.61,color=ORANGE)
    ax.barh(ypos,100-flagged,left=flagged,height=.61,color=BLUE)
    ax.set_yticks(ypos,pa_names)
    ax.set_xticks(range(0,101,20))
    ax.xaxis.set_major_formatter(PercentFormatter(100,0))
    ax.set_xlim(0,100)
    ax.set_ylim(len(rows)-.45,-.55)
    ax.tick_params(pad=8)
    for s in ax.spines.values(): s.set_visible(False)
    for y,r in enumerate(rows):
        ax.text(114,y,f"{r['filtered_pct']:.1f}%",va="center",ha="right",weight="bold",fontsize=10.5)
        ax.text(127,y,f"{r['flagged']} / {r['total']}",va="center",ha="right",fontsize=10.5,color=SUB)
    ax.text(114,-.95,"Flagged",va="center",ha="right",weight="bold",fontsize=9.5,color=SUB)
    ax.text(127,-.95,"n / total",va="center",ha="right",weight="bold",fontsize=9.5,color=SUB)
    fig.legend(handles=[Patch(color=ORANGE,label="Flagged"),Patch(color=BLUE,label="Retained")],
               loc="upper left",bbox_to_anchor=(.064,.817),ncols=2,frameon=False)
    fig.text(.065,.033,"Percentages include all recordings for that PA, including unscored and automatically flagged recordings.",fontsize=10,color=SUB)
    finish(fig,f"filtered_by_pa_{t}")

for t in times:
    riskplot(t)
    paplot(t)

def escape(x):return html.escape(str(x),quote=True)
def fmt(v,k):
    if v is None: return "—"
    if k.endswith("pct"): return f"{v:.1f}%"
    if "f1" in k: return f"{v:.3f}"
    if k.endswith("_s"): return f"{v:.1f}"
    return escape(v)
def table(rows,headers,highlight=None):
    s='<div class="tbl"><table><thead><tr>'+''.join('<th scope="col">'+escape(label)+'</th>' for label in headers.values())+'</tr></thead><tbody>'
    for r in rows:
        s+='<tr'+(' class="em"' if highlight and highlight(r) else '')+'>'
        for i,k in enumerate(headers):
            val=fmt(r[k],k)
            s+=(f'<th scope="row">{val}</th>' if not i else f'<td>{val}</td>')
        s+='</tr>'
    return s+'</tbody></table></div>'
def embedded(stem,description):
    data=base64.b64encode((plots/(stem+".png")).read_bytes()).decode()
    return f'<img alt="{escape(description)}" src="data:image/png;base64,{data}">'
def highlight(r):return r["setting"]=="80%"
h1=dict(setting="Gating setting",total="Total recordings",retained="Retained",flagged="Flagged",scored="Scored",
        mean_f1="Mean F1",speaking_time_mae_s="MAE (s)",mean_duration_accuracy_pct="Mean duration accuracy")
h2=dict(setting="Gating setting",flagged="Flagged",caught="Below 80% caught",missed="Below 80% missed",
        at_least_80_flagged="At least 80% flagged",unscored_flagged="Unscored flagged",precision_pct="Precision",recall_pct="Recall")
h3=dict(PA="PA",total="Total",retained="Kept",flagged="Flagged",filtered_pct="Filtered",below_80_before="Below 80% before",
        below_80_caught="Below 80% caught",f1_before="F1 before",f1_after="F1 after",mae_before_s="MAE before (s)",
        mae_after_s="MAE after (s)",accuracy_before_pct="Accuracy before",accuracy_after_pct="Accuracy after")
h4=dict(setting="Target",method="Method",retained="Retained",flagged="Flagged",scored="Scored",caught="Caught",missed="Missed",
        at_least_80_flagged="At least 80% flagged",unscored_flagged="Unscored flagged",precision_pct="Precision",recall_pct="Recall",
        mean_f1="F1",speaking_time_mae_s="MAE (s)",mean_duration_accuracy_pct="Accuracy")
a=overall[0]
b=overall[2]
prev=stats[0]["All",80]
d=deltas[1]
scored=a["scored"]
low=a["below_80_total"]
good=scored-low
un=a["unscored_retained"]
na=next(x for x in new if x["rank"] is None)
reason_counts=Counter((r["participant"],r["unscored_reason"]) for r in new if r["acc"] is None)
untext=" ".join(f"{escape(p)} has {n} unscored ({escape(reason)})." for (p,reason),n in reason_counts.items()) or "All recordings were scored."
from reference_check import check_unscored
supp=check_unscored(old,new,summarize,methods,dump,key,idx)
altbefore,altprev,altnew=supp[0],supp[2],supp[6]
untext="The evaluator found 35 unmatched names, five ambiguous matches and two marker files with unpaired endpoints. The reference check below examines six recoverable cases separately."
charts=""
for t in (80,90,60):
    z=stats[1]["All",t]
    cut=cuts[t]
    tie=" The repository’s deterministic tie break separates recordings at this boundary." if cut["tied_at_boundary"]=="True" else ""
    charts+=f'''<section class="panel" id="t{t}" data-t="{t}"><h3>{t}% target</h3>
    <p>Risk rank 1 to {z["retained"]} retained. The highest retained risk was {float(cut["max_retained_risk"]):.6f} and the lowest ranked risk flagged was {float(cut["min_flagged_risk"]):.6f}.{tie}
    The gate retained {z["at_least_80_retained"]} of {good} recordings at or above 80% accuracy ({z["reliable_retention_pct"]:.1f}%) and flagged {z["caught"]} of {low} below it.</p>
    <div class="figs">{embedded(f"risk_vs_accuracy_{t}", f"Actual duration accuracy by risk at {t}% retention")}{embedded(f"filtered_by_pa_{t}", f"Flagged percentage per participant at {t}% retention")}</div></section>'''
report=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Target-speaker duration | Pooled gating study</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#112e45;background:#fff;font:16px/1.5 "Segoe UI",Arial,sans-serif}}
main{{margin:0 auto;max-width:1480px;padding:34px 4% 56px}}header{{border-top:6px solid #146abb;padding-top:22px}}
.kicker{{font-size:12px;letter-spacing:.16em;color:#146abb;font-weight:700;text-transform:uppercase}}
h1,h2,h3{{line-height:1.16;margin:0 0 12px}}h1{{font-size:clamp(32px,4vw,52px);letter-spacing:-.035em;margin-top:12px}}
h2{{font-size:24px;margin-top:36px}}h3{{font-size:19px;margin-top:24px}}
p{{max-width:1040px;margin:8px 0 16px}}.note,footer{{color:#4c6576;font-size:14px}}.lead{{font-size:19px}}
.tbl{{overflow:auto;margin:16px 0 10px}}table{{font-size:14px;width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse}}
th,td{{padding:10px 9px;border-bottom:1px solid #d9e4e9;text-align:right;line-height:1.32}}
thead{{color:#fff;background:#173e58}}th:first-child,td:first-child{{text-align:left;white-space:nowrap}}tbody tr:nth-child(even){{background:#f5f8fa}}
tbody tr.em{{background:#e4f2fc}}tbody tr:hover{{background:#faf0db}}tbody th{{color:#115c9c}}
button{{border:1px solid #a8c5d6;color:#11466b;background:white;font:inherit;font-weight:600;padding:7px 18px;cursor:pointer;border-radius:6px;margin-right:6px}}
[aria-pressed=true]{{color:white;background:#146abb;border-color:#146abb}}
.figs{{display:grid;grid-template-columns:1.16fr 1fr;gap:14px;align-items:start}}img{{width:100%;height:auto;border:1px solid #d9e4e9}}
footer{{border-top:2px solid #d9e4e9;margin-top:30px;padding-top:16px}}
@media(max-width:1000px){{.figs{{grid-template-columns:1fr}} .tbl{{font-size:13px}}}}
@media print{{@page{{size:A4 landscape;margin:12mm}}body{{font-size:11pt}}main{{max-width:none;padding:0}}table{{font-size:9pt}}td,th{{padding:5px 6px}}
.tbl{{overflow:visible}}tr,img{{break-inside:avoid}}button{{display:none}}.panel,.panel[hidden]{{display:block!important;break-before:page}}
.figs{{grid-template-columns:1.16fr 1fr}}h2,h3{{break-after:avoid}}*{{print-color-adjust:exact}}}}
</style></head><body><main><header><div class="kicker">Autism study &nbsp; / &nbsp; Audio-only screening &nbsp; / &nbsp; 14 Dec 2026</div>
<h1>Screening target-speaker duration predictions</h1>
<p class="lead">At the 80% retention target, timeline disagreement flagged <b>{b["caught"]} of {low}</b> low-accuracy recordings and kept <b>{b["at_least_80_retained"]} of {good}</b> reliable recordings. The three-gate method caught {prev["caught"]} while also flagging {b["flagged"]} recordings.</p>
<p>All 221 expected originals were available across 18 participants ({sum(float(q["hours"]) for q in read(D/"inventory.csv")):.1f} audio hours). The run excluded seven cleaned PA10 copies. Evaluation yielded {scored} scored recordings and {un} unscored. {untext}</p></header>
<h2>1 &nbsp; Overall performance</h2>
{table(overall,h1,highlight)}
<p class="note">Scored counts include retained recordings with a usable duration reference. F1 is the mean timeline F1 on a 0–1 scale. Speaking-time MAE is the mean absolute error in seconds. Duration accuracy is 100 times the shorter of predicted and reference durations divided by the longer. Each scored recording has equal weight.</p>
<h2>2 &nbsp; Detection of recordings below 80% accuracy</h2>
{table(failures,h2,highlight)}
<p>Precision divides caught failures by scored flags. Recall divides caught failures by all {low} scored failures. Exactly 80% counts as reliable. Unscored flags are excluded from both rates. A dash means the denominator is zero.</p>
<h2>3 &nbsp; Performance by participant at 80% retention</h2>
{table(per_pa,h3)}
<p class="note">Filtered percentages use all originals for that participant. Before and after means use available scores before and after filtering. The pooled ranking allows different review shares across participants.</p>
<h2>4 &nbsp; Matched comparison with the previous three-gate method</h2>
{table(paired,h4,highlight)}
<p>At the 80% target the methods flagged {d["flagged_by_both"]} of the same recordings. The {d["only_timeline"]} flagged only by timeline disagreement included {d["below_80_only_timeline"]} failures. The {d["only_three_gate"]} flagged only by the previous method included {d["below_80_only_three_gate"]} failures.</p>
<p class="note">The two evaluations used identical recording IDs, speaker intervals, reference scores and missing-score rules. The prior 90% setting uses the original saved ranks and the same rounding rule. Both methods shared the ungated baseline.</p>
<h2>Risk and participant plots</h2>
<div id="controls" aria-label="Display retention target"><button data-value="90">90%</button><button data-value="80">80%</button><button data-value="60">60%</button></div>
{charts}
<h2>Supplementary reference check</h2>
<p>The standard evaluation above uses the repository’s original filename rules. Five PA1 recordings have duplicate exports that agree on every interval at 0.1-second precision. For this separate check, the full-precision marker exports were used. One PA11 file has a repeated <code>Timeline_</code> prefix. For all six, every marker’s internal name matched the recording ID. Both methods kept their original decisions.</p>
<p>This adds six scores for a total of 185. There are {altbefore["below_80_total"]} scores below 80%. At the 80% retention target, timeline disagreement caught {altnew["caught"]} and the previous method caught {altprev["caught"]}. Of the remaining 36 unscored recordings, 34 have no matching CSV and two have unpaired markers.</p>
{table([dict(method="Both",**{k:v for k,v in altbefore.items() if k!="method"}),*sorted([r for r in supp if r["setting"]!="Ungated"],key=lambda r: -int(r["setting"].rstrip("%")))],h4,highlight)}
<h2>Interpretation and reproducibility</h2>
<p>Higher risk means less overlap between the predicted target timelines. The score is one minus their overlap divided by the longer predicted speaking time after the common enrollment opening. Evaluation includes the opening. Both rankings were fixed before any scoring. Only <code>new_label</code> folders supplied evaluation references. The 80% accuracy criterion had no role in screening.</p>
<p>The runner ranked 220 recordings across all participants and rounded each retention budget up. One {escape(na["participant"])} recording had no target cluster and was always flagged. It was {"scored using its saved opening prediction" if na["acc"] is not None else "unscored"}. Retention changes the mix of evaluated recordings. It leaves individual speaker predictions unchanged.</p>
<p>These results measure performance on the complete available dataset. No list identifying all 51 pilot recordings was available to isolate a pilot-independent test set.</p>
<footer>Commit {audit["git_commit"][:7]} &nbsp; / &nbsp; NVIDIA GeForce RTX 2080 &nbsp; / &nbsp; PyTorch 2.8.0+cu126 &nbsp; / &nbsp; 221 previous target predictions verified unchanged. The output directory includes per-recording CSVs, decision hashes, full-precision thresholds, and PDF and PNG figures.</footer>
</main><script>
const panels=[...document.querySelectorAll(".panel")], buttons=[...document.querySelectorAll("button")];
function show(t){{panels.forEach(p=>p.hidden=p.dataset.t!==t);buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.value===t)))}}
buttons.forEach(b=>b.addEventListener("click",()=>show(b.dataset.value)));show("80")
</script></body></html>'''
(D/"report.html").write_text(report,encoding="utf-8")
print("Exported report, tables, matched data and six PNG/PDF plot pairs.")



