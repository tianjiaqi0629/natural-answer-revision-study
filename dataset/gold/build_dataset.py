"""Build and check the public revision cases and the private reference labels."""

import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import itertools
import json
from pathlib import Path
import random
import re

from recipes import ACCEPT, EXPENSE, families, num, parallel_records


VERSION = "1.2.0"
SEED = 20261203
TOKEN = re.compile(r"\[\[([a-z_]+)\]\]")
HAN = re.compile(r"[\u3400-\u9fff]")
FEEDBACK_ALIASES = {
    "城际车票金额": "城际段的票款",
    "站点接驳金额": "到站换乘的费用",
    "计费住宿晚数": "协议房费要计的夜数",
    "每晚协议价": "每夜按协议计的房价",
    "去程客运票额": "去时那张客车票的金额",
    "返程客运票额": "回程客车的票款",
    "每日补助标准": "一天的补助金额",
    "车辆出行审批单": "用车那笔申请的出行批准材料",
    "耗材发票原件": "耗材付款所要的原票",
    "主程车票金额": "主线路车票的票款",
    "协议内住宿费": "约定范围内的房费",
    "场景测试": "对现场使用情形的测试",
    "运维交接签字": "运维接收签认",
    "资料交付分数": "材料移交这个分项的得分",
    "接收方签章": "接管单位的盖章件",
    "归档备用证明": "资料归档里那份备选凭证",
    "抽样复测": "抽取样本后的再次测试",
    "物资组实收数量": "仓储那组实际收到的套数",
    "使用培训": "面向使用人员的培训",
    "合格补助天数": "符合发补贴条件的天数",
}
SOURCES = {
    EXPENSE: {
        "source_id": "travel_expense_2013_531",
        "title": "中央和国家机关差旅费管理办法",
        "issuer": "财政部",
        "document_number": "财行〔2013〕531号",
        "url": "https://www.gov.cn/gongbao/content/2014/content_2667621.htm",
        "html_sha256": "3ab1b42259ea3a80dd4966660ce4709da5908415a897973519d9fd2c9f0ff7e1",
        "evidence": [{"locator": "第二十四条",
                      "excerpt": "差旅费报销时应当提供出差审批单、机票、车票、住宿费发票等凭证。"}],
        "use": "取审批与票据分项核验作为背景。各案金额、简审限额与例外均在案内设定。",
    },
    ACCEPT: {
        "source_id": "procurement_acceptance_2016_205",
        "title": "财政部关于进一步加强政府采购需求和履约验收管理的指导意见",
        "issuer": "财政部",
        "document_number": "财库〔2016〕205号",
        "url": "https://www.mof.gov.cn/gp/xxgkml/gks/201612/t20161202_2511879.htm",
        "html_sha256": "a1bd3a1c4236a714e8fc4cc0daccc7d3edfb9261f0eec799f8b16e06878133d0",
        "evidence": [
            {"locator": "第四项", "excerpt": "采购需求、项目验收标准和程序应当作为采购合同的附件。"},
            {"locator": "第八项", "excerpt": "验收时，应当按照采购合同的约定对每一项技术、服务、安全标准的履约情况进行确认。"},
        ],
        "use": "取按合同逐项确认与留存材料作为背景。各案条件、评分与例外均在案内设定。",
    },
}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=stream)


def mention(key):
    return "[[" + key + "]]"


def decisions(family):
    used = {key for step in family.steps for key in step.inputs}
    return tuple(step.fact for step in family.steps if step.fact.key not in used)


def sentence(fact, verb="为"):
    return fact.label + verb + mention(fact.key) + "。"


def alternate_result(fact, index):
    formats = (
        "{label}仍按当前记录填为「{value}」。",
        "处理栏对应的「{label}」填为「{value}」。",
        "向经办人反馈时，{label}写作「{value}」。",
    )
    return formats[index % len(formats)].format(label=fact.label, value=mention(fact.key))


NOTES = {
    EXPENSE: (
        (
            "同一任务的票据和审批材料分开登记。票据先核对出行人员、活动范围和日期，再按照报销审核表中的对应栏确认金额。"
            "业务签收信息随原申请归档，财务处理所用的附件从票据索引进入。申请人写在邮件中的估算金额另存在来函，提交给经办人员时应标明材料的版本。",
            "凭证核验的纸面盖章件有扫描副本，持原件的岗位在底稿上登记材料去向。核验时采用单据所载人民币金额，"
            "票据开具时间与活动、车辆或住宿记录相对照。表中如有转记项目，可从附件上的申请编号回查原始业务材料。",
            "业务系统的支付流水在后续经办环节生成。财务沟通单可同时附上这一版底稿和业务编号，接手人员据此查询审核范围及凭证状态。"
            "单据发生退回或正式支付时，应保留相应文书与当前意见的关联。",
        ),
        (
            "原申请按业务事项建档，票根与审批记录使用不同的附件类别。接收人员查验本批单据后把可核验的项目登记在审核表，"
            "对同一事项重复发送的扫描件按登记编号归并。其他任务所用的凭证仍登记在各自申请里，便于付款经办根据一份申请定位对应的附件。",
            "本批材料按照收件顺序登记。经办岗位凭申请号核对票据内容、出行记录或业务签收信息，纸面原件和内部审核表分处不同档案。"
            "这里的金额使用人民币口径，凭证上的日期和申请号作为同批材料的核对依据。",
            "审核沟通单应携带申请编号与这次核验表的版本，申请人可以据此向经办人查询进度。如果还有附件补送，经办人先核对材料来源，"
            "再把收件记录附在同一申请下。支付处理完成后，付款以业务系统流水为复查入口。",
        ),
        (
            "底稿从当前申请的材料册摘录，申请人和票据对应的业务活动已核对。临时送交的复印件随卷保留，由档案岗位登记其持有情况。"
            "申请审批与付款复核分别走各自流程，经办人可用业务编号连接两类记录。取到重新开具的凭证时，应保存原始提交的日期与渠道。",
            "附件目录对每份凭证记录申报编号和核验位置。核对人在表内引用经过核验的资料，用人民币列报费用。"
            "如果收件清单里另有纸面原件，复查可先找目录编号再核对原件及审核状态。活动本身的签到和人员确认仍保存在业务档案。",
            "核对页供申请人和经办岗确认接下来走哪个流程。需要对照原证据时，用申请编号找到本表和随卷附件，再看哪一栏关联该笔材料。"
            "付款时间和复核签收在后续流程中分别登记，便于经办人在同一申请下追踪。",
        ),
    ),
    ACCEPT: (
        (
            "检查表和合同附表对应同一交付批次。现场人员按交付清单登记实际检查的项目，供应方的材料报送另附签收记录。"
            "某项材料如需使用部门确认，可从材料目录查到送审岗位。原始现场记录由检查人员签名，归档时与本次验收意见保持关联。",
            "交接底稿按检查时间登记材料的名称和签收方。意见中的结果来自本批次核验记录，文件目录中还能查到相应原件。"
            "归档时可以将供应方已经送交的文件和检查人员自己形成的记录分别收存，以便区分记录的责任人。",
            "项目经办可按上述意见填写验收沟通单，并向有关收件岗位提供本次核对表。正式文件按合同要求留存签署记录，"
            "之后的材料如需追加，仍应明确所属交付批次。接受转交的岗位可用同一项目号调阅材料和验收意见。",
        ),
        (
            "使用岗位填写现场检查信息，接收岗位在材料目录登记供应方提交的交付文件。意见汇总时按本批约定处理，"
            "其他批次的检查结果在各自验收记录中保留。对应的合同附件和档案编号应随这份意见转交，避免经办人员引用另一批资料。",
            "材料核验表中的编号可回溯到交付清单和现场记录。签认件由相应接收岗位保管，核对人员根据记载的接收部门确认适用范围。"
            "提交时间和核验时间在底稿上分开记录，经办人员可用来追溯材料的流转顺序。",
            "本意见与现场检查表一起供通知有关岗位。签认、交卷与资料入库均按本项目合同指定的流程分别登记。"
            "如经办人员需要向接收方复核某项材料，可按清单上的编号追到原件与提交记录。",
        ),
        (
            "此次核验围绕本次交付清单展开，提交材料中同时有现场使用人和交付方的记录。合同适用条款与对应的验收附件一起入卷。"
            "若交付方提交同名新版材料，经办岗应登记收件日期和原记录编号，复查人员据此核对引用的是当前批次。",
            "现场复核组以接收清单确认材料属于本案，再在检查表里登记结论。分项材料的签收人与意见签发岗位在现场底稿上分别记录。"
            "书面文件原件由附件管理岗收存，验收答复所引用的底稿可以通过同一交付批次号调取。",
            "经办人员使用本次意见和登记表整理后续通知，发送时保留案名及附件索引。交付档案包含现场记录、合同附表和正式验收材料，"
            "查询签收或报送状态时可以从索引找到原始文档。",
        ),
    ),
}


def natural_sections(family, variant, supplemental, index, *, revised):
    answers = decisions(family)
    result_keys = {fact.key for fact in answers}
    middle = [step.fact for step in family.steps if step.fact.key not in result_keys]
    present = [fact for fact in family.facts if revised or fact.key != family.optional]
    mid_text = "".join(sentence(fact, "核得") for fact in middle)
    restatement = "".join(alternate_result(fact, index) for fact in answers)
    rules = "".join(mention(f"rule_{key}") for key in rule_evidence(family).values())
    facts = "".join(sentence(fact, "记为") for fact in present)
    supplemental_notes = "".join(sentence(fact, "登记为") for fact in supplemental)
    archive_ref = mention("archive_primary") + "，" + mention("archive_secondary") + "。"
    scope_note, record_note, action_note = NOTES[family.domain][index % 3]
    if family.domain == EXPENSE:
        return [
            ("审核摘要",
             f"{variant.name}的审核意见如下。{''.join(sentence(fact) for fact in answers)}"
             "此处给出报销流转建议，付款仍由经办岗依内部流程办理。后文列清楚本次使用的单据、计算口径和需要保留的附件，方便申请人拿本答复逐笔核对。"),
            ("申请范围",
             variant.context + f"这次核对以「{family.record}」为工作底稿。" + scope_note),
            ("底稿与凭证",
             f"{family.record}记录了本批次核验结果。{facts}" + record_note),
            ("审核口径", rules +
             f"{family.focus}的用语随本次申请材料保留。金额以审核记录确定的单位计算，付款记录和业务材料分别归卷。"
             "如果经办人补交材料，审核表应关联补交记录的编号与收到时间，以便后续人员辨认引用的是哪一次核对。"
             "审批人的签收动作在付款流程中另行记录。对已经核验的凭证，答复中的简写与档案中的正式材料名称保持对应。"),
            ("金额与后续处理",
             mid_text + restatement + f"经办人可以用「{family.record}」对照材料中的相关条目。" + action_note),
            ("另外记录的归档事项",
             archive_ref + supplemental_notes +
             "这一事项由材料交接岗位登记，与本次费用审核分栏归档。归档索引采用任务名称和申请号，"
             "费用材料及业务签收材料分别由对应经办岗位保管。后续查询凭证来源时，可从归档索引进入原始单据，再回看审核表和处理意见。"
             "申请材料中的个人联系方式在共享附件里按机构现行流程处理。"),
        ]
    return [
        ("验收摘要",
         f"{variant.name}的核对意见如下。{''.join(sentence(fact) for fact in answers)}"
         "这份答复连同附表交给项目经办人，用于汇总本批次的检查结果。正式验收材料由合同约定的有关人员处理后归档。"),
        ("项目范围及资料来历",
         variant.context + f"本次参考「{family.record}」与合同相应条款。" + scope_note),
        ("材料核验",
         f"根据{family.record}，本批次暂按以下核验记录判断。{facts}" + record_note),
        ("合同判定依据", rules +
         f"{family.focus}对应本次交付范围。验收意见应写明所用条款和相关证据，归档时保留同批次的合同附件。"
         "独立登记的材料可作为追溯记录，是否参加结论判断以相应判定条件为准。复核人员在交付清单中保留检查记录及负责人，"
         "如果提交了补充材料，要在目录上登记来源和收件人。"),
        ("处理意见",
         mid_text + restatement + action_note),
        ("单独归档记录",
         archive_ref + supplemental_notes +
         "这条记录来自日常交付登记，留在项目的辅助材料部分。需要出具档案清单时，可以直接引用原登记。"
         "验收人员把本次意见和补充材料各自登记在相应目录，其中日常交付记录保留原档案签收信息，"
         "以便项目经办人核对既有登记。材料位置变动时由接收岗在档案索引中更新。"),
    ]


def render(sections, snippets):
    """Render plain prose and register exact spans for the private labels."""
    pieces, occurrences = [], {}
    offset = 0
    for number, (title, body) in enumerate(sections, 1):
        prefix = title + "\n"
        pieces.append(prefix)
        offset += len(prefix)
        cursor = 0
        for match in TOKEN.finditer(body):
            chunk = body[cursor:match.start()]
            pieces.append(chunk)
            offset += len(chunk)
            key = match[1]
            text = snippets[key]
            pieces.append(text)
            occurrences.setdefault(key, []).append({"section": number, "start": offset,
                                                    "end": offset + len(text), "text": text})
            offset += len(text)
            cursor = match.end()
        tail = body[cursor:] + "\n\n"
        pieces.append(tail)
        offset += len(tail)
    return "".join(pieces).rstrip(), occurrences


def evaluate(op, inputs, parameter):
    if op == "sum":
        return sum(value for value in inputs if value is not None)
    if op == "product":
        a, b = inputs
        return a * b
    if op == "at_most":
        return inputs[0] <= parameter
    if op == "at_least":
        return inputs[0] >= parameter
    if op == "all":
        return all(inputs)
    if op == "any":
        return any(inputs)
    raise ValueError(f"Unknown operation: {op}")


def propagate(initial, steps):
    values = initial.copy()
    for step in steps:
        values[step.fact.key] = evaluate(step.op, [values[key] for key in step.inputs], step.parameter)
    return values


def probe_values(step, before, after):
    base = tuple(before[key] for key in step.inputs)
    revised = tuple(after[key] for key in step.inputs)
    probes = [("original", base), ("revised", revised)]
    if step.op in ("at_most", "at_least"):
        probes += [("boundary_minus_one", (step.parameter - 1,)),
                   ("boundary", (step.parameter,)), ("boundary_plus_one", (step.parameter + 1,))]
    if step.op in ("all", "any"):
        probes += [("condition_combination", args)
                   for args in itertools.product((False, True), repeat=len(step.inputs))]
    return [{"kind": name, "inputs": dict(zip(step.inputs, values, strict=True)),
             "expected": evaluate(step.op, values, step.parameter)}
            for name, values in probes]


def descends(start, edges):
    reached, pending = set(), [start]
    while pending:
        current = pending.pop()
        for source, target in edges:
            if current == source and target not in reached:
                pending.append(target)
                reached.add(target)
    return reached


def augment(family, index):
    """Add edited record-keeping fields to selected cases to vary batch size."""
    count = 2 + index % 3
    if (family.split == "dev" and index % 4 == 0) or index % 8 == 3:
        return [
            (num("sleeves", "这次交卷的封套数量", "个"), count + 1, count + 2),
            (num("copies", "留存的副本数量", "份"), count, count + 1),
        ]
    if index % 4 == 1:
        return [(num("copies", "留存的副本数量", "份"), count, count + 1)]
    return []


def feedback_text(fact, after, index, new):
    show = fact.display(after)
    if new and type(after) is int:
        return f"补记一条已核对的费用。{fact.label}为{show}，对应同一申请，凭证有效，也符合本次约定。"
    if new:
        return f"收到补交材料。{fact.label}{show}，范围就是本批交验，请纳入这次答复。"
    formats = (
        "我重新对了{label}这一栏，请以「{value}」为准。",
        "核对后的记录是「{label}：{value}」，请更新。",
        "{label}请改为「{value}」，这是本次经办人确认的新记录。",
        "底稿中{label}那一项需要更正，确认结果为「{value}」。",
    )
    label = fact.label
    if index % 3:
        for original, alias in FEEDBACK_ALIASES.items():
            if label == original or label.endswith("的" + original):
                label = label.removesuffix(original) + alias
                break
    return formats[index % len(formats)].format(label=label, value=show)


def place_sections(sections, index):
    """Vary which evidence the reader encounters first while keeping the task identical."""
    orders = ((0, 1, 2, 3, 4, 5), (0, 1, 3, 2, 4, 5), (0, 1, 2, 5, 3, 4))
    return [sections[offset] for offset in orders[index % len(orders)]]


def rule_evidence(family):
    """Both records cite the same text when the rule applies to each separately."""
    evidence = {}
    for step in family.steps:
        evidence.setdefault(step.rule, step.fact.key)
    return evidence


def with_parallel_record(family, variant, record):
    facts, steps, before, after = [], [], [], []
    for position, scope in enumerate(record.scopes):
        active = position == record.edited
        prefix = ("first_", "second_")[position]

        def scoped(fact):
            return replace(fact, key=prefix + fact.key, label=scope + "的" + fact.label)

        facts.extend(scoped(fact) for fact in family.facts)
        for step in family.steps:
            rule = step.rule.replace("该限额只用于这笔申请。", "每张申请单分别适用上述限额。")
            steps.append(replace(step, fact=scoped(step.fact), rule=rule,
                                 inputs=tuple(prefix + key for key in step.inputs)))
        before.extend(variant.before if active else record.other_facts)
        after.extend(variant.after if active else record.other_facts)

    context = record.context + "以下规则对两份记录分别适用，每项计算和判断均取同一对象的材料。"
    optional = None
    if family.optional:
        optional = ("first_", "second_")[record.edited] + family.optional
    return (replace(family, facts=tuple(facts), steps=tuple(steps), optional=optional),
            replace(variant, before=tuple(before), after=tuple(after), context=context))


def build_case(case_id, family, variant, index):
    family, variant = with_parallel_record(family, variant, parallel_records[variant.name])
    additions = augment(family, index)
    supplemental = tuple(fact for fact, _, _ in additions)
    before_raw = dict(zip((fact.key for fact in family.facts), variant.before, strict=True))
    after_raw = dict(zip((fact.key for fact in family.facts), variant.after, strict=True))
    for fact, before_value, after_value in additions:
        before_raw[fact.key] = before_value
        after_raw[fact.key] = after_value
    all_facts = {fact.key: fact for fact in (*family.facts, *supplemental, *(step.fact for step in family.steps))}
    old = propagate(before_raw, family.steps)
    new = propagate(after_raw, family.steps)
    labels = {key: fact.label for key, fact in all_facts.items()}
    edge_old = [(source, step.fact.key) for step in family.steps for source in step.inputs
                if old[source] is not None]
    edge_new = [(source, step.fact.key) for step in family.steps for source in step.inputs
                if new[source] is not None]
    changed = [key for key in before_raw if before_raw[key] != after_raw[key]]
    delta = set(changed)
    feedback_order = changed.copy()
    random.Random(SEED + index).shuffle(feedback_order)
    feedback = [{"id": f"F{number:02d}", "target": key,
                 "operation": "add" if old[key] is None else "replace",
                 "text": feedback_text(all_facts[key], new[key], index + number, old[key] is None)}
                for number, key in enumerate(feedback_order, 1)]
    original_snippets = {key: fact.display(old[key]) for key, fact in all_facts.items()}
    revised_snippets = {key: fact.display(new[key]) for key, fact in all_facts.items()}
    archive_primary, _, archive_secondary = variant.archive.rstrip("。").partition("，")
    assert archive_primary and archive_secondary
    archive_items = {"archive_primary": archive_primary, "archive_secondary": archive_secondary}
    for snippets in (original_snippets, revised_snippets):
        snippets.update({f"rule_{step.fact.key}": step.rule for step in family.steps})
        snippets.update(archive_items)
    sections = place_sections(natural_sections(family, variant, supplemental, index, revised=False), index)
    revision = place_sections(natural_sections(family, variant, supplemental, index, revised=True), index)
    original, old_positions = render(sections, original_snippets)
    answer, new_positions = render(revision, revised_snippets)
    terminals = {fact.key for fact in decisions(family)}
    impacted_by = {key: sorted(item["id"] for item in feedback if
                               key in descends(item["target"], edge_new)) for key in all_facts}
    annotations = []
    for key, fact in all_facts.items():
        role = "conclusion" if key in terminals else ("fact" if key in before_raw else "intermediate")
        if key in delta:
            expected_action = "add_fact" if old[key] is None else "correct_fact"
        elif old[key] != new[key]:
            expected_action = "update_derived"
        elif impacted_by[key]:
            expected_action = "recheck_and_retain"
        else:
            expected_action = "retain_unaffected"
        annotations.append({
            "id": key, "label": labels[key], "role": role, "expected_action": expected_action,
            "before": old[key], "after": new[key], "unit": fact.unit,
            "before_text": original_snippets[key] if old[key] is not None else None,
            "after_text": revised_snippets[key], "old_mentions": old_positions.get(key, []),
            "reference_mentions": new_positions[key], "affected_by_feedback": impacted_by[key],
        })
    for number, (key, value) in enumerate(archive_items.items(), 1):
        annotations.append({
            "id": key, "label": f"独立归档事实 {number}", "role": "fact", "expected_action": "retain_unaffected",
            "before": value, "after": value, "unit": "", "before_text": value,
            "after_text": value, "old_mentions": old_positions[key],
            "reference_mentions": new_positions[key], "affected_by_feedback": [],
        })
    evidence = rule_evidence(family)
    rules = [{"result": step.fact.key, "text": step.rule, "operation": step.op,
              "inputs": list(step.inputs), "parameter": step.parameter,
              "old_source_spans": old_positions[f"rule_{evidence[step.rule]}"],
              "test_points": probe_values(step, old, new)}
             for step in family.steps]
    topics = {"han_count": len(HAN.findall(original)), "sections": len(sections),
              "feedback_count": len(feedback), "cross_section_conclusions": sorted(terminals),
              "co_affected_conclusions": sorted(key for key in terminals if len(impacted_by[key]) >= 2)}
    public = {"case_id": case_id, "split": family.split, "original_answer": original,
              "feedback": [item["text"] for item in feedback]}
    gold = {"case_id": case_id, "split": family.split, "title": variant.name, "domain": family.domain,
            "category": family.category, "family": family.key, "source_id": SOURCES[family.domain]["source_id"],
            "feedback_map": feedback, "propositions": annotations, "rules": rules,
            "graph_before": [{"from": a, "to": b} for a, b in edge_old],
            "graph_after": [{"from": a, "to": b} for a, b in edge_new],
            "added_edges": [{"from": a, "to": b} for a, b in edge_new if (a, b) not in edge_old],
            "profile": topics, "reference_answer": answer}
    return public, gold


def make_records():
    catalog = [(family, item) for family in families for item in family.variants]
    random.Random(SEED).shuffle(catalog)
    return [build_case(f"N{index:03d}", family, item, index)
            for index, (family, item) in enumerate(catalog, 1)]


def files_digest(folder):
    files = ("cases.jsonl", "gold/labels.jsonl", "gold/sources.json")
    return {name: sha256((folder / name).read_bytes()).hexdigest() for name in files}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pairs = make_records()
    assert Counter(public["split"] for public, gold in pairs) == {"dev": 8, "test": 32}
    args.output.mkdir(exist_ok=True)
    if (args.output / "cases.jsonl").exists() or (args.output / "manifest.json").exists():
        parser.error("Choose a fresh output directory to preserve the existing dataset.")
    gold_dir = args.output / "gold"
    gold_dir.mkdir(exist_ok=True)
    write_jsonl(args.output / "cases.jsonl", [public for public, gold in pairs])
    write_jsonl(gold_dir / "labels.jsonl", [gold for public, gold in pairs])
    write_json(gold_dir / "sources.json", list(SOURCES.values()))
    write_json(args.output / "manifest.json", {
        "version": VERSION, "seed": SEED, "split_counts": {"dev": 8, "test": 32},
        "public_fields": ["case_id", "split", "original_answer", "feedback"],
        "public_data": "cases.jsonl", "reference_data": "gold/labels.jsonl",
        "hashes": files_digest(args.output),
    })
    for split in ("dev", "test"):
        print(split, Counter(gold["domain"] + "/" + gold["category"] for public, gold in pairs
                             if gold["split"] == split))
    counts = [gold["profile"]["han_count"] for public, gold in pairs]
    print("Han character range:", min(counts), max(counts))


if __name__ == "__main__":
    main()
