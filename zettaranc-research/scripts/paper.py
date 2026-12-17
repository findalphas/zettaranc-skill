"""冻结关注池和预案，用后来取得的日线进行纸面模拟。无券商连接，不是交易指令。"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
import re
from decimal import Decimal
from pathlib import Path

from casebook import VERSION
from paper_engine import allocate, config, current_rules, halted_on_decision, simulate
import paper_store as store
import paper_lots
import paper_plans as plans_api
from paper_store import check
from portfolio import unique
import quotes
from quote_identity import check_symbol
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


def _unit(row, table, explicit):
    if row["market"] != "HK":
        row["lot_source"] = "手填" if explicit else "市场默认"
        return
    item = paper_lots.resolve(table, row["symbol"], row["date"])
    if item:
        check(not row["lot"] or item["lot"] == row["lot"], "港股手填交易单位与已核资料冲突")
        row.update(lot=item["lot"], lot_source=item["source"], lot_evidence=item)
    else:
        row["lot_source"] = "手填，未经来源表核对" if row["lot"] else "无当期已核资料"


def preview(folder, result):
    """供一键研究在登记之前展示。单只标准试算与实际同日分配可能不同。"""
    if not result["price"]:
        return "缺当日收盘价，暂停预算试算。"
    pos, g = result["position"], result["gates"]
    raw = dict(symbol=result["symbol"], date=result["day"], close=result["price"],
               stop=pos["stop"], signal=g["signal"], environment=g["environment"],
               passed=g["passed"], reason="、".join(g["reasons"]))
    lot = result["assumptions"].get("lot")
    if lot is not None:
        n = float(lot)
        check(n.is_integer(), "交易单位必须为整数")
        raw["lot"] = int(n)
    row = _decision(raw)
    chain = [] if result["demo"] else store.read(store.ledger(folder))
    if chain and halted_on_decision(row, _state(chain)[1]):
        return "判断日收盘停牌，个人和标准模拟均暂停新增。"
    cfg = chain[0]["payload"]["config"] if chain else config(100000, 2, 20, 10, 5)
    table = ({}, "") if row["market"]!="HK" or result["demo"] else paper_lots.load(folder)
    _unit(row, table, "lot" in raw)
    try:
        row.update(horizon=cfg["horizon"], days=_dates(row["market"], _day(row["date"]), cfg["horizon"]))
    except ValueError:
        return "判断日无法核准交易会话，暂停预算试算。"
    personal = plans_api.allowance(row, result, cfg)
    allocate([row], cfg)
    def show(x):
        return "待核" if x is None else f"{x:g}"
    return (f"一键研究 V{VERSION} · 每手 {show(row['lot'])} 股。"
            f"个人净值 {show(personal['nav'])}，风险 {show(personal['risk_pct'])}%，单股上限 "
            f"{show(pos.get('cap_pct',personal['cap_pct']))}%，总股数上界 {show(personal['cap'])}，"
            f"可模拟新增 {personal['planned']} 股（{personal['block'] or '单笔预算内'}）。"
            f"独立标准资金 {cfg['capital']:g}，风险 {cfg['risk_pct']:g}%，单股上限 {cfg['cap_pct']:g}%，"
            f"单只试算 {row['planned']} 股（{row['block'] or '未计其他候选与已有仓位'}）。"
            "实际模拟数量以账本为准，个人计划仅复核新增部分。")


def _state(events):
    plans, prices = {}, defaultdict(dict)
    for e in events:
        for p in e["payload"]["decisions"]:
            if "channel" not in p:
                p = dict(p, channel=plans_api.LEGACY, rule_version=e["payload"]["version"],
                         lot_source="旧版记录")
            plans[(p["symbol"], p["date"], p["channel"])] = p
        for symbol, group in e["payload"]["bars"].items():
            for bar in group:
                prices[symbol][bar["date"]] = bar
    return plans, prices


def checked_bar(raw, symbol, line=None):
    """分组行情先核对证券和重名列，再按与 CSV 相同的列名规则读取交易状态和口径。"""
    check_symbol(raw, symbol, line)
    return {key.strip().lower(): value for key, value in raw.items()}


def bar_volume(raw):
    """两个入口共用成交量口径。未提供与明确零量不同，别名同时出现须一致。"""
    result = None
    for name in ("v", "volume"):
        if name not in raw:
            continue
        value = raw[name]
        text = str(value).strip()
        check(type(value) in (int, float, str) and len(text) <= 50 and
              re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,2})?", text),
              "成交量须为有限非负数")
        volume = Decimal(text)
        check(0 <= volume <= 10**18, "成交量超出范围")
        check(result is None or result == volume, "成交量字段 v 与 volume 冲突")
        result = volume
    return result


def _quotes(bars, plans, prices, stamp):
    check(isinstance(bars, dict), "日线输入请按证券代码分组")
    dates = defaultdict(dict)
    bases, closes = {}, {}

    def remember(symbol, basis):
        if basis:
            check(bases.setdefault(symbol, basis) == basis,
                  symbol+" 复权口径与已知判断或行情不一致，请核对来源或另建账本")

    for symbol, series in prices.items():
        for bar in series.values():
            remember(symbol, bar.get("basis"))
    for p in plans.values():
        if p["close"] is not None:
            key = p["symbol"], p["date"]
            check(abs(closes.setdefault(key, p["close"])-p["close"]) <= max(1e-9, p["close"]*1e-8),
                  "不同入口的同日收盘价不一致")
        for symbol in (p["symbol"], p["benchmark"]):
            if symbol:
                dates[symbol].update(zip(p["days"], p["closes"]))
                remember(symbol, p["basis"])
                # 首份判断也要核对当日收盘状态，不能等同股另一笔计划先覆盖该日。
                if current_rules(p) and p["days"]:
                    dates[symbol].setdefault(p["date"], p["registered"])
    added = defaultdict(list)
    for code, seq in bars.items():
        symbol = quotes.identity(_label(code, 32))[0]
        check(isinstance(seq, (list, tuple)), "每个证券需要日线数组")
        for line, raw in enumerate(seq,1):
            check(isinstance(raw, dict), "日线需要 date、o、c")
            d = raw.get("date")
            _day(d)
            if d not in dates[symbol]:
                continue
            raw = checked_bar(raw, symbol, line)
            check(quotes.instant(dates[symbol][d]) <= stamp, "不可提前导入未收盘日线")
            basis = _label(raw["basis"], 512) if raw.get("basis") is not None else ""
            remember(symbol, basis)
            flag = raw.get("flag") or ""
            check(flag in ("", "open", "halt", "limit_down", "limit_up"), "交易状态无效")
            volume = bar_volume(raw)
            if volume == 0:
                check(flag in ("", "halt"), "零成交与交易状态冲突")
                flag = "halt"
            elif volume is not None:
                check(flag != "halt", "停牌与成交量冲突")
            for full, short in (("open", "o"), ("close", "c")):
                check(full not in raw or short not in raw or raw[full] == raw[short], "日线价格字段冲突")
            bar = dict(date=d, o=_price(raw.get("o", raw.get("open"))),
                       c=_price(raw.get("c", raw.get("close"))), flag=flag)
            status = raw.get("close_flag")
            if status is not None:
                check(status in ("open","halt","limit_up","limit_down"), "收盘交易状态无效")
                check(flag != "halt" or status=="halt","全天停牌不能同时标为收盘交易")
                if status!=flag:
                    bar["close_flag"] = status
            signal_close = closes.get((symbol, d))
            if signal_close is not None:
                check(abs(signal_close-bar["c"]) <= max(1e-9, bar["c"]*1e-8), "同日行情与已登记收盘价冲突")
            old = prices[symbol].get(d)
            if basis or (old and old.get("basis")):
                bar["basis"] = basis or old["basis"]
            # 历史日线未写口径时，允许另批补证，价量状态和旧事件均不改写。
            if old and basis and "basis" not in old:
                check(dict(old, basis=basis) == bar, f"{symbol} {d} 与封存行情不同")
                old = None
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
        if demo and p["symbol"] == "SIM.US":
            # 仅用于已标记的内存演练，模拟 1,000 单位个人净值与标准账本的差异。
            sample = dict(position=dict(nav=1000, risk_pct=1, cap=8, shares=0),
                          assumptions=dict(cap_pct=10, used_risk=0, overlap=0))
            p = dict(p, allowance=plans_api.allowance(p, sample, cfg))
        groups[(p["market"], p["mode"], p["channel"], p["rule_version"])].append(p)
    books, rows = [], []
    for (market, mode, channel, version), group in sorted(groups.items()):
        symbols = {s for p in group for s in (p["symbol"], p["benchmark"]) if s}
        until = max([p["date"] for p in group] + [max(prices[s]) for s in symbols if prices[s]])
        if mode == FORWARD:
            # 没有后续行情也能在已核会话到期时报告缺项，不虚构零收益。
            elapsed = {day for p in group for day, close in zip(p["days"], p["closes"])
                       if quotes.instant(close) <= at}
            until = max(elapsed | {until})
        book, entries = simulate(group, prices, cfg, until)
        for row in entries:
            row["personal"] = plans_api.track(row, prices, cfg, until)
        book.update(channel=channel, rule_version=version, **plans_api.activity(entries, until))
        books.append(book)
        rows.extend(entries)
    frozen = {e["payload"]["decisions"][0]["source"] for e in events if "research" in e["payload"]}
    for row in rows:
        row["has_research"] = row["source"] in frozen
    result = dict(version=VERSION, demo=demo, count=len(rows), config=cfg, books=books, rows=rows,
                  comparisons=plans_api.compare(rows), batches=len(events), head=events[-1]["sha256"] if events else "",
                  recorded=events[-1]["recorded"] if events else "",
                  calendars=sorted({e["payload"]["calendar"] for e in events}))
    missing = {s for p in plans.values() if not p["basis"] for s in (p["symbol"], p["benchmark"]) if s}
    missing.update(s for s, series in prices.items() if any(not bar.get("basis") for bar in series.values()))
    if missing:
        result["basis_warning"] = "部分判断或日线未注明复权口径，请人工核对原始资料。涉及 " + "、".join(sorted(missing))
    return dict(result, sha256=quotes.digest(result))


def _prepare(chain, decisions, bars, cfg, replay, stamp, research=None, automatic=False, lots=None):
    check(isinstance(decisions, (list, tuple)), "判断需要列表")
    check(type(replay) is bool, "请明确是否只作补录")
    check(not chain or chain[0]["payload"]["config"] == cfg, "账本参数已冻结，请使用原参数或另建实验")
    plans, prices = _state(chain)
    check(type(automatic) is bool and not (research is not None and automatic), "请选择唯一登记入口")
    channel = plans_api.MANUAL if research is not None else plans_api.AUTO if automatic else plans_api.INPUT
    if research is not None:
        check(len(decisions)==1 and isinstance(decisions[0], dict) and isinstance(research, dict) and research.get("schema")=="dossier-1"
              and research.get("demo") is False and research.get("day")==decisions[0].get("date")
              and research.get("symbol")==decisions[0].get("symbol")
              and quotes.digest(research)==decisions[0].get("source"), "研究截面与登记不一致")
    additions = []
    for data in decisions:
        row = _decision(data)
        key = row["symbol"], row["date"], channel
        _unit(row, lots or ({}, ""), "lot" in data)
        old = plans.get(key)
        if old:
            check(all(old.get(k) == v for k, v in row.items() if k != "lot_evidence"),
                  "同日同股判断已封存，不能改写或改变前瞻资格")
            continue
        prior = prices.get(row["symbol"], {}).get(row["date"])
        if prior and row["close"] is not None:
            check(abs(prior["c"]-row["close"]) <= max(1e-9, prior["c"]*1e-8), "收盘价与已封存行情不符")
        item = _freeze(row, stamp, cfg["horizon"], replay)
        item.update(channel=channel, rule_version=VERSION)
        if research is not None:
            check(research.get("version")==VERSION and research.get("price")==row["close"]
                  and isinstance(research.get("gates"), dict) and isinstance(research.get("position"), dict)
                  and isinstance(research.get("assumptions"), dict)
                  and research["gates"].get("signal") == row["signal"]
                  and research["gates"].get("environment") == row["environment"]
                  and research["basis"] == row["basis"] and research["benchmark"] == row["benchmark"]
                  and research["gates"]["passed"] == row["passed"]
                  and research["position"]["stop"] == row["stop"], "个人预算与研究判断不一致")
        plans[key] = item
        additions.append(item)
    added_bars = _quotes(bars, plans, prices, stamp)
    if research is not None and additions:
        item, = additions
        trial = dict(item, close_halted=current_rules(item) and halted_on_decision(item, prices))
        item["allowance"] = plans_api.allowance(trial, research, cfg)
    if not additions and not added_bars:
        return chain
    payload = dict(version=VERSION, calendar=calendar.identity()["sha256"], config=cfg,
                   decisions=additions, bars=added_bars)
    if research is not None and additions:
        payload["research"] = research
    return store.extend(chain, payload, stamp)


def update(root, decisions=(), bars=None, *, capital=100000, risk_pct=2, cap_pct=20, cost_bps=10,
           horizon=5, replay=False, research=None, automatic=False):
    """在锁内读取本机时钟，同一批次中的材料整批验证通过后才追加。"""
    path = store.ledger(root)
    cfg = config(capital, risk_pct, cap_pct, cost_bps, horizon)
    with store.writing(path):
        chain = store.read(path)
        stamp = store.now()
        check(not chain or quotes.instant(chain[-1]["recorded"]) <= stamp, "账本时间早于最新登记，请校时")
        needs_hk = isinstance(decisions, (list, tuple)) and any(
            isinstance(x, dict) and str(x.get("symbol")).strip().upper().endswith(".HK") for x in decisions)
        lots = paper_lots.load(root) if needs_hk else None
        new = _prepare(chain, decisions, bars if bars is not None else {}, cfg, replay, stamp,
                       research, automatic, lots)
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
        if result.get("basis_warning"):
            lines.extend(["", result["basis_warning"]])
        lines.append("每本初始资金 {capital}，总防线风险预算 {risk_pct}%，单股上限 {cap_pct}%，"
                     "单边费用及滑点 {cost_bps} 基点，最长计划持有 {horizon} 个交易日。".format(**cfg))
        _table(lines, "市场|类别|入口|版本|币种|截至|现金|底仓市值|动态仓市值|权益|净收益 %|最大回撤 %|已退出|基准覆盖 %|配对超额百分点",
               "market mode channel rule_version currency as_of cash base trade equity net_pct drawdown_pct completed coverage_pct matched_excess_pct".split(),
               result["books"])
        _table(lines, "市场|类别|入口|版本|首日|末日|登记日数|期间无登记交易日|到期|到期待核|日历不足",
               "market mode channel rule_version first last registered_days missing_days due unresolved unverified_calendar".split(),
               result["books"])
        _table(lines, "市场|类别|入口|版本|研究通过|计划|到期已退出|前瞻已结|其中假定成交|前瞻盈利|前瞻可配对|其中跑赢",
               "market mode channel rule_version passed orders due_settled forward_samples forward_assumed forward_gains forward_paired forward_outperformed".split(),
               result["books"])
        lines.extend(["", "受阻或触线按原防线与压力价取低，计入卖出成本。旧版缺少的压力数据留空。"])
        _table(lines, "市场|类别|入口|版本|截至|压力跌幅 %|受阻市值|风险占用|剩余风险",
               "market mode channel rule_version as_of blocked_shock blocked risk risk_left".split(), result["books"])
        for book in result["books"]:
            if book["gap"]:
                lines.extend(["", book["market"]+" 已暂停。"+ "、".join(book["gap"])+"。现金与持仓为最后完整时点。"])
        _table(lines, "证券|判断日|类别|入口|版本|环境|信号|记录理由|防线|每手|单位依据|计划数量|状态|净收益 %|基准 %|超额百分点|观察窗|观察涨跌 %|复核",
               "symbol date mode channel rule_version environment signal reason stop lot lot_source planned status net_pct benchmark_pct excess_pct observation observed_pct review".split(),
               result["rows"])
        personal = [dict(r["personal"], symbol=r["symbol"], date=r["date"], standard=r["planned"])
                    for r in result["rows"] if r["personal"]]
        if personal:
            lines.extend(["", "## 个人计划与标准模拟", "",
                          "个人计划只复核单笔可新增额度，不可相加推算组合收益。总股数上界包含原持股。"])
            _table(lines, "证券|判断日|个人净值|总股数上界|原持股|个人新增|标准计划|个人成交|个人状态|单笔净损益|净值影响 %|阻断原因",
                   "symbol date nav cap shares planned standard filled status pnl nav_change_pct block".split(), personal)
        if result["comparisons"]:
            _table(lines, "证券|判断日|主动筛选通过|自动筛选通过|主动状态|自动状态|标准模拟主动减自动（百分点）",
                   "symbol date manual_passed auto_passed manual_status auto_status manual_minus_auto_pct".split(),
                   result["comparisons"])
        for r in result["rows"]:
            if r["events"]:
                lines.extend(["", f"{r['symbol']} {r['date']} 事件清单　"+_cell("、".join(r["events"]))])
        fills = [dict(f, symbol=r["symbol"], decision=r["date"], channel=r["channel"], part="底仓" if f["part"] == "base" else "动态仓",
                      state="假定可成交" if f["assumed"] else "给定状态")
                 for r in result["rows"] for f in r["fills"]]
        if fills:
            _table(lines, "证券|判断日|入口|模拟日|方向|分仓|数量|开盘价|成本|依据|成交限制",
                   "symbol decision channel date side part qty price fee reason state".split(), fills)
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
    opt.add_argument("--activity", action="store_true", help="核对项目收盘任务的日志缺跑日期")
    opt.add_argument("--hk-lots", type=Path, help="导入已核港股交易单位 CSV，整表替换")
    p.add_argument("--confirm-lots", action="store_true", help="确认已核对交易单位、日期与来源")
    opt.add_argument("--at", help="按带时区的登记时刻回看")
    p.add_argument("--format", choices=("json", "md"), default="md")
    args = p.parse_args()
    try:
        if args.activity:
            import paper_automation
            folder = args.root.absolute()
            check(folder.name == "paper" and folder.parent.name == "local", "请选择项目下的 local/paper 目录")
            print(json.dumps(paper_automation.coverage(folder.parent.parent), ensure_ascii=False, indent=2))
            return
        if args.hk_lots:
            saved = paper_lots.save(args.root, args.hk_lots.read_text("utf-8-sig"), args.confirm_lots)
            print("已导入港股交易单位", saved["count"], "条，资料指纹", saved["sha256"])
            return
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
