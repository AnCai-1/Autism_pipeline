from pathlib import Path
import os,csv
D=Path(__file__).resolve().parent
os.environ['MPLCONFIGDIR']=str(D.parent/'.tmp'/'mpl-study')
import matplotlib
matplotlib.use('Agg')
from matplotlib.backends.backend_pdf import PdfPages
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
def read(name):
    with (D/(name+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
paired=read('matched_recordings')
summary=read('previous_vs_updated')
subset=read('participant_all_targets')
cuts=read('thresholds')
blue,orange,navy,dim,grid='#146ABB','#E5721A','#132F44','#496276','#DCE7EF'
plt.rcParams.update({'text.color':navy,'font.size':11,'axes.labelcolor':dim,'xtick.color':dim,'ytick.color':dim,'axes.edgecolor':grid,'xtick.major.size':0,'ytick.major.size':0})
def page(title,kicker):
    fig=plt.figure(figsize=(12,8.5))
    fig.text(.06,.938,'TARGET-SPEAKER DURATION     /     PA1, PA3, PA6 AND PA9     /     '+kicker,weight='bold',color=blue,size=10)
    fig.text(.06,.874,title,fontsize=22,weight='bold')
    return fig
def table(fig,y,title,labels,rows,positions,em):
    fig.text(.06,y,title,size=14,weight='bold')
    y-=.05
    for i,row in enumerate([labels]+rows):
        shade=navy if not i else '#DAEEFC' if i in em else '#F1F6F8' if i%2==1 else '#F9FBFC'
        fig.add_artist(plt.Rectangle((.06,y-.018),.88,.035,fc=shade,ec='none',zorder=-1))
        for j,(x,label) in enumerate(zip(positions,row)):
            fig.text(x,y,label,ha='right' if j else 'left',va='center',weight='bold' if i in em or i==0 else 'normal',size=10.2,color='white' if not i else navy)
        y-=.036
def number(r,col,n=1):return f"{float(r[col]):.{n}f}" if r[col] else '—'
def p(r,col):return number(r,col)+'%' if r[col] else '—'
with PdfPages(D/'four_PA_report.pdf') as pdf:
    fig=page("Screening results for the 51 recordings","POOLED RANKING")
    fig.text(.06,.822,"At 80% retention the new gate caught 6 of 8 known failures and retained 30 of 32 reliable recordings.",size=13)
    fig.text(.06,.785,"All ten flags came from PA3. Two had no score. The other three participants had no recordings flagged.",color=dim)
    data=[[r['retention_target'],r['retained'],r['flagged'],r['scored'],number(r,'mean_f1',3),number(r,'mean_abs_speaking_time_error_sec',2),p(r,'mean_duration_accuracy_pct'),r['below_floor_caught']+' / 8',p(r,'precision_pct'),p(r,'recall_pct')] for r in summary[:4]]
    table(fig,.712,"Timeline disagreement",["Target","Kept","Flagged","Scored","F1","MAE (s)","Accuracy","Caught","Precision","Recall"],data,[.074,.202,.294,.383,.451,.55,.654,.741,.849,.926],[3])
    data=[[r['retention_target']+'   '+('Timeline' if i==0 else 'Three-gate'),r['flagged'],r['below_floor_caught'],r['below_floor_missed'],r['at_or_above_floor_flagged'],r['unscored_flagged'],number(r,'mean_abs_speaking_time_error_sec',2),p(r,'mean_duration_accuracy_pct')] for t in [1,2,3] for i,r in enumerate([summary[t],summary[t+4]])]
    table(fig,.437,'Matched comparison by retention target',["Target and gate","Flagged","Caught","Missed","≥80% flagged","Unscored flags","MAE (s)","Accuracy"],data,[.074,.282,.37,.455,.589,.721,.823,.926],[3,4])
    fig.text(.06,.118,"The same 51 recordings were ranked together using cached audio predictions. Each budget rounds up to the next whole recording.",size=10,color=dim)
    fig.text(.06,.087,"Only new_label files were used for scoring. Of 40 scored recordings, 8 had duration accuracy below 80%. Precision excludes unscored flags.",size=10,color=dim)
    fig.text(.06,.056,"A separate check recovered 5 verified PA1 references. At 80% retention 6 of 9 failures were caught under that check.",size=10,color=dim)
    fig.savefig(D/'overview.png',dpi=118)
    pdf.savefig(fig)
    plt.close(fig)
    for i,t in enumerate((90,80,60)):
        s=summary[i+1]
        cut=float(cuts[i]['highest_retained_risk'])
        fig=page(f'Timeline disagreement at {t}% retention','51 RECORDINGS')
        fig.text(.06,.817,f"{s['retained']} retained   /   {s['flagged']} flagged   /   {s['below_floor_caught']} of 8 failures caught   /   {s['reliable_retained']} of 32 reliable recordings retained",size=13)
        ax=fig.add_axes([.115,.414,.813,.302])
        ax.set_xlim(.065,1.02)
        ax.set_ylim(-18,105)
        ax.set_yticks([-10,0,20,40,60,80,100],['Unscored','0%','20%','40%','60%','80%','100%'])
        ax.set_xticks([i/10 for i in range(1,11)])
        ax.grid(color=grid,linewidth=.7)
        ax.set_axisbelow(True)
        ax.axhspan(-18,-3,color='#F2F6F8')
        ax.axhline(80,color='#783B73',ls='--',lw=1.4)
        ax.axvline(cut,color=navy,ls='--',lw=1.4)
        for state,c in [('True',blue),('False',orange)]:
            q=[r for r in paired if r[f'keep_{t}']==state]
            ax.scatter([float(r['model_timeline_gap']) for r in q],[float(r['duration_accuracy_pct'] or -10) for r in q],color=c,s=53,ec='white',lw=.7,zorder=4)
        ax.set_xlabel("Timeline disagreement score",labelpad=6)
        ax.set_ylabel("Duration accuracy",labelpad=8)
        fig.legend(handles=[Line2D([],[],color=c,ls='',marker='o',label=l) for c,l in [(blue,'Retained'),(orange,'Flagged')]]+[Line2D([],[],color=c,ls='--',label=l) for c,l in [('#783B73','80% accuracy'),(navy,f'Last retained risk  {cut:.4f}')]],loc='center',bbox_to_anchor=(.5,.763),ncols=4,frameon=False)
        fig.text(.06,.294,'Share flagged by participant',size=14,weight='bold')
        ax=fig.add_axes([.115,.098,.66,.16])
        g=[x for x in subset if x['retention_target']==f'{t}%']
        for j,r in enumerate(g):
            v=float(r['filtered_pct'])
            ax.barh(j,v,color=orange,height=.65)
            ax.barh(j,100-v,left=v,color=blue,height=.65)
            ax.text(103,j,f"{v:.1f}%   ({r['flagged']} of {r['total']})",va='center')
        ax.set_yticks(range(4),[r['participant'] for r in g])
        ax.set_ylim(3.5,-.5)
        ax.set_xlim(0,100)
        ax.set_xticks([0,25,50,75,100],['0%','25%','50%','75%','100%'])
        for spine in ax.spines.values():spine.set_visible(False)
        pdf.savefig(fig)
        fig.savefig(D/f'risk_and_filtering_{t}.png',dpi=118)
        plt.close(fig)
