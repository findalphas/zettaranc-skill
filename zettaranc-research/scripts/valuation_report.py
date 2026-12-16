"""将同一份估值结果渲染为便于审阅的中文报告。不访问网络或本机路径。"""
from html import escape
import re


LABELS = dict(statement="财报", estimate="预测", identity="身份", bar="日线", calendar="日历", action="公司行动",
              shares="股数", capex="资本开支", revenue="收入", net_income="归母净利润", cfo="经营现金流",
              equity="普通股权益", fcff="FCFF", ebitda="EBITDA", cash="现金", debt="有息债务",
              preferred="优先股", minority="少数股东权益")
MULTIPLES = dict(pe="PE", pb="PB", ps="PS", ev_ebitda="EV/EBITDA", forward_pe="预测 PE", normalized_pe="正常化 PE")


def _text(value):
    safe = escape(str(value), quote=False)
    return re.sub(r"([\\*`_\[\]#!~])", r"\\\1", safe).replace("|", "&#124;")


def _number(value, digits=2):
    if value is None:
        return "—"
    if value and abs(value) < 10**(-digits):
        return f"{value:.4g}"
    return f"{value:,.{digits}f}"


def _pct(ratio):
    return "—" if ratio is None else _number(100 * ratio) + "%"


def _millions(value):
    return "—" if value is None else _number(value / 1_000_000)


def _table(lines, headings, rows):
    lines.extend(["", "| " + " | ".join(headings) + " |", "|" + "---|" * len(headings)])
    for row in rows:
        lines.append("| " + " | ".join(_text(x) for x in row) + " |")


def render(r):
    i, a, n = r["identity"], r["assumptions"], r["normalized"]
    mode = "模拟研究" if r["demo"] else "个人研究"
    style = "周期正常化" if a["style"] == "cycle" else "成长预测"
    ccy = i["currency"]
    title = f"{i['name']} · {i['symbol']} · {i['id']}"
    lines = [f"# {_text(title)} · {style}估值", "",
             f"**{mode}**　交易日 {r['day']}　资料截止 {r['at']}　"
             + ("仅当时已采集" if r["strict"] else "按公开时刻"),
             "", "本页独立检验估值假设。情景值不代表目标价、讲者判断或买卖指令。"
             + ("所有证券和数字均为离线教学模拟。" if r["demo"] else "个人快照与输出仅供获准用途。"),
             "", f"报价和每股价值用 {ccy}，股数用百万股，总额用百万货币单位。各报表币种另列。横线表示缺失或停算。",
             "", "## 报价与估值口径", "",
             f"原始收盘 {_number(r['price'])}　股数 {_millions(r['shares'])}　市值 {_millions(r['market_cap'])}　"
             f"企业价值 {_millions(r['ev'])}　净债务及非普通股权益调整 {_millions(r['bridge'])}"]
    for key, name in (("statement", "财报"), ("estimate", "预测")):
        row = r[key]
        if row:
            lines += ["", f"{name}　{row['date']} {row.get('period', 'FY')} · {row['currency']} · "
                      f"{row['standard']} · {row['scope']} · 单位乘数 {row['unit']} · "
                      f"第 {row['version']} 版 · {row['known']} · {_text(row['source'])}"]
        else:
            lines += ["", name + "　无适用记录"]
    _table(lines, ["指标", "倍数", "口径或停算原因"],
           [(label, _number(r["metrics"][key]["value"]), r["metrics"][key]["reason"] or "可计算")
            for key, label in MULTIPLES.items()])
    lines += ["", "## 盈利质量与现金流"]
    if r["history"]:
        _table(lines, ["报告期", "币种", "收入", "收入同比", "净利", "净利同比", "净利率", "经营现金流",
                       "经营现金流/净利", "资本开支", "经营现金流减资本开支", "FCFF"],
               [(h["date"] + " " + h["period"], h["currency"], _millions(h["revenue"]), _pct(h["revenue_growth"]),
                 _millions(h["net_income"]), _pct(h["profit_growth"]), _pct(h["margin"]), _millions(h["cfo"]),
                 _pct(h["cash_conversion"]), _millions(h["capex"]), _millions(h["fcf"]), _millions(h["fcff"]))
                for h in r["history"]])
    else:
        lines += ["", "未见完整财报。"]
    lines += ["", "正常化使用的年度　" + ("、".join(map(str, n["years"])) or "—"),
              "", f"正常化净利率 {_pct(n['margin'])}　正常化利润 {_millions(n['income'])}　{_text(n['reason'] or '')}",
              "", "## 披露和预测修订"]
    if r["changes"]:
        _table(lines, ["类型", "期间", "字段", "前版", "本版", "变化", "本版可见时刻"],
               [(LABELS[x["kind"]], x["date"] + " " + x["period"], LABELS[x["metric"]],
                 _millions(x["before"]) + (" 百万股" if x["metric"] == "shares" else " " + x["previous_currency"]),
                 _millions(x["after"]) + (" 百万股" if x["metric"] == "shares" else " " + x["currency"]),
                 _millions(x["delta"]) if x["comparable"] else "口径不同", x["known"]) for x in r["changes"]])
    else:
        lines += ["", "该截点没有可对照的数值变化。"]
    lines += ["", f"## 三种情景 · 显式预测 {a['years']} 年", "", _text(r["basis"]), "",
              "情景参数用于压力测试。终值占比按折现后的终值与企业价值比较。"]
    _table(lines, ["情景", "FCFF 增速", "WACC", "永续增长", "假设 PE", "使用净利", "PE 每股", "DCF 每股", "终值占比"],
           [(s["name"], _pct(p["growth"]), _pct(p["wacc"]), _pct(p["terminal"]), _number(p["pe"]),
             _millions(s["income"]), _number(s["pe_value"]), _number(s["dcf_value"]), _pct(s["terminal_share"]))
            for s, p in zip(r["scenarios"], a["scenarios"])])
    for s in r["scenarios"]:
        if s["reason"]:
            lines.extend(["", s["name"] + "　" + _text(s["reason"])])
    lines += ["", "### 基准情景折现过程"]
    base = r["scenarios"][1]
    if base["flows"]:
        _table(lines, ["年序", "FCFF", "现值"], [(x["year"], _millions(x["fcff"]), _millions(x["pv"]))
                                                    for x in base["flows"]])
        lines += ["", f"终值现值 {_millions(base['terminal_pv'])}　企业价值 {_millions(base['enterprise'])}　"
                  f"普通股价值 {_millions(base['equity'])}"]
    else:
        lines.extend(["", _text(base.get("dcf_reason") or "没有可用现金流。")])
    lines += ["", "### 基准情景敏感性"]
    _table(lines, ["WACC", "永续增速", "DCF 每股", "停算原因"],
           [(_pct(x["wacc"]), _pct(x["terminal"]), _number(x["value"]), x["reason"] or "—")
            for x in r["sensitivity"]])
    lines += ["", "## 反证与失效条件", ""]
    lines.extend("- " + _text(x) for x in r["warnings"])
    lines += ["- 若盈利预测继续下修、资本开支挤压现金流或折现率上升，需重算当前情景。",
              "- 若产能、竞争格局或税负发生结构变化，历史利润率可能不再适用。回归越迟，直接套用正常化利润越容易高估。",
              "", "## 依据与复核", "", f"项目版本 {r['version']}　入库时刻 {r['imported'] or '内置模拟'}　"
              f"入库截止 {r['vintage'] or '未限定'}",
              "", "整批版本 `" + r["revision"] + "`", "", "可见证据 SHA-256 `" + r["evidence_hash"] + "`",
              "", "计算结果 SHA-256 `" + r["fingerprint"] + "`",
              "", "下表截取每条记录指纹的前 12 位。完整记录和假设随 JSON 保存。"]
    _table(lines, ["类型", "日期", "版本", "首次可用", "实际采集", "来源", "使用范围", "指纹前缀"],
           [(LABELS[x["kind"]], x["date"], x["version"], x["known"], x.get("collected", "—"),
             x["source"], x.get("license", "未注明"), x["sha256"][:12]) for x in r["evidence"]])
    return "\n".join(lines) + "\n"
