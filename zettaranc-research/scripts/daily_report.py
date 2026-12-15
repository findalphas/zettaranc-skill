"""每日复盘正文。逐笔持仓仍由分账模块生成。"""
from portfolio_report import render as portfolio_text


def cell(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.2f}" if abs(value) >= .01 or value == 0 else f"{value:.3g}"
    return " ".join(str(value).split()).translate(str.maketrans("|[]<>", "｜［］＜＞"))


def pattern(r):
    if r["signal"]:
        return ("新触发 " if r["is_new"] else "在途 ") + r["signal"]["type"]
    return "失效" if r["invalidated"] else "到期" if r["expired"] else "未触发"


def case_line(label, x):
    o = x["outcome"]
    moves = " / ".join(cell(o["returns"][k]) for k in ("5", "10", "20"))
    return (f"- {cell(label)}　{x['symbol']} {x['date']}，差异最大项 {x['difference']['feature']}，"
            f"后续 5 / 10 / 20 根涨跌幅（%）为 {moves}，20 根超额 {cell(o['excess20'])} 个百分点。"
            f"{o['status']}，{o['window']}，观察至 {o['through']}。来源 {cell(x['source'])}。")


def render(report):
    rows = report["rows"]
    errors = report["failures"]
    status = "部分数据受阻" if errors else "已完成"
    out = [f"# Z哥投资体系每日复盘　{report['as_of']}", ""]
    if report["synthetic"]:
        out += ["**模拟行情与流水，仅用于验证工作流。**", ""]
    mode = "严格截点" if report["strict"] else "历史复算，须留意后续修订"
    out += [f"V{report['version']}　·　{mode}　·　{status}", "", "## 一、今日结论", "",
            f"扫描 {report['requested']} 个证券，取得 {len(rows)} 个有效截面。"
            f"新触发 {sum(x['is_new'] for x in rows)} 个，"
            f"在途延续 {sum(bool(x['signal']) and not x['is_new'] for x in rows)} 个，"
            f"失效 {sum(x['invalidated'] for x in rows)} 个，到期 {sum(x['expired'] for x in rows)} 个。", ""]
    caution = [x["symbol"] for x in rows if x["environment"] == "防守" or x["invalidated"] or "danger" in x["flags"]]
    if caution:
        out += ["优先复核防守、失效或结构风险标的　" + "、".join(caution), ""]
    if not rows:
        out += ["没有可用于判断的行情，暂停市场与个股结论。", ""]

    def section(title):
        out.extend(["", "## " + title, ""])

    def table(headers, entries):
        out.extend(["|"+headers+"|", "|"+"---|"*(headers.count("|")+1)])
        for entry in entries:
            out.append("|" + "|".join(map(cell, entry)) + "|")
        out.append("")

    section("二、数据与异常")
    for f in errors:
        out.append(f"- {cell(f['id'])}　{cell(f['reason'])}")
    if not errors:
        out.append("没有阻断项。下列提示仍需核对。")
    out.append("")
    if rows:
        table("标的|价格口径|来源|采集时间|提示", [
            (x["symbol"], x["basis"], x["source"], x["observed_at"], "、".join(x["warnings"]) or "无")
            for x in rows])

    section("三、市场环境")
    if rows:
        table("市场|基准|口径|当日 %|20 日 %|量比|池内上涨数|环境", [
            (x["region"], x["benchmark"], x["basis"], x["change_pct"], x["r20"], x["ratio"],
             f"{x['advancing']} / {x['members']}", "、".join(x["environments"])) for x in report["markets"]])
        out.append("池内涨跌仅反映观察样本。市场宽度、资金或行业缺失时保留条件判断。")
        out += ["", *[f"- {m['benchmark']}　{m['review']}" for m in report["markets"]]]
    section("四、行业强弱与轮动")
    if report["sectors"]:
        table("市场|板块|行业基准|市场基准|5 日 %|20 日 %|20 日超额（百分点）|较上期超额变化", [
            (s["region"], s["label"], s["symbol"], s["benchmark"], s["r5"], s["r20"], s["excess"],
             s.get("rotation")) for s in report["sectors"]])
    else:
        out.append("缺少独立行业序列，暂不判断轮动。")

    section("五、自选股扫描")
    if rows:
        out += ["分数为可核对分项之和，覆盖为可用权重。不同覆盖条件下不宜直接排名。", ""]
        table("证券|股票池|阶段|买点|防线|分数|覆盖 %", [
            (r["symbol"], "、".join(r["pools"]), r["stage"], pattern(r), (r["signal"] or {}).get("line"),
             r["score"]["value"], r["score"]["coverage"]) for r in rows])
        for key in ("B1", "SB1", "超级B1", "B2", "B3", "失效"):
            matches = [r["symbol"] for r in rows if (r["invalidated"] if key == "失效" else
                       r["is_new"] and r["signal"]["type"].split()[0] == key)]
            out.append(f"- {key}　" + ("、".join(matches) or "无"))
    section("六、个股依据与反证")
    for r in rows:
        out += [f"### {r['symbol']}　{r['stage']}　收盘 {r['close']:g}", "",
                cell(r["market"]["evidence"]), "",
                "依据包括" + "。".join(map(cell, r["evidence"])) + "。",
                "", "反证与缺口包括" + "。".join(map(cell, r["counter"])) + "。", ""]
        table("分项|得分|可用权重|预设权重|依据", [
            (s["label"], s["points"], s["available"], s["weight"], s["evidence"]) for s in r["score"]["parts"]])

    section("七、持仓与风险")
    portfolio = report["portfolio"]
    if portfolio:
        if portfolio["reconciliation"]["status"] == "mismatch":
            out.append("现金或股数对账不符，暂停持仓判断。请先核对成交流水及费用。")
            table("项目|代码或币种|账内|对账单|差异", [
                (d["item"], d["key"], d["ledger"], d["statement"], d["difference"])
                for d in portfolio["reconciliation"]["differences"]])
        else:
            content = portfolio_text(portfolio).replace("portfolio.json", "report.json 的 portfolio 字段")
            out.extend("##" + line if line.startswith("#") else line for line in content.splitlines())
    else:
        out.append("没有可用的分账结果，持仓状态未知。")

    section("八、相似案例与量化证据")
    study = report.get("research", {})
    if study:
        p = study["plan"]
        mode = "冻结主检验" if study["mode"] == "frozen" else "当前池历史回算，未经独立验证，历史分留空"
        out += [f"{mode}。样本外窗口从 {p['test_start']} 至 {p['end']}，固定持有 {p['horizon']} 日，"
                f"单边费率 {p['fee_bps']} bp、滑点 {p['slippage_bps']} bp、卖出税 {p['sell_tax_bps']} bp。", ""]
        if study.get("retrospective"):
            out += ["本次未按严格截点验证历史研究的可见时间。", ""]
        tested = [s for s in study["primary"] if s["events"]]
        if tested:
            table("组别|信号|触发|结算|胜率 %|净期望 %|最差单笔回撤 %|结论",
                  [(s["group"], s["signal"], s["events"], s["n"], s["win"], s["net"],
                    s["worst_dd"], s["label"]) for s in tested])
    out += ["主近邻按已知特征匹配。额外对照按后续结果挑选，不并入胜率。缺失结果用破折号标记。", ""]
    for r in rows:
        out += ["### " + r["symbol"], ""]
        s = r["study"]
        if s:
            out += [f"{s['signal']} 在 {s['group']} 有 {s['events']} 次样本外触发，{s['n']} 笔可结算，"
                    f"其中 {s['assumed']} 笔依赖成交假设。{s['label']}，{s['reason']}。", ""]
            table("胜率 %|净期望 %|超额（百分点）|最差单笔回撤 %|校正 p", [
                (s["win"], s["net"], s["excess"], s["worst_dd"], s["adjusted"])])
        else:
            out += ["没有匹配当前在途信号的可用主检验。", ""]
        own = r["own"]
        for label, item in [("同标的近邻", x) for x in own["nearest"]] + [("同标的反例", own["adverse"])]:
            if item:
                out.append(f"- {label}　{item['date']}，{item['difference']}，随后 20 根涨跌 "
                           f"{item['returns']['20']:+.2f}%，观察至 {item['through']}。")
        cases = r["cases"]
        if cases and cases["nearest"]:
            out.extend(case_line("跨证券主近邻", x) for x in cases["nearest"])
            out.extend(case_line("对照 · "+label, x) for label, x in cases["controls"].items())
        else:
            out.append("- 无合格的跨证券主近邻。")
        out.append("")
    section("九、下一交易日观察计划")
    for r in rows:
        out.append(f"- {r['symbol']}　{r['plan']}")
    section("十、上次判断与待复核事项")
    for x in report["tracking"]["changes"]:
        out.append(f"- {x['symbol']}　{cell(x['summary'])}")
    for k, v in report["review_notes"].items():
        out.append(f"- 人工备注　{cell(k)}　{cell(v)}")
    if report.get("evidence_lock"):
        lock = report["evidence_lock"]
        versions = lock["versions"]
        section("十一、证据与版本")
        out += [f"归档时间 {lock['frozen_at']}。基线规则 {lock['profile']}，"
                f"规则目录 V{cell(versions['registry']['version'])}，日历 {cell(versions['calendar']['version'])}。",
                f"有效行情 {len(lock['datasets'])} 组，阻断项 {lock['blocked']} 个。"
                "原始序列指纹、实际采集时间、观察截点和配置指纹见 report.json 的 evidence_lock。",
                "inputs.json.gz 仅保留截至当日的有效日线，可离线复算信号。"
                "参考知识库另记指纹，未读取本地增量稿，纪要未作为自动打分依据。",
                "按参照或主题追查当日信号和反证可用 report_evidence.py 加 --trace W362 或 --trace B2。"
                "下列编号只解释基线，实验规则不参与本报告。"]
        for rule in lock["rule_catalogue"]:
            if rule["profile"] == lock["profile"]:
                out.append(f"- {cell(rule['topic'])}　{cell(rule['id'])}　图谱 {cell(rule['scope'])}　"
                           "参照 "+cell("、".join(rule["refs"])))
    out += ["", "依据为项目规则、行情与分账记录。逐项来源、原防线和反面路径见 report.json。"
            "复盘只记录条件与风险，不执行交易。"]
    return "\n".join(out) + "\n"
