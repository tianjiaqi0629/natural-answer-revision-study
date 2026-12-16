"""Build compact, method-blind evidence for Codex review and save decisions separately."""
import argparse, difflib, json
from collections import defaultdict
from pathlib import Path
from score_study import ROOT, load, read, mentions, csvfile
from run_study import lines
from run_dev import save

def packet(base,case):
    g=next(r for r in load(ROOT/"dataset/gold/labels.jsonl") if r["case_id"]==case)
    original=next(r for r in load(ROOT/"dataset/cases.jsonl") if r["case_id"]==case)["original_answer"]
    import csv
    with (base/"review_key.csv").open(encoding="utf-8-sig") as f:
        ids={r["blind"] for r in csv.DictReader(f) if r["case"]==case}
    reviewed=read(base/"codex_decisions.json") if (base/"codex_decisions.json").exists() else {}
    if not ids - reviewed.keys(): return
    print(case, g["title"], " | ".join(f'{i} {p["label"]} {p["before_text"]}→{p["after_text"]}' for i,p in enumerate(g["propositions"])))
    for row in load(base/"blinded_evidence.jsonl"):
        if row["blind"] not in ids or row["blind"] in reviewed: continue
        print(row["blind"], "auto-missing", [i for i,p in enumerate(row["gold_claims"].values()) if not p["exact_match"]])
        if not row["final"]: print("MISSING"); continue
        old,new=lines(original),lines(row["final"])
        for op,a,b,c,d in difflib.SequenceMatcher(None,old,new,autojunk=False).get_opcodes():
            if op!="equal":
                print("-","".join(old[a:b]).strip(),"+","".join(new[c:d]).strip())

def apply(base,decisions):
    dest=base/"codex_decisions.json"
    existing=read(dest) if dest.exists() else {}
    answers={r["blind"]:r for r in load(base/"blinded_evidence.jsonl")}
    for line in decisions.splitlines():
        if not line.strip(): continue
        ident,promote,demote,passed,reason=line.split("|",4)
        row=answers[ident]
        grades={k:v["exact_match"] for k,v in row["gold_claims"].items()}
        keys=list(grades)
        for idx in promote.split(): grades[keys[int(idx)]]=True
        for idx in demote.split(): grades[keys[int(idx)]]=False
        if not row["final"]: assert not any(grades.values()) and passed=="0"
        if passed=="1": assert all(grades.values())
        existing[ident]=dict(claims=grades,full_pass=passed=="1",reason=reason)
    save(dest,existing)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("split");ap.add_argument("cases",nargs="*");ap.add_argument("--apply",action="store_true")
    args=ap.parse_args();base=ROOT/"runs/full_v120_02"/args.split/"scores"
    if args.apply:
        import sys
        apply(base,sys.stdin.read())
    else:
        for case in args.cases: packet(base,case)

