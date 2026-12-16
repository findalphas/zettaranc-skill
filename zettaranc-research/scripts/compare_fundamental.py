"""同一质量截面上的四种外部研究方法。阈值为项目假设，不改动讲者规则。"""
from collections import Counter, defaultdict

import event_analysis
import quality_engine as qe
import supply_engine
import valuation_engine as va


LIMITS = {
    "growth": ("增速可能来自低基数，预测不等于已实现利润。还要核实现金持续性和价格所含预期。",
               "新增财报改变收入、盈利或现金覆盖，下一财年预测修订或口径变化时重新检验。"),
    "cycle": ("过去的中位数未必代表正常盈利，结构升级可以抬高中枢，长期过剩也能使中枢下移。",
              "下一份年报改变利润率方向，或产品结构、会计口径发生变化时停用旧中枢。"),
    "supply": ("渠道补库、促销和产品组合也会引起量价变化。单一产品毛利不能代表整家公司。",
               "新增月报出现反向量价、库存或毛利变化，或规格与数量口径切换时重估。"),
    "event": ("预期差可能已被定价，其他同时发生的消息也能影响股价。此项不推断价格反应。",
              "正式更正跨过原预期、撤回、改变指标或首发离开 30 日窗口时重算。"),
}


def _card(key, refs, summary, stance="insufficient", facts=(), counter=(), **metrics):
    limit, invalidation = LIMITS[key]
    return dict(key=key, stance=stance, summary=summary, facts=list(facts) or [summary],
                counter=[*counter, limit], invalidation=invalidation,
                refs=list(dict.fromkeys(r["sha256"] for r in refs)), metrics=metrics)


def _finance(target, annual, day):
    last = annual[-1] if annual else None
    issue = va._comparability(target, last)
    if not issue and va._days(day, last["date"]) > 548:
        issue = "最近 FY 期末距资料日超过 548 天"
    return issue


def _growth(annual, estimates, forecast_history, history, day):
    refs = annual[-2:]
    if len(refs) < 2 or history[-1]["prior_date"] != refs[-2]["date"]:
        return _card("growth", refs, "需要连续且同口径的两个 FY，不用单季或滚动数据代替。")
    current = history[-1]
    future = [r for r in estimates if r["date"] > day and 358 <= va._days(r["date"], current["date"]) <= 372]
    if len(future) != 1:
        return _card("growth", refs + future, "缺少唯一且尚未到期的下一财年预测，不跳年计算。")
    forecast = future[0]
    updates = [r for r in forecast_history if r["date"] == forecast["date"]]
    refs += updates[-2:]
    if not va._matching(current, forecast):
        return _card("growth", refs, "预测与 FY 的币种、准则或合并范围不一致。")
    income = va.amount(forecast, "net_income")
    revenue = va.amount(forecast, "revenue")
    changes = [current["revenue_growth"], current["profit_growth"],
               va._change(revenue, current["revenue"]), va._change(income, current["net_income"])]
    cash = current["cash_conversion"]
    if None in changes or cash is None:
        return _card("growth", refs, "营收、净利润、经营现金流或预测缺失，或比较基数非正。")
    sales, profit, next_sales, next_profit = changes
    facts = [f"{current['date']} FY 营收同比 {sales:+.2%}，归母净利润同比 {profit:+.2%}，"
             f"经营现金流覆盖净利润 {cash:.2%}。",
             f"{forecast['date']} 预测较当期 FY 的营收变化 {next_sales:+.2%}，归母净利润变化 {next_profit:+.2%}。"]
    doubts = []
    if cash < 1:
        doubts.append("经营现金流未完全覆盖净利润。")
    if qe._instant(forecast["known"]) < qe._instant(current["known"]):
        doubts.append("预测早于最近可见年报版本，尚未核对预测是否吸收了年报信息。")
    if len(updates) >= 2:
        old = updates[-2]
        if not va._matching(old, forecast) or None in (old["net_income"], old["revenue"]):
            doubts.append("上版预测缺项或口径不同，无法判断是否下修。")
        elif income < va.amount(old, "net_income") or revenue < va.amount(old, "revenue"):
            doubts.append("与上版同一期预测相比，营收或归母净利润下修。")
        else:
            facts.append("相对上一版同一期预测，营收与归母净利润均未下调。")
    if min(changes) > 0 and not doubts:
        stance, summary = "support", "实际和预测的收入与利润均增长，经营现金流覆盖利润。"
    elif (max(changes) <= 0 and min(changes) < 0) or max(next_sales, next_profit) < 0:
        stance, summary = "oppose", "实际与预测均未扩张，或下一财年营收和利润预测双降。"
    else:
        stance, summary = "neutral", "增长、现金覆盖与预测信息尚未形成一致支持。"
    return _card("growth", refs, summary, stance, facts, doubts, revenue_growth=sales, profit_growth=profit,
                 forecast_revenue_growth=next_sales, forecast_profit_growth=next_profit, cash_conversion=cash)


def _cycle(annual, history):
    # 与估值引擎同样使用截至当期的连续 FY 样本，不从月度产品涨跌反推利润周期。
    normalized = va._normalize(history, "")
    if normalized["reason"]:
        return _card("cycle", annual[-5:], normalized["reason"] + "，无法核对盈利中枢。")
    sample = normalized["years"]
    anchor = normalized["margin"]
    latest, previous = history[-1]["margin"], history[-2]["margin"]
    spread = round(latest - anchor, 12)
    if spread >= .02:
        stance, summary = "oppose", "净利率高于中枢至少 2 个百分点，警惕将高位盈利长期外推。"
    elif spread <= 0 and latest > previous:
        stance, summary = "support", "净利率较上年修复且尚未超过中枢，符合低位恢复假设。"
    elif spread < 0 and latest < previous:
        stance, summary = "oppose", "净利率低于中枢且继续下滑，低位修复假设未获支持。"
    else:
        stance, summary = "neutral", "尚未同时满足低位与改善条件，也未明显偏离中枢上沿。"
    facts = [f"{sample[0]} 至 {sample[-1]} 的 {len(sample)} 个连续 FY，净利率中位数 {anchor:.2%}。",
             f"上年 {previous:.2%}，最新 {latest:.2%}，较中枢 {spread*100:+.2f} 个百分点。"]
    return _card("cycle", annual[-len(sample):], summary, stance, facts, margin=latest, previous_margin=previous,
                 median_margin=anchor, spread=spread, years=len(sample))


def _supply(rows, product, day):
    if product == "未指定":
        return _card("supply", [], "未选择可比产品，供需视角保留缺项。")
    refs = [r for r in rows if r["kind"] == "supply" and r["product"] == product][-2:]
    if not refs:
        return _card("supply", refs, f"没有该厂商 {product} 月报，不能用其他产品替代。")
    if va._days(day, refs[-1]["date"]) > 62:
        return _card("supply", refs, "最新供需月末已超过 62 天，请补充近期月报。")
    study = supply_engine.analyze(refs)
    if not study["comparable"]:
        return _card("supply", refs, study["comparison_reason"] + "。")
    previous, latest = refs
    changes = study["changes"]
    price, volume, gross = (changes[k] for k in ("asp", "shipments", "gross_profit"))
    if None in (price, volume, gross, latest["inventory"], previous["inventory"]):
        return _card("supply", refs, "需两期实际均价、出货、库存和单位成本，上期出货与产品毛利额须为正。")
    rising = latest["inventory"] > previous["inventory"]
    facts = [f"{previous['date']} 至 {latest['date']}，{product} · {latest['spec']}，"
             f"均价 {price:+.2%}，出货 {volume:+.2%}，产品毛利额 {gross:+.2%}。",
             f"库存从 {previous['inventory']:g} 变为 {latest['inventory']:g} {latest['volume_unit']}。"]
    doubts = []
    for k, name in (("spot", "现货"), ("contract", "合约")):
        change = changes[k]
        if change is not None:
            facts.append(f"{name}价环比 {change:+.2%}。")
            if change * price < 0:
                doubts.append(f"{name}与实际均价方向相反，留意后续价格传导。")
    if price > 0 and volume > 0 and not rising and gross > 0:
        stance, summary = "support", "同规格价量齐升、库存未增，产品毛利额同步改善。"
    elif (price < 0 and volume < 0) or (rising and gross < 0):
        stance, summary = "oppose", "量价齐跌或增库伴随毛利额下降，供需趋紧的依据减弱。"
    else:
        stance, summary = "neutral", "量价、库存与毛利额未指向同一方向，继续核查需求弹性。"
    return _card("supply", refs, summary, stance, facts, doubts, asp_change=price, shipments_change=volume,
                 gross_profit_change=gross, inventory=latest["inventory"], previous_inventory=previous["inventory"])


def _event_signal(notices, expectations, strict):
    official = [r for r in notices if r["role"] != "repost"]
    first = official[0]
    info = event_analysis._expectations(first, expectations, strict)
    reason = list(info["warnings"])
    heading = f"{first['date']} · {first['event']} · {first['metric']}，"
    if any(r["role"] == "withdrawn" for r in official):
        return "insufficient", heading + "已有撤回记录，停止引用原结论。", reason
    if info["gap"] is None:
        return "insufficient", heading + "缺少首发值或可比的事前预期。", reason
    baseline = info["baseline"]["value"]
    detail = heading + f"预期 {baseline:g}，首发 {first['actual']:g} {first['unit']}，{info['verdict']}。"
    if len(official) > 1:
        for updated in official[1:]:
            if updated["actual"] is None or any(first[k] != updated[k] for k in ("direction", "metric", "unit", "category")):
                return "insufficient", detail + "修订缺值或口径变化，首发仅供追溯。", reason
        detail += f"最新更正为 {official[-1]['actual']:g} {first['unit']}。"
        if any((r["actual"] > baseline) != (first["actual"] > baseline)
               or (r["actual"] < baseline) != (first["actual"] < baseline) for r in official[1:]):
            reason.append("修订改变了相对原预期的方向，须复核变化原因。")
            return "neutral", detail, reason
        if official[-1]["actual"] != first["actual"]:
            reason.append("正式更正改变数值，但未改变相对首发前预期的方向。")
    stance = {"好于预期": "support", "弱于预期": "oppose"}.get(info["verdict"], "neutral")
    return stance, detail, reason


def _events(history, day, strict):
    notices, forecasts = defaultdict(list), defaultdict(list)
    for row in history:
        if row["kind"] == "event":
            notices[row["event"]].append(row)
        elif row["kind"] == "expectation":
            forecasts[row["event"]].append(row)
    releases = [r for r in history if r.get("role") == "release" and va._days(day, r["date"]) < 30]
    if not releases:
        pending = [r for r in history if r["kind"] in ("event", "expectation") and va._days(day, r["date"]) < 30]
        return _card("event", pending, "近 30 个自然日缺少正式首发，不将预期、更正或转载当成新事件。")
    facts, doubts, refs, counts = [], [], [], Counter()
    post_release = late_collections = 0
    for row in reversed(releases):
        key = row["event"]
        publication = qe._instant(row["known"])
        for estimate in forecasts[key]:
            if qe._instant(estimate["known"]) >= publication:
                post_release += 1
            elif strict and qe._instant(estimate["collected"]) >= publication:
                late_collections += 1
        stance, fact, warnings = _event_signal(notices[key], forecasts[key], strict)
        refs.extend(notices[key] + forecasts[key])
        counts[stance] += 1
        if len(facts) < 5:
            facts.append(fact)
        doubts.extend(warnings)
    known = set(counts) - {"insufficient"}
    if not known:
        stance, summary = "insufficient", "近 30 日首发均缺乏有效可比信息或已撤回。"
    elif known == {"support"}:
        stance, summary = "support", "可比首发均好于事前预期。"
    elif known == {"oppose"}:
        stance, summary = "oppose", "可比首发均弱于事前预期。"
    else:
        stance, summary = "neutral", "可比首发存在分歧、方向不明或修订改变预期差方向。"
    if counts["insufficient"]:
        doubts.append(f"{counts['insufficient']} 项首发撤回或无法核对，未纳入方向判断。")
    if post_release:
        facts.append(f"首发同刻或之后公布的 {post_release} 条预期仅供追溯，未纳入方向判断。")
    if late_collections:
        facts.append(f"另有 {late_collections} 条事前预期在首发时或之后才采集，严格模式未纳入方向判断。")
    if len(releases) > 5:
        facts.insert(0, f"共 {len(releases)} 项首发，涉及 {counts['support']} 项正向和 {counts['oppose']} 项负向，列最近五项。")
    return _card("event", refs, summary, stance, facts, list(dict.fromkeys(doubts)),
                 releases=len(releases), favorable=counts["support"], adverse=counts["oppose"],
                 post_release_expectations=post_release, late_collections=late_collections,
                 mixed=counts["neutral"], excluded=counts["insufficient"])


def evaluate(view, target, day, at, product, strict=False):
    """仅从目标企业的可见版本取数。财报及月报用末版，预期与修订保留当时顺序。"""
    if target["state"] != "listed" or target["asset"] != "stock":
        return [_card(key, [target], "需要可核实的在市企业，不直接套用于基金或已退市主体。") for key in LIMITS]
    limit = qe._instant(at)
    kinds = {"statement", "estimate", "supply", "expectation", "event"}
    history = []
    latest = {}
    for r in view["history"]:
        if r["kind"] not in kinds or r["id"] != target["id"]:
            continue
        stamp = qe._instant(r["known"])
        date = qe.event_local(target["market"], stamp).date().isoformat() if r["kind"] == "estimate" else r["date"]
        if date > day or stamp > limit or (strict and (not r.get("collected") or qe._instant(r["collected"]) > limit)):
            continue
        history.append(r)
    history.sort(key=lambda r: (qe._instant(r["known"]), qe._key(r)))
    for r in history:
        latest[qe._key(r)] = r
    rows = sorted(latest.values(), key=lambda r: r["date"])
    annual = [r for r in rows if r["kind"] == "statement" and r["period"] == "FY"]
    estimates = [r for r in rows if r["kind"] == "estimate"]
    revisions = [r for r in history if r["kind"] == "estimate"]
    issue = _finance(target, annual, day)
    if issue:
        growth, cycle = [_card(k, annual[-1:], issue + "，暂停比较。") for k in ("growth", "cycle")]
    else:
        # 对各视角分别检查数值范围。极小正基数仍可能在计算比率时上溢。
        try:
            actuals = va._history(annual[-5:])
            growth = _growth(annual, estimates, revisions, actuals, day)
        except (ValueError, ArithmeticError):
            growth = _card("growth", annual[-5:] + revisions, "财务增长比率无法计算，请核对金额、单位及比较基数。")
        try:
            # 中枢只依赖净利率。经营现金流的异常比率不应屏蔽可核对的周期样本。
            margins = va._history([dict(r, cfo=None, capex=None) for r in annual[-5:]])
            cycle = _cycle(annual, margins)
        except (ValueError, ArithmeticError):
            cycle = _card("cycle", annual[-5:], "盈利中枢无法计算，请核对历年收入和净利润的金额范围。")
    try:
        industry = _supply(rows, product, day)
    except (ValueError, ArithmeticError):
        product_rows = [r for r in rows if r["kind"] == "supply" and r["product"] == product]
        industry = _card("supply", product_rows[-2:], "供需计算超出可比范围，请核对价格、数量与单位。")
    try:
        events = _events(history, day, strict)
    except (ValueError, ArithmeticError):
        inputs = [r for r in history if r["kind"] in ("event", "expectation")]
        events = _card("event", inputs, "预期差超出可比范围，请核对首发和预期的数值。")
    return [growth, cycle, industry, events]
