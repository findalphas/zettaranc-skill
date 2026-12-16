"""按首次公开时间和可见交易日历对齐事件窗口。只读取质量中心截面。"""
from collections import defaultdict
from datetime import date, time
from decimal import Decimal, localcontext
from math import isfinite

import quality_engine as qe
from valuation_engine import _price


OFFSETS = (-5, -3, -1, 0, 1, 3, 5)
LABELS = {"pre": "盘前", "during": "开收市之间", "post": "盘后", "closed": "休市", "unknown": "时段待核"}


def _session(local, calendar, warnings):
    """收市时刻为右开边界。没有开市时刻仍可按可靠的收市时刻区分前后。"""
    if not calendar:
        return "unknown"
    if not calendar["open"]:
        return "closed"
    closing = time.fromisoformat(calendar["close"])
    if local.time() >= closing:
        if local.time() == closing:
            warnings.append("披露与收市时刻相同，按盘后处理。请核实收市竞价和消息发布时间的先后。")
        return "post"
    if not calendar.get("start"):
        warnings.append("缺开市时刻，不能区分盘前与盘中。已确认在收市前披露，以前一交易日收盘为基线。")
        return "unknown"
    if local.time() < time.fromisoformat(calendar["start"]):
        return "pre"
    warnings.append("披露位于开收市之间，可能含午间休市。日线包含当日披露前的变化，不能分离盘中即时反应。")
    return "during"


def _align(calendar, bars, local, end, warnings):
    """按自然日向两侧逐日核对。日历缺口阻断该方向，停牌或缺价不改变交易日编号。"""
    dates, gaps, visited = {}, {}, set()

    def lookup(day):
        visited.add(day)
        row = calendar.get(day)
        if row is None:
            return None, f"{day} 缺可见交易日历，不能跨过未知日期编号"
        if not row["open"] and any(b.get(day, {}).get("status") == "trading" for b in bars.values()):
            return None, f"{day} 休市日历与成交报价冲突，须先核实开市状态"
        return row, ""

    anchor = local.date()
    today, issue = lookup(anchor.isoformat())
    session = _session(local, today, warnings)
    if issue:
        warnings.append(issue)
        return session, dates, dict.fromkeys(OFFSETS, issue), sorted(visited)

    # 盘后把当天含在基线一侧。其他情况从当天起找首个反应日。
    pivot = anchor.toordinal() + int(session == "post")
    for step, offset, ordinal in ((-1, 0, pivot - 1), (1, 1, pivot)):
        while abs(offset) <= max(OFFSETS):
            if ordinal > end.toordinal():
                issue = "尚未到达该交易日，资料日之后的报价不参与计算"
            elif ordinal < 1:
                issue = "已到日历边界"
            else:
                day = date.fromordinal(ordinal).isoformat()
                row, issue = lookup(day)
            if issue:
                warnings.append(issue)
                gaps.update((k, issue) for k in OFFSETS if (k - offset) * step >= 0)
                break
            if row["open"]:
                dates[offset] = day
                offset += step
            ordinal += step
    return session, dates, gaps, sorted(visited)


def _quote(trading_day, listings, bars, calendar):
    state = next((row for row in listings if row["date"] <= trading_day), None)
    if not state or state["state"] != "listed":
        return None, None, "缺当日上市身份或已退市"
    bar = bars.get(trading_day)
    close, reason = _price(bar, calendar[trading_day], state)
    if reason:
        return None, None, reason.replace("估值日", "当日")
    if bar["adjusted"] is None:
        return close, None, "缺复权收盘价，未用原价替代"
    return close, bar["adjusted"], ""


def _change(offset, value, baseline, name, reasons):
    if value is None:
        return None
    if baseline is None:
        reasons.append(name + "缺有效基线")
        return None
    start, finish = (value, baseline) if offset < 0 else (baseline, value)
    with localcontext() as ctx:
        ctx.prec = 40
        change = float(Decimal(str(finish)) / Decimal(str(start)) - 1)
    if not isfinite(change):
        reasons.append(name + "复权变动超出数值范围")
        return None
    return change


def analyze(records, identity, release, day, benchmark=None):
    """负端点表示该日到基线的涨跌，正端点表示基线到该日的涨跌。基准按同日简单相减。"""
    market, uid = identity["market"], identity["id"]
    end = qe._day(day)
    local = qe.event_local(market, release["known"])
    if release.get("id", uid) != uid or release.get("role", "release") != "release":
        raise ValueError("价格窗口只接受所查证券的正式首发记录")
    if local.date().isoformat() != release["date"] or local.date() > end:
        raise ValueError("首发当地日期不符或晚于资料日")
    targets = [uid]
    if benchmark:
        if benchmark["market"] != market or benchmark["id"] == uid:
            raise ValueError("基准必须为同一市场的另一只证券")
        targets.append(benchmark["id"])

    calendar, bars, listings = {}, defaultdict(dict), defaultdict(list)
    for row in records:
        if row["date"] > day:
            continue
        kind, key = row["kind"], row["id"]
        if kind == "calendar" and row["market"] == market:
            calendar[row["date"]] = row
        elif key in targets and kind == "bar":
            bars[key][row["date"]] = row
        elif key in targets and kind == "identity":
            listings[key].append(row)
    for key in targets:
        listings[key].sort(key=lambda r: r["date"], reverse=True)

    warnings = []
    session, dates, gaps, visited = _align(calendar, bars, local, end, warnings)
    quotes = {}
    for offset in OFFSETS:
        if offset in dates:
            quotes[offset] = [_quote(dates[offset], listings[key], bars[key], calendar) for key in targets]
    base = quotes.get(0, [(None, None, "")] * len(targets))
    points = []
    for offset in OFFSETS:
        reasons = []
        point = dict(offset=offset, date=dates.get(offset), close=None, adjusted=None, change=None,
                     benchmark_close=None, benchmark=None, benchmark_change=None, excess=None)
        if offset in gaps:
            reasons.append(gaps[offset])
        else:
            for n, (close, adjusted, reason) in enumerate(quotes[offset]):
                label = "基准" if n else "标的"
                if reason:
                    reasons.append(label + reason)
                point["benchmark_close" if n else "close"] = close
                point["benchmark" if n else "adjusted"] = adjusted
                point["benchmark_change" if n else "change"] = _change(offset, adjusted, base[n][1], label, reasons)
            if point["change"] is not None and point["benchmark_change"] is not None:
                point["excess"] = point["change"] - point["benchmark_change"]
        point["reason"] = "。".join(reasons)
        points.append(point)
    if not benchmark:
        warnings.append("未选择同市场基准，仅报告标的自身变化。")
    if any(point["date"] and point["reason"] for point in points):
        warnings.append("部分端点缺少可核报价、身份或基线。保留原交易日序号，未向前或向后补价。")
    return dict(session=session, session_label=LABELS[session], local_time=local.isoformat(),
                base_day=dates.get(0), points=points, calendar_days=visited, warnings=warnings)
