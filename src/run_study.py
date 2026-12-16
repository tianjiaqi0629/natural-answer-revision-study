"""Five-arm local revision experiment with direct natural-language full-text output."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, re, random, shutil
from time import perf_counter
from hashlib import sha256
from urllib.request import urlopen
from run_dev import ROOT, ALIAS, LocalAgent, ask, array, record, STRING, EDGE, RESULT, freeze, save, evaluate

NUM={"type":"integer","minimum":1}
NODE=record(id=STRING, sentences=array(NUM))
CH=record(feedback=NUM,id=STRING,fact=STRING)
EDITS=record(edits=array(record(sentence=NUM,text=STRING)))

def lines(text):
    return re.findall(r"[^。！？\n]+[。！？]?|[。！？]|\n+", text)

def numbered(parts):
    return "\n".join(f"{i} {s}" for i,s in enumerate(parts,1) if s.strip())

def inference(client, folder, stage, prompt, data, schema):
    path=folder/f"stage{stage}.json"
    if path.exists():
        trace=json.loads(path.read_text("utf8"))
        if "reply" in trace:
            choice=trace["reply"]["choices"][0]
            if choice["finish_reason"]!="stop":
                raise ValueError("previous output truncated")
            return json.loads(choice["message"]["content"])
    return ask(client,folder,stage,prompt,data,schema)

def render(client,folder,stage,parts,info):
    path=folder/f"stage{stage}.json"
    if path.exists():
        trace=json.loads(path.read_text("utf8"))
        choice=trace.get("reply",{}).get("choices",[])
        if choice and choice[0]["finish_reason"]=="stop":
            return choice[0]["message"]["content"]
    instruction=("根据原文与同轮反馈写出完整修订稿。" if stage==4 else
                 "逐项对照原文与反馈校订草稿，修正漏改和矛盾，交付完整终稿。")
    return ask(client,folder,stage,instruction+
        "只输出自然语言正文，保持原有小节、实质信息和不同对象的范围。"
        "所有重复出现的结论都要一致，不要输出命题编号或编辑指令。",
        {"待修订正文":"".join(parts),**info})


def initial(case,parts,mode,client,folder,ref):
    if mode=="R":
        # Reference projection contains only old mentions, old vertices and edges.
        return ref
    graph=mode=="C"
    fields={"nodes":array(NODE)}
    if graph: fields["edges"]=array(EDGE)
    result=inference(client,folder,1,
        "给独立事实、中间结果和最终判断编号。只输出短ID和原文句号编号，同一对象同一结论的重复句合并。"
        +("另列直接依赖边parent到child。" if graph else ""),
        {"原答案":numbered(parts)},record(**fields))
    for n in result["nodes"]:
        n["quote"]=" ".join(parts[i-1] for i in n["sentences"] if 1<=i<=len(parts))
        n["claim"]=n["quote"]
    return result

def work(case,mode,base,ref):
    folder=base/case["case_id"]/mode
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/"status.json").exists(): return
    start=perf_counter()
    client=LocalAgent(18237)
    original=case["original_answer"]
    parts=lines(original)
    assert "".join(parts)==original
    feedback=case["feedback"]
    shared={"原答案":numbered(parts),"反馈":feedback}
    try:
        if mode=="B":
            final=render(client,folder,4,parts,{"反馈":feedback})
        else:
            source=base/case["case_id"]/"C"
            if mode=="D":
                nodes=json.loads((source/"nodes.json").read_text("utf8"))
                plan=json.loads((source/"plan.json").read_text("utf8"))
            else:
                nodes=initial(case,parts,mode,client,folder,ref)
                save(folder/"nodes.json",nodes)
                fields={"changes":array(CH)}
                graph=mode!="Bplus"
                fields.update({"added_edges":array(record(feedback=NUM,parent=STRING,child=STRING))} if graph else {"review":array(STRING)})
                short=[{"id":n["id"],"句号":n["sentences"]} for n in nodes["nodes"]]
                plan=inference(client,folder,2,
                    "将每条反馈按1起编号绑定到直接变化事实ID，新事实可新建ID。"
                    +("仅列因新事实需要的新增边。" if graph else "review列出全部还须复核的下游命题ID。"),
                    shared|{"命题":short,"原有边":nodes.get("edges",[])},record(**fields))
                save(folder/"plan.json",plan)
            reports=[]
            snapshot=freeze(nodes,plan,mode!="Bplus")
            save(folder/"before_evaluation.json",snapshot)
            for step in (range(1,len(feedback)+1) if mode=="D" else [len(feedback)]):
                active=plan
                stage_folder=folder
                pending=snapshot
                if mode=="D":
                    active={"changes":[x for x in plan["changes"] if x["feedback"]==step],
                            "added_edges":[e for e in plan["added_edges"] if e["feedback"]<=step]}
                    pending=freeze(nodes,active,True)
                    stage_folder=folder/f"step{step}"
                    stage_folder.mkdir(exist_ok=True)
                    save(stage_folder/"before_evaluation.json",pending)
                result=inference(client,stage_folder,3,
                    "按清单次序逐项根据原文规则和已经收到的全部反馈求值。result写结论。算式填calculation，其余留空。",
                    {"原答案":numbered(parts),"反馈":feedback[:step],"本次变更":active["changes"],
                     "待核":pending["items"],"已有结果":reports},record(results=array(RESULT)))
                for item in result["results"]:
                    if item["calculation"]:
                        try: item["calculator"]=evaluate(item["calculation"],{})
                        except (ArithmeticError,ValueError,TypeError,SyntaxError,KeyError): item["calculator"]=None
                reports.append(result)
            save(folder/"evaluation.json",reports)
            draft=render(client,folder,4,parts,{"反馈":feedback,"求值":reports,"变更":plan["changes"]})
            (folder/"draft.txt").write_text(draft,encoding="utf8")
            final=render(client,folder,5,lines(draft),{"原答案":original,"反馈":feedback})
        (folder/"final.txt").write_text(final,encoding="utf8")
        status={"status":"complete"}
    except Exception as e:
        status={"status":"failed","reason":repr(e)}
    save(folder/"status.json",status|{"seconds":perf_counter()-start})
    print(case["case_id"],mode,status,flush=True)

def projection(g,parts):
    ends=[]; pos=0
    for i,s in enumerate(parts,1):
        ends.append((pos,pos+len(s),i)); pos+=len(s)
    ids={p["id"]:f"p{i}" for i,p in enumerate(g["propositions"]) if p["old_mentions"]}
    ns=[]
    for p in g["propositions"]:
        if p["id"] in ids:
            indices=sorted({i for m in p["old_mentions"] for a,b,i in ends if a<=m["start"]<b})
            quote=" ".join(parts[i-1] for i in indices)
            ns.append(dict(id=ids[p["id"]],sentences=indices,claim=quote,quote=quote))
    return dict(nodes=ns,edges=[dict(parent=ids[e["from"]],child=ids[e["to"]]) for e in g["graph_before"]])

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("split",choices=["dev","test"])
    ap.add_argument("--calibrate",action="store_true")
    args=ap.parse_args()
    dataset=ROOT/"dataset"
    base=ROOT/"runs/full_v120_02"/("calibration" if args.calibrate else args.split)
    base.mkdir(parents=True,exist_ok=True)
    cases=[c for c in map(json.loads,(dataset/"cases.jsonl").read_text("utf8").splitlines()) if c["split"]==args.split]
    if args.calibrate:
        assert args.split=="dev"
        cases=[c for c in cases if c["case_id"]=="N022"]
    gold={g["case_id"]:g for g in map(json.loads,(dataset/"gold/labels.jsonl").read_text("utf8").splitlines())}
    refs={c["case_id"]:projection(gold[c["case_id"]],lines(c["original_answer"])) for c in cases}
    del gold
    random.Random(42).shuffle(cases)
    with urlopen("http://127.0.0.1:18237/props") as f: props=json.load(f)
    import hashlib
    with open(props["model_path"],"rb") as f: modelhash=hashlib.file_digest(f,"sha256").hexdigest()
    assert modelhash=="85e4a5b7b8ef0e48af0e8658f5aaab9c2324c76c1641493f4d1e25fce54b18b9"
    conf=dict(split=args.split,model=ALIAS,weights=modelhash,server=props,seed=42,concurrency=3,
              dataset=json.loads((dataset/"manifest.json").read_text()),sequence=[c["case_id"] for c in cases],
              code={f.name:sha256(f.read_bytes()).hexdigest() for f in [Path(__file__),ROOT/"src/run_dev.py"]})
    path=base/"manifest.json"
    if path.exists():
        prior=json.loads(path.read_text("utf8"))
        assert all(prior[k]==conf[k] for k in ("code","dataset","weights","sequence"))
    else: save(path,conf)
    def sequence(pair):
        i,c=pair
        order=["Bplus","C","D","B","R"] if i%2==0 else ["R","B","C","Bplus","D"]
        for mode in order: work(c,mode,base,refs[c["case_id"]] if mode=="R" else None)
    if args.calibrate:
        case=cases[0]
        source=ROOT/"runs/full_v120_02/dev"/case["case_id"]
        for method in ("Bplus","C","D","R","B"):
            folder=base/case["case_id"]/method
            folder.mkdir(parents=True,exist_ok=True)
            for trace in (source/method).rglob("stage*.json"):
                if trace.name in ("stage1.json","stage2.json","stage3.json"):
                    dest=folder/trace.relative_to(source/method)
                    dest.parent.mkdir(exist_ok=True)
                    shutil.copy2(trace,dest)
    with ThreadPoolExecutor(3) as pool: list(pool.map(sequence,enumerate(cases)))
if __name__=="__main__": main()

