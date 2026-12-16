"""按冻结抽样表逐一重建次日开盘至到期收盘的监测窗口。"""
from collections import defaultdict
from datetime import date

import quality_engine as qe
import quotes
import trading_calendar


HORIZONS = (5, 10, 20, 60)


def _sessions(market, signal_day):
    """不以行情行数计天，不跨过未经核定的年度。收盘缓冲沿用行情模块。"""
    path = []
    cursor = signal_day
    while len(path) < HORIZONS[-1] and cursor < date.max:
        cursor += quotes.DAY
        if not trading_calendar.covered(market, cursor.year):
            break
        ready = quotes.available(market, cursor)
        if ready:
            path.append((cursor.isoformat(), ready))
    return path


def _index(plan, records, day, at):
    signals, bars = {}, {}
    for record in records:
        kind = record["kind"]
        if kind not in ("observation", "trackbar") or record["id"] != plan["id"]:
            continue
        if record["date"] > day or qe._instant(record["known"]) > at:
            continue
        target = signals if kind == "observation" else bars
        key = (record["symbol"], record["date"])
        if kind == "observation":
            key += (record["rule"],)
        if key in target:
            raise ValueError("监测窗口只接受截面中每个观察或日线的单一可见版本")
        target[key] = record
    return signals, bars


def _measure(row, path, bars, cost):
    """两侧都要求全窗完整。MFE、MAE 是标的相对开盘的毛波动。"""
    prices, reference = [], []
    for day, _ in path:
        for code, values in ((row["symbol"], prices), (row["benchmark_symbol"], reference)):
            bar = bars.get((code, day))
            if not bar:
                return "missing", f"{code} 在 {day} 缺少可见日线，全窗不计"
            values.append(bar)
    entry, exit_price = prices[0]["open"], prices[-1]["close"]
    gross = exit_price / entry - 1
    benchmark = reference[-1]["close"] / reference[0]["open"] - 1
    net = gross - cost
    mfe = max(bar["high"] for bar in prices) / entry - 1
    mae = min(bar["low"] for bar in prices) / entry - 1
    row.update(entry_price=entry, exit_price=exit_price, cost=cost,
               gross=round(gross, 12), benchmark=round(benchmark, 12),
               net=round(net, 12), excess=round((gross - benchmark) - cost, 12),
               mfe=round(max(0, mfe), 12), mae=round(min(0, mae), 12))
    return "ok", "标的与基准均有完整日线"


def _classify(row, path, occupied, bars, plan, day, at):
    if row["triggered"] is None:
        return "absent", "计划抽样日缺少可见观察，不能归入未触发对照"
    if not row["exit_day"]:
        return "calendar", "交易日历未覆盖完整窗口，待补表"
    if row["period"] == "reference" and row["exit_day"] >= plan["split"]:
        return "purged", "前段观察的结果跨入近期，隔离该窗口"

    # 按计划日期先占窗。缺价不能让较晚样本补位；触发与对照各自去重。
    key = (row["symbol"], row["rule"], row["triggered"], row["horizon"])
    prior = occupied.get(key)
    if prior and row["entry_day"] <= prior[1]:
        row["overlap_date"] = prior[0]
        return "overlap", f"与 {prior[0]} 的观察重叠，前一窗口截至 {prior[1]}"
    occupied[key] = (row["date"], row["exit_day"])
    if row["exit_day"] > day or path[-1][1] > at:
        return "pending", "尚未到达窗口末日及收盘数据可用时刻"
    return _measure(row, path, bars, plan["cost_bps"] / 10000)


def evaluate(plan, records, day, at):
    """输入已校验的计划和可见截面。每个到达的抽样机会逐期限留痕。"""
    cutoff, limit = qe._day(day), qe._instant(at)
    signals, bars = _index(plan, records, day, limit)
    members = defaultdict(list)
    for symbol in sorted(plan["universe"]):
        members[quotes.identity(symbol)[1]].append(symbol)
    occupied, rows = {}, []
    for market, schedule in sorted(plan["schedule"].items()):
        for raw in sorted(schedule):
            if raw < plan["start"] or raw > plan["end"]:
                continue
            signal_day = qe._day(raw)
            if signal_day > cutoff:
                continue
            if not trading_calendar.covered(market, signal_day.year):
                raise ValueError(f"{market} 在 {raw} 缺少抽样日历")
            ready = quotes.available(market, signal_day)
            if not ready:
                raise ValueError(f"{market} 在 {raw} 无交易，无法抽样")
            if ready > limit:
                continue
            sessions = _sessions(market, signal_day)
            for symbol in members[market]:
                for rule in sorted(plan["rules"]):
                    signal = signals.get((symbol, raw, rule), {})
                    for horizon in HORIZONS:
                        path = sessions[:horizon]
                        row = dict(
                            rule=rule, market=market, environment=signal.get("environment", "未知"),
                            symbol=symbol, date=raw, triggered=signal.get("triggered"),
                            period="reference" if raw < plan["split"] else "recent",
                            horizon=horizon, entry_day=path[0][0] if path else None,
                            exit_day=path[-1][0] if len(path) == horizon else None,
                            benchmark_symbol=plan["benchmarks"][market],
                            observation_hash=signal.get("sha256"), observation_reason=signal.get("reason"),
                            overlap_date=None, entry_price=None, exit_price=None, cost=None,
                            gross=None, benchmark=None, net=None, excess=None, mfe=None, mae=None)
                        row["status"], row["reason"] = _classify(row, path, occupied, bars, plan, day, limit)
                        rows.append(row)
    return rows
