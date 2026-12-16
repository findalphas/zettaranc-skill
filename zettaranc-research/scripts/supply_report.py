"""产业链中文报告。披露时点、估算口径与反证跟随导出。"""
from valuation_report import _table, _text, _pct, _number as num, _millions as mm


TYPES = {"identity": "身份", "holding": "持仓", "statement": "年报", "supply": "月报",
         "commitment": "协议", "action": "公司行动", "bar": "日线", "calendar": "日历"}


def _product(lines, item, product):
    selected = item["products"][product]
    if not selected["latest"]:
        lines += ["", f"未见 {product} 月报，无法推算产品收入或毛利。"]
        return
    row = selected["latest"]
    lines += ["", f"### {product} 月报及压力测试", "",
              "单价和成本按每个基础单位，出货、库存和产能按原始数量，金额按当期币种百万计。"]
    _table(lines, ["月份", "规格", "币种/单位", "现货", "合约", "实际均价", "单位成本", "出货", "库存", "产能", "资本开支"],
           [(h["date"], h["spec"], h["currency"] + "/" + h["volume_unit"], num(h["spot"], 4),
             num(h["contract"], 4), num(h["asp"], 4), num(h["unit_cost"], 4), num(h["shipments"]), num(h["inventory"]),
             num(h["capacity"]), mm(h["capex"])) for h in selected["history"]])
    lines += ["", f"产品收入 {mm(selected['revenue'])}　毛利 {mm(selected['gross_profit'])}　毛利率 {_pct(selected['margin'])}"
              f"　库存月数 {num(selected['inventory_months'])}　现货相对合约溢价 {_pct(selected['spot_premium'])}"]
    b = selected["bridge"]
    if b["total"] is not None:
        lines += ["", f"收入变动 {mm(b['total'])}　价格贡献 {mm(b['price'])}　出货贡献 {mm(b['volume'])}"
                  f"　交互项 {mm(b['interaction'])}　单位为百万 {row['currency']}"]
    lines += [""] + ["- " + _text(s) for s in selected["signals"]]
    _table(lines, ["情景", "均价变化", "出货变化", "成本变化", "收入变化", "毛利", "毛利变化", "保收入所需量增", "保毛利所需量增"],
           [(s["name"], _pct(a["price"]), _pct(a["volume"]), _pct(a["cost"]), _pct(s["revenue_change"]),
             mm(s["gross_profit"]), _pct(s["profit_change"]), _pct(s["break_even_volume"]), _pct(s["gross_break_even_volume"]))
            for a, s in zip(selected["assumptions"], selected["scenarios"])])
    lines += [""]
    for s in selected["scenarios"]:
        if s["reason"]:
            lines.append("- " + s["name"] + "　" + _text(s["reason"]))
    lines.extend("- " + _text(w) for w in selected["warnings"])


def _company(lines, item):
    c = item["company"]
    lines.extend(["", "### 客户、资金与股东影响"])
    if item["deals"]:
        _table(lines, ["协议", "生效日", "客户或投资人", "产品", "类型及状态", "金额（百万）", "原新增百万股", "拆并后百万股", "原行权价", "单笔稀释"],
               [(d["deal"], d["date"], d["customer"], d["product"], d["meaning"],
                 d["currency"] + " " + mm(d["amount"]), mm(d["new_shares"]), mm(d["adjusted_new_shares"]),
                 num(d["strike"]), _pct(d["dilution"]))
                for d in item["deals"]])
        lines += [""] + ["- " + _text(d["deal"] + "　" + d["terms"] + "　" + d["caution"]) for d in item["deals"]]
    current = c["current"]
    if current:
        lines += ["", f"年报 {current['date']} · {current['currency']} 百万　收入 {mm(c['revenue'])}　归母净利 {mm(c['net_income'])}"
                  f"　经营现金流减资本开支 {mm(c['fcf'])}",
                  "", f"收入同比 {_pct(c['revenue_growth'])}　归母净利同比 {_pct(c['profit_growth'])}　"
                  f"股数同比 {_pct(c['share_growth'])}　每股利润同比 {_pct(c['eps_growth'])}",
                  "", f"现有股数 {mm(c['shares'])} 百万股　未含拟议方案的潜在稀释 {_pct(c['contracted_dilution'])}"
                  f"　含拟议方案的潜在新增 {mm(c['potential_shares'])} 百万股　潜在稀释 {_pct(c['dilution'])}",
                  "", f"期末股数口径每股利润 {num(c['eps'], 4)}　假设利润不变且全部实施后 {num(c['pro_forma_eps'], 4)}"]
    lines += ["", f"共同窗口复权价变化 {_pct(c['adjusted_return'])}。月度产品、年度公司利润和证券短期涨跌的期间不同。", ""]
    lines += ["- " + _text(w) for w in c["warnings"]]


def render(r):
    i = r["identity"]
    mode = "模拟研究" if r["demo"] else "个人研究"
    lines = [f"# {_text(i['name'])} · {_text(i['symbol'])} · {r['product']} 供需研究", "",
             f"**{mode}**　日期 {r['day']}　可见截止 {r['at']}　" + ("严格采集" if r["strict"] else "按首次公开"),
             "", "## 结论与边界", ""]
    lines += ["- " + _text(t) for t in r["summary"] + r["warnings"]]
    lines += ["", f"共同窗口 {r['return_start'] or '—'} 至 {r['day']}　所查证券复权价变化 {_pct(r['adjusted_return'])}。"
              "不含个人费用、税费和汇率调整。横线表示缺项、无可比基数或不适用。"]
    if r["holdings"]:
        lines += ["", "## 当期持仓依据"]
        _table(lines, ["基金 ID", "生效日", "首次可用", "直接成分及原权重"],
               [(h["id"], h["date"], h["known"], "、".join(m["id"] + " " + _pct(m["weight"]) for m in h["members"]))
                for h in r["holdings"]])
    if r["relationships"]:
        lines += ["", "## 客户与供应商", "", "按原始名称分组，剔除已取消或到期的协议。拟议、已签和实付分开核对。"]
        _table(lines, ["客户或出资方", "相关证券", "产品或用途", "记录数", "其中拟议", "其中已付款"],
               [(x["customer"], "、".join(x["suppliers"]), "、".join(x["products"]),
                 x["agreements"], x["proposed"], x["paid"]) for x in r["relationships"]])
    for m in r["members"]:
        lines += ["", "## " + _text(m["identity"]["symbol"]) + " · " + _pct(m["weight"])]
        _table(lines, ["产品", "最新期", "实际均价变化", "出货变化", "收入变化", "毛利变化"],
               [(key, (p["latest"] or {}).get("date", "—"), _pct(p["changes"]["asp"]),
                 _pct(p["changes"]["shipments"]), _pct(p["changes"]["revenue"]), _pct(p["changes"]["gross_profit"]))
                for key, p in m["products"].items()])
        _product(lines, m, r["product"])
        _company(lines, m)
    lines += ["", "## 复核依据", "", f"程序 {r['version']}　入库 {r['imported'] or '内置样本'}　"
              f"入库截止 {r['vintage'] or '未限定'}", "", "整个批次 `" + r["revision"] + "`",
              "", "可见证据 SHA-256 `" + r["evidence_hash"] + "`", "", "计算结果 SHA-256 `" + r["fingerprint"] + "`",
              "", "表中为指纹前十二位，完整输入和修订值见随附 JSON。情景假设仅用于研究，不构成讲者指令或交易建议。"]
    _table(lines, ["主体", "类型", "日期", "维度", "版本", "公开时刻", "采集时刻", "来源", "授权", "指纹"],
           [(x["id"], TYPES[x["kind"]], x["date"], x.get("deal", x.get("product", x.get("period", ""))),
             x["version"], x["known"], x.get("collected", "—"), x["source"], x.get("license", "未注明"), x["sha256"][:12])
            for x in r["evidence"]])
    return "\n".join(lines) + "\n"
