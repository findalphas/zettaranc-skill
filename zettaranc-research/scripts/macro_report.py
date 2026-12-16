"""宏观报告与工作台共用同一截面和原始记录。"""
from valuation_report import _table, _text


SIGN = {1: "支持", -1: "承压", 0: "持平", None: "待核"}
RELEASE = {"first": "首发", "revision": "修订", "withdrawn": "撤回", "": "—"}


def _items(lines, items):
    lines.append("")
    lines.extend("- " + _text(x) for x in items)


def _amount(value, unit):
    return "—" if value is None else f"{value} {unit}"


def _factor(row):
    return (row["label"], row["name"] or "—", row["previous_date"] or "—",
            _amount(row["previous"], row["previous_unit"]), row["date"] or "—",
            _amount(row["value"], row["unit"]), _amount(row["delta"], "个百分点" if row["unit"] in ("%", "％") else row["unit"]),
            RELEASE[row["release"]], SIGN[row["signal"]], row["reason"])


def render(r):
    mode = "模拟研究" if r["demo"] else "个人研究"
    lines = [f"# {_text(r['panel'])} · 宏观与市场状态", "",
             f"**{mode}**　资料日 {r['day']}　可用截止 {r['at']}　" + ("严格采集" if r["strict"] else "按公开时刻"),
             "", "## " + r["latest"]["status"]]
    _items(lines, r["summary"])
    _items(lines, r["warnings"])
    lines.extend(["", "## 同一观测期的两种口径", "",
                  "各取最近两期。变动为本期减上期，百分数之差按百分点读。首发列固定两端的初值，最新列采用截止时可见的末版。"])
    for mode, title in (("first", "首次公布"), ("latest", "最新可见")):
        state = r[mode]
        lines.extend(["", f"### {title} · {state['status']}"])
        _table(lines, ["维度", "指标", "上期日", "上期值", "本期日", "本期值", "变动", "本期版本", "环境", "依据"],
               [_factor(row) for row in state["factors"]])
    lines.extend(["", "## 逐日演变", "",
                  "最近六个自然日内，历史截面按各日北京时间 23:00 独立重建，末行采用查询截止。缺报和撤回均不补零。"])
    _table(lines, ["资料日", "可用截止", "首发", "最新", "支持", "承压", "持平", "待核", "与上个截面对照"],
           [(p["date"], p["at"], p["first"], p["latest"], p["support"], p["pressure"],
             p["neutral"], p["missing"], p["transition"]) for p in r["history"]])
    lines.extend(["", "## 风格与行业假设", "", "暴露表生效日　" + (r["exposure_date"] or "未见") +
                  "。仅核对表内非零方向，行业结论可与整体环境不同。"])
    if r["exposures"]:
        _table(lines, ["市场", "风格", "行业", "原假设", "首发", "最新", "支持", "反证", "持平", "待核", "复核方法"],
               [(x["market"], x["style"], x["sector"], x["thesis"], x["first"]["status"], x["latest"]["status"],
                 *("、".join(x["latest"][k]) or "—" for k in ("supports", "pressures", "neutral", "missing")),
                 x["latest"]["review"]) for x in r["exposures"]])
    lines.extend(["", "### 固定前一截面的研究条件"])
    _items(lines, r["impact"])
    if r["reading"]:
        lines.extend(["", "## 纪要对照", "", "单篇发布时间待核。纪要用于提出问题，五项方向与判定门槛为项目实验设定。"])
        _items(lines, [f"{x['note']} · {x['anchor']}　{x['topic']}" for x in r["reading"]])
    lines.extend(["", "## 证据与复算", "", "下表保留本面板可见的原始版本，完整字段和指纹见配套 JSON。"])
    _table(lines, ["观测或生效日", "项目", "版本", "数值或条数", "公开时刻", "采集时刻", "来源", "说明", "指纹前缀"],
           [(x["date"], x.get("name", "暴露表"), RELEASE[x["release"]] if x["kind"] == "macro" else str(x["version"]),
             _amount(x["value"], x["unit"]) if x["kind"] == "macro" else str(len(x["members"])),
             x["known"], x.get("collected", "未知"), x["source"], x.get("reason", "—"), x["sha256"][:12])
            for x in r["evidence"]])
    lines.extend(["", f"程序版本 {r['version']}　面板 {_text(r['panel'])}　入库时刻 {r['imported'] or '内置模板'}　"
                  f"入库截止 {r['vintage'] or '未限'}", "",
                  f"- 数据版本 `{r['revision']}`", f"- 可见证据 SHA-256 `{r['evidence_hash']}`",
                  f"- 计算结果 SHA-256 `{r['fingerprint']}`", ""])
    return "\n".join(lines)
