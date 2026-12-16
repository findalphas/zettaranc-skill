"""多币种现金多头账。用期末外部现金流约定复原净值，以七项本位币金额核对损益。"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
import math

from casebook import check
import ledger


ZERO = Decimal(0)
ONE = Decimal(1)
# 本币金额与汇率各至多六位小数。基准收益率可能无限循环，只舍入基准金额。
UNIT = Decimal("1e-12")
PARTS = ("benchmark", "allocation", "selection", "fx", "timing", "fees", "income")


def _json(obj):
    if isinstance(obj, Decimal):
        value = float(obj)
        check(math.isfinite(value) and (value != 0 or not obj), "折算结果超过可显示范围，请核对汇率与现金流")
        return value
    if isinstance(obj, dict):
        return {key: _json(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_json(value) for value in obj]
    return obj


def _events(rows):
    """上游已按时间选版。任何一期整体缺失都不能假定为无交易。"""
    check(rows, "没有可见的日结资料")
    events, last = [], ""
    for row in rows:
        day = row["date"]
        check(row.get("id") == rows[0].get("id") and row["base"] == rows[0]["base"],
              "不可混合不同账簿或本位币")
        check(day > last and row["previous"] == last,
              f"{day} 日结不连续，请补齐上期记录并核对前期日期")
        batch = row["events"]
        check(isinstance(batch, list), day + " 流水须为数组")
        for event in batch:
            check(isinstance(event, dict) and isinstance(event.get("date"), str)
                  and last < event["date"] <= day, day + " 流水日期须晚于上期并不晚于本期")
        if not last:
            check(batch and all(e.get("type") == "deposit" for e in batch), "首期须仅含入金，用于建立期初净值")
        events.extend(batch)
        last = day
    return events


def _total(values):
    result = ZERO
    for value in values:
        if value is None:
            return None
        result += value
    return result


def _missing(issues, label, items):
    if items:
        names = "、".join(sorted(items)[:5])
        suffix = f" 等 {len(items)} 项" if len(items) > 5 else ""
        issues.append(f"{label}缺失，请核对 {names}{suffix}。")


def _money(amount, rate):
    return ZERO if not amount else amount * rate if rate is not None else None


def _mark(row, cash, holdings, issues):
    prices, rates = ({k: ledger.amount(v, True) for k, v in row[key].items() if v is not None}
                     for key in ("prices", "fx"))
    base = row["base"]
    check(base not in row["fx"] or rates.get(base) == ONE, "本位币的折算汇率必须为 1")
    rates[base] = ONE
    # 同一证券的不同批次只形成一条直接持仓，动态仓股数另列。
    shares, trade, currencies = defaultdict(int), defaultdict(int), {}
    for lot in holdings.values():
        symbol = lot["symbol"]
        shares[symbol] += lot["shares"]
        currencies[symbol] = lot["currency"]
        if lot["book"] == "trade":
            trade[symbol] += lot["shares"]
    positions = []
    for symbol, qty in sorted(shares.items()):
        ccy = currencies[symbol]
        price, fx = prices.get(symbol), rates.get(ccy)
        value = _money(qty * price, fx) if price is not None else None
        positions.append(dict(symbol=symbol, currency=ccy, shares=qty, trade_shares=trade[symbol],
                              price=price, fx=fx, value=value))
    money = [dict(currency=c, amount=v, fx=rates.get(c), value=_money(v, rates.get(c)))
             for c, v in sorted(cash.items())]
    cash_value = _total(x["value"] for x in money)
    invested = _total(x["value"] for x in positions)
    nav = _total([cash_value, invested])
    _missing(issues, "持仓收盘价", shares.keys() - prices.keys())
    _missing(issues, "估值汇率", (set(currencies.values()) | {c for c in cash if cash[c]}) - rates.keys())
    return dict(positions=positions, cash=money, invested_value=invested, cash_value=cash_value,
                nav=nav, prices=prices, rates=rates)


def _flow(row, rates):
    # 正数为外部入金，负数为外部出金。股息和买卖现金流不计入。
    return _total(_money((1 if e["type"] == "deposit" else -1) * ledger.amount(e["amount"]),
                         rates.get(e["currency"])) for e in row["events"] if e["type"] in ("deposit", "withdraw"))


def _bridge(parts, pnl):
    total = sum(parts.values(), ZERO)
    check(pnl == total, "七项归因与净值变动不平，请检查价格、汇率及流水")
    return dict(parts, total=total, residual=pnl - total)


def _split(prior, closing, row, lots, pnl, issues):
    """固定期初持股。价格变化按期初汇率，价格与汇率的交叉项计入汇兑。"""
    prices, rates = closing["prices"], closing["rates"]
    held = prior["positions"]
    trades = {lots[e.get("lot", e["id"])]["symbol"] for e in row["events"] if e["type"] in ("buy", "sell")}
    no_quote = ({x["symbol"] for x in held} | trades) - prices.keys()
    required_fx = ({x["currency"] for x in held} | {x["currency"] for x in prior["cash"] if x["amount"]}
                   | {e["currency"] for e in row["events"]})
    no_fx = required_fx - rates.keys()
    _missing(issues, "已售证券归因收盘价", no_quote - {x["symbol"] for x in closing["positions"]})
    _missing(issues, "归因汇率", no_fx)
    if closing["benchmark_name"] != prior["benchmark_name"]:
        issues.append("基准口径变化，不能跨期拆分。")
        return None
    if prior["benchmark"] is None or closing["benchmark"] is None:
        issues.append("缺少基准点位，不能计算本期归因。")
        return None
    if no_quote or no_fx or pnl is None:
        return None

    change = closing["benchmark"] - prior["benchmark"]

    def target(amount):
        return (amount * change / prior["benchmark"]).quantize(UNIT, rounding=ROUND_HALF_UP)

    benchmark, invested = target(prior["nav"]), target(prior["invested_value"])
    fx = sum((x["amount"] * (rates[x["currency"]] - x["fx"]) for x in prior["cash"] if x["amount"]), ZERO)
    price_move = ZERO
    for item in held:
        mark = prices[item["symbol"]]
        price_move += item["shares"] * (mark - item["price"]) * item["fx"]
        fx += item["shares"] * mark * (rates[item["currency"]] - item["fx"])
    fees = timing = income = ZERO
    for event in row["events"]:
        fx_today = rates[event["currency"]]
        if event["type"] == "dividend":
            income += ledger.amount(event["amount"]) * fx_today
        elif event["type"] in ("buy", "sell"):
            sym = lots[event.get("lot", event["id"])]["symbol"]
            qty = event["shares"] if event["type"] == "buy" else -event["shares"]
            timing += qty * (prices[sym] - ledger.amount(event["price"])) * fx_today
            fees -= ledger.amount(event["fee"]) * fx_today
    return _bridge(dict(benchmark=benchmark, allocation=invested - benchmark, selection=price_move - invested,
                        fx=fx, timing=timing, fees=fees, income=income), pnl)


def _analyze(rows):
    lots, _, _, journal = ledger.replay(_events(rows), rows[-1]["date"])
    # 只用最终批次的静态属性。数量、现金均取当时的核销记录，不能回填最终余量。
    entries = iter(journal)
    cash, holdings, history, warnings = {}, {}, [], []
    funding = ZERO
    index = peak = ONE
    maximum = ZERO
    prior = None
    for row in rows:
        day, issues = row["date"], []
        for _ in row["events"]:
            entry = next(entries)
            cash[entry["currency"]] = entry["balance"]
            key = entry["lot"]
            if key and entry["remaining"]:
                lot = lots[key]
                holdings[key] = dict(symbol=lot["symbol"], currency=lot["currency"],
                                     book=lot["book"], shares=entry["remaining"])
            elif key:
                holdings.pop(key, None)
        audit = ledger.reconcile(row.get("statement"), day, cash, holdings)
        if audit["status"] == "mismatch":
            issues.append("对账不符，保留账面估值，暂停涉及该期的收益率及归因。")
        closing = _mark(row, cash, holdings, issues)
        closing.update(benchmark_name=row["benchmark_name"], reconciliation=audit["status"],
                       benchmark=ledger.amount(row["benchmark"], True) if row["benchmark"] is not None else None)
        nav = closing["nav"]
        flow = _flow(row, closing["rates"])
        if flow is None:
            issues.append("出入金缺汇率，累计净入金无法核实。")
        funding = _total([funding, flow])
        pnl = interval = parts = drawdown = None
        if prior is None:
            if nav is None or audit["status"] == "mismatch":
                index = None
        else:
            if prior["nav"] is None:
                issues.append("上期净值不可用。")
            elif nav is not None and flow is not None:
                pnl = nav - flow - prior["nav"]
            if prior["reconciliation"] == "mismatch":
                issues.append("上期对账不符，暂停该区间的收益率及归因。")
            elif audit["status"] != "mismatch":
                parts = _split(prior, closing, row, lots, pnl, issues)
                if pnl is not None:
                    if prior["nav"] > 0 and pnl >= -prior["nav"]:
                        interval = pnl / prior["nav"]
                    else:
                        issues.append("上期净值为零或剔除净流后为负，须增加估值截点核实收益率。")
            # 区间收益在缺口之后仍可独立核对，但不能重新定基后拼接全段。
            if index and interval is not None:
                index = index * (nav - flow) / prior["nav"]
            else:
                if index == ZERO:
                    issues.append("前期调整后净值归零，全段收益链不能续接。")
                index = None
        if index is not None:
            peak = max(peak, index)
            drawdown = index / peak - ONE
            maximum = min(maximum, drawdown)
        history.append(dict(date=day, nav=nav, flow=flow, pnl=pnl, period_return=interval, index=index,
                            drawdown=drawdown, attribution=parts, issues=issues,
                            reconciliation=audit["status"], differences=audit["differences"]))
        warnings.extend(day + "　" + issue for issue in issues)
        prior = closing

    intervals = len(rows) - 1
    covered = [x["attribution"] for x in history if x["attribution"] is not None]
    pnl = nav - funding if nav is not None and funding is not None else None
    totals = None
    if intervals and len(covered) == intervals:
        totals = _bridge({k: sum(x[k] for x in covered) for k in PARTS}, pnl)
    linked = intervals and index is not None
    result = {k: closing[k] for k in ("nav", "cash_value", "invested_value", "positions", "cash")}
    return dict(result, base=rows[-1]["base"], funding=funding, pnl=pnl,
                total_return=index - ONE if linked else None, max_drawdown=maximum if linked else None,
                intervals=intervals, covered=len(covered), coverage=Decimal(len(covered)) / intervals if intervals else None,
                reconciliation=audit["status"], differences=audit["differences"],
                history=history, attribution=totals, warnings=warnings)


def analyze(rows):
    """rows 为质量中心同一账簿按观测日升序的可见末版，每期只含新增流水。"""
    with localcontext() as ctx:
        ctx.prec = 80
        return _json(_analyze(rows))
