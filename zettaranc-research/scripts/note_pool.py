"""按当时可见的纪要还原讨论对象和观点变化。绝不从未出现的文字推断真实交易。"""
import argparse
from collections import Counter, defaultdict
import json

from casebook import VERSION
from lookup import norm
from views import locate
import thesis


# 主体已由决策表标明的段落直接复用其判断和反证。这里仅区分语义，不能根据价格给自己打标签。
RELATIONS = {"突破失败": "失败案例", "明确观察": "明确关注", "淘汰后重提": "重提",
             "暂停观察": "暂缓", "等待财报": "明确关注", "B1 后未推进": "失败案例",
             "阶段讨论": "阶段讨论", "回调讨论": "阶段讨论", "退出转述": "退出转述"}

# 同一段可谈多项对象。每个标签均绑定原段，昵称、行业和基金不会自动合并。
# 先前动作只有回顾时，按本次材料的可见日期登记，禁止编造先前生效日。
REVIEWED = (
    ("20250105:L209", "PCB", "技术风险", "科技龙头难以仅凭当下优势判断五年后的地位", "仍需核对产品代际与份额"),
    ("20250112:L246", "机器人", "未知", "讨论潜力，认为当时龙头未定", "行业前景不能直接指认具体赢家"),
    ("20250124:L194", "小兆 海子 芯子", "未配置转述", "回顾未配置的原因，涉及估值和波动", "没有完整账户，提醒风险也不等于永久排除"),
    ("20250124:L285", "苹果", "条件讨论", "把回调与换机预期及仓位限制放在一起讨论", "换机需求需要后续销量验证"),
    ("20250127:L59", "存储 小兆", "未知", "在 AI 与存储一段列举名称", "字面列举无法确认买点或芯片价格走势"),
    ("20250127:L90", "红利低波", "组合讨论", "以篮子分担行业轮动风险", "防守目的不能保证下跌时不亏损"),
    ("20250127:L90", "cjdl zgsh", "明确排除", "因已有红利低波覆盖，转述不单独看这两项", "未核基金名单和实际敞口，不能推成清仓"),
    ("20250209:L210", "阿里", "条件讨论", "谈到云业务热度和等待回调", "条件式讨论不足以证明当时持有"),
    ("20250216:L83", "新前锋", "角色变化", "从前锋转到前腰的转述", "没有证据确定具体交易或份额"),
    ("20250216:L84", "发仔 恒恒", "组合讨论", "谈到过去表现与信任", "信任不能替代新的估值和风控判断"),
    ("20250216:L153", "阿里", "条件讨论", "提到短期位置和回调后重新找机会", "无法确认回调发生或有实际成交"),
    ("20250216:L153", "德德", "条件讨论", "讨论长期持有及电池商业化进展", "装车和储能的预期仍需单独核实"),
    ("20250302:L24", "阿里", "淘汰", "回顾此前曾被淘汰，原动作日期未知", "只能确认本段提及的既往判断，不能回填日期"),
    ("20250420:L15", "半导体", "行业讨论", "把国产替代列为研究方向", "无法识别最终受益标的和利润兑现"),
    ("20250622:L4", "保险", "明确关注", "提到下半年业绩释放", "资金去向属于推测，仍需核对保费与利润披露"),
    ("20250622:L11", "米儿 迪迪", "减量转述", "回顾此前一两个月的减量", "缺精确日期和数量，不能当作清仓"),
    ("20250622:L11", "创新药 新消费 券商", "增量转述", "谈到调整后增加的方向", "没有逐股清单或可核实的权重"),
    ("20250817:L45", "恒恒", "阶段讨论", "再次用涨停后量能讨论走势", "重新举例不能证明恢复配置"),
    ("20250824:L63", "曼城", "估值分歧", "认可阵容，质疑当前价格", "历史成本与新入场价格有差异"),
    ("20251109:L3", "曼城 有色", "防守讨论", "低估值防守，有色继续走强时考虑回收", "收缩计划还需检查后续执行"),
    ("20251116:L5", "煤炭 有色 铝 瑞达", "回收意向", "连续走强后讨论逐步回收", "纪要明确提到尚无清仓依据"),
    ("20251207:L11", "马老板", "调入转述", "提到港股角色调入", "后续拟议的调整与这次提及的调入要区分"),
    ("20251207:L11", "曼城", "条件讨论", "视下周活跃市值和走势考虑调整", "条件未必满足，尚无完整调仓清单"),
    ("20251214:L4", "曼城", "暂缓", "解释市场条件没有变化，维持阵容", "维持整体不排除局部仓位变化"),
    ("20260125:L13", "巴巴 队长 德德 阿免 宁子", "估值分歧", "认为估值已经修复，旧仓有成本优势", "原成本差异未核，不能直接套用持有结论"),
    ("20260125:L18", "英伟达", "估值讨论", "用每股收益变化解释估值倍数可能回落", "推演中已经提示不确定性，需核对同一期间盈利"),
    ("20260208:L51", "英伟达", "行业讨论", "把领涨与 AI 基建景气联系起来", "财报指标与持续性仍需核原始披露"),
    ("20260208:L64", "江铜", "条件讨论", "讨论等待 S1，兼顾价格与需求", "S1 未出现不保证趋势完好"),
    ("20260308:L9", "煤炭ETF", "回收意向", "因涨幅较大考虑调整动态部分", "没有确认交易，也没有指认某一个基金代码"),
    ("20260308:L12", "半导体 存储", "行业讨论", "将韩国指数贡献与国内半导体发展作比较", "不能推出某家公司份额、盈利或存储合约价"),
    ("20260308:L13", "三星", "竞争讨论", "结合韩国龙头谈竞争压力", "产业假设和资金动机均未由交易资料证实"),
    ("20260308:L14", "OpenClaw", "明确关注", "提出跟踪相关板块和异动对象", "仅有主题观察，没有当时个股全名单"),
    ("20260315:L4", "某铜 有色", "条件讨论", "美元与利率压力下，破线时考虑回收", "昵称未核，不等同于此前江铜的成交"),
    ("20260315:L12", "曼城", "暂缓", "提到先不动，再观察", "组合暂缓调整与单项动态仓分开核对"),
    ("20260315:L12", "煤炭 白酒 特高压", "组合讨论", "结合防守与进攻角色复核组合", "不能据此确认实际盈亏、持股比例或基金代码"),
    ("20260322:L17", "兰兰 晶科 太力", "保留转述", "回顾上周留下的对象", "没有账户核验，不能推定当前仍有持仓"),
    ("20260322:L17", "厚朴", "未知", "回顾更早的观察对象，提及下影线", "原段未完整交代后续处理"),
    ("20260322:L30", "光模块", "条件讨论", "高位震荡下保留出货与换手两种解释", "股东数量也不能单独证明交易动机"),
    ("20260805:W1", "光模块", "估值分歧", "对照产业成长与买入价格", "即使行业增长也可能低于隐含预期"),
    ("20260819:W2", "机器人 商业航天 可控核聚变", "行业讨论", "对照各方向的商业化阶段", "不能用题材讨论替代已兑现收入"),
)


def _reviewed(end, strict):
    timeline = defaultdict(list)
    for ref, names, state, claim, counter in REVIEWED:
        for name in names.split():
            entry = thesis._source(ref, end, strict, norm(name))
            if entry and entry["cut"]:
                timeline[name].append(dict(entry, state=state, claim=claim, counter=counter))
    for d in thesis._decisions("", end, strict):
        if d.get("subject") and d["cut"]:
            name = d["subject"]
            entry = thesis._source(d["ref"], end, strict, norm(name))
            timeline[name].append(dict(entry, state=RELATIONS.get(d["relation"], "未知"),
                                       claim=d["claim"], counter=d["counter"]))
    return timeline


def _summary(name, events, pages):
    # 同期资料按段号排，阿里同一原段中的“此前淘汰”先于“重提”。绝不反推淘汰日。
    ordered = sorted(events, key=lambda x: (x["cut"], x["day"], int(x["ref"].split(":")[1][1:])))
    latest = ordered[-1]
    query = norm(name)
    hits = [(cut, ref) for cut, rows in pages for ref, text in rows if query in text]
    last_cut, last_ref = hits[-1] if hits else (None, None)
    after = len({cut for cut, _ in pages if last_cut and cut > last_cut})
    message = "无可定日字面命中"
    if last_cut:
        message = f"最近同字样 {last_ref}，资料日 {last_cut}"
        if after:
            message += f"。后续 {after} 个资料日未再提及同一字样"
        if last_cut > latest["cut"]:
            message += "。另有较晚文字，未据此更新判断"
    return dict(latest, name=name, mention=message, events=ordered, last_ref=last_ref, last_cut=last_cut,
                last_link=locate(last_ref)["link"] if last_ref else None,
                occurrences=len(hits), after=after, holding="未知")


def research(term="", as_of=None, strict=False):
    """按可见日筛选全部已核对象，查询无核对记录时最多补一条可追溯的字面提及。"""
    end = thesis._cutoff(as_of, strict)
    if not isinstance(term, str) or len(term) > 80 or any(not (c.isprintable() or c == "　") for c in term):
        raise ValueError("检索词应为不超过 80 字的单行文字")
    query = norm(term)
    pages = [(cut, rows) for cut, day, local, rows in thesis._index()
             if cut and thesis._visible(cut, day, local, end, strict)]
    timeline = _reviewed(end, strict)
    rows = []
    for name, events in timeline.items():
        if query == "未再提及":
            summary = _summary(name, events, pages)
            if summary["after"]:
                rows.append(summary)
            continue
        if query and query not in norm(name) and not any(
                thesis._matches(query, e["state"], e["ref"], e["claim"]) for e in events):
            continue
        rows.append(_summary(name, events, pages))
    rows.sort(key=lambda row: (row["cut"], row["name"]), reverse=True)
    literal = False
    if query and query != "未再提及" and not rows:
        hits = [ref for _, originals in pages for ref, text in originals if query in text]
        if hits:
            entry = thesis._source(hits[-1], end, strict, query)
            entry.update(state="未知", claim="仅字面命中，未作对象归类",
                         counter="同名、提问和转述都可能命中，不能认定关注或淘汰")
            rows.append(_summary(term, [entry], pages))
            literal = True
    count = 0 if literal else len(rows)
    items = 0 if literal else sum(len(r["events"]) for r in rows)
    summary = f"可用 {len(pages)} 个日期页，检得 {count} 个已核对象、{items} 条观点记录。"
    if literal:
        summary += "附上一条字面提及，去向未知。"
    elif not rows:
        summary += "没有足够记录还原去向。"
    warnings = [
        "标签是对当时纪要或摘要的整理，按资料日列示。最后一条已核观点不代表最新立场或真实持仓。",
        "未再提及仅统计后续可定日正文的同一字样，不合并别名。退出转述、暂缓、明确排除与沉默分开。",
        "同段可讨论多项对象。淘汰回顾与重提可出自同一段，不能补造淘汰日期或据此生成历史订单。"
    ]
    if not strict:
        warnings.append("包含只有来稿日期的纪要。严格模式排除此类材料，日期待核的文字均不参与先后排序。")
    return dict(version=VERSION, term=term, as_of=end, strict=strict, summary=summary, warnings=warnings,
                reviewed=count, events=items, literal=literal, pages=len(pages), rows=rows,
                states=dict(Counter(x["state"] for x in rows)))


def render(result):
    """链接按技能根目录解析。"""
    out = ["# 历史观点池", "", "截至资料日 "+(result["as_of"] or "全库可定日材料"), "", result["summary"], ""]
    out.extend("- "+line for line in result["warnings"])
    for item in result["rows"]:
        out += ["", "## "+thesis._escape(item["name"])+" · "+item["state"], "", item["mention"], ""]
        if item["last_ref"] and item["last_ref"] != item["ref"]:
            out += [f"最后字面提及　[{item['last_ref']}]({item['last_link']})", ""]
        for e in item["events"]:
            out += ["- "+thesis._link(e)+"　"+e["state"]+"　"+e["claim"], "",
                    "> "+thesis._escape(e["excerpt"]), "", "反证与限制　"+e["counter"], ""]
    return "\n".join(out).rstrip()+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("term", nargs="?", default="", help="对象、标签或原段，如 阿免、暂缓、20260322:L17")
    parser.add_argument("--as-of", help="资料日 YYYYMMDD 或 YYYY-MM-DD")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    args = parser.parse_args()
    try:
        result = research(args.term, args.as_of, args.strict)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result).rstrip())


if __name__ == "__main__":
    main()
