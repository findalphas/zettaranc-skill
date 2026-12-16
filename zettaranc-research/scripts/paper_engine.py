"""模拟资金分配。只用当日收盘前已有计划与当日开盘执行，盘中穿线不假定成交。"""
from collections import defaultdict
from math import floor, isfinite

from paper_store import check
from quotes import MARKETS


def config(capital, risk_pct, cap_pct, cost_bps, horizon):
    for x, high, name in [(capital, 1e15, "资金"), (risk_pct, 100, "风险百分比"),
                          (cap_pct, 100, "集中度百分比"), (cost_bps, 500, "单边成本基点")]:
        check(type(x) in (int, float) and 0 <= x <= high and (x or name == "单边成本基点"),
              "请检查模拟参数" + name)
    check(type(horizon) is int and 1 <= horizon <= 60, "持有期须为 1 至 60 个交易日")
    return dict(capital=capital, risk_pct=risk_pct, cap_pct=cap_pct, cost_bps=cost_bps, horizon=horizon)


def value(x):
    return None if x is None else round(x, 6)


def _shares(limit, price, lot):
    return max(0, floor(limit / price / lot)) * lot


def _gate(r):
    if not r["passed"]:
        return r["reason"] or "未通过研究条件"
    if not r["signal"] or r["signal"] in ("无", "未知", "无买点"):
        return "缺可核信号"
    if not r["close"] or not r["stop"] or r["stop"] >= r["close"]:
        return "收盘价或有效防线不足"
    if r["environment"] in ("", "未知", "防守", "待核", "缺失"):
        return "环境缺失或处于防守"
    if not r["lot"]:
        return "缺交易单位"
    if len(r["days"]) < r["horizon"] + 1:
        return "已核交易日历不足"
    return ""


def allocate(items, cfg, cash=None, held=()):
    """同日同市场。持仓先占用预算，候选等分余下风险及资金，同组受行业上限约束。"""
    if cash is None:
        cash = cfg["capital"]
    positions = set()
    sectors = defaultdict(float)
    fee = cfg["cost_bps"] / 10000
    equity = cash
    occupied = 0.
    for h in held:
        positions.add(h["symbol"])
        amount = h["left"] * h["mark"]
        sectors[h["sector"]] += amount
        equity += amount
        occupied += h["left"] * max(0., h["mark"] - h["stop"] * (1-fee))
    risk = max(0., equity * cfg["risk_pct"] / 100 - occupied)
    free = max(0., cash - equity * .1)
    names = defaultdict(int)
    ready = []
    for r in items:
        why = _gate(r)
        if not why and r["symbol"] in positions:
            why = "同证券仍有持仓，不重复模拟"
        r.update(block=why, planned=0, budget=0., planned_risk=0., planned_cash=0.)
        if not why:
            ready.append(r)
            names[r["sector"]] += 1
    for r in ready:
        sector = r["sector"]
        industry = max(0., equity * .4 - sectors[sector]) / names[sector]
        budget = risk / len(ready)
        amount = min(free / len(ready), industry, equity * cfg["cap_pct"] / 100)
        ask = r["close"] * (1+fee)
        risk_unit = ask - r["stop"] * (1-fee)
        shares = min(_shares(budget, risk_unit, r["lot"]), _shares(amount, ask, r["lot"]))
        r.update(planned=shares, budget=budget, allocation=amount,
                 planned_risk=shares*risk_unit, planned_cash=shares*ask)
        if not shares:
            r["block"] = "现金、行业、单股或风险余量不足一手"
    return dict(equity=equity, cash=cash, available_risk=risk, current_risk=occupied,
                planned_risk=sum(r["planned_risk"] for r in items),
                planned_cash=sum(r["planned_cash"] for r in items))


def _order(r, day, side, part, qty, price, fee, reason, flag):
    cost = qty * price * fee
    r["fills"].append(dict(date=day, side=side, part=part, qty=qty, price=price,
                           fee=value(cost), reason=reason, assumed=not flag))
    r["fees"] += cost
    if side == "买":
        r["left"] += qty
        r["spent"] += qty * price + cost
        r[part] += qty
        r["entry"] = day
        return -qty * price - cost
    r["left"] -= qty
    r["proceeds"] += qty * price - cost
    r[part] -= qty
    if not r["left"]:
        r.update(status="已退出", exit=day)
    return qty * price - cost


def _buy(r, day, bar, fee):
    p, lot = bar["o"], r["lot"]
    if bar["flag"] in ("halt", "limit_up"):
        r.update(status="未成交", block="停牌或涨停，取消次日开盘计划")
        return 0.
    if p <= r["stop"]:
        r.update(status="未成交", block="开盘已到防线，取消计划")
        return 0.
    ask = p * (1+fee)
    qty = min(r["planned"], _shares(r["allocation"], ask, lot),
              _shares(r["budget"], ask - r["stop"]*(1-fee), lot))
    if not qty:
        r.update(status="未成交", block="开盘超预算，取消计划")
        return 0.
    trade = (qty // (lot*2)) * lot
    r.update(status="持有中", filled=qty, trimmed=qty < r["planned"])
    return sum(_order(r, day, "买", part, n, p, fee, "次日开盘", bar["flag"])
               for part, n in (("base", qty-trade), ("trade", trade)) if n)


def _sell(r, day, bar, fee):
    age = r["days"].index(day)
    full = bool(r["trigger"]) or age >= r["horizon"]
    if not full and (age < (r["horizon"]+1)//2 or not r["trade"]):
        return 0.
    if bar["flag"] in ("halt", "limit_down"):
        r.update(status="退出受阻")
        r["delays"].append(day)
        return 0.
    why = "收盘触线" if r["trigger"] else ("到期" if full else "半程收回动态仓")
    return sum(_order(r, day, "卖", part, r[part], bar["o"], fee, why, bar["flag"])
               for part in (("base", "trade") if full else ("trade",)) if r[part])


def _returns(r, quotes, fee, end):
    # 同样的资金分批改持基准。缺少任一对照价格，整个超额未知。
    if not r["spent"] or r["net_pct"] is not None:
        return
    gain = r["proceeds"] + r["left"] * r["mark"] - r["spent"]
    r.update(net_pct=value(gain/r["spent"]*100), pnl=value(gain))
    ref = quotes.get(r["benchmark"], {})
    start = ref.get(r["entry"])
    if not start or start["flag"] in ("halt", "limit_up"):
        return
    weighted = 0.
    for f in r["fills"]:
        if f["side"] != "卖":
            continue
        b = ref.get(f["date"])
        if not b or b["flag"] in ("halt", "limit_down"):
            return
        weighted += f["qty"] * b["o"] * (1-fee)
    if r["left"]:
        if end not in ref or ref[end]["flag"] == "halt":
            return
        weighted += r["left"] * ref[end]["c"]
    bench = (weighted / (r["filled"] * start["o"] * (1+fee)) - 1)*100
    r.update(benchmark_pct=value(bench), excess_pct=value(gain/r["spent"]*100-bench))


def _observation(r, quotes, until):
    """全部判断，包括未入场记录，使用独立固定时间窗的毛涨跌供复核。"""
    days = r["days"]
    if len(days) <= r["horizon"]:
        return "日历待核"
    first, last = days[0], days[r["horizon"]]
    if until < last:
        return "未到期"
    path = quotes.get(r["symbol"], {})
    if first not in path or last not in path or any(path[d]["flag"] == "halt" for d in (first, last)):
        return "观察窗首尾缺价"
    r["observed_pct"] = value(100*(path[last]["o"]/path[first]["o"]-1))
    return "观察到期"


def _initial(plan):
    return dict(plan, fills=[], delays=[], trigger="", status="待复核", block="", fees=0., planned=0,
                base=0, trade=0, left=0, spent=0., proceeds=0., mark=None, observed_pct=None,
                net_pct=None, benchmark_pct=None, excess_pct=None, pnl=None)


def simulate(plans, quotes, cfg, until):
    check(plans, "需要模拟判断")
    market, mode = plans[0]["market"], plans[0]["mode"]
    rows = [_initial(p) for p in sorted(plans, key=lambda p: (p["date"], p["symbol"]))]
    sessions = set()
    curve = []
    close = defaultdict(list)
    for r in rows:
        close[r["date"]].append(r)
        sessions.update(d for d in r["days"] if d <= until)
    cash, fee = cfg["capital"], cfg["cost_bps"] / 10000
    waiting, held, gap, as_of = [], [], [], ""
    equity, high, drawdown = cash, cash, 0.
    for d in sorted(sessions | set(close)):
        # 交易约束只在当天开盘执行。缺日线不顺延假装成交，整本停在最后完整日。
        for r in held + waiting:
            if d not in r["days"]:
                gap.append(r["symbol"]+" "+d+" 超出已核日历或延卖窗口")
            elif d not in quotes.get(r["symbol"], {}):
                gap.append(r["symbol"]+" "+d+" 缺日线")
        if gap:
            break
        for r in held:
            cash += _sell(r, d, quotes[r["symbol"]][d], fee)
        for r in waiting:
            cash += _buy(r, d, quotes[r["symbol"]][d], fee)
        check(cash >= -1e-6 and isfinite(cash), "模拟账本现金失衡")
        held = [r for r in held + waiting if r["left"]]
        for r in held:
            bar = quotes[r["symbol"]][d]
            r["mark"] = bar["c"]
            if bar["flag"] != "halt" and r["mark"] <= r["stop"] and not r["trigger"]:
                r.update(trigger=d, status="触线待退出")
        metrics = allocate(close[d], cfg, cash, held)
        equity = metrics["equity"]
        # 个人单笔复核单独开账，沿用冻结额度。禁止把另一套本金再次按标准组合切分。
        for r in close[d]:
            if "personal_limit" in r:
                check(len(rows) == 1, "个人计划须按单笔复核")
                for key in ("planned", "budget", "allocation", "block"):
                    r[key] = r["personal_limit"][key]
        curve.append(dict(date=d, equity=value(equity), net_pct=value(100*(equity/cfg["capital"]-1))))
        high = max(high, equity)
        drawdown = min(drawdown, (equity/high-1)*100)
        waiting = []
        for r in close[d]:
            if r["planned"]:
                r.update(status="待次日开盘")
                waiting.append(r)
            else:
                r.update(status="未通过")
        as_of = d
    if not gap:
        for r in held:
            if r["days"][-1] <= until:
                gap.append(r["symbol"]+" 延卖窗口结束，仍未退出")
    total_fees = 0.
    covered, paired, completed, wins = 0., 0., 0, 0
    for r in rows:
        r["observation"] = _observation(r, quotes, until)
        if gap and (r["left"] or r["status"] in ("待次日开盘", "待复核")):
            r.update(status="待补数据", block=gap[0])
        else:
            _returns(r, quotes, fee, as_of)
        total_fees += r["fees"]
        if r["net_pct"] is not None:
            if r["benchmark_pct"] is not None:
                covered += r["spent"]
                paired += r["spent"] * r["excess_pct"] / 100
            if not r["left"]:
                completed += 1
                wins += int(r["net_pct"] > 0)
        if r["trigger"]:
            r["review"] = "防线被收盘跌破或触及，检查假设与跳空损失"
        elif r["block"]:
            r["review"] = r["block"]
        elif r["status"] != "已退出":
            r["review"] = "尚未完成，不能计作胜负"
        elif r["net_pct"] < 0:
            r["review"] = "毛利不足以覆盖成本" if r["pnl"]+r["fees"] >= 0 else "价格路径不利"
        elif r["excess_pct"] is not None and r["excess_pct"] < 0:
            r["review"] = "盈利但落后同窗口基准"
        else:
            r["review"] = "对照基准待补" if r["excess_pct"] is None else "观察结束"
        for k, v in r.items():
            if isinstance(v, float) and k not in ("close", "stop"):
                r[k] = value(v)
    invested = sum(r["spent"] for r in rows)
    if not gap:
        check(abs(equity-cfg["capital"]-sum((r["pnl"] or 0) for r in rows))
              <= max(.01, len(rows)*.000001, cfg["capital"]*1e-10), "模拟损益不平")
    book = dict(curve=curve, market=market, mode=mode, currency=MARKETS[market][1], capital=cfg["capital"],
                as_of=as_of, until=until, cash=value(cash), equity=None if gap else value(equity),
                last_equity=value(equity), fees=value(total_fees), gap=gap, count=len(rows),
                drawdown_pct=value(drawdown), net_pct=None if gap else value((equity/cfg["capital"]-1)*100),
                completed=completed, wins=wins, coverage_pct=value(covered/invested*100) if invested else None,
                matched_excess_pct=value(paired/cfg["capital"]*100) if not gap and covered and abs(covered-invested)<1e-6 else None,
                base=value(sum(r["base"]*r["mark"] for r in held)),
                trade=value(sum(r["trade"]*r["mark"] for r in held)))
    return book, rows
