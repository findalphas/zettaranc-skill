"""冻结关注池和预案，用后来取得的日线进行纸面模拟。无券商连接，不是交易指令。"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from casebook import VERSION
from paper_engine import allocate, config, simulate
import paper_store as store
from paper_store import check
from portfolio import unique
import quotes
import trading_calendar as calendar

FORWARD, REPLAY = "前瞻", "补录重演"
DEFAULT = Path(__file__).resolve().parents[2]/"local"/"paper"
_FIELDS = {"symbol", "date", "benchmark", "close", "signal", "environment", "passed", "reason",
           "stop", "lot", "sector", "source", "basis", "known_at", "events"}


def _day(text):
    check(isinstance(text, str) and len(text) == 10, "交易日请用 YYYY-MM-DD")
    result = date.fromisoformat(text)
    check(result.isoformat() == text, "请用当地公历交易日")
    return result


def _label(name, size):
    check(isinstance(name, str) and len(name) <= size and not any(ord(c) < 32 for c in name),
          "模拟判断字段长度或格式异常")
    return name.strip()


def _price(x, optional=False):
    if optional and x is None:
        return None
    check(type(x) in (int, float) and 1e-8 <= x <= 1e12, "行情价格无效")
    return float(x)


def _decision(raw):
    check(isinstance(raw, dict) and set(raw) <= _FIELDS and {"symbol", "date"} <= set(raw),
          "模拟判断字段不全或含未知字段")
    day = _day(raw["date"])
    symbol, market, _ = quotes.identity(_label(raw["symbol"], 32))
    benchmark = raw.get("benchmark") or ""
    if benchmark:
        benchmark, region, _ = quotes.identity(_label(benchmark, 32))
        check(market == region and symbol != benchmark, "基准须为同市场的另一证券")
    lot = raw.get("lot", {"CN": 100, "HK": None}.get(market, 1))
    check(lot is None or (type(lot) is int and 1 <= lot <= 1000000), "请核实整手股数")
    check(type(raw.get("passed", False)) is bool, "是否通过须用 true 或 false")
    row = dict(date=day.isoformat(), symbol=symbol, market=market, benchmark=benchmark,
               stop=_price(raw.get("stop"), True), close=_price(raw.get("close"), True),
               lot=lot, passed=raw.get("passed", False))
    for field in ("signal", "environment", "reason", "sector", "source", "basis", "known_at"):
        row[field] = _label(raw.get(field) or "", 512)
    events = raw.get("events", [])
    check(isinstance(events, list) and len(events) <= 32, "日内信号记录过多或格式不符")
    row["events"] = [_label(event, 120) for event in events]
    if row["known_at"]:
        row["known_at"] = quotes.instant(row["known_at"]).isoformat()
    return row


def _dates(region, day, horizon):
    # 冻结当时已核会话，不能沿用未经核准的工作日近似。
    check(day.weekday() < 5, "判断日不是交易日")
    if not calendar.covered(region, day.year):
        return []
    check(quotes.available(region, day) is not None, "休市日不能生成交易判断")
    days = []
    while len(days) < horizon + 6:
        day += timedelta(days=1)
        if not calendar.covered(region, day.year):
            break
        if quotes.available(region, day):
            days.append(day.isoformat())
    return days


def _open(region, day):
    hour = 9
    if region == "KR" and calendar.session(region, day) in ("late_open", "late_close"):
        hour += 1
    return datetime(day.year, day.month, day.day, hour, 0 if region == "KR" else 30,
                    tzinfo=quotes.zone(region, day)).astimezone(quotes.UTC)


def _freeze(row, stamp, horizon, replay):
    region, day = row["market"], _day(row["date"])
    days = _dates(region, day, horizon)
    ready = quotes.available(region, day) if calendar.covered(region, day.year) else None
    check((ready is not None and stamp >= ready)
          or (ready is None and day < quotes.localday(region, stamp)), "尚未到当日日线可用时间")
    if row["known_at"]:
        when = quotes.instant(row["known_at"])
        check((not ready or ready <= when) and when <= stamp, "资料可用时刻早于收盘或晚于登记")
    cutoff = _open(region, _day(days[0])) if days else None
    mode = FORWARD if not replay and cutoff and stamp < cutoff else REPLAY
    return dict(row, days=days, horizon=horizon, mode=mode, registered=stamp.isoformat(),
                deadline=cutoff.isoformat() if cutoff else None,
                closes=[quotes.available(region, _day(t)).isoformat() for t in days])


def optimize(decisions, capital=100000, risk_pct=2, cap_pct=20, cost_bps=10, horizon=5):
    """单日同一市场的独立预算试算，不写账，不替换既有持仓。"""
    cfg = config(capital, risk_pct, cap_pct, cost_bps, horizon)
    rows = [_decision(p) for p in decisions]
    check(len({(r["date"], r["market"]) for r in rows}) == 1 and len({r["symbol"] for r in rows}) == len(rows),
          "独立预算需要同市场、同日且不重复的候选")
    for r in rows:
        r.update(days=_dates(r["market"], _day(r["date"]), horizon), horizon=horizon)
    return dict(allocate(rows, cfg), config=cfg, rows=rows)


def _state(events):
    plans, prices = {}, defaultdict(dict)
    for e in events:
        for p in e["payload"]["decisions"]:
            plans[(p["symbol"], p["date"])] = p
        for symbol, group in e["payload"]["bars"].items():
            for bar in group:
                prices[symbol][bar["date"]] = bar
    return plans, prices


def _quotes(bars, plans, prices, stamp):
    check(isinstance(bars, dict), "日线输入请按证券代码分组")
    dates = defaultdict(dict)
    bases = {}
    for p in plans.values():
        for symbol in (p["symbol"], p["benchmark"]):
            if symbol:
                dates[symbol].update(zip(p["days"], p["closes"]))
                if p["basis"]:
                    check(bases.setdefault(symbol, p["basis"]) == p["basis"],
                          "同一证券复权口径发生变化，请另建账本")
    added = defaultdict(list)
    for code, seq in bars.items():
        symbol = quotes.identity(_label(code, 32))[0]
        check(isinstance(seq, (list, tuple)), "每个证券需要日线数组")
        for raw in seq:
            check(isinstance(raw, dict), "日线需要 date、o、c")
            d = raw.get("date")
            _day(d)
            if d not in dates[symbol]:
                continue
            check(quotes.instant(dates[symbol][d]) <= stamp, "不可提前导入未收盘日线")
            if raw.get("basis") and symbol in bases:
                check(raw["basis"] == bases[symbol], "行情复权口径与模拟判断不一致")
            flag = raw.get("flag") or ""
            check(flag in ("", "open", "halt", "limit_down", "limit_up"), "交易状态无效")
            if raw.get("v", raw.get("volume")) == 0:
                check(flag in ("", "halt"), "零成交与交易状态冲突")
                flag = "halt"
            for full, short in (("open", "o"), ("close", "c")):
                check(full not in raw or short not in raw or raw[full] == raw[short], "日线价格字段冲突")
            bar = dict(date=d, o=_price(raw.get("o", raw.get("open"))),
                       c=_price(raw.get("c", raw.get("close"))), flag=flag)
            signal_day = plans.get((symbol, d))
            if signal_day and signal_day["close"] is not None:
                check(abs(signal_day["close"]-bar["c"]) <= max(1e-9, bar["c"]*1e-8), "同日行情与已登记收盘价冲突")
            old = prices[symbol].get(d)
            check(not old or old == bar, f"{symbol} {d} 与封存行情不同，请核对复权和来源并另建账本")
            if not old:
                prices[symbol][d] = bar
                added[symbol].append(bar)
    return dict(added)


def _result(events, at, demo=False):
    plans, prices = _state(events)
    groups = defaultdict(list)
    cfg = events[0]["payload"]["config"] if events else None
    for p in plans.values():
        groups[(p["market"], p["mode"])].append(p)
    books, rows = [], []
    for (market, mode), group in sorted(groups.items()):
        symbols = {s for p in group for s in (p["symbol"], p["benchmark"]) if s}
        until = max([p["date"] for p in group] + [max(prices[s]) for s in symbols if prices[s]])
        if mode == FORWARD:
            # 没有后续行情也能在已核会话到期时报告缺项，不虚构零收益。
            elapsed = {day for p in group for day, close in zip(p["days"], p["closes"])
                       if quotes.instant(close) <= at}
            until = max(elapsed | {until})
        book, entries = simulate(group, prices, cfg, until)
        books.append(book)
        rows.extend(entries)
    frozen = {e["payload"]["decisions"][0]["source"] for e in events if "research" in e["payload"]}
    for row in rows:
        row["has_research"] = row["source"] in frozen
    result = dict(version=VERSION, demo=demo, count=len(rows), config=cfg, books=books, rows=rows,
                  batches=len(events), head=events[-1]["sha256"] if events else "",
                  recorded=events[-1]["recorded"] if events else "",
                  calendars=sorted({e["payload"]["calendar"] for e in events}))
    return dict(result, sha256=quotes.digest(result))


def _prepare(chain, decisions, bars, cfg, replay, stamp, research=None):
    check(isinstance(decisions, (list, tuple)), "判断需要列表")
    check(type(replay) is bool, "请明确是否只作补录")
    check(not chain or chain[0]["payload"]["config"] == cfg, "账本参数已冻结，请使用原参数或另建实验")
    plans, prices = _state(chain)
    additions = []
    for data in decisions:
        row = _decision(data)
        key = row["symbol"], row["date"]
        old = plans.get(key)
        if old:
            check(all(old[k] == v for k, v in row.items()), "同日同股判断已封存，不能改写或改变前瞻资格")
            continue
        prior = prices.get(row["symbol"], {}).get(row["date"])
        if prior and row["close"] is not None:
            check(abs(prior["c"]-row["close"]) <= max(1e-9, prior["c"]*1e-8), "收盘价与已封存行情不符")
        item = _freeze(row, stamp, cfg["horizon"], replay)
        plans[key] = item
        additions.append(item)
    added_bars = _quotes(bars, plans, prices, stamp)
    if not additions and not added_bars:
        return chain
    payload = dict(version=VERSION, calendar=calendar.identity()["sha256"], config=cfg,
                   decisions=additions, bars=added_bars)
    if research is not None and additions:
        check(len(additions) == 1 and isinstance(research, dict) and research.get("schema")=="dossier-1"
              and research.get("demo") is False and research.get("day")==additions[0]["date"]
              and research.get("symbol")==additions[0]["symbol"]
              and quotes.digest(research)==additions[0]["source"], "研究截面与登记不一致")
        payload["research"] = research
    return store.extend(chain, payload, stamp)


def update(root, decisions=(), bars=None, *, capital=100000, risk_pct=2, cap_pct=20, cost_bps=10,
           horizon=5, replay=False, research=None):
    """在锁内读取本机时钟，同一批次中的材料整批验证通过后才追加。"""
    path = store.ledger(root)
    cfg = config(capital, risk_pct, cap_pct, cost_bps, horizon)
    with store.writing(path):
        chain = store.read(path)
        stamp = store.now()
        check(not chain or quotes.instant(chain[-1]["recorded"]) <= stamp, "账本时间早于最新登记，请校时")
        new = _prepare(chain, decisions, bars if bars is not None else {}, cfg, replay, stamp, research)
        result = _result(new, stamp)
        if new is not chain:
            store.commit(path, new)
        return result


def research_at(root, fingerprint):
    """按当日摘要回取原报告，不用今天的行情和规则改写历史。"""
    for event in store.read(store.ledger(root)):
        body = event["payload"].get("research")
        if body and event["payload"]["decisions"][0]["source"] == fingerprint:
            check(quotes.digest(body)==fingerprint, "原报告指纹不一致")
            return dict(body, fingerprint=fingerprint, recorded=event["recorded"])
    raise ValueError("该账本没有对应的一键研究报告")


def summary(root, at=None):
    """按登记时刻截断，不能只按行情归属日回填事前材料。"""
    now = store.now()
    stamp = quotes.instant(at) if at else now
    check(stamp <= now, "不能提前查看未来的账本")
    chain = store.read(store.ledger(root))
    return _result([e for e in chain if quotes.instant(e["recorded"]) <= stamp], stamp)


def demo():
    """教学日线。使用隔离的内存链并强制标注补录。"""
    inputs = [
        dict(symbol="SIM.US", date="2026-06-10", close=11.26, benchmark="INDEX.US",
             signal="B3", stop=11.10, environment="偏强待核", passed=True, reason="观察趋势延续"),
        dict(symbol="ALT.US", date="2026-06-10", close=21, benchmark="INDEX.US",
             signal="B1", stop=19.1, environment="震荡", passed=False, reason="行业强度不足"),
        dict(symbol="BASE.US", date="2026-06-10", close=25, benchmark="INDEX.US",
             signal="B2", stop=23.8, environment="偏强", passed=True, reason="观察回踩"),
    ]
    dates = ["2026-06-11", "2026-06-12", "2026-06-15", "2026-06-16", "2026-06-17", "2026-06-18"]
    bars = {s+".US": [dict(date=d, o=o, c=c, flag="open") for d, o, c in zip(dates, seq, seq[1:])]
            for s, seq in {"INDEX": [100, 101, 102, 103, 104, 105, 106],
                           "SIM": [11.25, 11, 10.9, 10.7, 10.6, 10.5, 10.8],
                           "ALT": [21, 22, 23, 24, 25, 26, 27],
                           "BASE": [25.2, 25.7, 26.2, 26.3, 26.8, 27.1, 27.3]}.items()}
    cfg = config(100000, 2, 20, 10, 5)
    t0 = quotes.instant("2026-06-10T21:00:00Z")
    end = quotes.instant("2026-06-18T21:00:00Z")
    events = _prepare([], inputs, {}, cfg, True, t0)
    return _result(_prepare(events, (), bars, cfg, True, end), end, demo=True)


def _cell(x):
    return "待核" if x is None else str(x).replace("|", "／").replace("<", "＜").replace(">", "＞")


def _table(lines, labels, keys, rows):
    lines.extend(["", "|"+labels+"|", "|"+"---|"*len(keys)])
    lines.extend("|"+"|".join(_cell(r.get(k)) for k in keys)+"|" for r in rows)


def markdown(result):
    lines = ["# 持续模拟与前瞻复核", "",
             "人工模拟数据，仅作离线演练。" if result["demo"] else "本机模拟账本，不连接券商、不下单。",
             "", f"登记 {result['count']} 条判断，共 {result['batches']} 批。前瞻与补录、不同市场分别核算。"]
    if result["count"]:
        cfg = result["config"]
        lines.append("每本初始资金 {capital}，总防线风险预算 {risk_pct}%，单股上限 {cap_pct}%，"
                     "单边费用及滑点 {cost_bps} 基点，最长计划持有 {horizon} 个交易日。".format(**cfg))
        _table(lines, "市场|类别|币种|截至|现金|底仓市值|动态仓市值|权益|净收益 %|最大回撤 %|已退出|基准覆盖 %|配对超额百分点",
               "market mode currency as_of cash base trade equity net_pct drawdown_pct completed coverage_pct matched_excess_pct".split(),
               result["books"])
        for book in result["books"]:
            if book["gap"]:
                lines.extend(["", book["market"]+" 已暂停。"+ "、".join(book["gap"])+"。现金与持仓为最后完整时点。"])
        _table(lines, "证券|判断日|类别|环境|信号|记录理由|防线|计划数量|状态|净收益 %|基准 %|超额百分点|观察窗|观察涨跌 %|复核",
               "symbol date mode environment signal reason stop planned status net_pct benchmark_pct excess_pct observation observed_pct review".split(),
               result["rows"])
        for r in result["rows"]:
            if r["events"]:
                lines.extend(["", f"{r['symbol']} {r['date']} 事件清单　"+_cell("、".join(r["events"]))])
        fills = [dict(f, symbol=r["symbol"], decision=r["date"], part="底仓" if f["part"] == "base" else "动态仓",
                      state="假定可成交" if f["assumed"] else "给定状态")
                 for r in result["rows"] for f in r["fills"]]
        if fills:
            _table(lines, "证券|判断日|模拟日|方向|分仓|数量|开盘价|成本|依据|成交限制",
                   "symbol decision date side part qty price fee reason state".split(), fills)
    lines.extend(["", "观察窗为次日到到期日开盘的毛涨跌。持仓收益扣已发生的成本，未退出部分按收盘估值。"
                  "基准匹配相同投入和退出比例。补录、未到期和缺失不计入前瞻胜负。失败标签只供复核。",
                  "", "账本链头 "+(result["head"] or "空"), "", "报告指纹 "+result["sha256"]])
    return "\n".join(lines)+"\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    p.add_argument("--root", type=Path, default=DEFAULT, help="本机模拟账本目录")
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--demo", action="store_true", help="内存演示")
    opt.add_argument("--input", type=Path, help="追加本机判断或日线 JSON")
    opt.add_argument("--at", help="按带时区的登记时刻回看")
    p.add_argument("--format", choices=("json", "md"), default="md")
    args = p.parse_args()
    try:
        if args.demo:
            result = demo()
        elif args.input:
            batch = json.loads(args.input.read_text("utf-8-sig"), object_pairs_hook=unique)
            check(isinstance(batch, dict) and set(batch) <= {"decisions", "bars", "capital", "risk_pct",
                  "cap_pct", "cost_bps", "horizon", "replay"}, "输入字段不正确")
            result = update(args.root, **batch)
        else:
            result = summary(args.root, args.at)
    except (ValueError, OSError, TypeError, AttributeError, OverflowError) as exc:
        p.error(str(exc) if isinstance(exc, ValueError) else "模拟账本路径或输入格式异常")
    print(markdown(result) if args.format == "md" else json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
