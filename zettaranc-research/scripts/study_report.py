"""从结构化统计生成可复查的本地研究报告。"""


def fmt(x):
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:.4g}" if 0 < abs(x) < .01 else f"{x:.2f}"
    return str(x).replace("|", "／").replace("\n", " ")


def render(lock, stats):
    p = lock["plan"]
    simulated = any(x["meta"]["source"] == "synthetic" for x in lock["items"].values())
    lines = ["# Z哥战法量化研究报告", "",
             "**模拟日线演示，重复构造形态，仅用于核对程序。**" if simulated else
             "**历史日线复算。未经时间点与样本构成复核的分组，不能据此证明未来有效。**", "",
             f"版本 {lock['version']}，共 {len(lock['items'])} 个证券 ID。训练段从 {p['start']} 开始，"
             f"样本外从 {p['test_start']} 至 {p['end']}，按自然年独立结算，参数固定。", "",
             f"次日开盘进入，持有 {p['horizon']} 个基准交易日，最多延卖 {p['max_delay']} 日。"
             f"单边费率 {p['fee_bps']} bp、滑点 {p['slippage_bps']} bp、卖出税 {p['sell_tax_bps']} bp。"
             f"交易状态缺失时{'拒绝成交' if p['require_flags'] else '假设可交易'}。", "",
             "## 样本外主检验", "",
             "各项收益、胜率和回撤用百分数，超额和回吐用百分点。盈亏比为平均盈利除以平均亏损绝对值。"
             "最差回撤取单笔持有期内的最大跌幅。破折号表示无法计算。", ""]

    def table(title, data, fields):
        if title:
            lines.extend(["### " + title, ""])
        lines.extend(["|" + "|".join(fields.values()) + "|", "|" + "---|" * len(fields)])
        for row in data:
            lines.append("|" + "|".join(fmt(row[key]) for key in fields) + "|")
        lines.append("")

    tag = dict(group="组别", signal="信号")
    core = dict(n="成交", win="胜率", net="净期望", excess="超额", worst_dd="最差回撤")
    table("", stats["primary"], dict(**tag, events="触发", ids="证券", **core, payoff="盈亏比",
                                     giveback="回吐", assumed="假设成交", delayed="延卖", label="结论"))
    lines += [f"每组至少 {p['min_trades']} 笔、{p['min_ids']} 个证券、{p['min_folds']} 个年度、"
              f"{p['min_months']} 个非平局月份。月均超额双侧符号检验，α 为 {p['alpha']}，"
              f"按 {stats['family']} 个预设假设校正。跨月持有与共同风险会削弱独立性。", ""]
    table("检验强度与反证", stats["primary"], dict(**tag, positive="正月数", months="有效月",
          p="原始 p", adjusted="校正 p", reason="判定依据"))
    lines += ["## 入场与防线对照", "",
              "仅比较双方均可结算的样本。差值为替代方案净收益减固定持有净收益，单位为百分点。"
              "等 B2 到期未确认按现金计，价位缺失、无法成交及截尾不参与配对。", ""]
    names = dict(signal="信号防线", white="白线", yellow="黄线", key="关键 K",
                 fixed=f"固定 {p['stop_pct']}%", wait_B2="等 B2")
    comparisons = []
    for r in stats["comparisons"]:
        if not r["status"]:
            continue
        status = "、".join(f"{k} × {v}" for k, v in sorted(r["status"].items()))
        comparisons.append(dict(r, name=names[r["method"]], details=status))
    table("", comparisons, dict(**tag, name="方案", n="配对", hold="原净收益", alternative="替代净收益",
                                delta="差值", details="替代方案状态"))
    lines += ["## 参数敏感性与分期", "",
              "仅展示基线有触发或至少一个变体有触发的信号。J 为严格上限，V 为较昨日最低增量百分比，"
              "D 为推进涨幅与累计换手上限。各变体独立重放，未据此选优。", ""]
    for r in stats["primary"]:
        pool = [x for x in stats["sensitivity"] if all(x[k] == r[k] for k in tag)]
        splits = [x for x in stats["splits"] if all(x[k] == r[k] for k in tag)]
        if not any(x["events"] for x in pool) and not splits:
            continue
        title = r["group"] + " " + r["signal"]
        table(title, pool, dict(variant="规则", events="触发", **core))
        rolling = [x for x in stats["rolling"] if all(x[k] == r[k] for k in tag)]
        table("", rolling, dict(year="留出年份", train_n="此前累计笔数", train_net="此前净期望",
                               n="当年笔数", net="当年净期望", excess="当年超额"))
        if splits:
            table("", splits, dict(axis="分层", value="切片", **core))
    lines += ["## 无触发对照和样本损耗", "",
              "无触发日按固定间隔向后取首个可用日。各组的样本构成可能不同。"
              "趋势取基准均线方向，流动性仅用基准量比近似。", ""]
    table("", stats["controls"], dict(group="组别", **core))
    for r in stats["primary"]:
        if r["status"]:
            counts = "、".join(f"{k} × {v}" for k, v in sorted(r["status"].items()))
            lines.append(f"- {r['group']} {r['signal']}　{counts}")
    lines.append("")
    universe = [dict(x["meta"], first=x["first"], last=x["last"]) for x in lock["items"].values()]
    table("行情来源与区间", universe, dict(id="证券", symbol="代码", benchmark="基准", source="来源",
                                         first="首日", last="末日", observed_at="采集时间"))
    table("信号观察日的字段缺口", stats["coverage"],
          dict(id="证券", group="组别", days="观察日", missing_turn="缺换手", missing_lines="缺双线",
               missing_flags="缺状态", late="迟到", missing_market="缺基准"))
    lines += ["零成交可能来自缺项、分期隔离或没有触发。样本选择、幸存者偏差、复权修订、"
              "缺失交易状态和交易成本假设都可能改变结论。未覆盖组合资金占用与真实成交深度。", "",
              "随运行输出的 lock.json、events.jsonl 和 statistics.json 分别记录冻结条件、逐笔路径和统计明细。"]
    return "\n".join(lines) + "\n"
