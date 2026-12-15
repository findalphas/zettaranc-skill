"""把底仓、动态仓、现金和独立对账差异放在同一份日末报告中。"""
from decimal import Decimal


def fmt(value):
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        return format(value, ".6f").rstrip("0").rstrip(".")
    return str(value).replace("|", "／").replace("\n", " ")


def render(result):
    audit = result["reconciliation"]
    labels = {"matched": "与所给对账单一致", "unchecked": "未提供独立对账单",
              "mismatch": "对账有差异，暂停持仓判断，先查原始流水"}
    mode = "模拟流水，仅演示计算" if result["scope"] == "synthetic" else "本地持仓，勿公开"
    lines = [f"# 底仓与动态仓复盘　{result['as_of']}", "", f"**{mode}　·　{labels[audit['status']]}**", "",
             "按币种分账，破折号表示缺项或不适用。内部现金与损益勾稽通过。"
             "持仓按日末计，历史行情可能经过修订。", ""]

    def table(headers, rows):
        lines.extend(["|" + headers + "|", "|" + "---|" * (headers.count("|")+1)])
        for row in rows:
            lines.append("|" + "|".join(map(fmt, row)) + "|")
        lines.append("")

    if audit["differences"]:
        table("项目|代码或币种|账内|对账单|账内减对账单",
              [(r["item"], r["key"], r["ledger"], r["statement"], r["difference"])
               for r in audit["differences"]])
    names = {"core": "底仓", "trade": "动态仓"}
    for cur, totals in result["currencies"].items():
        lots = [x for x in result["lots"] if x["currency"] == cur]
        lines += [f"## {cur}", "",
                  f"净入金 {fmt(totals['funding'])}，现金 {fmt(totals['cash'])}，"
                  f"权益 {fmt(totals['nav'])}，合并风险预算 {fmt(totals['limits'].get('budget'))}。", ""]
        for alert in totals["alerts"]:
            lines.append("- " + alert)
        if totals["alerts"]:
            lines.append("")
        table("仓别|剩余成本|市值|已实现|未实现|净分红|累计费用|总损益|至线风险|线下跳空 5%",
              [(name, x["cost"], x["value"], x["realized"], x["unrealized"], x["income"],
                x["fees"], x["pnl"], x["risk"], x["stress"])
               for name, x in [(names[k], v) for k, v in totals["books"].items()] + [("合计", totals)]])
        if lots:
            table("证券|仓别|余量|已实现|浮动|净分红|总损益",
                  [(symbol, names[book], x["shares"], x["realized"], x["unrealized"], x["income"], x["pnl"])
                   for symbol, group in totals["securities"].items() for book, x in group.items()])
            table("批次|证券|仓别|买入日|余量|单位成本|收盘|防线|已实现|浮动|净分红|总损益|至线风险|批次预算",
                  [(x["id"], x["symbol"], names[x["book"]], x["entry"], x["shares"], x["unit_cost"],
                    x["close"], x["stop"], x["realized"], x["unrealized"], x["income"], x["pnl"],
                    x["risk"], x["budget"])
                   for x in lots])
            for x in lots:
                facts = list(x["alerts"])
                if x["closed"]:
                    facts.insert(0, x["closed"] + " 已清仓")
                elif x["book"] == "core":
                    facts.append("核对行业兑现、现金流、估值和集中度")
                else:
                    facts.append(f"已观察 {x['sessions']} 根，约定 {fmt(x['days'])} 根，按原批次复核")
                lines.append(f"- {x['id']}　" + "。".join(facts))
            lines.append("")
        table("类别|名称|市值|占本币权益 %|上限 %",
              [(x["kind"], names.get(x["name"], x["name"]) if x["kind"] == "仓别" else x["name"],
                x["value"], x["pct"], x["limit"]) for x in totals["weights"]])
    if result["quotes"]:
        lines += ["## 行情背景", ""]
        for symbol, info in result["quotes"].items():
            signal = info["signal"]
            lines += [f"- {symbol}　末日 {fmt(info['last'])}，{info['environment']}，"
                      f"{info['stage'] or '阶段未知'}，{signal['type'] if signal else '无可用在途信号'}。"
                      f"{info['counter'] or '缺少可核对的环境证据'}。采集于 {info['observed_at']}"]
        lines.append("")
    lines += ["费用已计入损益。至线风险按预设价格和每股退出费估算，未模拟停牌与成交深度。"
              "触线后需核对实际执行，动态仓保持原归属。流水余额和行情指纹见 portfolio.json。"]
    return "\n".join(lines) + "\n"
