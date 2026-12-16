"""将日结、风险和收益核对导出为同一份中文离线报告。"""
from valuation_report import _number as num, _pct, _table, _text


AUDIT = {"matched": "相符", "mismatch": "不符", "unchecked": "未对账"}
ITEMS = {"benchmark": "基准", "allocation": "仓位", "selection": "选股", "timing": "择时",
         "fees": "费用", "income": "净分红", "fx": "汇率", "total": "合计", "residual": "余差"}


def _money(x):
    return num(x, 3)


def _items(lines, items):
    lines.append("")
    lines.extend("- " + _text(item) for item in items)


def render(r):
    book, risk = r["book"], r["risk"]
    mode = "模拟研究" if r["demo"] else "个人研究"
    lines = [f"# {_text(r['account'])} · 组合风险与归因", "",
             f"**{mode}**　估值日 {r['day']}　可用截止 {r['at']}　" + ("严格采集" if r["strict"] else "按公开时刻"),
             "", "## 组合总览", "", f"本位币 {book['base']}。金额展示到三位小数，勾稽使用舍入前的计算值。"]
    _items(lines, r["summary"])
    _table(lines, ["现金", "证券", "期末净值", "累计净入金", "累计损益", "时间加权收益率", "最大回撤"],
           [(*(_money(book[k]) for k in ("cash_value", "invested_value", "nav", "funding", "pnl")),
             _pct(book["total_return"]), _pct(book["max_drawdown"]))])
    lines.extend(["", "## 估值与对账", "", "各期采用本次截止可见的末版。按期末汇率剔除外部出入金，收益链中断后不跨缺口拼接。"])
    _table(lines, ["日期", "净值", "净流入", "区间损益", "收益率", "单位净值", "回撤", "对账", "待核"],
           [(x["date"], _money(x["nav"]), _money(x["flow"]), _money(x["pnl"]), _pct(x["period_return"]),
             num(x["index"], 6), _pct(x["drawdown"]), AUDIT[x["reconciliation"]], " ".join(x["issues"]) or "—")
            for x in book["history"]])
    diffs = [(x["date"], "现金" if d["item"] == "cash" else "股数", d["key"], _money(d["ledger"]),
              _money(d["statement"]), _money(d["difference"])) for x in book["history"] for d in x["differences"]]
    if diffs:
        _table(lines, ["日期", "项目", "币种或代码", "流水推算", "对账单", "差额"], diffs)
    lines.extend(["", "## 收益归因", "",
                  "以期初净值全额跟踪基准为参照，分开核对仓位、期初持股相对表现和期内成交相对期末价的影响。"
                  "费用为负，价格与汇率交叉项归入汇率。空白区间不参与全段合计。"])
    parts = [(p["date"], p["attribution"]) for p in book["history"][1:]] + [("全段", book["attribution"])]
    _table(lines, ["区间末", *ITEMS.values()],
           [(day, *(_money((a or {}).get(k)) for k in ITEMS)) for day, a in parts])
    lines.extend(["", "## 持仓与预算"])
    _table(lines, ["币种", "原币现金", "折算汇率", "折算现金"],
           [(p["currency"], _money(p["amount"]), num(p["fx"], 6), _money(p["value"])) for p in book["cash"]])
    if book["positions"]:
        _table(lines, ["代码", "币种", "底仓", "动态仓", "原币估值价", "折算汇率", "本位币市值"],
               [(x["symbol"], x["currency"], x["shares"] - x["trade_shares"], x["trade_shares"], num(x["price"], 6),
                 num(x["fx"], 6), _money(x["value"])) for x in book["positions"]])
    _table(lines, ["预算项目", "实际", "上限", "状态", "核对说明"],
           [(x["label"], _pct(x["actual"]), _pct(x["limit"]), x["status"], x["detail"]) for x in risk["budgets"]])
    lines.extend(["", "## ETF 穿透与重叠", "",
                  f"直接持股 {_money(risk['direct'])}，已穿透 {_money(risk['indirect'])}，未覆盖 {_money(risk['uncovered'])}。"
                  f"同时直持和间接持有的标的合计敞口 {_money(risk['overlap'])}，已含在前两项中。"])
    if risk["exposures"]:
        _table(lines, ["底层证券", "直持", "间接", "合计", "占净值", "持有渠道"],
               [(x["symbol"], _money(x["direct"]), _money(x["indirect"]), _money(x["total"]),
                 _pct(x["weight"]), "、".join(x["sources"])) for x in risk["exposures"]])
    lines.extend(["", "## 相关性", "", "按期末持有证券的本位币价格收益率比较，至少三个共同有效区间。短样本仅作提示。"])
    if risk["correlations"]:
        _table(lines, ["证券一", "证券二", "相关系数", "共同区间", "覆盖率", "说明"],
               [(x["left"], x["right"], num(x["value"], 4), f"{x['covered']}/{x['intervals']}",
                 _pct(x["coverage"]), x["reason"] or "—") for x in risk["correlations"]])
    else:
        lines.extend(["", "没有可配对的持仓。"])
    lines.extend(["", "## 情景压力", "", "先计算底层价格冲击，再折算证券与外币现金。未知成分按统一价格情景估算。"])
    if risk["scenarios"]:
        _table(lines, ["情景", "价格影响", "汇率影响", "合计损益", "情景净值", "损失比例", "穿透覆盖", "预算", "限制"],
               [(x["name"], _money(x["price_pnl"]), _money(x["fx_pnl"]), _money(x["pnl"]), _money(x["nav"]),
                 _pct(x["loss"]), _pct(x["coverage"]), x["status"], x["detail"] or "—") for x in risk["scenarios"]])
    else:
        lines.extend(["", "本期未设置情景。"])
    lines.extend(["", "## 限制与反证"])
    _items(lines, r["warnings"])
    if r["reading"]:
        lines.extend(["", "## 纪要对照", "", "单篇发布时间未核实，段落仅作方法对照。归因公式和压力假设属于本项目。"])
        _items(lines, [f"{n['note']} · {n['anchor']}　{n['topic']}" for n in r["reading"]])
    lines.extend(["", "## 证据与复算", "", "原始流水、预算、情景输入及各次修订见配套 JSON。"])
    kinds = {"account": "组合账单", "identity": "证券身份", "holding": "基金成分", "action": "拆并股"}
    _table(lines, ["日期", "类型", "编号", "版本", "公开或可用", "采集", "来源", "原因", "指纹前缀"],
           [(d["date"], kinds[d["kind"]], d["id"], d["version"], d["known"], d.get("collected", "未知"),
             d["source"], d.get("reason", "—"), d["sha256"][:12]) for d in r["evidence"]])
    lines.extend(["", f"程序版本 {r['version']}　入库时刻 {r['imported'] or '内置模板'}　入库截止 {r['vintage'] or '未限'}", "",
                  f"- 数据版本 `{r['revision']}`", f"- 可见证据 SHA-256 `{r['evidence_hash']}`",
                  f"- 计算结果 SHA-256 `{r['fingerprint']}`", ""])
    return "\n".join(lines)
