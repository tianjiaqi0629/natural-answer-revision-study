"""Write the final results after all formal outputs have been reviewed."""
import csv, json
from pathlib import Path
from statistics import mean
from collections import defaultdict
from score_study import ROOT,read,csvfile,summarize,METHODS

RUN=ROOT/"runs/full_v120_02"
def rows(path):
    with path.open(encoding="utf-8-sig") as f: return list(csv.DictReader(f))
def pct(x):
    return "无可用分母" if x is None else f"{100*x:.1f}%"

def main():
    base=RUN/"test"; out=base/"scores"; summarize(RUN,"test")
    summary=read(out/"summary.json")
    if summary["observed_jobs"]!=160 or any(s["reviewed"]!=32 for s in summary["methods"].values()):
        raise SystemExit("Pending formal outputs or Codex reviews")
    usage=rows(out/"usage.csv"); score=rows(out/"scores.csv")
    cost={}
    for method in METHODS:
        group=[r for r in usage if r["method"]==method]
        for r in group:
            r["attributed_tokens"]=int(r["total_tokens"]);r["attributed_seconds"]=float(r["seconds"])
            if method=="D":
                for stage in (1,2):
                    trace=base/r["case"]/"C"/f"stage{stage}.json"
                    if trace.exists():
                        t=read(trace)
                        r["attributed_tokens"]+=t.get("reply",{}).get("usage",{}).get("total_tokens",0)
                        r["attributed_seconds"]+=t.get("seconds",0)
        cost[method]=dict(tokens=mean(r["attributed_tokens"] for r in group),
            seconds=mean(r["attributed_seconds"] for r in group),calls=mean(int(r["calls"]) for r in group))
    csvfile(out/"attributed_costs.csv",usage)
    categories=defaultdict(list)
    for r in score:
        categories[(r["category"],r["method"])].append(float(r["semantic_downstream"]))
    csvfile(out/"by_category.csv",[dict(category=k,method=m,n=len(v),mean_downstream=mean(v)) for (k,m),v in categories.items()])
    h=["# 中文答案修订实验结果","","正式集使用数据集 v1.2.0，32 份样本各运行五种方法。各组采用同一份本地 Qwen3-4B-Instruct-2507 Q4_K_M 权重。结果采用单次 Codex 语义复核，未做双人盲评。缺失全文按失败计分。","","| 方法 | 有效终稿 | 下游语义正确率 | 全文通过 | 直接反馈正确率 | 独立信息保留率 | 平均归属 token | 平均归属秒 |","|---|---:|---:|---:|---:|---:|---:|---:|"]
    for m in METHODS:
        s=summary["methods"][m]; c=cost[m]
        h.append(f'| {m} | {s["completed"]}/32 | {pct(s["semantic_downstream"]["mean"])} | {round(32*s["full_pass"]["mean"])}/32 | {pct(s["factual_score"]["mean"])} | {pct(s["retain_score"]["mean"])} | {c["tokens"]:.0f} | {c["seconds"]:.1f} |')
    pair=summary["paired_semantic"]
    h.extend(["",f'C 减 B+ 的配对下游语义正确率差为 {100*pair["difference"]:.1f} 个百分点，按场景家族重抽样的 95% 区间为 [{100*pair["family_ci95"][0]:.1f}, {100*pair["family_ci95"][1]:.1f}]。C 胜、平、负分别为 {pair["wins"]}、{pair["ties"]}、{pair["losses"]} 份。',
              "", "## 自动指标","","逐样本按参考句匹配下游更新，并从求值前保存的证据句对齐命题。自动指标按字面匹配，等义改写另计入语义复核。",
              "", "| 方法 | 参考句匹配率 | 计划召回率 | 计划精确率 | 有精确率的样本 |","|---|---:|---:|---:|---:|"])
    for m in METHODS:
        a=summary["process_evidence_alignment"].get(m,{})
        h.append(f'| {m} | {pct(summary["methods"][m]["exact_sentence_downstream"])} | {pct(a.get("recall"))} | {pct(a.get("precision"))} | {a.get("precision_denominator","—")} |')
    h.extend(["","## 复核与成本口径","","同一命题跨段出现时检查相互矛盾的陈述。评分接受等义表述。每个样本先计算正确比例，再对样本等权平均。完整答案还要求直接反馈落实、已有信息保留、正文一致且没有新增实质错误。",
              "", "D 复用 C 的建图与反馈绑定，成本表计入 C 前两阶段的共用成本。并发度为三，耗时含排队。R 使用从原文旧图和证据位置投影的参考结构。开发阶段使用过句子替换接口，正式结果采用直接生成全文。只依据本模型和本套规则型中文构造样本解释结果。",
              "", "逐项裁定见 scores/codex_decisions.json，配对数据见 scores/scores.csv，实际用量见 scores/usage.csv，原始调用保存在各样本、各方法目录。"])
    (base/"results.md").write_text("\n".join(h)+"\n",encoding="utf8")

if __name__=="__main__":main()

