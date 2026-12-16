"""监测计划和逐日台账。以计划编号隔离，冻结后只能追加。"""
from collections import defaultdict
from datetime import datetime, time

import quality_engine as qe
import quotes
from study_stats import SIGNALS
import trading_calendar


def market_of(symbol):
    code, market, _ = quotes.identity(qe._string(symbol, "监测代码", 16))
    qe._check(code == symbol, "监测代码须带规范后缀，如 000001.SZ 或 ABC.US")
    return market


def session(market, value):
    day = qe._day(value)
    qe._check(trading_calendar.covered(market, day.year), "请先补齐监测市场年度日历")
    cutoff = quotes.available(market, day)
    qe._check(cutoff is not None, "抽样或价格日期必须是当地开市日")
    return cutoff


def before_start(plan, stamp):
    day = qe._day(plan["start"])
    return all(stamp < datetime.combine(day, time.min, quotes.zone(market, day))
               for market in plan["benchmarks"])


def _plan(row):
    for k in ("start", "split", "end"):
        qe._day(row[k])
    check = qe._check
    check(row["date"] < row["start"] < row["split"] <= row["end"], "须先冻结，再依次进入前段和近期段")
    known = qe._instant(row["known"])
    check(row["date"] == row["known"][:10], "冻结日期须与所填可用时刻的当地日期一致")
    symbols, schedule, benchmarks = row["universe"], row["schedule"], row["benchmarks"]
    check(isinstance(symbols, list) and 1 <= len(symbols) <= 100, "请给出 1 至 100 个观察标的")
    markets = [market_of(s) for s in symbols]
    check(len(set(symbols)) == len(symbols), "监测标的重复")
    check(isinstance(schedule, dict) and isinstance(benchmarks, dict)
          and set(benchmarks) == set(markets) == set(schedule), "抽样表与基准须逐一匹配标的市场")
    check(before_start(row, known), "必须在所有市场的样本外开始日前冻结")
    count = 0
    for market, dates in schedule.items():
        check(market_of(benchmarks[market]) == market and benchmarks[market] not in symbols,
              "基准须在同一市场且不在观察池内")
        check(isinstance(dates, list) and 2 <= len(dates) <= 400, "每个市场的两段都须列出抽样日期")
        for d in dates:
            session(market, d)
        check(dates == sorted(set(dates)) and row["start"] <= dates[0] < row["split"] <= dates[-1] <= row["end"],
              "抽样日期必须在计划内、升序不重复且覆盖两段")
        count += len(dates) * markets.count(market)
    rules = row["rules"]
    check(isinstance(rules, dict) and 1 <= len(rules) <= 10, "计划需要 1 至 10 套规则")
    check(count * len(rules) <= 400, "每个计划最多 400 个观察点，请分批设计独立计划")
    seen = set()
    for key, item in rules.items():
        qe._id(key, "规则编号")
        check(isinstance(item, dict) and set(item) == {"signal", "version", "definition"}
              and item["signal"] in SIGNALS, "请填明买点类型、版本和规则定义")
        qe._string(item["version"], "规则版本", 40)
        qe._string(item["definition"], "规则定义", 512)
        signature = item["signal"], qe._norm(item["version"])
        check(signature not in seen, "同一买点版本不能重复登记")
        seen.add(signature)
    environments = row["environments"]
    check(isinstance(environments, list) and 1 <= len(environments) <= 10, "需预先列出环境分类")
    names = {qe._norm(qe._string(e, "环境", 32)) for e in environments}
    check("未知" not in names and len(names) == len(environments), "环境不能重复或使用保留名称“未知”")
    qe._string(row["basis"], "价格口径及环境分类依据", 512)
    check(type(row["cost_bps"]) is int and 0 <= row["cost_bps"] <= 1000, "往返成本须为 0 至 1000 个整数基点")
    check(type(row["min_count"]) is int and 3 <= row["min_count"] <= 400, "每段样本下限须为 3 至 400 的整数")
    for k in ("min_coverage", "decay"):
        qe._number(row[k], k, positive=True)
        check(row[k] <= 1, k + " 请用 (0, 1] 内的小数")


def validate(row):
    if row["kind"] == "monitor":
        return _plan(row)
    market = market_of(row["symbol"])
    stamp = qe._instant(row["known"])
    qe._check(stamp >= session(market, row["date"]), "记录时刻早于收市及数据等待期")
    if row["kind"] == "observation":
        qe._check(qe.event_local(market, stamp).date().isoformat() == row["date"], "观察必须在当日收市后登记")
        qe._id(row["rule"], "规则编号")
        qe._string(row["environment"], "当时环境", 32)
        qe._check(type(row["triggered"]) is bool and "reason" in row, "观察须注明是否触发和当时依据")
        return
    for k in ("open", "high", "low", "close"):
        qe._number(row[k], k, positive=True)
        qe._check(1e-12 <= row[k] <= 1e12, "价格超出监测计算范围")
    qe._check(row["low"] <= min(row["open"], row["close"]) <= max(row["open"], row["close"]) <= row["high"],
              "价格高低界与开收盘矛盾")


def check_links(rows):
    plans, seen = {}, set()
    for r in rows:
        if r["kind"] == "monitor":
            qe._check(r["id"] not in plans, "监测计划禁止原地修订，请新设编号")
            plans[r["id"]] = r
    for r in rows:
        if r["kind"] == "monitor":
            continue
        plan = plans.get(r["id"])
        qe._check(plan is not None, "观察与价格都需要相同编号的冻结计划")
        symbol = r["symbol"]
        qe._check(r["date"] >= plan["start"], "记录早于计划起点")
        if r["kind"] == "trackbar":
            qe._check(symbol in plan["universe"] or symbol in plan["benchmarks"].values(), "计划之外的价格代码")
            continue
        key = qe._key(r)
        qe._check(key not in seen, "同日同标的同规则不得改写触发状态或环境")
        seen.add(key)
        qe._check(symbol in plan["universe"] and r["date"] in plan["schedule"][market_of(symbol)]
                  and r["rule"] in plan["rules"] and r["environment"] in plan["environments"],
                  "观察不在冻结的标的、日期、规则或环境内")


def receipts(root, revision, ids):
    """沿选定批次向过去追溯。隔批省略计划也不能借机改写原件。"""
    import quality
    seen, first = set(), defaultdict(dict)
    while revision:
        qe._check(revision not in seen, "监测批次引用成环")
        seen.add(revision)
        item = quality._revision(root, revision)
        for r in item["dataset"]["records"]:
            if r["kind"] in qe.MONITOR_KINDS and r["id"] in ids:
                first[r["id"]][quotes.digest(r)] = item["imported"]
        revision = item["parent"]
    return first


def guard(root, head, rows):
    ids = {r["id"] for r in rows if r["kind"] == "monitor"}
    if not ids or not head:
        return
    submitted = {quotes.digest(r) for r in rows if r["kind"] in qe.MONITOR_KINDS}
    for uid, old in receipts(root, head, ids).items():
        qe._check(old.keys() <= submitted, f"监测计划 {uid} 只能追加。请保留原记录，改口径请另设计划编号")
