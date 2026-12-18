"""Verify inputs, freeze both audio-only rankings and run the repository evaluator on each."""
from pathlib import Path
import csv, hashlib, sys, subprocess, json, copy, re
from collections import Counter
from datetime import datetime, timezone

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
OLD = ROOT / "study_out_gating"
BASE = OUT / "previous"
sys.path.insert(0, str(ROOT))
from scripts.run_study_gating import discover, rank_recordings, TIMELINE_GAP, RETENTION_TARGETS

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))

def save(p, obj):
    p.write_text(json.dumps(obj, indent=2)+"\n", encoding="utf-8")

def write(p, rows):
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def key(r):
    return (r["participant"], r["recording_id"])

def inventory():
    groups = discover(ROOT / "data")
    counts = Counter()
    for wav in (ROOT / "data").rglob("*.wav"):
        if wav.parent.name.lower() == "cleaned_audio":
            counts[next(p.name.upper() for p in wav.parents if re.fullmatch(r"PA\d+",p.name,re.I))] += 1
    prior = read(OLD / "decisions.json")["recordings"]
    files = {(n,p.stem):p for n,paths in groups.items() for p in paths}
    assert len(groups)==18 and len(files)==len(prior)==221
    assert set(files)==set(map(key,prior))
    originals = []
    for r in prior:
        name,stem = key(r)
        p = files[name,stem]
        sha_saved = read(OLD / "cache-v1" / name / (stem+".prediction.json"))["signature"][0]
        assert sha_saved == read(OLD / "cache-v1" / name / (stem+".turns.json"))["fingerprint"]
        originals.append(dict(participant=name,recording_id=stem,bytes=p.stat().st_size,
                              mtime_ns=p.stat().st_mtime_ns,sha256=sha_saved))
    assert len({o["sha256"] for o in originals}) == len(originals)
    write(OUT / "audio_manifest.csv", originals)
    write(OUT / "inventory.csv", [dict(participant=n,original_recordings=len(groups[n]),
          previous_recordings=sum(r["participant"]==n for r in prior), cleaned_excluded=counts[n],
          missing_vs_previous=0, hours=sum(r["duration_sec"] for r in prior if r["participant"]==n)/3600)
          for n in sorted(groups,key=lambda n:int(n[2:]))])
    print("Verified 221 original IDs, 18 participants, unique cached audio digests,",
          sum(counts.values()),"cleaned recordings excluded.")

def verify():
    prior = read(OUT / "prior_sha256.json")
    assert all(sha(OLD/k)==v for k,v in prior.items()), "Original run changed"
    assert sha(BASE/"decisions.json")==prior["decisions.json"]
    methods = [read(p/"decisions.json") for p in (BASE,OUT)]
    old, new = methods
    assert new["gate_ranking"]=="timeline-disagreement" and new["calibration"] is None
    assert old["calibration"] and not old.get("gate_ranking")
    inputs = {(n,p.stem):p for n,paths in discover(ROOT / "data").items() for p in paths}
    with (OUT/"audio_manifest.csv").open(encoding="utf-8-sig") as f:
        manifest = {key(r):r for r in csv.DictReader(f)}
    assert set(inputs)==set(manifest) and len(inputs)==221
    for k,p in inputs.items():
        assert p.stat().st_size==int(manifest[k]["bytes"]) and p.stat().st_mtime_ns==int(manifest[k]["mtime_ns"])
    for m in methods:
        rows = m["recordings"]
        assert len(rows)==len(inputs) and set(map(key,rows))==set(inputs)
        check = copy.deepcopy(rows)
        rank_recordings(check,m["calibration"],risk_field=TIMELINE_GAP)
        for r,c in zip(rows,check):
            assert c["risk_rank"]==r["risk_rank"]
            for t in RETENTION_TARGETS:
                col=f"keep_{t}"
                if m is old and t==90:
                    r[col] = c[col]
                assert r[col]==c[col]
    prev = {key(r):r for r in old["recordings"]}
    assert Counter(r["status"] for r in new["recordings"]) == Counter(ok=220,no_target_cluster=1)
    added=0
    for r in new["recordings"]:
        name,stem=key(r)
        base=prev[name,stem]
        for col in ("target_seconds","selected_speaker","primary_ranges","duration_sec","opening_end_sec","status",
                    "vad_unsupported_fraction","plausible_cluster_duration_gap_sec","model_duration_gap_sec"):
            assert r[col]==base[col], (name,stem,col)
        d=Path("cache-v1")/name
        turns=d/(stem+".turns.json")
        assert sha(OUT/turns)==prior[str(turns)]
        prediction=d/(stem+".prediction.json")
        before,after=(read(p/prediction) for p in (OLD,OUT))
        assert before["signature"]==after["signature"]
        assert before["signature"][0]==manifest[name,stem]["sha256"]
        assert all(after["prediction"][k]==v for k,v in before["prediction"].items())
        if r["status"]=="ok":
            assert 0<=r[TIMELINE_GAP]<=1
            assert after["prediction"][TIMELINE_GAP]==r[TIMELINE_GAP]
            added+=TIMELINE_GAP not in before["prediction"]
        else:
            assert r["risk_rank"] is None
    assert added==220
    write(BASE/"recordings.csv",[{k:v for k,v in r.items() if k!="primary_ranges"} for r in old["recordings"]])
    ranked=sorted((r for r in new["recordings"] if r["risk_rank"] is not None),key=lambda r:r["risk_rank"])
    cutoffs=[]
    for t in RETENTION_TARGETS:
        n=(len(ranked)*t+99)//100
        assert n==sum(r[f"keep_{t}"] for r in old["recordings"])==sum(r[f"keep_{t}"] for r in new["recordings"])
        a,b=ranked[n-1][TIMELINE_GAP],ranked[n][TIMELINE_GAP]
        assert a<=b
        cutoffs.append(dict(target_pct=t,ranked=len(ranked),max_rank_retained=n,max_retained_risk=a,
                            min_flagged_risk=b,tied_at_boundary=a==b,automatic_flags=len(inputs)-len(ranked)))
    write(OUT/"thresholds.csv",cutoffs)
    paths=["previous/decisions.json","decisions.json","recordings.csv","previous/recordings.csv","thresholds.csv"]
    hashes={p:sha(OUT/p) for p in paths}
    audit=dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
               git_commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
               inventory=len(inputs),prior_files_unchanged=len(prior),turns_identical=221,
               unchanged_prediction_signatures=221,unchanged_target_predictions=221,
               timeline_scores_added=added, unranked=1, prior_90="Ceiling of 90% of previous rankable count, using original ranks",
               decision_sha256=hashes)
    save(OUT/"audit.json",audit)
    print(json.dumps(audit,indent=2),flush=True)
    print("Both rankings frozen. Beginning new_label evaluation.",flush=True)
    for dest in (OUT,BASE):
        cmd=[sys.executable,"-B","scripts/run_study_gating.py","evaluate","--data-root","data",
             "--out",str(dest),"--accuracy-floor","80"]
        with (dest/"evaluate.log").open("w",encoding="utf-8") as f:
            subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
    assert all(sha(OUT/p)==v for p,v in hashes.items())
    print("Evaluation completed for both rankings. Frozen files unchanged.")

if __name__=="__main__":
    if sys.argv[1:]==["inventory"]:
        inventory()
    elif sys.argv[1:]==["evaluate"]:
        verify()
    else:
        raise SystemExit("Specify inventory or evaluate.")
