"""同一交易所、同一截点的市场样本、板块及资金。只读可见记录。"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from math import fsum, isfinite

import quality_engine as qe
import quotes
from valuation_engine import _price


def _finite(value):
    if not isfinite(value):
        raise ValueError("复权换算超出数值范围，请检查价格和单位")
    return value


def _change(last, base):
    if last is None or base is None:
        return None
    return _finite(float(Decimal(str(last)) / Decimal(str(base)) - 1))


def _diff(left, right):
    return None if left is None or right is None else left - right


def _total(values):
    return fsum(values) if len(values) == 5 and None not in values else None


def _breadth(values):
    return sum(v > 0 for v in values) / len(values) if values else None


class Frame:
    """记录每次实际用到的自然键，供筛选本次查询的历史证据。"""

    def __init__(self, records, target, benchmark, day):
        self.target = target
        self.bench = benchmark
        self.market = target["market"]
        self.day = day
        self.used = set()
        self.warnings = []
        self.rows = {}
        self.listings = defaultdict(list)
        self.pool = None
        for r in records:
            kind, uid = r["kind"], r["id"]
            if r["date"] > day:
                continue
            if kind == "identity":
                self.listings[uid].append(r)
            elif kind == "universe" and benchmark and uid == benchmark["id"]:
                if not self.pool or r["date"] > self.pool["date"]:
                    self.pool = r
            elif kind in ("calendar", "bar", "tape", "flow") or (kind == "action" and r["action"] == "split"):
                self.rows[kind, uid, r["date"]] = r
        for versions in self.listings.values():
            versions.sort(key=lambda w: w["date"], reverse=True)
        self.closed = []
        self.days = self._days()
        self.identity(target["id"], day)
        if benchmark:
            listed = self.identity(benchmark["id"], day)
            if not listed or listed["state"] != "listed":
                self.pool = None
                self.warnings.append("基准在该截点缺少有效上市身份，停用样本名单。")
        if self.pool:
            self.used.add(qe._key(self.pool))

    def at(self, kind, uid, day):
        row = self.rows.get((kind, uid, day))
        if row:
            self.used.add(qe._key(row))
        return row

    def identity(self, uid, day):
        row = next((r for r in self.listings.get(uid, ()) if r["date"] <= day), None)
        if row:
            self.used.add(qe._key(row))
        return row

    def _days(self):
        days = []
        ordinal = date.fromisoformat(self.day).toordinal()
        while ordinal > 0 and len(days) < 32:
            d = date.fromordinal(ordinal).isoformat()
            session = self.at("calendar", self.market, d)
            if not session:
                self.warnings.append(f"{d} 缺可见日历，未跨过未知日期拼接行情。")
                break
            if session["open"]:
                days.append(d)
            else:
                self.closed.append(d)
                if d == self.day:
                    self.warnings.append("资料日休市，未用之前的价格替代。")
                    break
            ordinal -= 1
        return days

    def quote(self, uid, d):
        ident = self.identity(uid, d)
        if not ident or ident["state"] != "listed" or ident["market"] != self.market:
            return None, "缺同市场在市身份"
        bar = self.at("bar", uid, d)
        _, reason = _price(bar, self.at("calendar", self.market, d), ident)
        if reason:
            return None, reason.replace("估值日", "当日")
        return (bar, "") if bar["adjusted"] is not None else (None, "缺复权收盘价")

    def changes(self, uid):
        values, gaps = [], []
        for offset in (0, 1, 5):
            if len(self.days) <= offset:
                values.append(None)
                gaps.append("缺连续交易日历")
                continue
            day = self.days[offset]
            if offset and self.conflict(uid, day):
                gaps.append(f"{offset} 日区间内休市日有成交记录")
                values.append(None)
                continue
            bar, reason = self.quote(uid, day)
            values.append(bar["adjusted"] if bar else None)
            if reason:
                gaps.append(day + " " + reason)
        return _change(values[0], values[1]), _change(values[0], values[2]), "；".join(dict.fromkeys(gaps))

    def conflict(self, uid, start):
        return any(d > start and (self.at("bar", uid, d) or {}).get("status") == "trading" for d in self.closed)

    def after_close(self, kind, uid, d):
        row = self.at(kind, uid, d)
        if not row:
            return None
        session = self.at("calendar", self.market, d)
        close = datetime.fromisoformat(d + "T" + session["close"])
        if qe._instant(row["known"]) < close.replace(tzinfo=quotes.zone(self.market, close.date())):
            self.warnings.append(d + " 的资金资料早于当地收市，停用该日对应记录。")
            return None
        return row

    def bars(self):
        """倒推至缺价、拆并股或日历断点，不用今日复权因子回填历史筹码原价。"""
        uid = self.target["id"]
        series = []
        splits = sorted(r["date"] for r in self.rows.values() if r["kind"] == "action" and r["id"] == uid)
        for d in self.days:
            if self.conflict(uid, d):
                self.warnings.append("标的存在休市日成交冲突，连续量价序列已截断。")
                break
            if splits and d < splits[-1]:
                self.at("action", uid, splits[-1])
                self.warnings.append(f"{splits[-1]} 发生拆并股，量价和筹码序列从该日起重新积累。")
                break
            bar, reason = self.quote(uid, d)
            if not bar:
                self.warnings.append(f"{d} {reason}，连续量价序列到此截断。")
                break
            tape = self.after_close("tape", uid, d) or {}
            factor = _finite(bar["adjusted"] / bar["close"])

            def adjust(x):
                return None if x is None else _finite(x * factor)

            series.append(dict(date=d, raw_close=bar["close"], close=bar["adjusted"], open=adjust(bar.get("open")),
                               high=adjust(bar.get("high")), low=adjust(bar.get("low")), volume=bar.get("volume"),
                               chip_low=adjust(tape.get("band_low")), chip_high=adjust(tape.get("band_high")),
                               holders=tape.get("holders"), method=tape.get("method"),
                               turnover=tape.get("turnover"), net_flow=tape.get("net_flow")))
        return list(reversed(series))

    def flows(self, series):
        """ETF 申赎与个股口径互相独立，五日累计必须五天齐备。"""
        recent = series[-5:]
        methods = {b["method"] for b in recent}
        method = recent[-1]["method"] if recent else None
        stock = _total([r["net_flow"] for r in recent]) if len(methods) == 1 and method else None
        if stock is None:
            self.warnings.append("个股五日资金存在缺项或口径变化，未累计，未以涨跌或成交额代替净额。")
        funds = []
        if self.bench and self.bench["asset"] == "etf":
            for d in self.days[:5]:
                current = self.identity(self.bench["id"], d)
                flow = self.after_close("flow", current["id"], d) if current and current["state"] == "listed" else None
                funds.append(flow or {})
        current = funds[0] if funds else {}
        values = [_diff(f.get("subscription"), f.get("redemption")) for f in funds]
        if self.bench and self.bench["asset"] == "etf" and _total(values) is None:
            self.warnings.append("基准 ETF 五日申赎不全，保留可见单日记录，累计值留空。")
        return dict(method=method, net_five=stock, etf_flow=values[0] if values else None, flow_five=_total(values),
                    subscription=current.get("subscription"), redemption=current.get("redemption"))

    def members(self, benchmark_five):
        members, symbols = [], set()
        if not self.pool:
            self.warnings.append("未见该基准当时生效的样本名单，不从单只证券或今日成分推算市场广度。")
            return members
        for entry in self.pool["members"]:
            uid = entry["id"]
            current = self.identity(uid, self.day)
            symbol = current["symbol"] if current else uid
            if current and current["state"] == "listed":
                normalized = qe._symbol(symbol)[0]
                if normalized in symbols:
                    raise ValueError("样本中同一证券代码对应多个在市 ID，请先复核历史身份")
                symbols.add(normalized)
            change, five, reason = self.changes(uid)
            members.append(dict(id=uid, symbol=symbol, name=current["name"] if current else "身份待核",
                                sector=entry["sector"], change=change, five=five, excess=_diff(five, benchmark_five),
                                reason=reason))
        return sorted(members, key=lambda r: (r["five"] is None, -(r["five"] or 0), r["id"]))


def _sectors(members, benchmark_five):
    groups = defaultdict(list)
    for r in members:
        groups[r["sector"]].append(r)
    result = []
    for name, rows in groups.items():
        daily = [r["change"] for r in rows if r["change"] is not None]
        comparable = [r for r in rows if r["five"] is not None]
        avg = fsum(r["five"] for r in comparable) / len(comparable) if comparable else None
        top = comparable[0]["five"] if comparable else None
        leaders = [r["symbol"] for r in comparable if r["five"] == top and top > 0]
        result.append(dict(name=name, total=len(rows), covered=len(daily), breadth=_breadth(daily),
                           five=avg, five_count=len(comparable), excess=_diff(avg, benchmark_five),
                           leader="、".join(leaders) or None, leader_change=top if leaders else None))
    return sorted(result, key=lambda r: (r["five"] is None, -(r["five"] or 0), r["name"]))


def analyze(records, identity, benchmark, day):
    frame = Frame(records, identity, benchmark, day)
    notes = frame.warnings
    bars = frame.bars()
    bc = bf = None
    if benchmark:
        bc, bf, issue = frame.changes(benchmark["id"])
        if issue:
            notes.append("基准行情缺项 · " + issue)
    else:
        notes.append("未指定基准，不计算相对表现或基金资金流。")
    members = frame.members(bf)
    sectors = _sectors(members, bf)
    target = next((r for r in members if r["id"] == identity["id"]), None)
    sector = next((s for s in sectors if target and s["name"] == target["sector"]), None)
    if members and not target:
        notes.append("所查股票未在当时样本中，不推定所属板块。")
    _, target_five, _ = frame.changes(identity["id"])
    daily = [r["change"] for r in members if r["change"] is not None]
    breadth = _breadth(daily)
    up = sum(v > 0 for v in daily)
    down = sum(v < 0 for v in daily)
    strong = sum(v >= .03 for v in daily)
    weak = sum(v <= -.03 for v in daily)
    enough = len(daily) >= 3 and 2 * len(daily) >= len(members)
    if len(daily) < len(members):
        notes.append(f"日变化覆盖 {len(daily)}/{len(members)}，缺失部分未按平盘处理。")
    if not enough:
        emotion = "资料不足"
    elif breadth >= .6 and strong > weak:
        emotion = "扩散偏强"
    elif breadth < .4 and weak > strong:
        emotion = "扩散偏弱"
    else:
        emotion = "分化或中性"
    if any(s["five_count"] < s["total"] for s in sectors):
        notes.append("板块五日等权表现和领涨仅覆盖有可比端点的样本，缺项可能改变排序。")
    market = dict(pool_day=frame.pool["date"] if frame.pool else None, total=len(members), covered=len(daily),
                  up=up, flat=len(daily)-up-down, down=down, strong=strong, weak=weak, breadth=breadth, emotion=emotion,
                  benchmark_change=bc, benchmark_five=bf, sector=target["sector"] if target else None,
                  sector_excess=sector["excess"] if sector else None, excess=_diff(target_five, bf),
                  sectors=sectors, members=members, **frame.flows(bars))
    market["warnings"] = list(dict.fromkeys(notes))
    context = {k: market[k] for k in ("breadth", "sector_excess", "excess", "etf_flow")}
    if not enough:
        context["breadth"] = None
    if not sector or sector["five_count"] < 2 or sector["five_count"] * 2 < sector["total"]:
        context["sector_excess"] = None
        if sector:
            market["warnings"].append("同板块五日可比不足两只或覆盖不到一半，板块相对表现不参与阶段判断。")
    return market, bars, context, frame.used
