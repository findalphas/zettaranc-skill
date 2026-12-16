"""离线数据质量。按生效日期、首次可用时刻和可选的本机采集时刻重建截面。"""
from calendar import monthrange
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
import re
import unicodedata

import quotes


MARKETS = {k: v[:2] for k, v in quotes.MARKETS.items()}
COMMON = {"kind", "id", "date", "known", "source"}
OPTIONAL = {"reason", "collected", "license"}
ESTIMATE = "revenue net_income fcff"
STATEMENT = ESTIMATE + " equity cfo capex ebitda cash debt minority preferred shares"
FINANCE = "currency unit standard scope "
SUPPLY = "spot contract asp shipments inventory capacity capex unit_cost"
INSTRUMENTS = ("prepayment", "expansion", "contract", "warrant", "financing")
EVENT_CATEGORIES = ("announcement", "news", "earnings", "call", "policy", "contract", "financing")
MACRO_METRICS = ("rate", "fx", "credit", "liquidity", "risk")
PANEL_KINDS = ("macro", "exposure")
MONITOR_KINDS = ("monitor", "observation", "trackbar")
NON_SECURITIES = (*PANEL_KINDS, *MONITOR_KINDS, "account")
BEIJING = timezone(timedelta(hours=8))
FIELDS = {
    "identity": "symbol market currency name aliases state asset",
    "bar": "close adjusted status",
    "action": "action value",
    "financial": "metric value currency",
    "statement": FINANCE + "period " + STATEMENT,
    "estimate": FINANCE + ESTIMATE,
    "supply": "product spec currency volume_unit " + SUPPLY,
    "commitment": "deal customer product instrument status currency amount new_shares strike terms",
    "event": "event role category headline detail metric unit actual direction related",
    "expectation": "event metric unit value",
    "universe": "members",
    "tape": "method currency turnover net_flow band_low band_high holders",
    "monitor": "start split end schedule benchmarks universe rules environments basis cost_bps min_count min_coverage decay",
    "observation": "symbol rule environment triggered",
    "trackbar": "symbol open high low close",
    "account": "previous base fx prices benchmark_name benchmark events statement limits scenarios",
    "macro": "metric name unit direction value max_age release",
    "exposure": "members",
    "calendar": "market open close timezone",
    "holding": "members",
    "flow": "subscription redemption currency",
}
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
                   r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)")


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _string(s, label, length=128):
    _check(isinstance(s, str) and 0 < len(s) <= length and s == s.strip()
           and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", s), label + "为空、超长或含非法字符")
    return s


def _id(s, label="证券 ID"):
    _check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", _string(s, label)), label + " 格式错误")


def _day(value):
    _check(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
           "日期须为 YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("无效的日历日期") from exc


def _instant(value):
    _check(isinstance(value, str) and STAMP.fullmatch(value), "时刻须为带时区的 ISO 时间")
    # 兼容 Python 3.9 对小数秒长度与 UTC 后缀的要求。
    value = re.sub(r"\.([0-9]+)", lambda m: "." + m[1].ljust(6, "0"), value)
    try:
        return quotes.instant(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError("无效的时刻或时区") from exc


def event_local(market, known):
    """事件用交易所当地的自然日。美股切换日 02:00 前沿用前一日时差。"""
    _check(isinstance(market, str) and market in MARKETS, "事件所属市场无效")
    stamp = known if isinstance(known, datetime) else _instant(known)
    _check(stamp.utcoffset() is not None, "事件时刻须带时区")
    try:
        utc = stamp.astimezone(timezone.utc)
        day = utc.date()
        zone = quotes.zone(market, day)
        if market == "US" and day.month in (3, 11):
            prior = quotes.zone(market, day - timedelta(days=1))
            if zone != prior and utc < datetime.combine(day, datetime.min.time(), prior) + timedelta(hours=2):
                zone = prior
        return utc.astimezone(zone)
    except OverflowError as exc:
        raise ValueError("事件时间超出当地日历范围") from exc


def _number(x, label, *, positive=False, nonnegative=False):
    _check(type(x) in (int, float) and -1e100 < x < 1e100 and math.isfinite(x), label + "须为有限数值")
    if positive:
        _check(x > 0, label + "须大于零")
    if nonnegative:
        _check(x >= 0, label + "不能为负")


def _norm(text):
    return unicodedata.normalize("NFKC", text).strip().casefold()


def _symbol(symbol):
    return quotes.identity(symbol)[:2]


def _identity(row):
    region = row["market"]
    _check(isinstance(region, str) and region in MARKETS, "不支持此市场")
    _check(_symbol(_string(row["symbol"], "证券代码"))[1] == region, "证券代码与市场不符")
    _check(row["currency"] == MARKETS[region][1], "证券币种与市场不符")
    _check(row["asset"] in ("stock", "etf"), "证券类别无效")
    _check(row["state"] in ("listed", "delisted"), "上市状态无效")
    _string(row["name"], "证券名称")
    aliases = row["aliases"]
    _check(isinstance(aliases, list) and len(aliases) <= 100, "别名须为列表，最多 100 项")
    _check(len({_norm(_string(a, "证券别名")) for a in aliases}) == len(aliases), "证券别名重复")


def _bar(row):
    status = row["status"]
    _check(status in ("trading", "suspended", "missing"), "报价状态无效")
    if status == "trading":
        _number(row["close"], "原始收盘价", positive=True)
        if row["adjusted"] is not None:
            _number(row["adjusted"], "复权收盘价", positive=True)
        else:
            _check("reason" in row, "缺复权价须说明原因")
        for name in ("open", "high", "low"):
            if name in row:
                _number(row[name], name, positive=True)
        bounds = [row["close"], row.get("open", row["close"])]
        _check(row.get("low", min(bounds)) <= min(bounds)
               and row.get("high", max(bounds)) >= max(bounds), "原始高低价与开收盘价不符")
    else:
        _check("reason" in row, "停牌或缺报价须说明原因")
        _check(all(row.get(k) is None for k in ("close", "adjusted", "open", "high", "low"))
               and row.get("volume") in (None, 0), "停牌或缺报价不得填价格或虚构成交量")
    if "volume" in row and (status == "trading" or row["volume"] is not None):
        _number(row["volume"], "成交量", nonnegative=True)


def _holding(row):
    members = row["members"]
    _check(isinstance(members, list) and (members or "reason" in row), "成分须为列表，空表须说明原因")
    seen, weight = set(), Decimal(0)
    for member in members:
        _check(isinstance(member, dict) and set(member) == {"id", "weight"}, "成分字段错误")
        _id(member["id"])
        _check(member["id"] not in seen, "同一成分表中证券 ID 重复")
        seen.add(member["id"])
        _number(member["weight"], "成分权重", nonnegative=True)
        weight += Decimal(str(member["weight"]))
    _check(weight <= 1, "成分权重之和不能超过 1，请使用小数比例")


def _universe(row):
    members = row["members"]
    _check(isinstance(members, list) and (members or "reason" in row), "样本池须为列表，空池须注明原因")
    seen = set()
    for member in members:
        _check(isinstance(member, dict) and set(member) == {"id", "sector"}, "样本池成员须提供编号与板块")
        _id(member["id"])
        _string(member["sector"], "板块名")
        _check(member["id"] not in seen, "同一份样本池内证券编号不能重复")
        seen.add(member["id"])


def _tape(row):
    _string(row["method"], "资金与筹码统计口径")
    _check(re.fullmatch(r"[A-Z]{3}", _string(row["currency"], "币种")), "请使用三位大写币种代码")
    for field in ("turnover", "net_flow", "band_low", "band_high", "holders"):
        if row[field] is None:
            _check("reason" in row, field + " 缺失须说明原因")
        else:
            _number(row[field], field, positive=field in ("band_low", "band_high", "holders"),
                    nonnegative=field == "turnover")
    if row["turnover"] is not None and row["net_flow"] is not None:
        _check(abs(row["net_flow"]) <= row["turnover"], "样本净流量绝对值不能超过当日成交额")
    low, high = row["band_low"], row["band_high"]
    _check((low is None) == (high is None), "筹码区间原始价格的上下沿须成对提供")
    _check(low is None or low <= high, "筹码区间原始价格的下沿不能高于上沿")
    _check(row["holders"] is None or type(row["holders"]) is int, "股东户数必须为正整数")


def _calendar(row):
    market, closing = row["market"], row["close"]
    opening = row.get("start")
    _check(market == row["id"] and market in MARKETS, "日历 ID 与市场不符")
    _check(row["timezone"] == MARKETS[market][0], "日历时区与市场不符")
    _check(type(row["open"]) is bool, "开市状态须为布尔值")
    if row["open"]:
        clock = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
        _check(isinstance(closing, str) and re.fullmatch(clock, closing),
               "收市时刻须为交易所当地时间 HH:MM")
        if "start" in row:
            _check(isinstance(opening, str) and re.fullmatch(clock, opening) and opening < closing,
                   "开市时刻须为交易所当地时间 HH:MM 且早于收市")
    else:
        _check(opening in (None, "") and closing in (None, ""), "休市日不应指定开市或收市时刻")


def _event_key(value):
    _check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", _string(value, "事件编号")),
           "事件编号格式错误")


def _event(row):
    _event_key(row["event"])
    _string(row["metric"], "事件指标")
    _string(row["unit"], "事件单位", 64)
    if row["kind"] == "expectation":
        if row["value"] is None:
            _check("reason" in row, "预期缺失须说明原因")
        else:
            _number(row["value"], "预期值")
        return
    _check(row["role"] in ("release", "repost", "revision", "withdrawn"), "事件来源类型无效")
    _check(row["category"] in EVENT_CATEGORIES, "事件类别无效")
    _check(row["direction"] in ("higher", "lower", "neutral"), "指标方向无效")
    _string(row["headline"], "事件标题", 256)
    _string(row["detail"], "事件内容", 2048)
    if row["actual"] is not None:
        _number(row["actual"], "实际值")
    links = row["related"]
    _check(isinstance(links, list) and len(links) <= 100, "关联事件须为最多 100 项的数组")
    for event in links:
        _event_key(event)
    _check(row["event"] not in links and len(links) == len(set(links)), "关联事件不能重复或指向自身")


def _finance(row):
    """一条记录代表整张报表或整版预测。修订中的缺项不能沿用前值。"""
    actual = row["kind"] == "statement"
    if actual:
        _check(row["period"] in ("FY", "TTM", "Q", "YTD"), "报告期类型须为 FY、TTM、Q 或 YTD")
    _check(re.fullmatch(r"[A-Z]{3}", _string(row["currency"], "币种")), "请使用三位大写币种代码")
    _check(type(row["unit"]) is int and row["unit"] in (1, 1000, 10000, 1000000, 100000000),
           "金额与股数使用相同的单位倍数，须为 1、1000、10000、1000000 或 100000000")
    _check(row["standard"] in ("US-GAAP", "IFRS", "CAS", "other"), "请检查财务准则")
    _check(row["scope"] in ("consolidated", "standalone"), "财务范围须为 consolidated 或 standalone")
    for field in (STATEMENT if actual else ESTIMATE).split():
        if row[field] is None:
            _check("reason" in row, field + " 缺失须说明原因")
        else:
            _number(row[field], field, positive=field == "shares",
                    nonnegative=field in ("capex", "cash", "debt", "preferred"))


def _supply(row):
    end = _day(row["date"])
    _check(end.day == monthrange(end.year, end.month)[1], "供需月报的日期须为月末")
    _check(row["product"] in ("DRAM", "NAND", "HBM"), "存储产品须为 DRAM、NAND 或 HBM")
    _string(row["spec"], "产品规格")
    _string(row["volume_unit"], "数量基础单位", 32)
    for field in SUPPLY.split():
        if row[field] is None:
            _check("reason" in row, field + " 缺失须说明原因")
        else:
            price = field in ("spot", "contract", "asp")
            _number(row[field], field, positive=price, nonnegative=not price)


def _commitment(row):
    if row["status"] == "paid":
        _check(row["known"][:10] >= row["date"], "实付状态不得早于付款日，预告付款请用拟议或签署状态")
    _check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", _string(row["deal"], "交易编号")),
           "交易编号的格式不正确")
    _string(row["customer"], "客户或出资方")
    _string(row["product"], "产品")
    _string(row["terms"], "条款", 1024)
    instrument = row["instrument"]
    _check(instrument in INSTRUMENTS, "客户承诺或融资类型不受支持")
    _check(row["status"] in ("proposed", "signed", "paid", "cancelled", "expired"), "交易状态不受支持")
    _check(instrument == "warrant" or row["strike"] is None, "行权价仅适用于认股权证，请分开登记")
    _check(instrument in ("warrant", "financing") or row["new_shares"] is None,
           "潜在新增股数仅适用于认股权证和融资，请分开登记")
    for field in ("amount", "new_shares", "strike"):
        if row[field] is not None:
            _number(row[field], field, nonnegative=True)
    _check(row["status"] != "paid" or row["amount"] != 0, "实付金额须大于零，未披露请用 null")


def _macro(row):
    _check(row["metric"] in MACRO_METRICS, "宏观指标须为 rate、fx、credit、liquidity 或 risk")
    _string(row["name"], "宏观指标名称")
    _string(row["unit"], "宏观指标单位", 32)
    _check(type(row["direction"]) is int and row["direction"] in (-1, 1), "指标方向须为整数 -1 或 1")
    _check(type(row["max_age"]) is int and 1 <= row["max_age"] <= 366, "有效天数须为 1 至 366 的整数")
    # 原始时区的日期与观测日比较。不同版本的先后顺序另按 UTC 计算。
    _check(row["known"][:10] >= row["date"], "宏观指标的披露不能早于当地观测日")
    release = row["release"]
    _check(release in ("first", "revision", "withdrawn"), "宏观披露须标为首发、修订或撤回")
    _check(release == "first" or "reason" in row, "修订或撤回须说明原因")
    _check(release != "withdrawn" or row["value"] is None, "撤回的宏观指标须将数值置为 null")
    if row["value"] is None:
        _check("reason" in row, "宏观指标缺失须说明原因")
    else:
        _number(row["value"], "宏观指标数值")


def _exposure(row):
    members = row["members"]
    _check(isinstance(members, list) and len(members) <= 40 and (members or "reason" in row),
           "暴露表须为至多 40 项的列表，空表须说明原因")
    seen = set()
    for m in members:
        _check(isinstance(m, dict) and set(m) == {"market", "style", "sector", "weights", "thesis"},
               "暴露表每项须含市场、风格、行业、方向及研究假设")
        _check(isinstance(m["market"], str) and m["market"] in MARKETS, "暴露表市场不受支持")
        key = (m["market"], _norm(_string(m["style"], "风格")), _norm(_string(m["sector"], "行业")))
        _check(key not in seen, "同一暴露表中市场、风格与行业组合重复")
        seen.add(key)
        _string(m["thesis"], "研究假设", 512)
        weights = m["weights"]
        _check(isinstance(weights, dict) and set(weights) == set(MACRO_METRICS),
               "须逐一填写五项宏观指标的暴露方向")
        _check(all(type(x) is int and x in (-1, 0, 1) for x in weights.values()),
               "暴露方向须为整数 -1、0 或 1")


def _validate_row(row):
    _check(isinstance(row, dict) and COMMON <= row.keys(), "缺少编号、日期、时刻、来源或类型")
    kind = _string(row["kind"], "记录类型")
    _check(kind in FIELDS, "未知记录类型")
    required = COMMON | set(FIELDS[kind].split())
    allowed = required | OPTIONAL
    if kind == "bar":
        allowed.update(("open", "high", "low", "volume"))
    elif kind == "calendar":
        allowed.add("start")
    _check(required <= row.keys() <= allowed, kind + " 字段缺失或存在未识别字段")
    _id(row["id"], "组合编号" if kind == "account" else "宏观面板编号" if kind in PANEL_KINDS else "证券 ID")
    _day(row["date"])
    known = _instant(row["known"])
    _string(row["source"], "资料来源", 1024)
    if "collected" in row:
        _check(_instant(row["collected"]) >= known, "采集时刻不能早于首次可用时刻")
    for key in ("reason", "license"):
        if key in row:
            _string(row[key], key, 512)
    if kind == "identity":
        _identity(row)
    elif kind == "bar":
        _bar(row)
    elif kind == "calendar":
        _calendar(row)
    elif kind in ("event", "expectation"):
        _event(row)
    elif kind == "holding":
        _holding(row)
    elif kind == "universe":
        _universe(row)
    elif kind == "tape":
        _tape(row)
    elif kind in MONITOR_KINDS:
        import monitor_data
        monitor_data.validate(row)
    elif kind == "account":
        import account_data
        account_data.validate(row)
    elif kind == "macro":
        _macro(row)
    elif kind == "exposure":
        _exposure(row)
    elif kind in ("statement", "estimate"):
        _finance(row)
    elif kind in ("supply", "commitment"):
        _check(re.fullmatch(r"[A-Z]{3}", _string(row["currency"], "币种")), "请使用三位大写币种代码")
        if kind == "supply":
            _supply(row)
        else:
            _commitment(row)
    elif kind == "action":
        _check(row["action"] in ("split", "dividend"), "公司行动须为拆并股或分红")
        _number(row["value"], "公司行动数值", positive=True)
    else:
        _check(re.fullmatch(r"[A-Z]{3}", _string(row["currency"], "币种")), "请使用三位大写币种代码")
        if kind == "financial":
            _string(row["metric"], "财务指标")
        for key in (("value",) if kind == "financial" else ("subscription", "redemption")):
            if row[key] is None:
                _check("reason" in row, "数值缺失须说明原因")
            else:
                _number(row[key], key, nonnegative=kind == "flow")
    return known


def _key(row):
    if row["kind"] in MONITOR_KINDS:
        return row["kind"], row["id"], row["date"], row.get("symbol", ""), row.get("rule", "")
    if row["kind"] in ("event", "expectation"):
        # 同一事件跨日追踪。转载单列，不覆盖正式披露；相同时刻不同渠道可分别留痕。
        channel = row["source"] if row.get("role") == "repost" else ""
        return row["kind"], row["id"], row["event"], channel
    if row["kind"] in ("supply", "commitment"):
        # 规格调整是一次整月修订。交易的状态变更另记生效日，同日修订保留原编号。
        return row["kind"], row["id"], row["date"], row.get("deal", row["product"])
    # 同一天可以同时有年报、单季和滚动十二个月；预测按目标年度跟踪修订。
    dimension = row.get("metric", row.get("action", row.get("period", "")))
    return row["kind"], row["id"], row["date"], _norm(dimension)


def validate(dataset):
    """只验证原始行。相同自然键以 UTC 时刻区分修订，不依赖导入顺序。"""
    _check(isinstance(dataset, dict) and set(dataset) == {"schema", "records"}
           and type(dataset["schema"]) is int and dataset["schema"] == 1
           and isinstance(dataset["records"], list), "数据集须为 schema=1 和 records 数组")
    observed, identities, deals, releases = set(), {}, {}, {}
    definitions, firsts, panels = {}, {}, set()
    books = {}
    sessions = defaultdict(list)
    for i, row in enumerate(dataset["records"], 1):
        try:
            known = _validate_row(row)
            key = (_key(row), known)
            _check(key not in observed, "同一记录的可用时刻重复或冲突")
            observed.add(key)
            if row["kind"] == "account":
                check_base = books.setdefault(row["id"], row["base"])
                _check(check_base == row["base"], "同一组合不得切换本位币")
            if row["kind"] in PANEL_KINDS:
                panels.add(row["id"])
            if row["kind"] == "macro":
                ref = key[0]
                definition = tuple(row[k] for k in ("name", "unit", "direction", "max_age"))
                _check(definitions.setdefault(ref, definition) == definition, "同日同项修订不得更换指标口径")
                if row["release"] == "first":
                    _check(ref not in firsts, "同日同项只能有一次首发")
                    firsts[ref] = known
            if row["kind"] == "calendar":
                sessions[row["market"], row["date"]].append((known, row))
            if row["kind"] == "identity":
                info = (row["market"], row["asset"])
                _check(identities.setdefault(row["id"], info) == info, "同一证券 ID 不得跨市场或变更品种")
            if row["kind"] == "commitment":
                ref = row["id"], row["deal"]
                pair = row["instrument"], _norm(row["customer"])
                _check(deals.setdefault(ref, pair) == pair, "同一供应商的交易编号不得变更客户或交易类型")
            if row.get("role") == "release":
                ref = row["id"], row["event"]
                _check(ref not in releases, "同一证券和事件只能有一次首发，后续请标为转载、修订或撤回")
                releases[ref] = known
        except ValueError as exc:
            raise ValueError(f"第 {i} 条 · {exc}") from exc
    monitors = [r for r in dataset["records"] if r["kind"] in MONITOR_KINDS]
    monitor_ids = {r["id"] for r in monitors}
    if monitors:
        import monitor_data
        monitor_data.check_links(monitors)
    for i, row in enumerate(dataset["records"], 1):
        if row["kind"] in MONITOR_KINDS:
            continue
        _check(row["id"] not in monitor_ids, f"第 {i} 条 · 监测编号不能与其他资料共用")
        if row["kind"] == "calendar":
            continue
        if row["kind"] == "account":
            continue
        _check(row["id"] not in books, f"第 {i} 条 · 组合编号不能与证券或宏观面板共用")
        if row["kind"] in PANEL_KINDS:
            if row["kind"] == "macro" and row["release"] != "first":
                first = firsts.get(_key(row))
                _check(first is None or _instant(row["known"]) > first, f"第 {i} 条 · 修订或撤回须晚于首发")
            continue
        _check(row["id"] not in panels, f"第 {i} 条 · 宏观面板编号不能与证券编号共用")
        if row["kind"] in ("universe", "tape"):
            _check(row["id"] in identities, f"第 {i} 条 · 缺样本池基准或资金资料所属证券的身份")
            market, asset = identities[row["id"]]
            if row["kind"] == "universe":
                _check(asset == "etf", f"第 {i} 条 · 样本池基准须为 ETF")
                # 可保留尚无身份的成员。分析时显式计入分母并标记覆盖缺口。
                for member in row["members"]:
                    info = identities.get(member["id"])
                    _check(info is None or info == (market, "stock"), f"第 {i} 条 · 样本池只接受同市场股票")
            else:
                _check(asset == "stock", f"第 {i} 条 · 资金与筹码记录须属于股票")
                _check(row["currency"] == MARKETS[market][1], f"第 {i} 条 · 成交额币种与证券不符")
                known = _instant(row["known"])
                local = event_local(market, known)
                _check(local.date().isoformat() >= row["date"], f"第 {i} 条 · 资金与筹码资料早于当地交易日")
                # 后续日历修订不应倒推早期版本无效，只用该记录公布时已知的日历校验。
                earlier = (entry for entry in sessions[market, row["date"]] if entry[0] <= known)
                session = max(earlier, default=(None, None))[1]
                if session:
                    _check(session["open"], f"第 {i} 条 · 休市日不能录入当日资金与筹码")
                    close = datetime.fromisoformat(row["date"] + "T" + session["close"])
                    _check(known >= close.replace(tzinfo=quotes.zone(market, close.date())),
                           f"第 {i} 条 · 资金与筹码日表不能早于当地收市")
            continue
        if row["kind"] in ("event", "expectation"):
            _check(row["id"] in identities, f"第 {i} 条 · 请先提供证券身份以核验事件的交易所日期")
            known = _instant(row["known"])
            local = event_local(identities[row["id"]][0], known)
            _check(local.date().isoformat() == row["date"], f"第 {i} 条 · 事件与预期的日期须为本版公布的交易所当地日期")
            first = releases.get((row["id"], row["event"]))
            if first and row.get("role") == "repost":
                _check(known >= first, f"第 {i} 条 · 转载时刻不能早于正式首发")
            if first and row.get("role") in ("revision", "withdrawn"):
                _check(known > first, f"第 {i} 条 · 修订和撤回应晚于正式首发")
            continue
        if row["id"] not in identities:
            if row["kind"] == "supply":
                _check(row["known"][:10] >= row["date"], f"第 {i} 条 · 供需月报的披露不能早于月末")
            if row["kind"] == "statement":
                # 未知市场时退至原始披露时区，避免接受显然早于报告期末的实际值。
                _check(row["known"][:10] > row["date"], f"第 {i} 条 · 财报不得在报告期结束前公开")
            continue  # 分批导入时允许缺身份，按截点在诊断中揭示。
        market, asset = identities[row["id"]]
        if row["kind"] in ("supply", "commitment"):
            _check(asset == "stock", f"第 {i} 条 · 厂商供需及合约记录仅适用于股票，基金请穿透到成分")
        if row["kind"] == "supply":
            end = _day(row["date"])
            _check(_instant(row["known"]).astimezone(quotes.zone(market, end)).date() >= end,
                   f"第 {i} 条 · 供需月报的披露不能早于当地月末")
        if row["kind"] in ("statement", "estimate"):
            _check(asset == "stock", f"第 {i} 条 · 企业财报和盈利预测仅适用于股票")
        if row["kind"] == "statement":
            end = _day(row["date"])
            _check(_instant(row["known"]).astimezone(quotes.zone(market, end)).date() > end,
                   f"第 {i} 条 · 财报首次可用时刻须晚于交易所当地报告期末")
        if row["kind"] in ("holding", "flow"):
            _check(asset == "etf", f"第 {i} 条 · 只有 ETF 可登记成分与申赎")
        if row["kind"] == "flow":
            _check(row["currency"] == MARKETS[market][1], f"第 {i} 条 · 申赎币种与基金币种不符")
        if row["kind"] == "bar" and row["status"] == "trading":
            day = _day(row["date"])
            zone = quotes.zone(market, day)
            _check(_instant(row["known"]) >= datetime.combine(day, datetime.min.time(), zone),
                   f"第 {i} 条 · 行情可用时刻早于当地交易日")
    return dataset


def _latest(view, kind):
    # records 已按生效日期排序，因此只取每个 ID 最后一项。
    return {r["id"]: r for r in view["records"] if r["kind"] == kind}


def _issues(view):
    identities = _latest(view, "identity")
    sessions = {(r["market"], r["date"]): r for r in view["records"] if r["kind"] == "calendar"}
    seen, active, gaps = {}, {}, defaultdict(list)
    releases = {(r["id"], r["event"]) for r in view["history"] if r.get("role") == "release"}
    for item in identities.values():
        if item["state"] == "delisted":
            yield item["id"] + " 已退市，历史记录仅供复核"
        else:
            key = _symbol(item["symbol"])[0]
            if key in active:
                yield key + " 对应多个在市证券 ID，请核实"
            active[key] = item["id"]
    for row in view["records"]:
        uid, kind, day = row["id"], row["kind"], row["date"]
        if row.get("reason") and kind != "observation":
            yield f"{uid} {day} · {row['reason']}"
        if kind == "calendar":
            continue
        if kind in NON_SECURITIES:
            if kind == "macro" and not row["first_known"]:
                yield f"{uid} {day} {row['name']} 缺当时可见的首发，不能用修订或撤回代替"
            continue
        if kind == "identity":
            seen[uid] = row
            continue
        if kind == "event" and (uid, row["event"]) not in releases:
            yield f"{uid} {row['event']} 缺当时可见的正式首发，不能用转载或更正代替"
        identity = seen.get(uid)
        if not identity:
            yield f"{uid} {day} 缺当时可用的证券身份"
            continue
        if kind in ("financial", "statement", "estimate") and row["currency"] != identity["currency"]:
            source = "预测" if kind == "estimate" else "财报"
            yield f"{uid} {day} {source}与证券币种不同，未换算"
        if kind == "universe":
            missing = [m["id"] for m in row["members"] if m["id"] not in seen or seen[m["id"]]["state"] != "listed"]
            if missing:
                yield f"{uid} {day} 样本池有 {len(missing)} 个成员缺生效日在市身份，请核实覆盖范围"
        if kind == "tape":
            session = sessions.get((identity["market"], day))
            if identity["state"] != "listed":
                yield f"{uid} {day} 缺在市身份，资金与筹码待核"
            if not session or not session["open"]:
                yield f"{uid} {day} 缺可核开市日历，资金与筹码待核"
            else:
                close = datetime.fromisoformat(day + "T" + session["close"])
                if _instant(row["known"]) < close.replace(tzinfo=quotes.zone(identity["market"], close.date())):
                    yield f"{uid} {day} 资金与筹码早于当前可见的收市时刻"
        if kind != "bar" or row["status"] != "trading":
            continue
        if identity["state"] == "delisted":
            yield f"{uid} {day} 退市状态与成交报价冲突"
        market = identity["market"]
        session = sessions.get((market, day))
        if not session:
            gaps[market].append(day)
        elif not session["open"]:
            yield f"{uid} {day} 休市记录与成交报价冲突"
        else:
            local_day = _day(day)
            zone = quotes.zone(market, local_day)
            closing = datetime.fromisoformat(day + "T" + session["close"]).replace(tzinfo=zone)
            if _instant(row["known"]) < closing:
                yield f"{uid} {day} 收盘报价时间早于可见日历收市时刻，须核实"
    for market, days in gaps.items():
        yield f"{market} 缺 {len(set(days))} 个报价日的可见交易日历，最早 {min(days)}"


def snapshot(dataset, day, at, strict=False, *, local_estimates=False):
    """截至交易日且当时已知的每个自然键一条。严格模式另要求当时已采集。"""
    validate(dataset)
    if type(day) is date:
        day = day.isoformat()
    _day(day)
    if isinstance(at, datetime):
        at = at.isoformat()
    limit = _instant(at)
    _check(type(strict) is bool, "严格模式须为布尔值")
    _check(type(local_estimates) is bool, "预测当地日选项须为布尔值")
    versions, history = {}, []

    def available(r):
        known = _instant(r["known"])
        if known > limit or (strict and ("collected" not in r or _instant(r["collected"]) > limit)):
            return False
        # 预测的 date 指未来目标期。默认沿用北京发布日，当地日须等可见身份确定后再筛。
        if r["kind"] == "estimate":
            return local_estimates or known.astimezone(BEIJING).date().isoformat() <= day
        if r["kind"] == "commitment":
            return r["date"] <= min(day, limit.astimezone(BEIJING).date().isoformat())
        return r["date"] <= day

    visible = [r for r in dataset["records"] if available(r)]
    if local_estimates:
        # 不用未来才可见的身份决定市场。先按当地发布日截断，再按自然键选版。
        markets = {r["id"]: r["market"] for r in visible if r["kind"] == "identity"}
        visible = [r for r in visible if r["kind"] != "estimate" or
                   (r["id"] in markets and event_local(markets[r["id"]], r["known"]).date().isoformat() <= day)]
    for source in sorted(visible, key=lambda r: (_instant(r["known"]), _key(r))):
        key = _key(source)
        previous = versions.get(key)
        # 只有修订可见时，首发时间仍未知。版本号只计该截点可见的记录。
        initial = source["known"] if source.get("release", "first") == "first" else None
        row = dict(deepcopy(source), sha256=quotes.digest(source),
                   version=previous["version"] + 1 if previous else 1,
                   first_known=previous["first_known"] if previous else initial,
                   previous_known=previous["known"] if previous else None)
        versions[key] = row
        history.append(row)
    records = sorted(versions.values(), key=lambda r: (r["date"], r["kind"] != "identity",
                                                      _instant(r["known"]), _key(r)))
    view = dict(records=records, history=history)
    view["issues"] = list(dict.fromkeys(_issues(view)))
    if not records:
        view["issues"].append("该截点没有可见且已采集的记录" if strict else "该截点没有可见记录")
    return view


def resolve(view, query):
    """稳定 ID 精确匹配优先。只使用截点可见的当前身份和明确列出的别名。"""
    rows = _latest(view, "identity")
    _check(isinstance(query, str) and query.strip(), "请输入证券 ID、代码、名称或别名")
    query = query.strip()
    if query in rows:
        return rows[query]
    try:
        ticker = _symbol(query)[0]
    except ValueError:
        ticker = None
    needle = _norm(query)
    matches = [r for r in rows.values()
               if ticker == _symbol(r["symbol"])[0]
               or needle in {_norm(s) for s in [r["name"], r["id"], *r["aliases"]]}]
    _check(matches, "截点内找不到该证券身份")
    _check(len(matches) == 1, "匹配到多个证券，请改用稳定证券 ID")
    return matches[0]


def lookthrough(view, uid):
    """仅使用每只基金在截点可见的最后一份整表。未识别或未披露部分保留空缺。"""
    identities, holdings = _latest(view, "identity"), _latest(view, "holding")
    weights, issues, cycles = defaultdict(Decimal), {}, set()
    visits = 0

    def add(key, fraction, path):
        nonlocal visits
        if not fraction:
            return
        item = identities.get(key)
        visits += 1
        if visits > 100000 or len(path) > 40:
            issues["穿透层级或分支过多，未展开部分按未覆盖处理"] = None
        elif key in path:
            if key not in cycles:
                issues["成分循环 " + " → ".join((*path, key))] = None
                cycles.add(key)
        elif item is None:
            issues[key + " 缺当时可见的证券身份"] = None
        elif item["state"] == "delisted":
            issues[key + " 已退市，列为未覆盖"] = None
        elif item["asset"] == "stock":
            weights[key] += fraction
        elif key not in holdings or not holdings[key]["members"]:
            issues[key + " 缺当时可见的成分表"] = None
        else:
            total = Decimal(0)
            for member in holdings[key]["members"]:
                share = Decimal(str(member["weight"]))
                total += share
                add(member["id"], fraction * share, (*path, key))
                if visits > 100000:
                    return
            if total < 1:
                issues[key + " 权重未满 100%，未披露部分不摊回其他成分"] = None

    add(uid, Decimal(1), ())
    covered = sum(weights.values(), Decimal(0))
    return dict(weights={k: float(v) for k, v in sorted(weights.items())},
                uncovered=float(max(Decimal(0), 1-covered)), issues=list(issues))
