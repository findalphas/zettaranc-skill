"""在单个面板的可见历史内，对照两期首发和截点末版，检验预先登记的暴露假设。"""
from collections import defaultdict
from decimal import Decimal

import quality_engine as qe


LABELS = {"rate": "利率", "fx": "汇率", "credit": "信用", "liquidity": "流动性", "risk": "风险偏好"}


def _select(versions, first):
    # 严格采集模式下，可能只有修订可见。快照里的 version=1 不等于首发。
    if first:
        return next((r for r in versions if r["release"] == "first"), {})
    return versions[-1] if versions else {}


def _factor(metric, periods, first, day, panel_day):
    """两套口径使用相同的观测日对，任一端缺项都不向前再找一期。"""
    current_day, previous_day = periods
    current = _select(current_day, first)
    previous = _select(previous_day, first)
    date = current_day[0]["date"] if current_day else ""
    prev_date = previous_day[0]["date"] if previous_day else ""
    result = dict(metric=metric, label=LABELS[metric], date=date, previous_date=prev_date,
                  value=current.get("value"), previous=previous.get("value"), delta=None, signal=None)
    for prefix, row in (("", current), ("previous_", previous)):
        for key in ("name", "unit", "known", "release", "sha256"):
            result[prefix + key] = row.get(key, "")
        result[prefix + "direction"] = row.get("direction")

    issues = []
    if not date:
        return dict(result, reason="截点内没有这一指标。")
    if date != panel_day:
        issues.append(f"观测日未同步，其他指标已更新至 {panel_day}")
    if current and (day - qe._day(date)).days > current["max_age"]:
        issues.append(f"本期观测已过期，超过 {current['max_age']} 天")
    if not prev_date:
        issues.append("缺少上期观测")
    elif previous and (qe._day(date) - qe._day(prev_date)).days > previous["max_age"]:
        issues.append("两期相隔超过上期有效天数")
    for period, row in (("本期", current), ("上期", previous)):
        if not row:
            if period == "本期" or prev_date:
                issues.append(period + "缺可见首发，不能用修订代替")
        elif row["release"] == "withdrawn":
            issues.append(period + "已撤回，不沿用旧值")
        elif row["value"] is None:
            issues.append(period + "数值缺失")
    if current and previous:
        changes = [label for key, label in (("name", "指标名称"), ("unit", "单位"), ("direction", "方向定义"))
                   if current[key] != previous[key]]
        if changes:
            issues.append("、".join(changes) + "跨期变化")
    if issues:
        return dict(result, reason="，".join(issues) + "。")

    change = Decimal(str(current["value"])) - Decimal(str(previous["value"]))
    direction = current["direction"]
    signal = ((change > 0) - (change < 0)) * direction
    if not change:
        reason = "两期数值持平。"
    else:
        movement = "上升" if change > 0 else "下降"
        rule = "上升" if direction > 0 else "下降"
        impact = "支持" if signal > 0 else "承压"
        reason = f"本期{movement}。按“{rule}有利”的假设，环境{impact}。"
    return dict(result, delta=float(change), signal=signal, reason=reason)


def _status(support, pressure, missing, threshold):
    if missing:
        return "资料不足"
    if support and pressure:
        return "方向冲突"
    if support >= threshold:
        return "支持"
    if pressure >= threshold:
        return "承压"
    return "方向不明"


def _state(periods, first, day, panel_day):
    factors = [_factor(key, periods[key], first, day, panel_day) for key in LABELS]
    signs = [r["signal"] for r in factors]
    support, pressure, missing = signs.count(1), signs.count(-1), signs.count(None)
    status = _status(support, pressure, missing, 3)
    return dict(status="偏" + status if status in ("支持", "承压") else status,
                support=support, pressure=pressure, neutral=signs.count(0), missing=missing, factors=factors)


def impact(state, weights):
    """只纳入该假设指定的因子，反向敏感性翻转方向。零表示未建立传导关系。"""
    groups = {1: [], -1: [], 0: [], None: []}
    for factor in state["factors"]:
        weight = weights[factor["metric"]]
        if weight:
            sign = factor["signal"]
            groups[None if sign is None else sign * weight].append(factor["label"])
    supports, pressures, neutral, missing = groups[1], groups[-1], groups[0], groups[None]
    status = _status(len(supports), len(pressures), len(missing), 1)
    if not any(weights.values()):
        status = "资料不足"
        review = "没有登记非零敏感方向，请先明确哪些因素会影响原假设。"
    elif missing:
        review = f"先核对{'、'.join(missing)}的观测、时点与口径，暂缓判断原假设。"
    elif supports and pressures:
        review = f"分别核查{'、'.join(supports)}的支持和{'、'.join(pressures)}的反证，暂不合并方向。"
    elif supports:
        review = f"用行业相对表现核实{'、'.join(supports)}的传导。若走势背离，重新检查支持理由。"
    elif pressures:
        review = f"将{'、'.join(pressures)}列为原假设的反证，核对盈利或相对表现是否同步转弱。"
    else:
        review = "相关观测持平，保留原假设待核，等待新一期变化。"
    return dict(status=status, supports=supports, pressures=pressures, neutral=neutral,
                missing=missing, review=review)


def analyze(history, day):
    """history 由上层按可见时刻、采集口径和面板过滤。日历日期仅用于观测上限与有效期。"""
    asof = qe._day(day)
    rows = [r for r in history if r["kind"] in ("macro", "exposure") and r["date"] <= day]
    if len({r["id"] for r in rows}) > 1:
        raise ValueError("请按面板分别计算，不能混用不同面板的指标或暴露。")
    by_day = {key: defaultdict(list) for key in LABELS}
    exposure = {}
    for row in sorted(rows, key=lambda r: (r["date"], qe._instant(r["known"]))):
        if row["kind"] == "exposure":
            exposure = row
        else:
            by_day[row["metric"]][row["date"]].append(row)

    # 先按观测日定位最近两期，再分别选版。补发较早一期不能把最新观测挤出。
    periods, revisions = {}, []
    for metric, dates in by_day.items():
        recent = reversed(dates.values())
        periods[metric] = (next(recent, []), next(recent, []))
        if any(r["release"] != "first" for group in periods[metric] for r in group):
            revisions.append(LABELS[metric])
    panel_day = max((max(dates) for dates in by_day.values() if dates), default="")
    first = _state(periods, True, asof, panel_day)
    latest = _state(periods, False, asof, panel_day)
    exposures = [dict(member, first=impact(first, member["weights"]), latest=impact(latest, member["weights"]))
                 for member in exposure.get("members", [])]

    warnings = []
    if panel_day and panel_day < day:
        warnings.append(f"最近可见观测日为 {panel_day}，请核对各项有效期与更新频率。")
    for field, label in (("date", "本期"), ("previous_date", "上期")):
        if len({r[field] for r in latest["factors"] if r[field]}) > 1:
            warnings.append(label + "观测日未同步，留意时差与不同统计周期，不能视为同一时段的变化。")
    if revisions:
        warnings.append("、".join(revisions) + "最近两期内有修订或撤回，首发口径仅作对照。")
    if not exposures:
        warnings.append("当前截点未见有效暴露表，无法核对风格及行业假设。")
    return dict(first=first, latest=latest, exposures=exposures, exposure_date=exposure.get("date"),
                revisions=revisions, warnings=warnings)
