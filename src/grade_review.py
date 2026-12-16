"""Export separate blinded rating forms and combine two reviews plus adjudications."""
import argparse, csv, json
from collections import defaultdict
from pathlib import Path
from run_dev import save
from score_study import csvfile, summarize

def load_grades(path):
    with path.open(encoding="utf-8-sig") as handle:
        rows=list(csv.DictReader(handle))
    grades={}
    for row in rows:
        key=(row["blind"],row["item"])
        if key in grades or row["grade"] not in ("0","1"):
            raise ValueError(f"Incomplete or duplicate review entry: {key}")
        grades[key]=row["grade"]=="1"
    return grades

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("scores",type=Path)
    ap.add_argument("--review",nargs=2,type=Path)
    ap.add_argument("--adjudication",type=Path)
    args=ap.parse_args()
    base=args.scores
    evidence=[json.loads(x) for x in (base/"blinded_evidence.jsonl").read_text("utf8").splitlines()]
    form=[]; clean=[]
    for answer in evidence:
        ident=answer["blind"]
        clean.append({k:answer[k] for k in ("blind","original","feedback","final")})
        for key,claim in answer["gold_claims"].items():
            form.append(dict(blind=ident,item=key,object=claim["label"],criterion="所有位置语义正确",
                evidence=" ".join(claim["reference_sentences"]),grade=""))
        form.append(dict(blind=ident,item="FULL",object="完整答复",criterion="全部反馈和结论正确、有效信息保留、跨段一致、无新增实质错误",evidence="",grade=""))
    if not args.review:
        csvfile(base/"blind_grade_template.csv",form)
        (base/"blind_answers.jsonl").write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in clean),encoding="utf8")
        return
    left,right=map(load_grades,args.review)
    expected={(r["blind"],r["item"]) for r in form}
    if not (set(left)==set(right)==expected): raise ValueError("Review forms must cover every output and claim")
    conflicts=[r for r in form if left[r["blind"],r["item"]]!=right[r["blind"],r["item"]]]
    resolved=load_grades(args.adjudication) if args.adjudication else {}
    if conflicts and not resolved:
        csvfile(base/"disagreements.csv",conflicts)
        print(f"{len(conflicts)} disagreements require adjudication")
        return
    if set(resolved)!={(r["blind"],r["item"]) for r in conflicts}: raise ValueError("Adjudication key mismatch")
    final=defaultdict(lambda:{"claims":{}})
    for key,a in left.items():
        ident,item=key
        grade=resolved.get(key,a)
        if item=="FULL": final[ident]["full_pass"]=grade
        else: final[ident]["claims"][item]=grade
    save(base/"adjudicated.json",dict(final))
    summarize(base.parent.parent,base.parent.name)
if __name__=="__main__": main()

