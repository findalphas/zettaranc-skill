"""组合估值批次的输入约定。整行按披露时刻修订，持仓和余额由流水独立重算。"""
import re

from casebook import check
import ledger
import quality_engine as qe


def _symbol(value):
    check(isinstance(value, str) and qe._symbol(value)[0] == value, "请使用规范证券代码，例如 0001.HK")


def _currency(currency):
    check(isinstance(currency, str) and currency in ledger.CURRENCIES, "组合币种不受支持")


def _rates(table, label, *, prices=False):
    check(isinstance(table, dict) and len(table) <= 40, label + "须为至多 40 项的对象")
    for key, value in table.items():
        (_symbol if prices else _currency)(key)
        qe._number(value, label)
        check(-1 <= value <= 10, label + "请填小数冲击，范围为 -1 至 10")


def _event(event):
    check(isinstance(event, dict) and {"id", "type", "currency", "date"} <= event.keys(), "缺流水公共字段")
    action = event["type"]
    _currency(event["currency"])
    for key in ("id", "lot"):
        if key in event:
            check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", qe._string(event[key], "流水批次编号")),
                  "流水批次编号不规范")
    if action == "buy":
        _symbol(event.get("symbol"))
        if "chain" in event:
            qe._string(event["chain"], "产业链标签")
        ledger.new_lot(event, event["currency"])
    elif action == "sell":
        ledger.fields(event, "id date type currency lot shares price fee")
        ledger.quantity(event["shares"])
        ledger.amount(event["price"], True)
        ledger.amount(event["fee"])
    else:
        check(action in ("deposit", "withdraw", "dividend"), "未知流水类型")
        ledger.fields(event, "id date type currency amount" + (" lot" if action == "dividend" else ""))
        ledger.amount(event["amount"], True)


def validate(row):
    day, base, previous = row["date"], row["base"], row["previous"]
    _currency(base)
    check(row["known"][:10] >= day, "组合估值时间不能早于估值日")
    if previous != "":
        check(qe._day(previous) < qe._day(day), "前一估值日须早于本期")
    events = row["events"]
    check(isinstance(events, list) and len(events) <= 5000, "每期须提供流水数组，最多 5000 条")
    seen, last = set(), previous
    for event in events:
        _event(event)
        qe._day(event["date"])
        check(previous < event["date"] <= day and last <= event["date"], "流水日期超出区间或顺序错误")
        check(event["id"] not in seen, "流水编号重复")
        seen.add(event["id"])
        last = event["date"]
    check(previous or (events and all(e["type"] == "deposit" for e in events)), "首期只能包含入金")
    for key, label in (("fx", "汇率"), ("prices", "估值价格")):
        table = row[key]
        check(isinstance(table, dict) and len(table) <= 40, label + "须为至多 40 项的对象")
        for name, value in table.items():
            (_currency if key == "fx" else _symbol)(name)
            if value is None:
                check("reason" in row, label + "缺失须注明原因")
            else:
                ledger.amount(value, True)
    check(ledger.amount(row["fx"].get(base, "1")) == 1, "本位币的汇率须为 1")
    qe._string(row["benchmark_name"], "基准名称")
    if row["benchmark"] is None:
        check("reason" in row, "缺基准点位须说明原因")
    else:
        ledger.amount(row["benchmark"], True)
    stmt = row["statement"]
    if stmt is not None:
        ledger.fields(stmt, "date cash shares")
        check(stmt["date"] == day and isinstance(stmt["cash"], dict) and isinstance(stmt["shares"], dict),
              "对账单须同日并提供现金、股数表")
        for currency, value in stmt["cash"].items():
            _currency(currency)
            ledger.amount(value)
        check(len(stmt["shares"]) <= 40, "对账单最多 40 种证券")
        for symbol, value in stmt["shares"].items():
            _symbol(symbol)
            ledger.quantity(value, 0)
    ledger.fields(row["limits"], "", "invested single trade loss")
    for value in row["limits"].values():
        qe._number(value, "仓位与风险上限", nonnegative=True)
        check(value <= 1, "预算上限使用 0 到 1 的比例")
    scenarios = row["scenarios"]
    check(isinstance(scenarios, list) and len(scenarios) <= 12, "情景须为至多 12 项的列表")
    labels = set()
    for s in scenarios:
        ledger.fields(s, "name price overrides fx")
        key = qe._norm(qe._string(s["name"], "情景名", 64))
        check(key not in labels, "情景名称重复")
        labels.add(key)
        qe._number(s["price"], "统一价格冲击")
        check(-1 <= s["price"] <= 10, "统一价格冲击使用 -1 至 10 的小数")
        _rates(s["overrides"], "成分价格冲击", prices=True)
        _rates(s["fx"], "汇率冲击")
        check(s["fx"].get(base, 0) == 0, "本位币不能对自身设置汇率冲击")


def check_window(rows):
    check(0 < len(rows) <= 366, "每个组合最多支持 366 个估值截面")
    events = [e for row in rows for e in row["events"]]
    check(len(events) <= 5000, "组合可见流水超过 5000 条")
    symbols = {e["symbol"] for e in events if e["type"] == "buy"}
    check(len(symbols) <= 40, "查询区间内最多支持 40 种成交证券")
    return symbols
