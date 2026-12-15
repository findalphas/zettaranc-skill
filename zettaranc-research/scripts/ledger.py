"""现金多头账。每笔买入独立建批，只允许按批次核销。"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import re

from casebook import check, iso
from quotes import MARKETS, identity

ZERO = Decimal(0)
UNIT = Decimal("0.000001")
BOOKS = ("core", "trade")
CURRENCIES = {x[1] for x in MARKETS.values()}


def amount(value, positive=False):
    # 金额用十进制字符串传输，避免 JSON 浮点转换。
    check(isinstance(value, str) and re.fullmatch(r"(0|[1-9]\d{0,11})(\.\d{1,6})?", value),
          "金额须为非负十进制字符串，最多六位小数")
    x = Decimal(value)
    check(not positive or x > 0, "金额须为正")
    return x


def quantity(value, minimum=1):
    check(type(value) is int and minimum <= value <= 10**10, "数量须为限定范围内的整数")
    return value


def fields(obj, required, optional=""):
    keys = set(required.split())
    check(isinstance(obj, dict) and keys <= set(obj) <= keys | set(optional.split()), "字段缺失或多余")


def limits(data):
    check(isinstance(data, dict), "限额配置应按币种分组")
    result = {}
    for currency, caps in data.items():
        check(currency in CURRENCIES, "不支持的预算币种")
        fields(caps, "", "budget symbol_pct chain_pct trade_pct")
        result[currency] = {k: amount(v) for k, v in caps.items()}
        check(all(v <= 100 for k, v in result[currency].items() if k.endswith("_pct")), "集中度上限超界")
    return result


def new_lot(e, currency):
    fields(e, "id date type currency symbol book shares price fee basis", "stop days exit_fee budget chain")
    symbol, region, _ = identity(e["symbol"])
    check(symbol == e["symbol"] and MARKETS[region][1] == currency, "代码或币种不符")
    check(e["book"] in BOOKS and e["basis"] in ("raw", "split"), "仓别或成交价格口径错误")
    check("days" not in e or e["book"] == "trade", "仅动态仓使用观察期")
    if "chain" in e:
        check(re.fullmatch(r"[\w-]{1,32}", e["chain"]), "产业链标签错误")
    n, price, fee = quantity(e["shares"]), amount(e["price"], True), amount(e["fee"])
    cost = n * price + fee
    return dict(id=e["id"], symbol=symbol, currency=currency, book=e["book"], basis=e["basis"],
                entry=e["date"], original=n, shares=n, initial_cost=cost, cost=cost,
                unit_cost=cost/n, fees=fee, realized=ZERO, income=ZERO, closed=None,
                stop=amount(e["stop"], True) if "stop" in e else None,
                days=quantity(e["days"]) if "days" in e else None, chain=e.get("chain"),
                exit_fee=amount(e["exit_fee"]) if "exit_fee" in e else None,
                budget=amount(e["budget"]) if "budget" in e else None)


def sell(e, lot):
    fields(e, "id date type currency lot shares price fee")
    n, price, fee = quantity(e["shares"]), amount(e["price"], True), amount(e["fee"])
    check(n <= lot["shares"], "卖出超过批次余额")
    lot["shares"] -= n
    # 每次从原始总成本计算剩余成本，最后一股结清全部尾差。
    left = (lot["initial_cost"] * lot["shares"] / lot["original"]).quantize(UNIT, rounding=ROUND_HALF_UP)
    proceeds = n * price - fee
    lot["realized"] += proceeds - (lot["cost"] - left)
    lot["fees"] += fee
    lot["cost"] = left
    if not lot["shares"]:
        lot["closed"] = e["date"]
    return proceeds


def replay(events, end):
    check(isinstance(events, list), "流水须为数组")
    cash, funding = defaultdict(Decimal), defaultdict(Decimal)
    lots, seen, journal, identities = {}, set(), [], {}
    last = ""
    for i, e in enumerate(events, 1):
        try:
            d = iso(e["date"])
            if d > end:
                continue
            check(last <= d and d == e["date"], "请按交易日及当日成交顺序排列")
            last = d
            ident, action, currency = e["id"], e["type"], e["currency"]
            check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", ident) and ident not in seen,
                  "流水编号无效或重复")
            seen.add(ident)
            check(currency in CURRENCIES, "未知币种")
            lot = None
            if action in ("deposit", "withdraw"):
                fields(e, "id date type currency amount")
                delta = amount(e["amount"], True) * (1 if action == "deposit" else -1)
                funding[currency] += delta
            elif action == "buy":
                lot = new_lot(e, currency)
                key = lot["basis"], lot["chain"]
                check(identities.setdefault(lot["symbol"], key) == key, "同一证券的口径或产业链不一致")
                lots[ident] = lot
                delta = -lot["cost"]
            else:
                check(action in ("sell", "dividend"), "未知流水类型")
                lot = lots.get(e["lot"])
                check(lot and currency == lot["currency"], "批次不存在或币种不符")
                if action == "sell":
                    delta = sell(e, lot)
                else:
                    fields(e, "id date type currency lot amount")
                    delta = amount(e["amount"], True)
                    lot["income"] += delta
            cash[currency] += delta
            check(cash[currency] >= 0, "该币种现金不足")
            journal.append(dict(date=d, id=ident, type=action, currency=currency, delta=delta,
                                balance=cash[currency], lot=lot["id"] if lot else None,
                                remaining=lot["shares"] if lot else None,
                                remaining_cost=lot["cost"] if lot else None,
                                realized_to_date=lot["realized"] if lot else None))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"流水第 {i} 行校验失败，{exc}") from exc
    check(journal, "截止日内没有流水")
    return lots, cash, funding, journal


def reconcile(statement, end, cash, lots):
    if statement is None:
        return dict(status="unchecked", differences=[])
    fields(statement, "date cash shares")
    check(statement["date"] == end, "对账单须与截止日相同")
    expected = {}
    for currency, value in statement["cash"].items():
        check(currency in CURRENCIES, "对账单币种不符")
        expected[currency] = amount(value)
    balances = defaultdict(int)
    for lot in lots.values():
        balances[lot["symbol"]] += lot["shares"]
    positions = {}
    for symbol, value in statement["shares"].items():
        check(identity(symbol)[0] == symbol, "对账单代码须规范化")
        positions[symbol] = quantity(value, 0)
    diffs = []
    for kind, ours, theirs in (("cash", cash, expected), ("shares", balances, positions)):
        for key in sorted(set(ours) | set(theirs)):
            actual = ours.get(key, 0)
            target = theirs.get(key, 0)
            if actual != target or (kind == "cash" and key not in theirs):
                diffs.append(dict(item=kind, key=key, ledger=actual, statement=theirs.get(key),
                                  difference=actual-target if key in theirs or kind == "shares" else None))
    return dict(status="mismatch" if diffs else "matched", differences=diffs)
