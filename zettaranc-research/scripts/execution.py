"""信号日收盘决策，按市场基准交易日历模拟开盘成交。"""
import csv
from datetime import date

from casebook import check
from price_math import decimal_value, pct

STOPS = ("hold", "signal", "white", "yellow", "key", "fixed")


def read_flags(path):
    flags = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        check(rows.fieldnames == ["date", "halt", "limit_up", "limit_down"], "交易状态表头不符")
        for row in rows:
            day = date.fromisoformat(row.pop("date")).isoformat()
            check(day not in flags and None not in row and set(row.values()) <= {"0", "1"},
                  "交易状态须为 0/1 且日期唯一")
            active = [k for k, v in row.items() if v == "1"]
            check(len(active) <= 1, "交易状态冲突")
            flags[day] = active[0] if active else "open"
    return flags


def fold(day, plan):
    if plan["start"] <= day <= plan["end"]:
        return "train" if day < plan["test_start"] else day[:4]
    return None


def net(price, entry, plan, sold=True):
    slip = decimal_value(plan["slippage_bps"]) / 10000
    fee = decimal_value(plan["fee_bps"]) / 10000
    ask = decimal_value(entry) * (1 + slip) * (1 + fee)
    bid = decimal_value(price)
    if sold:
        bid *= (1 - slip) * (1 - fee - decimal_value(plan["sell_tax_bps"]) / 10000)
    return pct(bid, ask)


class Simulator:
    def __init__(self, bars, flags, plan, delisted=None):
        self.plan = plan
        self.delisted = delisted
        self.flags = flags
        self.stock = {r["date"]: r for r in bars["stock"]}
        self.market = {r["date"]: r for r in bars["market"]}
        self.days = list(self.market)
        self.index = {d: i for i, d in enumerate(self.days)}
        self.reserved = {}

    def window(self, day, key):
        t = self.index.get(day)
        if t is None:
            return "no_calendar"
        last = t + 1 + self.plan["horizon"] + self.plan["max_delay"]
        if last >= len(self.days) or fold(self.days[last], self.plan) != fold(day, self.plan):
            return "purged"
        if t <= self.reserved.get(key, -1):
            return "overlap"
        self.reserved[key] = last
        return None

    def blocked(self, day, buy):
        if self.delisted and day > self.delisted:
            return "delisted"
        flag = self.flags.get(day)
        if not flag and self.plan["require_flags"]:
            return "unknown"
        if flag in ("halt", "limit_up" if buy else "limit_down"):
            return flag
        if day not in self.stock:
            return "missing"
        return None

    def trade(self, day, stop="hold", level=None, confirm=None):
        """confirm 为 B2 收盘日。等待期间持现，终点仍按最初的 B1 计算。"""
        p = self.plan
        first = self.index[day] + 1
        target = first + p["horizon"]
        start = self.index[confirm] + 1 if confirm else first
        if start >= target:
            return dict(status="cash", net=0)
        entry = self.days[start]
        result = dict(entry=entry, planned=self.days[target])
        reason = self.blocked(entry, True)
        if reason:
            return dict(result, status="buy_" + reason)
        price = self.stock[entry]["o"]
        if stop == "fixed":
            level = decimal_value(price) * (100 - decimal_value(p["stop_pct"])) / 100
        elif level is not None:
            level = decimal_value(level)
        if stop != "hold" and level is None:
            return dict(result, status="no_level")
        result.update(level=float(level) if level is not None else None, price=price, trigger=None)
        peak = wealth_peak = 0.
        drawdown = 0.
        unknown = 0
        delayed = []
        due = target
        for k in range(start, target + p["max_delay"] + 1):
            d = self.days[k]
            if self.delisted and d > self.delisted:
                return dict(result, status="sell_delisted", delayed=delayed)
            unknown += int(d not in self.flags)
            if k >= due:
                reason = self.blocked(d, False)
                if not reason:
                    out = self.stock[d]["o"]
                    gain = net(out, price, p)
                    bench = net(self.market[d]["o"], self.market[entry]["o"], p)
                    drawdown = min(drawdown, pct(100 + gain, 100 + wealth_peak))
                    return dict(result, status="filled", exit=d, exit_price=out, delayed=delayed,
                                assumed=unknown, net=gain, gross=pct(out, price), benchmark=bench,
                                excess=gain - bench, drawdown=drawdown, giveback=max(0., peak - gain))
                delayed.append(reason)
                if k - due >= p["max_delay"] or reason in ("unknown", "missing"):
                    return dict(result, status="sell_" + reason, delayed=delayed)
            if self.flags.get(d) == "halt":
                continue
            if d not in self.stock or (p["require_flags"] and d not in self.flags):
                return dict(result, status="path_missing")
            close = self.stock[d]["c"]
            mark = net(close, price, p, sold=False)
            peak = max(peak, net(close, price, p))
            wealth_peak = max(wealth_peak, mark)
            drawdown = min(drawdown, pct(100 + mark, 100 + wealth_peak))
            if k < due and level is not None and decimal_value(close) <= level:
                due = k + 1
                result["trigger"] = d
        raise AssertionError("退出窗口越界")
