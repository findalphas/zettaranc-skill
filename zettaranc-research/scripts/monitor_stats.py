"""冻结窗口的分层统计与探索性衰减预警。收益、波动和覆盖均为小数。"""
from collections import Counter, defaultdict
from math import fsum, sqrt
from statistics import fmean


# 双侧 95% 的 t 临界值向上取整到千分位，表间使用较小的自由度。
_T = {2: 4.303, 3: 3.183, 4: 2.777, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.307,
      9: 2.263, 10: 2.229, 12: 2.179, 15: 2.132, 20: 2.087, 25: 2.060, 30: 2.043,
      40: 2.022, 60: 2.001, 120: 1.980}


def _uncertainty(rows, mean):
    """合并持有期相交的整条链，避免把同日多股或相邻重叠窗口算作独立证据。"""
    blocks, end = [], ""
    for r in sorted(rows, key=lambda x: (x["entry_day"], x["symbol"])):
        if r["entry_day"] > end:
            blocks.append([])
        blocks[-1].append(r["excess"] - mean)
        end = max(end, r["exit_day"])
    k = len(blocks)
    if k < 3:
        return k, None
    # 仅含截距的聚类稳健标准误，仍以每笔有效观察等权。时间块之间假设独立。
    scores = [fsum(block) / len(rows) for block in blocks]
    return k, sqrt(k / (k - 1) * fsum(x * x for x in scores))


def _describe(rows, signal_coverage, cost_bps):
    status = Counter(r["status"] for r in rows)
    valid = [r for r in rows if r["status"] == "ok"]
    n = len(valid)
    eligible = n + status["missing"] + status["calendar"]
    wins = sum(r["excess"] > 0 for r in valid)
    means = {key: fmean(r[key] for r in valid) if valid else None
             for key in ("gross", "benchmark", "net", "excess", "mfe", "mae")}
    clusters, se = _uncertainty(valid, means["excess"])
    return dict(total=len(rows), n=n, eligible=eligible, status=dict(sorted(status.items())),
                coverage=n / eligible if eligible else None, signal_coverage=signal_coverage,
                wins=wins, losses=n - wins, cost=cost_bps / 10000 if n else None,
                clusters=clusters, se=se, **means)


def _paired(triggers, controls):
    """同日有两组有效样本时，先各自等权再求差，避免多股日期占更大权重。"""
    def by_day(rows):
        days = defaultdict(list)
        for r in rows:
            if r["status"] == "ok":
                days[r["date"]].append(r["excess"])
        return days

    yes, no = by_day(triggers), by_day(controls)
    days = sorted(yes.keys() & no.keys())
    gaps = [fmean(yes[d]) - fmean(no[d]) for d in days]
    return dict(paired_days=len(days), paired_gap=fmean(gaps) if gaps else None)


def _shortfalls(plan, period):
    if not period["total"]:
        return "没有触发记录"
    problems = []
    if period["signal_coverage"] < plan["min_coverage"]:
        problems.append("信号覆盖不足")
    if period["coverage"] is not None and period["coverage"] < plan["min_coverage"]:
        problems.append("窗口覆盖不足")
    if not period["n"]:
        problems.append("暂无可结算窗口")
    else:
        if period["n"] < plan["min_count"]:
            problems.append(f"有效样本不足 {plan['min_count']} 笔")
        if period["clusters"] < 3:
            problems.append("持有期时间块不足 3 个")
    return "、".join(problems)


def _compare(plan, before, after):
    # 窗口已保留 12 位小数。差值保留 15 位，避免减法误差漏掉恰好达到预警线的结果。
    change = round(after["excess"] - before["excess"], 15) if before["n"] and after["n"] else None
    result = dict(change=change, low=None, high=None, state="insufficient")
    reasons = []
    for label, period in (("前段", before), ("近期", after)):
        problem = _shortfalls(plan, period)
        if problem:
            reasons.append(label + problem)
    if reasons:
        return dict(result, reason="，".join(reasons))
    error = sqrt(before["se"] * before["se"] + after["se"] * after["se"])
    if error < 1e-14:
        return dict(result, reason="时间块间缺少可辨别的变动，无法估计差值的不确定性")
    df = min(before["clusters"], after["clusters"]) - 1
    width = error * _T[max(k for k in _T if k <= df)]
    result.update(low=round(change - width, 15), high=round(change + width, 15))
    if result["high"] <= -plan["decay"]:
        return dict(result, state="alert", reason="净超额降幅的近似区间整体达到预警线，请复核反例与对照")
    if change <= -plan["decay"]:
        return dict(result, state="watch", reason="净超额降幅达到预警线，近似区间仍有不确定性")
    return dict(result, state="stable", reason="净超额变化未达到预警线，仍需跟踪")


def summarize(plan, windows):
    """同一规则编号在计划内只对应一个版本。缺信号无法分配环境，影响同市场所有环境的覆盖。"""
    grouped = defaultdict(lambda: defaultdict(list))
    signals = defaultdict(Counter)
    for r in windows:
        rule, market, horizon, period = r["rule"], r["market"], r["horizon"], r["period"]
        observed = r["triggered"] is not None
        signals[rule, market, horizon, period][observed] += 1
        if observed:
            grouped[rule, market, r["environment"], horizon][period, r["triggered"]].append(r)
    results = []
    for (rule, market, environment, horizon), cells in sorted(grouped.items()):
        config = plan["rules"][rule]
        group = dict(rule=rule, signal=config["signal"], version=config["version"],
                     market=market, environment=environment, horizon=horizon)
        for period in ("reference", "recent"):
            counts = signals[rule, market, horizon, period]
            total = sum(counts.values())
            coverage = counts[True] / total if total else None
            yes, no = cells[period, True], cells[period, False]
            group[period] = _describe(yes, coverage, plan["cost_bps"])
            group[period].update(_paired(yes, no))
            group["control_" + period] = _describe(no, coverage, plan["cost_bps"])
        group.update(_compare(plan, group["reference"], group["recent"]))
        results.append(group)
    return results
