"""Secondary evaluation of verified duplicate and repeated-prefix references.
The standard evaluator's decision and result files are never edited here.
"""
from pathlib import Path
import csv, json, sys
from collections import Counter
from copy import deepcopy

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from scripts.run_study_gating import canonical,parse_main_timeline_csv,clip_ranges,score_main_timeline

def confirm(r):
    pa,stem=r["participant"],r["recording_id"]
    folder=D.parent/"data"/pa/"new_label"
    paths=sorted(p for p in folder.glob("*.csv") if canonical(canonical(p.stem))==canonical(stem))
    if not paths: return "No matching CSV",None,None
    if r["unscored_reason"].startswith("Reference marker CSV has"):
        return "Unpaired markers",None,None
    if len(paths)==1 and canonical(paths[0].stem)!=canonical(stem):
        ref=paths[0]
        assert ref.stem.casefold().startswith("timeline_timeline_")
        label="Repeated Timeline_ prefix"
    elif len(paths)==2:
        raw,ref=sorted(paths,key=lambda p:len(p.stem))
        assert raw.stem.casefold()==stem.casefold() and ref.stem.casefold()=="timeline_"+stem.casefold()
        assert parse_main_timeline_csv(raw).ranges==[(round(a,1),round(b,1)) for a,b in parse_main_timeline_csv(ref).ranges]
        label="Matching exports at 0.1 s precision"
    else:
        raise ValueError("Unverified reference")
    with ref.open(encoding="utf-8-sig",newline="") as f:
        names={marker["Name"].casefold() for marker in csv.DictReader(f)}
    assert names=={stem.casefold()}
    return label,ref,parse_main_timeline_csv(ref).ranges

def check_unscored(old,new,summarize,methods,dump,key,idx):
    alt=D/"supplement"
    alt.mkdir(exist_ok=True)
    audited=[]
    refs={}
    for r in new:
        if r["acc"] is not None:continue
        reason,path,ranges=confirm(r)
        audited.append(dict(participant=r["participant"],recording_id=r["recording_id"],official_reason=r["unscored_reason"],
                            finding=reason,verified_label=path.name if path else "",supplement_scored=path is not None))
        if path is not None: refs[key(r)]=ranges
    assert len(refs)==6 and len(audited)==42
    dump("supplement/reference_audit.csv",audited)
    frozen=idx(json.loads((D/"decisions.json").read_text())["recordings"])
    updates={}
    for k,ranges in refs.items():
        pred=frozen[k]
        duration=pred["duration_sec"]
        reference=clip_ranges(ranges,0,duration)
        s=score_main_timeline(reference,pred["primary_ranges"],audio_duration_sec=duration)
        assert s["duration_accuracy_pct"] is not None
        updates[k]=dict(ref=s["ref_main_sec"],f1=s["f1"] or 0.0,mae=s["abs_speaking_time_error_sec"],
                        acc=s["duration_accuracy_pct"],unscored_reason="")
    comp=[]
    full=[]
    for method,rows in zip(methods,(old,new)):
        extra=deepcopy(rows)
        for r in extra:
            if key(r) in updates:
                assert r["acc"] is None
                r.update(updates[key(r)])
        assert sum(r["acc"] is not None for r in extra)==185
        for r in extra:
            full.append(dict(method=method,participant=r["participant"],recording_id=r["recording_id"],
                extra_reference=key(r) in updates,status=r["status"],ref_main_sec=r["ref"],target_seconds=r["target"],
                duration_accuracy_pct=r["acc"],f1=r["f1"],abs_speaking_time_error_sec=r["mae"],
                unscored_reason=r["unscored_reason"],**{f"keep_{t}":r[f"keep_{t}"] for t in (90,80,60)}))
        for t in (0,90,80,60):
            comp.append(dict(method=method,**summarize(extra,t)))
    dump("supplement/previous_vs_updated.csv",comp)
    dump("supplement/evaluated_recordings.csv",full)
    print("Reference audit",dict(Counter(x["finding"] for x in audited)))
    return comp
