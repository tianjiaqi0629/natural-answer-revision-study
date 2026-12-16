"""Prepare blinded sentence-level evidence and summarize adjudicated scores."""
import argparse
from collections import Counter, defaultdict
import csv, hashlib, json, random, re
from pathlib import Path
from statistics import mean
from run_dev import ROOT, save
from run_study import lines
METHODS=("B","Bplus","C","D","R")
CHANGE="update_derived"
STABLE="recheck_and_retain"

def read(p): return json.loads(p.read_text("utf8"))
def load(p): return [json.loads(x) for x in p.read_text("utf8").splitlines()]
def csvfile(path,rows):
    if not rows: return
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)

def mentions(text,spans):
    sentences=lines(text); out=[]; pos=0
    for s in sentences:
        if any(pos<=m["start"]<pos+len(s) for m in spans): out.append(s)
        pos+=len(s)
    return out

def plan_score(wanted, props, snapshot, original):
    # Exact source-sentence alignment. Ambiguous evidence is retained for blind adjudication.
    spans=[]; pos=0
    for i,s in enumerate(lines(original),1):
        spans.append((i,pos,pos+len(s))); pos+=len(s)
    locations={p["id"]:{i for i,a,b in spans for m in p["old_mentions"] if a<=m["start"]<b}
               for p in props}
    aligned=set(); unresolved=[]
    for node in snapshot.get("items",[]):
        chosen=set(node.get("sentences",[]))
        hits=[key for key,places in locations.items() if chosen and chosen <= places]
        if len(hits)==1: aligned.add(hits[0])
        else: unresolved.append(node.get("id",""))
    tp=len(aligned & wanted); n=len(aligned)+len(set(unresolved))
    return dict(tp=tp,required=len(wanted),selected=n,unresolved=len(set(unresolved)),
                recall=tp/len(wanted),precision=tp/n if n else None)


def summarize(run, split):
    out=run/split/"scores"; out.mkdir(exist_ok=True)
    cases={c["case_id"]:c for c in load(ROOT/"dataset/cases.jsonl") if c["split"]==split}
    refs=load(ROOT/"dataset/gold/labels.jsonl")
    results=[]; review=[]; key=[]; usage=[]; planning=[]
    judgments=read(out/"adjudicated.json") if (out/"adjudicated.json").exists() else {}
    rating_source="two_reviewers" if judgments else "unrated"
    if not judgments and (out/"codex_decisions.json").exists():
        judgments=read(out/"codex_decisions.json"); rating_source="single_codex_review"
    for g in refs:
        case=g["case_id"]
        if case not in cases: continue
        original=cases[case]["original_answer"]; wanted={p["id"] for p in g["propositions"] if p["expected_action"] in (CHANGE,STABLE)}
        for m in METHODS:
            folder=run/split/case/m
            if not (folder/"status.json").exists(): continue
            status=read(folder/"status.json")
            final=(folder/"final.txt").read_text("utf8") if (folder/"final.txt").exists() else ""
            blind=hashlib.sha256(("study-review-v2|"+case+"|"+m).encode()).hexdigest()[:12]
            key.append(dict(blind=blind,case=case,method=m))
            traces=[read(f) for f in folder.rglob("stage*.json")]
            tokens=sum(t.get("reply",{}).get("usage",{}).get("total_tokens",0) for t in traces)
            usage.append(dict(case=case,method=m,status=status["status"],reason=status.get("reason",""),
                              calls=len(traces),total_tokens=tokens,seconds=status["seconds"]))
            counts=Counter(); grades={}
            for p in g["propositions"]:
                ref=mentions(g["reference_answer"],p["reference_mentions"])
                old=mentions(original,p["old_mentions"])
                exact=all(final.count(s)>=k for s,k in Counter(ref).items()) and bool(ref)
                # Contradictory additional sentences and equivalent rewrites require a reviewer.
                obsolete=any(s not in ref and s in final for s in old)
                grade=judgments.get(blind,{}).get("claims",{}).get(p["id"])
                if not final: grade=False
                grades[p["id"]]=dict(label=p["label"],action=p["expected_action"],old_sentences=old,
                    reference_sentences=ref,exact_match=exact and not obsolete,adjudicated=grade)
                act=p["expected_action"]; counts[(act,"n")]+=1
                counts[(act,"exact")]+=int(exact and not obsolete)
                counts[(act,"adjudicated")]+=int(grade is not None);counts[(act,"yes")]+=int(grade is True)
            snapshot=read(folder/"before_evaluation.json") if (folder/"before_evaluation.json").exists() else {}
            if m in ("Bplus","C"):
                planning.append(dict(case=case,method=m,missing_snapshot=not bool(snapshot),
                    **plan_score(wanted,g["propositions"],snapshot,original)))
            review.append(dict(blind=blind,original=original,feedback=cases[case]["feedback"],final=final,
                      gold_claims=grades,planned=[p.get("claim","") for p in snapshot.get("items",[])],
                      required_review=sorted(wanted)))
            n=counts[(CHANGE,"n")]
            results.append(dict(case=case,family=g["family"],category=g["category"],method=m,status=status["status"],
                     exact_downstream=counts[(CHANGE,"exact")]/n,
                     semantic_downstream=counts[(CHANGE,"yes")]/n if counts[(CHANGE,"adjudicated")]==n else None,
                     full_pass=judgments.get(blind,{}).get("full_pass"),
                     factual_score=(counts[("correct_fact","yes")]+counts[("add_fact","yes")]) /
                        (counts[("correct_fact","n")]+counts[("add_fact","n")]) if blind in judgments else None,
                     retain_score=counts[("retain_unaffected","yes")]/counts[("retain_unaffected","n")]
                        if blind in judgments else None,
                     stable_score=counts[(STABLE,"yes")]/counts[(STABLE,"n")]
                        if blind in judgments and counts[(STABLE,"n")] else None,
                     exact_reference=int(final==g["reference_answer"])))
    random.Random(42).shuffle(review)
    with (out/"blinded_evidence.jsonl").open("w",encoding="utf8") as f:
        for row in review: print(json.dumps(row,ensure_ascii=False),file=f)
    csvfile(out/"plan_alignment.csv",planning); csvfile(out/"review_key.csv",key); csvfile(out/"usage.csv",usage); csvfile(out/"scores.csv",results)
    summary={"expected_jobs":len(cases)*len(METHODS),"observed_jobs":len(results),"methods":{}}
    for m in METHODS:
        rows=[r for r in results if r["method"]==m]
        if rows: summary["methods"][m]=dict(jobs=len(rows),completed=sum(r["status"]=="complete" for r in rows),
            exact_sentence_downstream=mean(r["exact_downstream"] for r in rows),
            exact_reference=sum(r["exact_reference"] for r in rows))
    summary["rating_source"]=rating_source
    for method,stats in summary["methods"].items():
        subset=[r for r in results if r["method"]==method]
        stats["reviewed"]=sum(r["full_pass"] is not None for r in subset)
        for metric in ["semantic_downstream","full_pass","factual_score","retain_score","stable_score"]:
            vals=[r[metric] for r in subset if r[metric] is not None]
            stats[metric]=dict(n=len(vals),mean=mean(vals) if vals else None)
    summary["process_evidence_alignment"]={}
    for method in ("Bplus","C"):
        values=[r for r in planning if r["method"]==method]
        prec=[r["precision"] for r in values if r["precision"] is not None]
        if values:
            summary["process_evidence_alignment"][method]=dict(recall=mean(r["recall"] for r in values),
                precision=mean(prec) if prec else None,precision_denominator=len(prec),
                unresolved=sum(r["unresolved"] for r in values))
    pairs=defaultdict(dict)
    for r in results: pairs[r["case"]][r["method"]]=r
    deltas=[(p["C"]["family"],p["C"]["exact_downstream"]-p["Bplus"]["exact_downstream"])
            for p in pairs.values() if "C" in p and "Bplus" in p]
    if deltas:
        families=defaultdict(list)
        for f,v in deltas: families[f].append(v)
        rng=random.Random(42); names=list(families)
        boot=sorted(mean(x for f in rng.choices(names,k=len(names)) for x in families[f]) for _ in range(5000))
        summary["paired_exact_only"]=dict(n=len(deltas),difference=mean(v for _,v in deltas),
            family_ci95=[boot[124],boot[4874]],wins=sum(v>0 for _,v in deltas),ties=sum(v==0 for _,v in deltas),
            losses=sum(v<0 for _,v in deltas))
    semantic=[(p["C"]["family"],p["C"]["semantic_downstream"]-p["Bplus"]["semantic_downstream"])
              for p in pairs.values() if "C" in p and "Bplus" in p and
              all(p[k]["semantic_downstream"] is not None for k in ("C","Bplus"))]
    if semantic:
        families=defaultdict(list)
        for fam,value in semantic: families[fam].append(value)
        rng=random.Random(42); names=sorted(families)
        boot=sorted(mean(x for fam in rng.choices(names,k=len(names)) for x in families[fam]) for _ in range(5000))
        summary["paired_semantic"]=dict(n=len(semantic),difference=mean(v for _,v in semantic),
            family_ci95=[boot[124],boot[4874]],wins=sum(v>0 for _,v in semantic),
            ties=sum(v==0 for _,v in semantic),losses=sum(v<0 for _,v in semantic))
    save(out/"summary.json",summary); print(json.dumps(summary,ensure_ascii=False))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("split",choices=["dev","test"])
    summarize(ROOT/"runs/full_v120_02",ap.parse_args().split)

