"""从结构报告的同一份计算结果导出中文 Markdown，不调用数据服务。"""
from valuation_report import _table, _text, _number as num, _pct


KIND = dict(identity="身份", bar="日线", tape="资金与筹码", calendar="日历",
            universe="样本名单", flow="申赎", action="公司行动")


def _list(lines, items):
    if items:
        lines.append("")
        lines.extend("- " + _text(s) for s in items)


def render(r):
    identity, benchmark, phase, market = r["identity"], r["benchmark"], r["phase"], r["market"]
    m = phase["metrics"]
    mode = "模拟研究" if r["demo"] else "个人研究"
    lines = [f"# {_text(identity['name'])} · {_text(identity['symbol'])} · 市场结构与资金行为", "",
             f"**{mode}**　资料日 {r['day']}　可用截止 {r['at']}　" + ("严格采集" if r["strict"] else "按公开时刻"),
             "", "基准　" + (_text(benchmark["symbol"]) if benchmark else "未指定") +
             "　原币金额单位　" + _text(identity["currency"]), "",
             f"## {phase['pattern']} · 阶段{phase['stage'] if phase['stage'] == '待辨' else '假设为' + phase['stage']}"]
    _list(lines, r["summary"])
    lines += ["", f"前五日支撑 {num(m['support'], 4)}　前十日压力 {num(m['resistance'], 4)}　"
              f"量比 {num(m['volume_ratio'])}　日涨跌 {_pct(m['change'])}",
              "", f"前一日止十日涨幅 {_pct(m['trend_gain'])}　近十一日收盘区间宽度 {_pct(m['width'])}　"
              f"筹码区间 {m['chip_shift']}　户数五日变化 {_pct(m['holder_change'])}"]
    if m["anchor_date"]:
        lines += ["", f"前一交易日 {m['anchor_date']} 的原观察位 {num(m['anchor_price'], 4)}。"]
    _list(lines, list(dict.fromkeys(phase["warnings"] + r["warnings"])))
    lines += ["", "## 四种竞争假设"]
    for card in phase["hypotheses"]:
        lines += ["", "### " + card["name"], "", "**支持**"]
        _list(lines, card["support"])
        lines += ["", "**反证**"]
        _list(lines, card["against"])
        lines += ["", "**替代解释**　" + _text(card["alternative"]), "", "**失效条件**　" + _text(card["invalidation"])]
    if phase["reading"]:
        lines += ["", "## 方法对照与历史反例", "",
                  "下列纪要只供对照研究方法。单篇发布时间未核实，不参与本次阶段判定。"]
        _list(lines, [f"{row['note']} · {row['anchor']}　{row['topic']}" for row in phase["reading"]])
    lines += ["", "## 逐日演变", "", "各行按当时可见的同一批资料重建，末行为查询截点。缺项不自动沿用前值。"]
    _table(lines, ["资料日", "可用截止", "复权收盘", "量比", "支撑", "压力", "形态", "阶段假设", "覆盖", "广度", "个股净额", "ETF 净申购"],
           [(p["date"], p["at"], num(p["close"], 4), num(p["volume_ratio"]), num(p["support"], 4),
             num(p["resistance"], 4), p["pattern"], p["stage"], f"{p['covered']}/{p['total']}", _pct(p["breadth"]),
             num(p["net_flow"]), num(p["etf_flow"])) for p in r["history"]])
    lines += ["", "## 广度、板块与领涨股", "",
              f"样本生效日 {market['pool_day'] or '—'}　上涨占比 {_pct(market['breadth'])}　上涨至少 3% 的有 {market['strong']} 只，"
              f"下跌至少 3% 的有 {market['weak']} 只。", "",
              f"基准当日 {_pct(market['benchmark_change'])}　基准五日 {_pct(market['benchmark_five'])}　"
              f"标的五日相对变化 {_pct(market['excess'])}　所属板块 {_text(market['sector'] or '—')}",
              "", "板块按有可比端点的成员等权计算，领涨股仅列正收益第一名。相对变化为同窗涨跌幅之差。"]
    if market["sectors"]:
        _table(lines, ["板块", "日覆盖", "广度", "五日覆盖", "五日等权", "五日相对基准", "五日领涨", "领涨涨幅"],
               [(s["name"], f"{s['covered']}/{s['total']}", _pct(s["breadth"]), f"{s['five_count']}/{s['total']}",
                 _pct(s["five"]), _pct(s["excess"]), s["leader"] or "—", _pct(s["leader_change"])) for s in market["sectors"]])
        _table(lines, ["股票", "名称", "板块", "当日变化", "五日变化", "五日相对基准", "缺项"],
               [(x["symbol"], x["name"], x["sector"], _pct(x["change"]), _pct(x["five"]), _pct(x["excess"]),
                 x["reason"] or "—") for x in market["members"]])
    _list(lines, market["warnings"])
    lines += ["", "## 资金与筹码", "",
              f"基准 ETF 申购 {num(market['subscription'])}　赎回 {num(market['redemption'])}　"
              f"净申购 {num(market['etf_flow'])}　五日累计净申购 {num(market['flow_five'])}", "",
              f"个股资金口径　{_text(market['method'] or '未提供')}　五日累计净额 {num(market['net_five'])}　"
              f"当日净额占成交额 {_pct(m['flow_ratio'])}", "",
              "价格及筹码区间按当日复权比例换算。成交量按股，资金和成交额为原币，横线表示未提供、不可比或不适用。"]
    if r["bars"]:
        _table(lines, ["日期", "原收盘", "开", "高", "低", "收", "成交量", "成交额", "资金净额", "区间下沿", "区间上沿", "户数", "口径"],
               [(b["date"], num(b["raw_close"], 4), num(b["open"], 4), num(b["high"], 4), num(b["low"], 4),
                 num(b["close"], 4), num(b["volume"], 0), num(b["turnover"]), num(b["net_flow"]),
                 num(b["chip_low"], 4), num(b["chip_high"], 4), num(b["holders"], 0), b["method"] or "—") for b in r["bars"]])
    lines += ["", "## 版本与可见证据", "", f"版本 {r['version']}　入库时间 {r['imported'] or '—'}　"
              f"入库截止 {r['vintage'] or '未限定'}", "", "资料版本 SHA-256　" + r["revision"], "",
              "证据 SHA-256　" + r["evidence_hash"], "", "计算结果 SHA-256　" + r["fingerprint"]]
    _table(lines, ["编号", "类型", "日期", "版本", "公开时刻", "采集时刻", "来源", "许可", "指纹前 12 位"],
           [(x["id"], KIND[x["kind"]], x["date"], x["version"], x["known"], x.get("collected", "—"),
             x["source"], x.get("license", "—"), x["sha256"][:12]) for x in r["evidence"]])
    return "\n".join(line.rstrip() for line in lines) + "\n"
