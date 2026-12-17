"""按日线复核原始批次预案，汇总时保留币种和未知值。"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from casebook import check, load_series
from engine import indicators, signals
from ledger import BOOKS, ZERO


def context(entry, root, end):
    meta, bars = load_series(entry, root, end=date.fromisoformat(end))
    return series_context(meta, bars, end)


def series_context(meta, bars, end):
    rows = [r.copy() for r in bars["stock"] if r["date"] <= end]
    benchmark = [r for r in bars.get("market", []) if r["date"] <= end]
    sector = [r for r in bars.get("sector", []) if r["date"] <= end]
    market = indicators(benchmark)
    indicators(rows)
    signals(rows, market, indicators(sector), "cn" if meta["region"] == "CN" else "other")
    current = rows[-1] if rows and rows[-1]["date"] == end else None
    env = current.get("env") if current else None
    return dict(symbol=meta["symbol"], basis=meta["basis"], currency=meta["currency"],
                source=meta["source"], observed_at=meta["observed_at"], hashes=meta["hashes"],
                stale=not current, last=rows[-1]["date"] if rows else None,
                environment=env[0] if env else "未知", counter=env[2] if env else None,
                stage=current.get("stage") if current else None,
                signal=current.get("active") if current else None,
                closes={r["date"]: Decimal(str(r["c"])) for r in rows},
                calendar={r["date"] for r in benchmark})


def mark(lot, data, end):
    if data:
        check(all(data[k] == lot[k] for k in ("symbol", "currency", "basis")), "行情与流水的证券、币种或复权不符")
    closes = data["closes"] if data else {}
    close = closes.get(end)
    stop, fee, n = lot["stop"], lot["exit_fee"], lot["shares"]
    trade = lot["book"] == "trade"
    dates = [d for d in closes if d >= lot["entry"] and (not lot["closed"] or d < lot["closed"])]
    calendar = data["calendar"] if data else set()
    expected = {d for d in calendar if d >= lot["entry"] and (not lot["closed"] or d < lot["closed"])}
    complete = bool(expected and expected == set(dates) and lot["entry"] in dates
                    and (lot["closed"] in calendar if lot["closed"] else end in dates))
    hit = next((d for d in dates if stop is not None and closes[d] <= stop), None)
    first_win = next((d for d in dates if closes[d] > lot["unit_cost"]), None)
    back = next((d for d in dates if first_win and d > first_win and closes[d] <= lot["unit_cost"]), None)
    days = lot["days"]
    deadline = None
    if days and complete and len(dates) >= days and (not first_win or first_win > dates[days-1]):
        deadline = dates[days-1]
    value = ZERO if not n else close*n if close is not None else None
    risk = stress = ZERO if not n else None
    alerts = []
    if hit:
        alerts.append("收盘已触线 " + hit)
    if trade and back:
        alerts.append("浮盈回到成本或以下 " + back)
    if deadline:
        alerts.append("观察期内未盈利 " + deadline)
    if n:
        if close is None:
            alerts.append("缺截止日收盘，暂停估值")
        if not complete:
            alerts.append("历史或基准不全，时间条件待核")
        if stop is None:
            alerts.append("缺预设防线")
        if fee is None:
            alerts.append("缺每股退出费用")
        if trade and not days:
            alerts.append("缺动态仓观察期")
        if hit:
            alerts.append("核实原预案执行，反弹不撤销触线")
        if close is not None and stop is not None and fee is not None and not hit and complete:
            risk = (close-stop+fee)*n
            stress = risk + stop*n*Decimal(".05")
            if lot["budget"] is not None and risk > lot["budget"]:
                alerts.append("批次风险超预算")
        if not data or data["environment"] == "未知":
            alerts.append("环境待核")
        elif data["environment"] == "防守":
            alerts.append("市场防守，复核风险敞口")
        if trade and data and data["stage"] == "出货风险":
            alerts.append("复核出货假设与反证")
    floating = value-lot["cost"] if value is not None else None
    return dict(lot, close=close if n else None, value=value, unrealized=floating,
                pnl=lot["realized"] + lot["income"] + floating if floating is not None else None,
                risk=risk, stress=stress, hit=hit, first_win=first_win,
                back=back if trade else None, deadline=deadline, complete=complete,
                sessions=len(dates), alerts=alerts)


def total(rows, key):
    values = [r[key] for r in rows]
    return sum(values, ZERO) if None not in values else None


def subtotal(rows):
    out = {k: total(rows, k) for k in ("cost", "fees", "realized", "income", "unrealized",
                                       "value", "risk", "stress")}
    out["pnl"] = (out["realized"] + out["income"] + out["unrealized"]
                  if out["unrealized"] is not None else None)
    return out


def summarize(rows, cash, funding, caps):
    result = {}
    for cur, balance in sorted(cash.items()):
        selected = [r for r in rows if r["currency"] == cur]
        limits = caps.get(cur, {})
        sums = subtotal(selected)
        nav = balance + sums["value"] if sums["value"] is not None else None
        check(balance + sums["cost"] == funding[cur] + sums["realized"] + sums["income"],
              "现金与剩余成本不平")
        check(nav is None or nav - funding[cur] == sums["pnl"], "权益与损益不平")
        books, securities, weights, alerts = {}, {}, [], []

        def exposure(kind, name, value, key):
            cap = limits.get(key)
            pct = value * 100 / nav if nav and value is not None else None
            weights.append(dict(kind=kind, name=name, pct=pct, limit=cap, value=value))
            if cap is not None and pct is not None and pct > cap:
                alerts.append(f"{kind} {name} 超限")

        for book in BOOKS:
            members = [r for r in selected if r["book"] == book]
            books[book] = subtotal(members)
            for symbol in sorted({r["symbol"] for r in members}):
                batch = [r for r in members if r["symbol"] == symbol]
                securities.setdefault(symbol, {})[book] = dict(subtotal(batch), shares=total(batch, "shares"))
            exposure("仓别", book, books[book]["value"], "trade_pct" if book == "trade" else None)
        for field, title in (("symbol", "证券"), ("chain", "产业链")):
            groups = defaultdict(list)
            for r in selected:
                if r["shares"]:
                    groups[r[field]].append(r)
            for name, members in sorted(groups.items(), key=lambda item: item[0] or ""):
                if name is None:
                    alerts.append("产业链标签缺失，集中度仅覆盖已标注批次")
                    continue
                exposure(title, name, total(members, "value"), field + "_pct")
        if nav is None:
            alerts.append("估值不全，权益与集中度未知")
        if sums["risk"] is None:
            alerts.append("已触线或风险资料不全，不能判断总预算余量")
        elif "budget" in limits and sums["risk"] > limits["budget"]:
            alerts.append("合并风险超预算")
        if "budget" not in limits:
            alerts.append("未提供合并预算")
        result[cur] = dict(sums, cash=balance, funding=funding[cur], nav=nav, books=books,
                           securities=securities, limits=limits, weights=weights, alerts=alerts)
    return result
