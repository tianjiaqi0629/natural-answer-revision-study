"""Run the primary development comparison on public inputs; retain every inference stage."""
import argparse
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
from time import perf_counter
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "dag_report_revision_pilot"))
sys.path.insert(0, str(ROOT.parent / "dag_revision_pilot"))
from local_agent import ALIAS, LocalAgent, STRING, array, compact, record
from calculator import evaluate

LIMITS = (1600, 1700, 2000, 2500, 2500)
SYSTEM = "你负责修订中文业务答复。只使用所给原文和反馈，分别核对不同对象。"
NODE = record(id=STRING, claim=STRING, quote=STRING)
EDGE = record(parent=STRING, child=STRING)
CHANGE = record(id=STRING, fact=STRING)
RESULT = record(id=STRING, result=STRING, calculation=STRING)


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def ask(client, folder, stage, instruction, payload, schema=None):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": instruction + "\n" + compact(payload)}]
    req = dict(model=ALIAS, messages=messages, temperature=0, seed=42,
               max_tokens=LIMITS[stage-1], stream=False)
    if schema:
        req["response_format"] = {"type": "json_schema", "json_schema": {"name": "stage", "schema": schema}}
    trace = {"request": req}
    path = folder / f"stage{stage}.json"
    save(path, trace)
    start = perf_counter()
    try:
        reply = client.request("/v1/chat/completions", req, 900)
        trace["reply"] = reply
        choice = reply["choices"][0]
        if reply["model"] != ALIAS or choice["finish_reason"] != "stop":
            raise ValueError("Model mismatch or incomplete output: " + str(choice["finish_reason"]))
        content = choice["message"]["content"]
        if not content.strip():
            raise ValueError("Empty output")
        return json.loads(content) if schema else content
    finally:
        trace["seconds"] = round(perf_counter() - start, 3)
        save(path, trace)


def freeze(nodes, plan, is_graph):
    claims = {n["id"]: n for n in nodes["nodes"]}
    if len(claims) != len(nodes["nodes"]):
        raise ValueError("Duplicate proposition ID")
    changed = {c["id"] for c in plan["changes"]}
    issues = []
    if is_graph:
        parents = defaultdict(set)
        for edge in nodes["edges"] + plan["added_edges"]:
            p, q = edge["parent"], edge["child"]
            if p in claims.keys() | changed and q in claims:
                parents[q].add(p)
            else:
                issues.append({"unbound_edge": edge})
        reachable = set(changed)
        while True:
            found = {q for q, inputs in parents.items() if inputs & reachable} - reachable
            if not found:
                break
            reachable.update(found)
        picked = reachable - changed
        try:
            ids = list(TopologicalSorter({q: parents[q] & picked for q in sorted(picked)}).static_order())
        except CycleError as exc:
            issues.append({"cycle": exc.args[1]})
            ids = sorted(picked)
    else:
        ids = list(dict.fromkeys(plan["review"]))
    return {"items": [claims.get(i, {"id": i, "claim": "未对齐", "quote": ""}) for i in ids],
            "issues": issues}


def run_case(client, case, method, folder):
    is_graph = method == "C"
    original = case["original_answer"]
    shared = {"原答案": original, "反馈": case["feedback"]}
    fields = {"nodes": array(NODE)}
    prompt = ("给事实、中间结果和最终判断分配唯一短编号。claim写所属对象、命题和原值，"
              "quote逐字摘录定位。合并同一对象的重复表述。")
    if is_graph:
        fields["edges"] = array(EDGE)
        prompt += "用parent到child的直接依赖边表示原文规则。"
    nodes = ask(client, folder, 1, prompt, {"原答案": original}, record(**fields))
    prompt = ("整批绑定反馈到直接变动事实，changes引用原编号，补入事实可用新编号。"
              "fact写对象和新事实。")
    if is_graph:
        prompt += "added_edges只补新证据要求增接的依赖边，程序将从changes传播。"
        schema = record(changes=array(CHANGE), added_edges=array(EDGE))
    else:
        prompt += "review按工作次序列出还需要重新核对的中间结果与结论编号，直接改动事实另列。"
        schema = record(changes=array(CHANGE), review=array(STRING))
    plan = ask(client, folder, 2, prompt, shared | {"命题记录": nodes}, schema)
    snapshot = freeze(nodes, plan, is_graph)
    save(folder / "before_evaluation.json", snapshot)
    evaluated = ask(client, folder, 3,
        "依清单次序用全部最新前提按原文规则求值。每个待核命题给编号和新结论，"
        "有数值运算在calculation填仅含数值和算符的表达式供计算器核对，其他填空串。",
        shared | {"变更计划": plan, "待复核": snapshot, "原命题": nodes}, record(results=array(RESULT)))
    for item in evaluated["results"]:
        if item["calculation"]:
            try:
                item["calculator"] = evaluate(item["calculation"], {})
            except (ValueError, SyntaxError, KeyError, TypeError, ArithmeticError) as exc:
                item["calculator_error"] = str(exc)
    save(folder / "evaluation.json", evaluated)
    draft = ask(client, folder, 4,
        "输出完整修订后的中文答复。沿用原答案的小节及仍有效的实质内容，落实反馈、求值和所有重复表述。",
        shared | {"计划": plan, "求值": evaluated})
    final = ask(client, folder, 5,
        "审读原文、反馈和草稿，校正遗漏、跨段冲突和误改。只交付完整最终中文答复。",
        shared | {"草稿": draft})
    (folder / "final.txt").write_text(final, encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--port", type=int, default=18236)
    args = parser.parse_args()
    run = args.run.resolve()
    run.mkdir(parents=True, exist_ok=True)
    public = ROOT / "dataset/cases.jsonl"
    cases = [json.loads(s) for s in public.read_text("utf8").splitlines()]
    dev = [c for c in cases if c["split"] == "dev"]
    random.Random(42).shuffle(dev)
    dev.sort(key=lambda c: c["case_id"] != "N022")
    jobs = [(c, m) for i, c in enumerate(dev) for m in (("Bplus","C") if i%2==0 else ("C","Bplus"))]
    client = LocalAgent(args.port)
    with urlopen(client.url + "/props", timeout=20) as response:
        props = json.load(response)
    model_path = Path(props["model_path"])
    config = {"split":"dev","dataset":"1.2.0","public_sha256":digest(public),"runner_sha256":digest(Path(__file__)),
              "model_sha256":digest(model_path),"model":ALIAS,"server":props,"stage_limits":LIMITS,
              "jobs":[[c["case_id"],m] for c,m in jobs]}
    if (run/"manifest.json").exists():
        raise FileExistsError("Use a fresh run directory")
    save(run/"manifest.json",config)
    rows = []
    for c, m in jobs:
        folder = run / c["case_id"] / m
        folder.mkdir(parents=True)
        start = perf_counter()
        row = {"case":c["case_id"], "method":m}
        try:
            run_case(client,c,m,folder)
            row["status"] = "complete"
        except Exception as exc:
            row.update(status="failed", error=repr(exc))
        row["seconds"] = round(perf_counter()-start, 3)
        rows.append(row)
        save(run/"progress.json",rows)
        print(compact(row),flush=True)


if __name__ == "__main__":
    main()

