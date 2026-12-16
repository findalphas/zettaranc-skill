"""同一交易窗口的分批持仓、费用、净值与归因。只在选择完成后读取成交路径。"""
from collections import Counter
import math
from statistics import pstdev


def factors(plan):
    slip = plan["slippage_bps"]/10000
    buy = (1+slip)*(1+plan["fee_bps"]/10000)
    sell = (1-slip)*(1-(plan["fee_bps"]+plan["sell_tax_bps"])/10000)
    return buy, sell


def window(prices, days, costs, line=None, strict=False, delist=None):
    """第一天开盘买，默认最后一天开盘平。限售只在原窗口内重试，未知路径不估价。"""
    def missing(d, reason):
        return dict(status="unknown", date=d, reason=reason)

    buy, sell = costs
    closes, trigger, blocked = [], None, 0
    for n, d in enumerate(days):
        if delist and d >= delist:
            if n == 0:
                return dict(status="blocked", reason="退市后不可买入")
            return missing(d, "退市且无清算价")
        row = prices.get(d)
        if not row:
            return missing(d, "持有路径缺行情" if n else "入场缺行情")
        if row["late"]:
            return missing(d, "行情晚于判断日")
        if strict and not row["status"]:
            return missing(d, "交易状态未核实")
        flag = row["status"]
        if n == 0:
            if flag in ("halt", "limit_up"):
                return dict(status="blocked", date=d, reason="停牌或涨停未买")
            entry = row["o"]
        if trigger or d == days[-1]:
            if flag not in ("halt", "limit_down"):
                gross = row["o"]/entry
                factor = gross*sell/buy
                return dict(status="filled", start=days[0], exit=d, trigger=trigger, delays=blocked,
                            sessions=n, gross=gross, factor=factor, marks=closes+[factor])
            if d == days[-1]:
                return missing(d, "期末仍无法卖出")
            blocked += 1
        if flag == "halt":
            closes.append(closes[-1])
        else:
            closes.append(row["c"]/(entry*buy))
            if not trigger and line is not None and row["c"] <= line:
                trigger = d
    raise AssertionError("窗口异常")


def drawdown(curve):
    peak = 1.
    worst = 0.
    for value in curve:
        peak = max(peak, value)
        worst = min(worst, value/peak-1)
    return 100*worst


def simple_hold(benchmark, days, costs, strict):
    if len(days) < 3:
        return None
    return window(benchmark, days[1:], costs, strict=strict)


def stats(curve):
    returns = [100*(b/a-1) for a, b in zip(curve, curve[1:]) if a]
    return dict(net_pct=100*(curve[-1]-1), drawdown_pct=drawdown(curve),
                volatility_pct=pstdev(returns) if len(returns) > 1 else None)


def reference(trade):
    if not trade or trade["status"] != "filled":
        return dict(net_pct=None, trades=0, excess_pct=None, drawdown_pct=None, volatility_pct=None,
                    costs_pct=None, turnover=None, cash_pct=None, unknown=1)
    out = stats([1.]+trade["marks"])
    return dict(out, trades=1, excess_pct=0., costs_pct=(trade["gross"]-trade["factor"])*100,
                turnover=1+trade["gross"], cash_pct=0., unknown=0)


class Book:
    """每日启用一个等额子账户，到期后才可滚动使用。只保存每个交易日的增量和子账户余额。"""
    def __init__(self, days, horizon):
        self.balance = [1/horizon]*horizon
        self.matched = self.balance[:]
        self.pnl = [0.]*len(days)
        self.usage = self.turnover = self.cost = 0.
        self.completed = self.orders = self.losses = self.stops = self.blocks = 0
        self.unknown = self.missing_signal = self.control_missing = 0
        self.filtered = dict.fromkeys(("up", "down", "flat", "unknown"), 0)
        self.missing = self.filtered.copy()
        self.why = Counter()
        self.unsettled = Counter()

    def step(self, i, candidates, forward, controls, missing=()):
        """加权使用事前筛选结果。买入失败的份额保留现金，不重排权重。"""
        h = len(self.balance)
        k = i % h
        capital = self.balance[k]
        profit = match = 0.
        size = len(candidates)
        for ident, (scale, trade) in candidates.items():
            self.orders += 1
            assert scale > 0 and scale <= 1
            if trade["status"] != "filled":
                self.why[trade["reason"]] += 1
                if trade["status"] == "unknown":
                    self.unknown += 1
                    self.unsettled[trade["reason"]] += 1
                else:
                    self.blocks += 1
                continue
            self.completed += 1
            self.stops += int(bool(trade["trigger"]))
            self.losses += int(trade["factor"] < 1)
            notional = capital*scale/size
            self.usage += scale/size*trade["sessions"]/h
            self.turnover += notional*(1+trade["gross"])
            self.cost += notional*(trade["gross"]-trade["factor"])
            profit += notional*(trade["factor"]-1)
            prior = 1.
            for j, value in enumerate(trade["marks"], 1):
                self.pnl[i+j] += notional*(value-prior)
                prior = value
            control = controls[trade["sessions"]]
            if control["status"] != "filled":
                self.control_missing += 1
            else:
                match += self.matched[k]*scale/size*(control["factor"]-1)
        self.balance[k] += profit
        self.matched[k] += match
        self.missing_signal += len(missing)
        for ident, net in forward.items():
            if ident not in candidates:
                outcomes = self.missing if ident in missing else self.filtered
                if net is None:
                    outcomes["unknown"] += 1
                elif net > 0:
                    outcomes["up"] += 1
                elif net < 0:
                    outcomes["down"] += 1
                else:
                    outcomes["flat"] += 1

    def report(self, dates, horizon, benchmark, detail):
        windows = max(0, len(dates)-horizon-1)
        missing_only = bool(self.missing_signal and not self.orders)
        measured = bool(windows and not self.unknown and not missing_only)
        legacy = {k: count+self.missing[k] for k, count in self.filtered.items()}
        result = dict(unavailable=missing_only, windows=windows, orders=self.orders, trades=self.completed, losses=self.losses,
                      stopped=self.stops, blocked=self.blocks, unknown=self.unknown,
                      missing_signal=self.missing_signal, missed=self.filtered["up"], avoided=self.filtered["down"],
                      filtered=self.filtered.copy(), missing=self.missing.copy(), legacy=legacy,
                      unobserved=self.filtered["unknown"], reasons=dict(self.why),
                      unsettled=dict(self.unsettled), control_missing=self.control_missing)
        for k in ("net_pct", "drawdown_pct", "volatility_pct", "excess_pct", "turnover", "costs_pct",
                  "cash_pct", "matched_pct", "selection_pct"):
            result[k] = None
        if measured:
            curve = [1.]
            for value in self.pnl[1:]:
                curve.append(curve[-1]+value)
            if not math.isclose(curve[-1], sum(self.balance), abs_tol=1e-9):
                raise ArithmeticError("净值与子账户未对平")
            result.update(stats(curve))
            result.update(turnover=self.turnover, costs_pct=100*self.cost,
                          cash_pct=100*(1-self.usage/(len(dates)-2)))
            if benchmark is not None:
                result["excess_pct"] = result["net_pct"]-benchmark
            if not self.control_missing:
                result["matched_pct"] = 100*(sum(self.matched)-1)
                result["selection_pct"] = result["net_pct"]-result["matched_pct"]
            if detail:
                result["curve"] = dict(zip(dates, curve))
        return result
