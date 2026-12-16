"""按证券整理面板。每次入池、淘汰、修订单独留档，不从最终名单倒推历史。"""
import csv
from datetime import date, timedelta
from functools import lru_cache
import io
import math
from pathlib import Path
import re

from casebook import check
from engine import indicators, signals
from quotes import identity


@lru_cache(maxsize=4096)
def ticker(value):
    return identity(value)[0]


def records(data):
    if isinstance(data, str):
        data = csv.DictReader(io.StringIO(data.lstrip("\ufeff")))
        check(data.fieldnames and len(set(data.fieldnames)) == len(data.fieldnames), "CSV 表头缺失或重复")
    for row in data:
        check(isinstance(row, dict) and None not in row, "CSV 列数有误")
        yield {k: "" if v is None else str(v).strip() for k, v in row.items()}


@lru_cache(maxsize=8192)
def day(value):
    check(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "日期须为 YYYY-MM-DD")
    return value


def number(s, name):
    v = float(s)
    check(math.isfinite(v), name + " 需要有限数值")
    return v


def pool_records(data, end):
    groups, ids, symbols, timeline = {}, {}, {}, set()
    corrections = []
    for row in records(data):
        since, known = day(row.get("since")), day(row.get("known_on"))
        if since > end:
            continue
        if known > end:
            # 截止日后的更正只供复核成交，不可借此增添一名历史候选或改变当时资料。
            if row.get("decision") == "delist":
                corrections.append(row)
            continue
        ident = row.get("id", "")
        check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", ident), "缺少稳定证券 id")
        symbol, market, _ = identity(row.get("symbol", ""))
        bench, region, _ = identity(row.get("benchmark", ""))
        sector = row.get("sector", "")
        if sector:
            sector, area, _ = identity(sector)
            check(area == market and sector not in (symbol, bench), "行业参照应为本市场第三只证券")
        check(region == market and symbol != bench, "标的与基准须同市场且不同代码")
        check(ids.setdefault(ident, symbol) == symbol and symbols.setdefault(symbol, ident) == ident,
              "身份变化或代码复用须拆分数据批次")
        key = (ident, since, known)
        check(key not in timeline, "同日出现冲突的名单版本")
        timeline.add(key)
        until = day(row["until"]) if row.get("until") else None
        check(not until or until >= since, "名单终点早于生效日")
        action = row.get("decision") or "watch"
        check(action in ("focus", "watch", "reject", "delist", "unconfirmed"), "未知名单状态")
        record = dict(id=ident, since=since, known_on=known, until=until, symbol=symbol,
                      sector=sector, decision=action, reason=row.get("reason", ""),
                      source=row.get("source", ""))
        for k in ("leader", "quality"):
            v = row.get(k, "")
            check(v in ("", "0", "1"), k + " 只能填 0、1 或空")
            record[k] = bool(int(v)) if v else None
        fair = number(row["fair_value"], "公允价") if row.get("fair_value") else None
        check(fair is None or fair > 0, "公允价须为正")
        record["fair_value"] = fair
        group = groups.setdefault(market, dict(benchmark=bench, members={}))
        check(group["benchmark"] == bench, "分市场分别固定唯一基准")
        group["members"].setdefault(ident, []).append(record)
    check(groups, "截止日没有已知且生效的名单记录")
    for market, group in groups.items():
        exits = group["delistings"] = {}
        for ident, revisions in group["members"].items():
            revisions.sort(key=lambda r: (r["since"], r["known_on"]))
            for r in revisions:
                if r["decision"] == "delist":
                    exits.setdefault(ident, []).append({k: r[k] for k in ("since", "known_on", "source")})
    for row in corrections:
        ident = row.get("id")
        if ident not in ids:
            continue
        symbol, market, _ = identity(row.get("symbol", ""))
        check(ids[ident] == symbol, "退市更正与证券身份不符")
        group = groups[market]
        check(identity(row.get("benchmark", ""))[0] == group["benchmark"], "退市更正与基准不符")
        key = (ident, row["since"], row["known_on"])
        check(key not in timeline, "同日出现冲突的名单版本")
        timeline.add(key)
        group["delistings"].setdefault(ident, []).append(
            dict(since=row["since"], known_on=row["known_on"], source=row.get("source", "")))
    for group in groups.values():
        for events in group["delistings"].values():
            events.sort(key=lambda x: (x["since"], x["known_on"]))
    return groups


def at(revisions, when):
    # 先锁定生效版本，再检查有效期。过期后不复活此前的旧记录。
    for row in reversed(revisions):
        if row["since"] <= when and row["known_on"] <= when:
            return row, ("expired" if row["until"] and when > row["until"] else row["decision"])
    return None, None


def prices(data, end):
    panels = {}
    for row in records(data):
        d = day(row.get("date"))
        if d > end:
            continue
        symbol = ticker(row.get("symbol", ""))
        known = day(row["known_on"]) if row.get("known_on") else d
        check(known >= d, "收盘日线不能提前公布")
        status = row.get("status", "")
        check(status in ("", "open", "halt", "limit_up", "limit_down"), "行情交易状态错误")
        panel = panels.setdefault(symbol, {})
        check(d not in panel, "日线重复，请按当时版本重建面板")
        rec = dict(date=d, known_on=known, status=status, late=known > d)
        if status != "halt":
            o, h, l, c, v = [number(row.get(k, ""), k) for k in ("open", "high", "low", "close", "volume")]
            check(0 < l <= min(o, c) <= max(o, c) <= h and v > 0, "价格、成交量或高低点有误")
            rec.update(o=o, h=h, l=l, c=c, v=v)
            for k in ("turnover", "breadth", "amv"):
                rec[k] = number(row[k], k) if row.get(k) else None
            check(rec["turnover"] is None or rec["turnover"] >= 0, "换手率不能为负")
            check(rec["breadth"] is None or 0 <= rec["breadth"] <= 100, "广度不在 0 至 100")
        panel[d] = rec
    return {key: dict(sorted(rows.items())) for key, rows in panels.items()}


def features(panel, calendar, region, benchmark=None):
    """分证券计算后只保留必要字段。未知缺口切断预热，可证停牌不补成交。"""
    results, seq = {}, []

    def flush():
        if len(seq) < (61 if benchmark is None else 91):
            seq.clear()
            return
        keyed = indicators(seq)
        if benchmark is None:
            for d, r in keyed.items():
                results[d] = {k: r[k] for k in ("r20", "r5", "chg", "trend", "ma20", "ma60",
                                                  "breadth", "amv", "c", "slope", "ratio", "flows")}
        else:
            signals(seq, benchmark, {}, "cn" if region == "CN" else "other")
            for r in seq[90:]:
                results[r["date"]] = dict(j=r["j"], line=r["l"], c=r["c"], b1=r["b1"],
                                          failed=[k for k, v in r["checks"]["B1"].items() if not v])
        seq.clear()

    for d in calendar:
        row = panel.get(d)
        if not row or row["late"]:
            flush()
        elif row["status"] != "halt":
            seq.append(dict(row, yellow=None, white=None))
    flush()
    return results


def demo():
    """使用既有人工 B1 路径，同时保留一次失败、淘汰、退市和资料缺口。"""
    start = date(2024, 1, 1)
    days = [str(start + timedelta(days=n)) for n in range(600) if n % 7 < 5][:400]
    with (Path(__file__).resolve().parents[1]/"data"/"synthetic.csv").open(encoding="utf-8-sig") as f:
        template = list(csv.DictReader(f))
    base = dict(benchmark="MKT.US", sector="IND.US", since=days[0], known_on=days[0],
                quality=1, leader=1, fair_value=12, source="模拟名单")
    pool = [dict(base, id="a", symbol="AAA.US", decision="focus"),
            dict(base, id="b", symbol="BBB.US", quality=0, leader=0),
            dict(base, id="c", symbol="CCC.US", decision="unconfirmed"),
            dict(base, id="d", symbol="DDD.US", decision="watch", leader="", quality="")]
    for ix, action, n in ((2, "reject", 207), (2, "delist", 317), (3, "reject", 230)):
        pool.append(dict(pool[ix], decision=action, since=days[n], known_on=days[n+1], reason="模拟状态变化"))
    bars = []
    for i, d in enumerate(days):
        for sym, slope in (("MKT.US", .02), ("IND.US", .06)):
            c = 100 + slope*i
            bars.append(dict(symbol=sym, date=d, open=c, high=c+.1, low=c-.1, close=c,
                             volume=100, status="open", breadth=65))
        for j, sym in enumerate(("AAA.US", "BBB.US", "CCC.US")):
            if j == 2 and i >= 317:
                continue
            offset = (i + j*8) % 134
            bar = template[offset] if offset < len(template) else template[-1]
            if offset == 110 and j == 0:
                bar = dict(bar, low=10.48, close=10.7)
            if offset == 111 and j == 1:
                bar = dict(bar, open=10.6, high=10.65, low=10, close=10.1, volume=150)
            bars.append(dict(bar, date=d, status="open", symbol=sym))
    return dict(prices=bars, pool=pool, start=days[90], test_start=days[200], end=days[-1],
                source="人工模拟，不代表历史盈利", basis="raw")
