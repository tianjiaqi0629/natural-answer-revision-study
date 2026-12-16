# 多条反馈下的中文答案修订

当两条更正共同影响一个结论时，模型能否把原文中的计算结果、摘要和处理建议一起改对？本实验用 40 份自建的中文业务答复，比较直接修订、无图复核和三种基于依赖图的修订流程。

[数据集说明](dataset/README.md) · [实验设计](natural_answer_revision_experiment_design.docx) · [正式结果](runs/full_v120_02/test/results.md) · [逐样本评分](runs/full_v120_02/test/scores/scores.csv) · [组会汇报](组会汇报-中文答案修订实验.html)

## 实验与结果

数据集 v1.2.0 含 8 份开发样本和 32 份正式样本。每份样本附有 2–4 条同轮反馈。报销审核和项目验收的业务背景参考了[两份财政部公开文件](dataset/gold/sources.json)。案情、金额、阈值和反馈由实验构造，模型参与撰写原答复，脚本负责组装文本和生成参考标注。

五组共用本地 Qwen3-4B-Instruct-2507 Q4_K_M 权重。主指标先按样本计算应当改变的衍生结论中改对的比例，再对 32 份样本等权平均。

| 组别 | 修订方法 | 交付完整终稿 | 下游语义正确率 | 全文通过 |
| --- | --- | ---: | ---: | ---: |
| B | 一次性直接修订 | 32/32 | 40.1% | 8/32 |
| B+ | 无图计划与复核 | 28/32 | 43.2% | 8/32 |
| C | 自动建图，批量修订 | 23/32 | 45.8% | 10/32 |
| D | 复用 C 的图，逐条处理 | 23/32 | 25.5% | 5/32 |
| R | 使用参考旧图，批量修订 | 31/32 | 62.5% | 15/32 |

正式实验共 160 次运行，缺失终稿的 23 次按失败计分。C 比 B+ 高 2.6 个百分点，按场景家族重抽样的 95% 区间为 −15.6 至 +20.3 个百分点，尚不足以确认优势。R 额外获得参考旧图和证据位置，用于诊断。语义评分由 Codex 单次复核，未做双人盲评。

## 本地核验

下载整个仓库并解压，或通过 Git 克隆。可在本地打开组会汇报 HTML 查看图文结果。以下命令在仓库根目录执行，使用 Python 3.12 标准库，无需模型权重。

1. 校验样本、参考答案、规则和文件指纹。

   ```shell
   python -B -X utf8 dataset/validate_dataset.py dataset
   ```

2. 将逐次推理记录解压到原目录，然后使用已保存的复核结果重新生成统计表。重算会写入 `runs/full_v120_02/test/`，建议在副本内操作。

   ```shell
   python -m zipfile -e run-traces-v1.2.0.zip .
   python -B -X utf8 src/report_study.py
   ```

   请先解压再运行汇总脚本。压缩包保存开发、校准和正式运行的详细记录，包含样本级输入输出、阶段耗时和失败状态。压缩包的 SHA-256 为 `996ac1faaf1236f7a64916e00ae91b75362844c8b921868a367fb8383a309b85`。

## 从头运行

在新的工作目录中仅复制 `dataset/` 和 `src/`，使运行目录为空。脚本会跳过已有状态的任务。重新推理时需要重新复核新输出，避免复用旧评分。

本次运行用 llama.cpp b7954 在本机 CPU 上提供推理服务。请另备服务端和与[原始运行清单](runs/full_v120_02/test/manifest.json)中 SHA-256 一致的 GGUF 文件。将权重放在工作目录的 `runtime/qwen3-4b-instruct-2507.gguf`，从该目录的上一级启动服务。

```shell
llama-server -m runtime/qwen3-4b-instruct-2507.gguf --alias qwen3-4b-instruct-2507-q4_K_M --host 127.0.0.1 --port 18237 --ctx-size 24576 --parallel 3 --threads 8 --threads-batch 14 --n-gpu-layers 0 --chat-template chatml --cache-ram 0 --spec-type ngram-simple --spec-ngram-size-n 5 --draft-max 24
```

在同一工作目录的另一个终端运行五组对照。

```shell
python -B -X utf8 src/run_study.py dev
python -B -X utf8 src/run_study.py test
python -B -X utf8 src/score_study.py test
```

`src/score_study.py` 导出自动评分和匿名复核材料。语义评分需要另行复核，处理脚本见 [codex_review.py](src/codex_review.py) 和 [grade_review.py](src/grade_review.py)。

## 归档说明

- [正式实验脚本](src/run_study.py) 与 [开发脚本](src/run_dev.py) 保留原版。其依赖的 `local_agent.py` 和 `calculator.py` 已从早期项目复制到 `src/`，独立下载后即可导入。
- 运行清单中的模型路径已改为相对路径。仓库不含模型权重、推理服务程序或服务器日志。
- 实验设计书末尾的两份预实验报告链接和历史调度脚本 `finish_local.ps1` 依赖原工作区。核验本次实验可直接使用上面的命令。
