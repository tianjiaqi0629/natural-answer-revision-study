"""Case recipes and Chinese source material authored for this dataset."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Fact:
    key: str
    label: str
    unit: str = ""
    wording: tuple[str, str] | None = None

    def display(self, value):
        if value is None:
            return "尚未登记"
        if self.wording is not None:
            return self.wording[int(value)]
        return f"{value}{self.unit}"


@dataclass(frozen=True)
class Step:
    fact: Fact
    op: str
    inputs: tuple[str, ...]
    rule: str
    parameter: int | None = None


@dataclass(frozen=True)
class Variant:
    name: str
    before: tuple
    after: tuple
    context: str
    archive: str


@dataclass(frozen=True)
class Family:
    key: str
    domain: str
    category: str
    split: str
    record: str
    focus: str
    facts: tuple[Fact, ...]
    steps: tuple[Step, ...]
    variants: tuple[Variant, ...]
    optional: str | None = None


def num(key, label, unit="元"):
    return Fact(key, label, unit)


def bit(key, label, no, yes):
    return Fact(key, label, wording=(no, yes))


def add(key, label, inputs, rule, unit="元"):
    return Step(num(key, label, unit), "sum", tuple(inputs.split()), rule)


def product(key, label, inputs, rule):
    return Step(num(key, label), "product", tuple(inputs.split()), rule)


def limit(key, label, source, boundary, false, true, rule, direction="max"):
    return Step(bit(key, label, false, true), "at_most" if direction == "max" else "at_least",
                (source,), rule, boundary)


def gate(key, label, inputs, false, true, rule, op="all"):
    return Step(bit(key, label, false, true), op, tuple(inputs.split()), rule)


EXPENSE, ACCEPT = "expense_reimbursement", "project_acceptance"
CHANGE, STABLE, SEPARATE, NEW = "shared_change", "shared_stable", "independent_branches", "new_fact"


def receipt_family(key, category, split, record, focus, facts, subtotal, cutoff, variants,
                   optional=None, extra_steps=()):
    decision = limit("decision", "审核建议", subtotal.fact.key, cutoff, "转人工审核", "按简易流程报销",
                     f"按「{focus}」办理时，{subtotal.fact.label}不超过{cutoff}元的申请可以走简易流程，"
                     f"超过{cutoff}元须转人工审核。该限额只用于这笔申请。")
    return Family(key, EXPENSE, category, split, record, focus, tuple(facts),
                  (*extra_steps, subtotal, decision), tuple(variants), optional)


def accept_family(key, category, split, record, focus, facts, steps, variants, optional=None):
    return Family(key, ACCEPT, category, split, record, focus, tuple(facts), tuple(steps),
                  tuple(variants), optional)


families = [
    receipt_family("fare_connections", CHANGE, "test", "联程交通费用核对表", "联程费用审核单",
        [num("rail", "城际车票金额"), num("shuttle", "站点接驳金额")],
        add("subtotal", "联程申报合计", "rail shuttle", "联程申报只汇总城际车票和当次站点接驳，两栏金额相加。"), 420,
        [Variant("湿地巡检交通报销", (270, 120), (290, 145),
                 "申请人从驻地到郊区巡检站参加晨间点位核查。去程列车与到站后的接驳分别出票，两段均发生在批准的出行时段。返程由接站人员安排，申报人没有在这笔联程里列返程费用。",
                 "出行任务单已由值班主管签认，任务起止日期可与出车台账对照。"),
         Variant("区域档案移交交通报销", (310, 84), (327, 105),
                 "移交人员携带待入库档案前往城区接收点。铁路运行区段和车站到档案库的摆渡服务来自不同供应方，申请将两笔归在同一线路下，档案搬运服务单另归物资交接。",
                 "档案交接回执已收齐，接收单位的签收日期有原件可供检查。")]),
    receipt_family("boarding_nights", CHANGE, "test", "驻点住宿明细表", "驻点住宿简审约定",
        [num("nights", "计费住宿晚数", "晚"), num("night_rate", "每晚协议价")],
        add("subtotal", "住宿审核金额", "lodging", "住宿审核金额取本次符合协议的住宿费。"), 710,
        [Variant("场馆设备联调住宿审核", (2, 225), (3, 250),
                 "联调人员在场馆交付前驻点，住宿清单和签到表分别由酒店与项目现场保管。收费条目里注明晚数和协议单价，延迟退房和个人消费另开单据。",
                 "项目签到表已由场馆管理员签收，可以作为驻点任务的归档材料。"),
         Variant("郊区线路巡检住宿审核", (2, 205), (3, 245),
                 "巡检小组按夜间窗口安排现场工作，住宿地点靠近集合点。申请对象是列在住宿明细里的合规房费，同行人员的住宿另有个人申请单。",
                 "夜间作业安排已在巡检台账登记，值守交接已经办结。")],
        extra_steps=(product("lodging", "协议房费", "nights night_rate",
                             "协议房费按符合条件的住宿晚数乘每晚协议价计算，个人消费从独立单据处理。"),)),
    receipt_family("meeting_travel_dev", CHANGE, "dev", "会务交通核对表", "会务报销内部流程",
        [num("coach", "会场拼车分摊额"), num("metro", "地铁报销额")],
        add("subtotal", "会务交通合计", "coach metro", "同一会务行程的交通合计由拼车分摊额与地铁报销额组成。"), 160,
        [Variant("展务布置交通审核", (99, 45), (109, 55),
                 "布展同事按通知在闭馆后配合搭建。去程集中拼车，返程由当事人自行换乘地铁，两种凭证分别从订车平台和出行清单取得。",
                 "布展签到由场馆负责人确认，人员名单已归入会务档案。")]),

    receipt_family("rural_route_spend", STABLE, "test", "乡镇往返交通明细", "乡镇工作交通审核单",
        [num("outbound", "去程客运票额"), num("return", "返程客运票额")],
        add("subtotal", "往返合计", "outbound return", "往返合计按同一次任务的去程票额和返程票额相加。"), 275,
        [Variant("乡站走访交通审核", (138, 101), (147, 113),
                 "走访安排在村站开放日，去程和返程采用两条客运线路。返程票上有中转站名称，审核只采纳列入活动路线的实际区段。",
                 "走访工作记录有村站经办人员的签字，活动材料已依数量归档。"),
         Variant("流动服务点巡查交通审核", (107, 122), (120, 135),
                 "申请人按轮值表往返流动服务点，其中一个方向因班次调整改乘同等级客车。换乘期间个人支出由当事人另行结算。",
                 "巡查日程已由业务站复核，现场检查照片有独立的存档编号。")]),
    receipt_family("field_meal_days", STABLE, "test", "外勤补助核对表", "外勤补助处理说明",
        [num("days", "合格补助天数", "天"), num("daily", "每日补助标准")],
        add("subtotal", "补助申报额", "meal", "单笔补助申报额取合格天数对应的定额补助。"), 330,
        [Variant("支援咨询点外勤补助", (2, 85), (3, 95),
                 "临时咨询点在两个乡镇轮换布置。外勤记录按实际在点服务的日期登记，集中培训日由另一张签到表管理。财务从补助表读取合格天数和日标准。",
                 "排班联系人已确认，紧急联络表由综合组保管。"),
         Variant("外站材料归集补助", (2, 105), (3, 110),
                 "材料归集小组在服务点核对纸质表单，签到采用现场与线上记录相互补证。参加远程准备的日期列在工作记录内，合格天数以单独的出勤审核栏为准。",
                 "材料移交清册已确认完整，纸质档案装袋后已入库。")],
        extra_steps=(product("meal", "定额补助金额", "days daily",
                             "以合格补助天数乘相应日标准计算定额补助，天数以审核栏为准。"),)),
    receipt_family("archive_pickup_dev", STABLE, "dev", "归档交通票据明细", "归档外勤简审约定",
        [num("bus", "公交票款"), num("connection", "中转接驳票款")],
        add("subtotal", "交通申请总额", "bus connection", "本次交通申请总额等于公交票款加中转接驳票款。"), 130,
        [Variant("取件归档交通审核", (63, 44), (70, 51),
                 "档案员按借阅登记到两个柜点取回纸质材料。公交票与临时中转接驳票来自不同渠道，均列在当天的费用单里。",
                 "借阅登记已关闭，两项档案去向都能在出入库记录中查到。")]),

    Family("expense_invoice_independent", EXPENSE, SEPARATE, "test", "费用分栏复核单", "双栏费用处理说明",
        (num("cost", "活动住宿票面金额"), bit("approval", "车辆出行审批单", "尚缺", "已提交")),
        (limit("lodging_decision", "住宿审核结论", "cost", 380, "送住宿专项复核", "可按住宿简审办理",
               "住宿栏按票面金额独立处理，380元及以下进简审，超过380元送住宿专项复核。"),
         gate("vehicle_decision", "车辆款处理结论", "approval", "暂缓办理车辆款", "可继续办理车辆款",
              "车辆费用仅以该笔出行审批单是否提交判定，已提交可继续办理，缺单时暂缓。")),
        (Variant("外勤培训费用分栏审核", (359, False), (395, True),
                 "培训组织人把讲师住宿和志愿者备勤车辆合并发给财务，但提交时各填一栏。住宿走活动协议，备勤车辆走单独的派车申请，两栏采用各自负责人审批。",
                 "培训签到名册已移交会务岗，参训资格已完成复核。"),
         Variant("协作站值班费用分栏审核", (401, True), (367, False),
                 "协作站提交住宿费用与次日保障用车资料。旅馆由值班人员自订，保障车属于设备保障岗的独立调度。此次财务答复分别给出两个处理意见。",
                 "保障设备交接表已由现场双方签认，设备编号已归档。"))),
    Family("expense_cap_and_receipt", EXPENSE, SEPARATE, "test", "两笔申报分项清单", "分项报销处理单",
        (num("cost", "城际票据报销额"), bit("receipt", "耗材发票原件", "尚未到账", "已经补齐")),
        (limit("travel_decision", "城际车票处理意见", "cost", 510, "提交票额复核", "可入车票支付批次",
               "城际票据报销额至多510元可入车票支付批次，超过该界限时提交票额复核。"),
         gate("supply_decision", "耗材款处理意见", "receipt", "等候耗材发票", "可入耗材支付批次",
              "耗材费用由自己的发票原件决定，原件到账后可排入耗材支付批次。")),
        (Variant("站点核对差旅与耗材审核", (498, False), (526, True),
                 "站点工作人员先提交了出城车票，库房随后转交耗材说明。两笔有各自的凭证编码和支付批次，汇总答复只供经办人跟踪进度。",
                 "耗材领用签收数量已核对，仓库的实物交接记录完整。"),
         Variant("巡展技术支持两笔报销审核", (544, True), (505, False),
                 "巡展人员出城做展板维护，耗材由本地供应商分批交付。交通经费和耗材经费分账，附件在同封业务邮件送达但归入不同档案类别。",
                 "展板送回清点已完成，运输外包装由场地方接收。"))),
    Family("expense_separate_dev", EXPENSE, SEPARATE, "dev", "资料与车费分项表", "分项费用约定",
        (num("cost", "印务票面金额"), bit("receipt", "临时用车派车单", "缺失", "已收")),
        (limit("printing", "印务分项审核", "cost", 260, "送印务复核", "进入印务简审",
               "印务票面金额不超过260元进入印务简审，超过260元时送印务复核。"),
         gate("driving", "车辆分项审核", "receipt", "等待派车单", "进入车辆初审",
              "临时用车需要派车单，资料已收时进入车辆初审，派车单缺失时等待补充。")),
        (Variant("读书活动印务与用车审核", (247, False), (272, True),
                 "活动报名单和交通服务记录分别归综合岗及车辆岗。答复汇总印务报销和车辆材料状态，方便经办人统一查看。",
                 "参加人数已经按报名记录核实，借用图书已全部归还。"),)),

    receipt_family("supplemental_shuttle", NEW, "test", "转站票据复核清册", "转站费用处理约定",
        [num("ticket", "主程车票金额"), num("addition", "新增合规接驳费")],
        add("subtotal", "转站申报总额", "ticket addition",
            "申报总额先列主程车票。只有独立有效凭证支持的新增接驳费才计入，补入时将其加到主程车票。"), 480,
        [Variant("展区转站车票补报审核", (448, None), (458, 38),
                 "工作人员按改签后的站点安排到达展区。这封答复根据主程票据形成，转站接驳由活动方与申请人分别联系，发生自付时要对应这次出行任务。",
                 "展区变更通知已经在项目群归档，经办人与接待岗均签收。"),
         Variant("样品送检转站车费审核", (446, None), (455, 27),
                 "送检人员从市郊主站转去近郊试验点。主程票据已收，实验点接待岗按进场登记核对到站时间，额外接驳在交通表内采用单独列项。",
                 "样品编号在送检单和接收单上一致，样品已交给收样窗口。")],
        optional="addition"),
    receipt_family("supplemental_room_fee", NEW, "test", "驻场住宿报销登记", "驻场住宿简审约定",
        [num("room", "协议内住宿费"), num("service", "随房合规服务费")],
        add("subtotal", "驻场可申报金额", "room service",
            "驻场可申报金额取协议内住宿费。若补来的服务费有独立凭证且条款准许随房报销，也加进本次金额。"), 600,
        [Variant("远端测点驻场住宿审核", (554, None), (562, 45),
                 "外站测点离通勤线路较远，驻场安排一处协议旅馆供轮值人员使用。住宿主发票已和人员名单核对，本案某些随房服务须阅读相应开票说明。",
                 "测点日交接已记录在设备台账中，现场钥匙按规定交还。"),
         Variant("分拣线试运行住宿审核", (545, None), (555, 32),
                 "试运行观察时间跨越凌晨，负责人员按排班入住。房费来自协议账单，随房服务若符合约定，由酒店补附带编号的服务发票。",
                 "试运行排班表经现场主管签认，夜班联系人和电话已登记。")],
        optional="service"),
    receipt_family("expense_add_dev", NEW, "dev", "交流活动车票登记", "交流活动交通处理约定",
        [num("base", "城际车票金额"), num("extra", "合规换乘费用")],
        add("subtotal", "交通审核总额", "base extra",
            "交通审核总额以城际车票为基本项。审核通过的同趟换乘费用作为新增项目加进总额。"), 225,
        [Variant("交流日跨线交通费用审核", (202, None), (208, 22),
                 "交流日结束后申请人按承办方通知由其他线路返程。城际票列在原清单，按约定可提供有效的同趟换乘票据。",
                 "活动议程已经归档，承办联系人确认出席记录无缺项。")], optional="extra"),

    accept_family("service_signoff_and_tests", CHANGE, "test", "交付材料核验表", "本项目的验收约定",
        [bit("tests", "场景测试", "尚未通过", "已经通过"),
         bit("handover", "运维交接签字", "尚未完成", "已经完成")],
        [gate("eligible", "签署条件核验", "tests handover", "条件尚有缺项", "条件全部满足",
              "场景测试通过且运维交接完成签字，签署条件才全部满足。只完成一项时仍有缺项。"),
         gate("decision", "总体验收建议", "eligible", "暂缓签署验收书", "可以签署验收书",
              "签署条件全部满足时可以签署验收书。条件有缺项时暂缓签署。")],
        [Variant("场馆导览服务验收", (False, False), (True, True),
                 "供应商在三个展厅部署同一套导览流程。验收范围包含现场启用与后续运维移交，测试结论由使用部门填写，交接签字由承接运行的值班组回传。",
                 "设备标签和实物清单核对一致，备件由展厅库房独立入账。"),
         Variant("工位预约服务验收", (False, False), (True, True),
                 "预约服务用于跨楼层共享工位，物业在现场观察实际使用流程。场景测试完成后需由运维负责人确认接管，两个结果分别归入交付材料册。",
                 "设备位置清单经物业确认，原有房间编号沿用。")]),
    accept_family("acceptance_score", CHANGE, "test", "两项验收计分单", "合同计分附表",
        [num("accuracy", "样例准确性分数", "分"), num("delivery", "资料交付分数", "分")],
        [add("total", "验收评分合计", "accuracy delivery",
             "验收评分由样例准确性与资料交付两项相加，表内分数已经按照约定折算。", "分"),
         limit("decision", "总体验收建议", "total", 85, "进入整改复验", "可以出具通过意见",
               "合计达到85分时可出具通过意见，低于85分时进入整改复验。", "min")],
        [Variant("馆藏条目整理项目验收", (45, 33), (49, 38),
                 "本次检查馆藏条目的整理质量和移交材料。抽样记录用于计准确性，资料交付由接收人员按目录核查，两个评分栏的来源不同。",
                 "项目文件命名规则已经得到馆方确认，备份介质已贴登记标签。"),
         Variant("历史表册整理服务验收", (43, 32), (48, 39),
                 "供应商提交了旧表册的转录结果与整理交付册。核验人从纸质底稿抽样检查准确性，交付分来自档案接收小组在对照清单上的计分。",
                 "原件数量核验已完成，原件仍由档案库保管。")]),
    accept_family("accept_sign_and_restore_dev", CHANGE, "dev", "试运行验收核对单", "服务合同附表",
        [bit("restore", "恢复演练", "未完成", "已完成"), bit("sign", "运维负责人签认", "未签认", "已签认")],
        [gate("eligible", "接管条件核验", "restore sign", "尚有缺项", "符合要求",
              "接管条件要求恢复演练完成，且运维负责人签认。两项均落实时符合要求。"),
         gate("decision", "总体验收建议", "eligible", "保留待验收状态", "可以出具通过意见",
              "接管条件符合要求时出具通过意见，尚有缺项时保留待验收状态。")],
        [Variant("会议室排期服务试运行验收", (False, False), (True, True),
                 "采购范围包含排期页面与日常维护交接，运维人员在内测末期核查恢复流程。现场组汇总演练记录，接管确认从物业运维岗回收。",
                 "试点楼层已经张贴使用说明，联系人名单已交给服务台。")]),

    accept_family("acceptance_persistent_gate", STABLE, "test", "交付门槛检查表", "交付合同的签发约定",
        [bit("testing", "功能检查", "未通过", "已通过"),
         bit("training", "使用培训", "未完成", "已完成"),
         bit("signing", "接收方签章", "尚未收到", "已收到")],
        [gate("service_ready", "现场准备条件", "testing training", "现场准备尚缺项", "现场准备已就绪",
              "功能检查通过且使用培训完成时，现场准备才达到要求。"),
         gate("decision", "总体验收建议", "service_ready signing", "继续暂缓签署验收书", "可以签署验收书",
              "签署验收书须同时满足现场准备就绪和收到接收方签章。一项欠缺时继续暂缓签署。")],
        [Variant("资料查询终端验收", (False, False, False), (True, True, False),
                 "新终端放在服务窗口供当事人查询。功能检查集中核验现场的查询流程，培训工作交给窗口班组安排，接收方签章需从资产接收岗位回收。",
                 "终端与货运清单的序号一致，机身附件已经点清。"),
         Variant("轮值登记终端验收", (False, False, False), (True, True, False),
                 "终端用于内部轮值登记，现场人员按班轮流尝试提交。培训材料由负责轮值管理的岗位签发，资产接收签章单由另一个部门办理。",
                 "试点地点与交付计划一致，设备存放地点已登记。")]),
    accept_family("backup_channel", STABLE, "test", "资料验证与替代通道核验表", "本项目的合同附录",
        [bit("online", "在线记录有效性", "未核验通过", "已核验通过"),
         bit("paper", "纸质记录有效性", "未核验通过", "已核验通过"),
         bit("backup", "归档备用证明", "尚未生效", "已确认有效")],
        [gate("standard", "常规证据条件", "online paper", "常规证据不足", "常规证据充分",
              "常规核验要求在线记录和纸质记录两项都通过，任一项未通过时常规证据不足。"),
         gate("decision", "验收建议", "standard backup", "继续补证", "可以确认本项通过",
              "常规证据充分或归档备用证明有效，满足一项即可确认通过，两项均不满足时补证。", "any")],
        [Variant("远程教学资料交付验收", (True, True, True), (False, False, True),
                 "供应商提交的教学资料同时保存在在线库和纸质档案中，馆藏保留一套约定的备用证明。抽样发现若干在线标识和纸质记录需要复核。",
                 "培训播放设备的发放数量已经核对，设备发放不属于本项判定。"),
         Variant("预约窗口资料验收", (False, False, True), (True, True, True),
                 "窗口预约资料分别用于线上审阅和纸质归档。合同附录允许经认可的备用证明单独支持本项。负责人先归档了备用证明，在线和纸质记录由现场验收员补核。",
                 "试点窗口的排班表已发布，名单与业务平台主管核对一致。")]),
    accept_family("accept_score_stable_dev", STABLE, "dev", "场馆服务分值核对表", "服务采购合同附录",
        [num("service", "现场服务评分", "分"), num("records", "值班记录评分", "分")],
        [add("total", "验收评分合计", "service records", "现场服务评分和值班记录评分相加，得到评分合计。", "分"),
         limit("decision", "验收建议", "total", 75, "继续整改", "可以确认服务通过",
               "合计达到75分时可以确认服务通过，低于75分时继续整改。", "min")],
        [Variant("临时服务台支持验收", (49, 31), (47, 32),
                 "验收对象是短期服务台支援。驻点组核查现场告知和引导服务，综合岗从日志里抽查值班记录。两个分项以评分表的最终核对数为准。服务转接给常设岗位的工作安排已经另行发布。",
                 "服务台位置和开台日期与原计划一致，现场联系牌已归还。")]),

    accept_family("accept_independent_labs", SEPARATE, "test", "两个子包验收记录", "合同分包验收条款",
        [bit("record", "教学区操作记录", "未核验", "已通过核验"),
         bit("photo", "展陈区复位照片", "未交齐", "已交齐")],
        [gate("teaching", "教学区子包结论", "record", "保留教学区待验收", "可确认教学区通过",
              "教学区仅按约定的操作记录核验，记录通过便可确认该子包通过。"),
         gate("exhibit", "展陈区子包结论", "photo", "保留展陈区待验收", "可确认展陈区通过",
              "展陈区以复位照片是否交齐确认，通过该项材料核验即可确认展陈区子包。")],
        [Variant("研学场地整改验收", (False, True), (True, False),
                 "研学场地把教学区设备恢复和展陈区布置复位列在两个可分别签署的子包中。两个区域的验收人员各负责一个清单，答复按分区反馈。",
                 "通用消防疏散图已经张贴，场地方留有独立巡查记录。"),
         Variant("互动体验馆复位验收", (True, False), (False, True),
                 "场地分为面向课程教学的操作区和开放日展陈区，复位工作由两支施工小组完成。合同将教学区的操作记录和展陈区复位照片分别作为交验依据。",
                 "开放时间公告已经更新，入场通道指引与场地台账一致。")]),
    accept_family("accept_independent_quantity", SEPARATE, "test", "两项服务交付核对表", "分项验收附件",
        [num("kits", "物资组实收数量", "套"),
         bit("signature", "支持组交接签字", "未接收", "已收到")],
        [limit("supply", "物资组验收意见", "kits", 30, "物资组待补足", "物资组可以验收",
               "物资组按实收数量独立验收，达到30套即可验收，少于30套则待补足。", "min"),
         gate("support", "支持组验收意见", "signature", "支持组等待签字", "支持组可以验收",
              "支持组以自己的交接签字独立判定，收到即可验收，未收到时等待签字。")],
        [Variant("服务站启用物资和支持交付验收", (28, True), (31, False),
                 "新服务站的启用涉及物资组供货与支持组备勤。交付清单分别列入仓储盘点和服务交接两份材料，验收人员按所属子项给出反馈。",
                 "服务站营业公告已经发布，试点站的联系方式已校对。"),
         Variant("周末集市保障子项验收", (34, False), (27, True),
                 "保障工作分为周转物资准备和现场支持服务。货品件数由物资岗按实收登记，支持团队由组织方收取交接签字，合同允许分别确认。",
                 "集市撤场时段已经通知商户，卸货指引已放在公共信息板。")]),
    accept_family("accept_separate_dev", SEPARATE, "dev", "两项交付范围核验表", "分项验收约定",
        [bit("manual", "甲项操作手册", "尚未通过", "已经通过"),
         bit("video", "乙项训练视频", "尚未通过", "已经通过")],
        [gate("alpha", "甲项验收结论", "manual", "甲项需补交", "甲项符合要求",
              "甲项以操作手册是否通过为准，手册通过则符合要求。"),
         gate("beta", "乙项验收结论", "video", "乙项需补交", "乙项符合要求",
              "乙项独立核验训练视频，视频通过则该项符合要求。")],
        [Variant("培训内容分包验收", (False, True), (True, False),
                 "操作手册和视频由两个不同制作方提供，分别供资料培训和线上排练使用。验收答复沿用两张子项确认单的范围。",
                 "现场培训日程已经确定，场地申请已由行政组确认。")]),

    accept_family("accept_add_delivery_proof", NEW, "test", "交付凭证核验表", "项目验收附件",
        [bit("tests", "抽样复测", "未通过", "已通过"),
         bit("act", "补充联合签收单", "无有效件", "已确认有效")],
        [gate("evidence", "交付证据核验", "act", "联合签收证据不足", "已具备联合签收证据",
              "可核对的联合签收单进入证据核验，有有效签收单才认定联合签收证据齐备。"),
         gate("decision", "验收建议", "tests evidence", "保持待验收", "可以提交验收通过意见",
              "抽样复测通过且具备联合签收证据时，可提交验收通过意见，否则保持待验收。")],
        [Variant("纸质档案整理交付验收", (False, None), (True, True),
                 "供应商在阅览室内整理完第一批档案，整理质量由接收方抽样复测。联合签收单须由库管和交付方核对批次后共同签署，业务员此前仅送来单方送达信息。",
                 "档案存放柜位已安排，既有借阅权限维持现行设置。"),
         Variant("展示器材配件移交验收", (False, None), (True, True),
                 "交付方把展柜配件送到指定保管点，抽样检验其规格与包装。有效的联合签收单另由保管点提供，上面的交接日期应与配件批次对应。",
                 "柜体清单已在财产册登记，原柜体摆放位置无变更。")], "act"),
    accept_family("accept_add_exception", NEW, "test", "替代证据登记表", "合同例外条款",
        [bit("normal", "常规交验记录", "尚未通过", "已通过"),
         bit("work_done", "补测项目", "尚未通过", "已通过"),
         bit("authorization", "替代路径书面同意", "未见有效件", "已核验有效")],
        [gate("alternative", "替代条件核验", "work_done authorization", "替代条件不足", "替代条件成立",
              "补测通过且有经双方确认的书面同意时，替代验收条件成立。只补测通过时条件仍不足。"),
         gate("decision", "验收建议", "normal alternative", "继续暂缓验收", "可以提交验收通过意见",
              "常规交验通过或替代条件成立时，可提交通过意见，两条路径均不成立时暂缓。", "any")],
        [Variant("室内巡检设备验收", (False, False, None), (False, True, True),
                 "设备安装后，由使用部门验证巡检流程。约定优先走常规交验，但若场地暂停开放，可按合同登记补测和替代材料。书面同意的适用范围限于本次安装。",
                 "设备保管人已经登记，试用期限按交付函执行。"),
         Variant("周转托盘租赁项目验收", (False, False, None), (False, True, True),
                 "周转托盘按两处库点交接，常规交验记录缺少受影响库点的确认。合同允许在两方书面同意后用补测结果确认，补测之前应标明货物流转批次。",
                 "租赁登记的起租日期已经确认，托盘数量日账独立存档。")], "authorization"),
    accept_family("accept_add_dev", NEW, "dev", "调试服务验收材料表", "服务验收的约定",
        [bit("tests", "功能复测", "尚未通过", "已通过"),
         bit("notice", "补充管理方签认", "无有效件", "确认有效")],
        [gate("decision", "验收建议", "tests notice", "继续复核", "具备本项验收条件",
              "功能复测通过且管理方签认有效时，具备本项验收条件。")],
        [Variant("门厅指引设施调试验收", (False, None), (True, True),
                 "调试任务在门厅更换引导说明后进行，试用范围包括主入口和一层通道。现场组按点位核查指示方向，再把复测记录交给设施管理岗。管理方另用签认文件确认是否接收。",
                 "设施位置和既有点位登记一致，原有指引图档案已经收存。")], "notice"),
]


@dataclass(frozen=True)
class ParallelRecord:
    """Two named records in display order. Only one receives feedback on its business facts."""
    scopes: tuple[str, str]
    edited: int
    other_facts: tuple
    context: str


# Every case has two named records governed by the same rules.
# Values for the other record follow the family's fact order and its own case evidence.
parallel_records = {
    "展务布置交通审核": ParallelRecord(("布展组", "撤展组"), 0, (76, 42),
        "布展与撤展各有一张交通审核单，各组的拼车与地铁凭证按各自的会务行程登记。"),
    "临时服务台支持验收": ParallelRecord(("东厅服务台", "西厅服务台"), 1, (38, 30),
        "东西两厅分别采购短期服务台支援，使用相同的服务计分表。现场观察记录和值班日志分别标注所在展厅。"),
    "培训内容分包验收": ParallelRecord(("春季班", "秋季班"), 0, (True, True),
        "春季班与秋季班各收到一套培训内容，每套含操作手册和训练视频，制作方按班别及子项分别交验。"),
    "交流日跨线交通费用审核": ParallelRecord(("上午场", "下午场"), 1, (164, 18),
        "两场活动的申请人分别递交车票，适用同一换乘约定。经办人按场次登记主程票款及已有凭证的换乘费。"),
    "区域档案移交交通报销": ParallelRecord(("南库移交单", "北库移交单"), 0, (252, 95),
        "两队各将一批档案送往接收库，分别提交城际车票和到站接驳票据。两张移交单各有自己的报销申请号。"),
    "郊区线路巡检住宿审核": ParallelRecord(("河西巡检组", "河东巡检组"), 1, (3, 240),
        "巡检分两组驻点，每组从所住旅馆取得住宿明细。计费晚数和协议单价按巡检组分别核验。"),
    "乡站走访交通审核": ParallelRecord(("柳河站行程", "松林站行程"), 1, (165, 125),
        "走访人员分两路到站，各自持有去程和返程的客运票。财务为两个行程分别编制往返明细。"),
    "支援咨询点外勤补助": ParallelRecord(("南街咨询点", "北街咨询点"), 0, (4, 92),
        "两处咨询点的支援人员各填一张补助申请，合格天数从本点出勤表核定，日标准取该点核准档次。"),
    "协作站值班费用分栏审核": ParallelRecord(("白班", "夜班"), 0, (345, False),
        "协作站按白班和夜班分别汇总保障申请，每班都分住宿与备勤车辆两栏。住宿发票和派车申请各有班次标记。"),
    "站点核对差旅与耗材审核": ParallelRecord(("江湾站", "城南站"), 1, (538, True),
        "两个站点分别提交了外出核对的城际车票与本地耗材发票。经办人按站点登记，同站的两笔款项分栏办理。"),
    "展区转站车票补报审核": ParallelRecord(("一号展区", "二号展区"), 0, (431, 24),
        "两处展区的布置人员各自提交去主站的车票，站点调整后发生的自付接驳按展区和有效凭证入表。"),
    "分拣线试运行住宿审核": ParallelRecord(("西线试运行组", "东线试运行组"), 1, (573, 38),
        "两条分拣线的观察人员分别入住协议旅馆，每组按自己的房费账单和已确认合规的随房服务单报销。"),
    "工位预约服务验收": ParallelRecord(("研发楼预约服务", "实训楼预约服务"), 1, (True, False),
        "两栋楼分别部署预约服务。物业按楼宇记录场景测试，运维组在对应楼宇的交接单上签字，各楼分别签发验收意见。"),
    "馆藏条目整理项目验收": ParallelRecord(("地方志批次", "期刊批次"), 0, (46, 40),
        "馆方将地方志和期刊条目分批交验，抽样准确性与资料交付分均登在各自的计分单上。"),
    "资料查询终端验收": ParallelRecord(("大厅终端", "阅览室终端"), 0, (True, True, True),
        "两台终端分别交付。接收岗位按设备登记功能检查、使用培训与接收方签章，验收书一机一份。"),
    "远程教学资料交付验收": ParallelRecord(("基础课程包", "进阶课程包"), 1, (True, False, False),
        "两套课程资料各有在线及纸质记录，备用证明标明适用的课程包。接收部门按包确认交付意见。"),
    "研学场地整改验收": ParallelRecord(("山前场地", "河湾场地"), 1, (True, True),
        "两处研学场地各设教学区及展陈区。每处按区域分别收操作记录和复位照片，按场地及子包签署。"),
    "周末集市保障子项验收": ParallelRecord(("花园集市", "滨河集市"), 0, (32, False),
        "两个集市各自确认周转物资和现场支持服务。实收套数依各集市清点表登记，交接签字归入相应场地的服务单。"),
    "室内巡检设备验收": ParallelRecord(("主楼设备", "附楼设备"), 0, (True, False, True),
        "主楼与附楼设备分别交验，合同均允许在补测通过并取得双方书面同意时采用替代路径。书面材料按楼宇和设备编号归卷。"),
    "展示器材配件移交验收": ParallelRecord(("北馆配件", "南馆配件"), 1, (False, True),
        "两馆配件分别在本馆入库，按馆别记录抽样复测。每份联合签收单仅覆盖单上登记的交付批次。"),
    "会议室排期服务试运行验收": ParallelRecord(("东楼会议室", "西楼会议室"), 1, (True, True),
        "东西两楼分别试运行会议室排期服务，各自保留恢复演练记录，运维负责人按楼签发接管凭据。"),
    "取件归档交通审核": ParallelRecord(("文书取件单", "图纸取件单"), 0, (72, 64),
        "文书和图纸分两趟送去归档。每趟各有一张取件单，公交票与中转接驳票均按该趟行程登记。"),
    "读书活动印务与用车审核": ParallelRecord(("绘本专场", "散文专场"), 1, (225, False),
        "两场读书活动各自结算，印务发票按场次汇总，临时用车由各场负责人提交派车单。"),
    "门厅指引设施调试验收": ParallelRecord(("访客门厅", "办事门厅"), 0, (False, True),
        "两个门厅各有一套指引设施，现场组分别复测各自通道的指向，管理方按照门厅出具签认文件。"),
    "湿地巡检交通报销": ParallelRecord(("观测塔路线", "水闸路线"), 1, (289, 98),
        "巡检人员分两路到湿地现场，每条路线各有一笔城际车费和一笔站点接驳费，分单申报。"),
    "场馆设备联调住宿审核": ParallelRecord(("灯光联调组", "音响联调组"), 0, (2, 270),
        "两个联调组分别驻场，酒店按组记录计费晚数和协议单价，两组经办人各自提交住宿申请。"),
    "流动服务点巡查交通审核": ParallelRecord(("滨江服务点", "新城服务点"), 0, (139, 143),
        "两名巡查员分别走访一个服务点，各自提交去程和返程客运票，经办人按目的地分别核对往返合计。"),
    "外站材料归集补助": ParallelRecord(("南区归集点", "北区归集点"), 1, (3, 98),
        "两处外站各派人归集材料，两张补助单分别按本站核定的合格天数和日标准计发。"),
    "外勤培训费用分栏审核": ParallelRecord(("基础班", "实操班"), 1, (412, True),
        "两个培训班分别结算外勤费用，讲师住宿发票和志愿者用车审批单均注明班别，按班分栏办理。"),
    "巡展技术支持两笔报销审核": ParallelRecord(("港城场", "山城场"), 0, (489, False),
        "巡展分两场安排技术支持，各场分别报送城际车票与本地耗材凭证，每场的两笔款项分栏审核。"),
    "样品送检转站车费审核": ParallelRecord(("水样送检单", "土样送检单"), 1, (451, 40),
        "水样和土样分两趟送检，人员各交一张主程票。到站后自付的接驳费按票据所列送检单入账。"),
    "远端测点驻场住宿审核": ParallelRecord(("山顶测点", "河谷测点"), 0, (519, 57),
        "两处测点各有值班人员驻场。协议旅馆分别开具住宿账单，随房服务凭证随对应测点的申请一并核验。"),
    "场馆导览服务验收": ParallelRecord(("一层导览服务", "二层导览服务"), 0, (False, True),
        "展厅按楼层分开交验导览服务，每层由使用方记录场景测试，运维岗在该层的服务交接单上签字。"),
    "历史表册整理服务验收": ParallelRecord(("地籍表册批次", "税籍表册批次"), 1, (44, 38),
        "馆方把两类历史表册分批交付，每批根据该批抽样转录的准确性和移交资料分别计分。"),
    "轮值登记终端验收": ParallelRecord(("门岗终端", "调度室终端"), 1, (True, False, True),
        "门岗和调度室各有一台轮值登记终端，功能测试、当班人员培训及接收签章均按设备登记。"),
    "预约窗口资料验收": ParallelRecord(("城区窗口", "园区窗口"), 0, (True, False, False),
        "两个预约窗口分别报送在线材料、纸质材料和适用本窗口的备用证明，接收部门逐个窗口判定。"),
    "互动体验馆复位验收": ParallelRecord(("科技体验馆", "文化体验馆"), 0, (False, True),
        "两座体验馆均设置教学区和展陈区。各馆分区交验教学操作记录与展陈复位照片，清单按馆分别签署。"),
    "服务站启用物资和支持交付验收": ParallelRecord(("广场服务站", "车场服务站"), 1, (26, False),
        "两处服务站分别清点启用物资、收取现场支持组签字。每站的物资和支持服务可分别确认。"),
    "周转托盘租赁项目验收": ParallelRecord(("临港库批次", "内河库批次"), 1, (False, True, True),
        "两库分别接收租赁托盘，各批次登记常规交验与补测结果。双方书面同意书注明适用的库点和批号。"),
    "纸质档案整理交付验收": ParallelRecord(("契据档案批次", "公函档案批次"), 0, (True, True),
        "两批档案分别整理装盒，接收方按批抽样复测。联合签收单由库管和交付方确认其所列批次。"),
}
