"""按可见成分、期末实际持仓和共同报价区间复核风险。所有金额以组合本位币表示。"""
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from math import isclose

import quality_engine as qe


ZERO = Decimal(0)
ONE = Decimal(1)


def _decimal(value):
    return Decimal(str(value)) if value is not None else None


def _number(value):
    return float(value) if value is not None else None


def _ratio(value, total):
    return float(value / total) if total and value is not None else None


def _sum(values):
    total = ZERO
    for value in values:
        if value is None:
            return None
        total += value
    return total


def _returns(rows, symbol, currency):
    """仅用两端都有价格及汇率的相邻结算区间，不跳过缺报日。"""
    result = {}
    last, day = None, ""
    for row in rows:
        price = _decimal(row["prices"].get(symbol))
        rate = ONE if currency == row["base"] else _decimal(row["fx"].get(currency))
        mark = price * rate if price and rate else None
        if last and mark and row["previous"] == day:
            result[row["date"]] = (mark - last) / last
        last, day = mark, row["date"]
    return result


def _pearson(left, right, dates):
    n = len(dates)
    if n < 3:
        return None, "共同有效区间不足 3 个"
    a = [left[d] for d in dates]
    b = [right[d] for d in dates]
    if min(a) == max(a) or min(b) == max(b):
        return None, "至少一侧收益率无波动"
    mean_a, mean_b = sum(a) / n, sum(b) / n
    x, y = [r - mean_a for r in a], [r - mean_b for r in b]
    norm = (sum(v * v for v in x) * sum(v * v for v in y)).sqrt()
    value = sum(u * v for u, v in zip(x, y)) / norm
    return float(max(-ONE, min(ONE, value))), ""

def _correlations(rows, positions):
    series = {p["symbol"]: _returns(rows, p["symbol"], p["currency"]) for p in positions}
    intervals = len(rows) - 1
    pairs = []
    for left, right in combinations(sorted(series), 2):
        a, b = series[left], series[right]
        dates = sorted(a.keys() & b.keys())
        value, reason = _pearson(a, b, dates)
        pairs.append(dict(left=left, right=right, value=value, covered=len(dates), intervals=intervals,
                          coverage=len(dates) / intervals if intervals else None, reason=reason))
    return pairs


def _map_assets(view, positions, warnings):
    """直接持股保留原值，基金按成分切分原值，不额外叠加基金本身。"""
    identities = qe._latest(view, "identity")
    active = defaultdict(list)
    for uid, info in identities.items():
        if info["state"] == "listed":
            active[qe._symbol(info["symbol"])[0]].append(uid)

    parts = []
    for p in positions:
        symbol = p["symbol"]
        weights = {}
        direct, gap = False, ONE
        ids = active[symbol]
        if len(ids) != 1:
            warnings.append(f"{symbol} 无唯一在市身份，按未覆盖处理。")
        elif identities[ids[0]]["asset"] == "stock":
            direct, gap = True, ZERO
            weights[symbol] = ONE
        else:
            fund = qe.lookthrough(view, ids[0])
            warnings.extend(f"{symbol} · {issue}" for issue in fund["issues"])
            gap = _decimal(fund["uncovered"])
            fractions = {k: _decimal(v) for k, v in fund["weights"].items()}
            if fractions:
                # 消除 lookthrough 返回浮点权重的转换尾差，不分摊未披露部分。
                key = max(fractions, key=fractions.get)
                fractions[key] += ONE - gap - sum(fractions.values())
            for key, weight in fractions.items():
                code = qe._symbol(identities[key]["symbol"])[0]
                if len(active[code]) != 1:
                    gap += weight
                    warnings.append(f"{symbol} 成分 {code} 的在市身份不唯一，按未覆盖处理。")
                elif weight > ZERO:
                    weights[code] = weight
        parts.append(dict(symbol=symbol, currency=p["currency"], value=_decimal(p["value"]),
                          direct=direct, weights=weights, gap=gap))
    return parts


def _exposures(parts, nav):
    by_code = defaultdict(list)
    gaps = []
    for part in parts:
        value = part["value"]
        if part["gap"]:
            gaps.append(value * part["gap"] if value is not None else None)
        for code, fraction in part["weights"].items():
            amount = value * fraction if value is not None else None
            by_code[code].append((part["symbol"], part["direct"], amount))

    entries, direct, indirect, overlap = [], [], [], []
    for code, origins in sorted(by_code.items()):
        amounts = [v for _, stock, v in origins if stock]
        via = [v for _, stock, v in origins if not stock]
        direct.extend(amounts)
        indirect.extend(via)
        total = _sum(amounts + via)
        if amounts and via:
            overlap.append(total)
        entries.append(dict(symbol=code, direct=_number(_sum(amounts)), indirect=_number(_sum(via)),
                            total=_number(total), weight=_ratio(total, nav),
                            sources=sorted("直持" if stock else symbol for symbol, stock, _ in origins)))
    entries.sort(key=lambda e: e["total"] if e["total"] is not None else -1, reverse=True)
    return dict(exposures=entries, direct=_number(_sum(direct)), indirect=_number(_sum(indirect)),
                uncovered=_number(_sum(gaps)), overlap=_number(_sum(overlap)))


def _status(actual, cap, mismatch, partial=False):
    if mismatch or actual is None:
        return "待核"
    if cap is None:
        return "未设置"
    # 账面金额和净值已分别转为 JSON 数字，消除两次转换的末位偏差。
    if actual > cap and not isclose(actual, cap, rel_tol=1e-15):
        return "超限"
    return "待核" if partial else "范围内"


def _stress(scenario, parts, cash, nav, coverage, cap, mismatch):
    """先冲击穿透后的证券价格，再按直接持仓的计价币折算。交叉项归入汇率。"""
    price_pnl = fx_pnl = pnl = loss = end = None
    details = []
    overrides, fx = scenario["overrides"], scenario["fx"]
    if nav is None:
        details.append("期末估值不完整，不能计算总压力。")
    else:
        price_pnl = ZERO
        fx_pnl = sum((_decimal(c["value"]) * _decimal(fx.get(c["currency"], 0)) for c in cash), ZERO)
        used = set()
        for part in parts:
            rate = part["gap"] * _decimal(scenario["price"])
            for symbol, weight in part["weights"].items():
                used.add(symbol)
                rate += weight * _decimal(overrides.get(symbol, scenario["price"]))
            moved = part["value"] * rate
            price_pnl += moved
            fx_pnl += (part["value"] + moved) * _decimal(fx.get(part["currency"], 0))
        pnl = price_pnl + fx_pnl
        # 现金多头的价格及汇率下限均为零。全损时不保留转换尾差。
        if isclose(-pnl, nav, rel_tol=1e-15):
            pnl = -nav
        end = nav + pnl
        loss = _ratio(max(-pnl, ZERO), nav)
        if any(p["gap"] for p in parts):
            details.append("未穿透部分按通用价格冲击估算，损失可能偏离实际。")
        if set(overrides) - used:
            details.append("未匹配到底层股票的单独冲击未使用。")
        if not nav:
            details.append("净值为零，无法计算损失比例。")
    if mismatch:
        details.append("请先核对账单差异。")
    return dict(name=scenario["name"], price_pnl=_number(price_pnl), fx_pnl=_number(fx_pnl),
                pnl=_number(pnl), loss=loss, nav=_number(end), coverage=coverage,
                status=_status(loss, cap, mismatch, any(p["gap"] for p in parts)),
                detail="".join(details) or "价格冲击后折算汇率，计入外币现金。")


def _budgets(report, limits, mismatch):
    partial = report["uncovered_ratio"] != 0
    top = next(iter(report["exposures"]), None)
    largest = top["weight"] if top else 0 if report["invested"] == 0 else None
    losses = [x["loss"] for x in report["scenarios"] if x["loss"] is not None]
    worst = max(losses, default=None)
    checks = [
        ("invested", "证券仓位", report["invested"], "证券市值占净值，ETF 只计一次。"),
        ("single", "单一底层标的", largest, "最大已识别敞口为 " + top["symbol"] + "。" if top else "无已识别的底层标的。"),
        ("trade", "动态仓", report["trade"], "按期末仍持有的动态仓份额计。"),
        ("loss", "情景损失", worst, "取所有情景的最大损失比例。" if losses else "未见可计算情景。"),
    ]
    budgets = []
    for key, label, actual, detail in checks:
        cap = limits.get(key)
        incomplete = partial and key in ("single", "loss")
        if mismatch:
            detail = "请先核对账单差异。"
        elif actual is None and key != "loss":
            detail = "无法计算比例，请核对净值、价格、汇率和持仓身份。"
        elif incomplete:
            detail += "穿透不完整，不能确认预算充足。"
        budgets.append(dict(key=key, label=label, actual=actual, limit=cap, detail=detail,
                            status=_status(actual, cap, mismatch, incomplete)))
    return budgets


def analyze(rows, view, book):
    """rows 为同一组合的有序日结行。view 只含已可见身份和成分。book 来自分账归因。"""
    current = rows[-1]
    positions = book["positions"]
    nav = _decimal(book["nav"])
    mismatch = book["reconciliation"] == "mismatch"
    warnings = []
    if mismatch:
        warnings.append("账单与流水不一致。请先对账，暂不确认预算状态。")
    if not nav:
        warnings.append("净值缺失或为零，无法核定仓位及损失比例。")
    parts = _map_assets(view, positions, warnings)
    report = _exposures(parts, nav)
    invested = _sum(p["value"] for p in parts)
    trade = _sum(_decimal(p["value"]) * p["trade_shares"] / p["shares"]
                 if p["value"] is not None else None for p in positions if p["trade_shares"])
    if invested is None:
        coverage, uncovered_ratio = None, None
        warnings.append("部分持仓无法估值，不能确定穿透覆盖率。")
    else:
        gap = _decimal(report["uncovered"])
        uncovered_ratio = _ratio(gap, invested) if invested else 0.0
        coverage = 1 - uncovered_ratio
        if gap:
            warnings.append("部分持仓未穿透，已知敞口未放大。情景对未覆盖部分统一施加通用价格冲击。")
    correlations = _correlations(rows, positions)
    if any(p["value"] is None or p["coverage"] != 1 for p in correlations):
        warnings.append("部分相关系数缺失或区间不全，请核对同一结算区间的价格和汇率。")
    scenarios = [_stress(s, parts, book["cash"], nav, coverage, current["limits"].get("loss"), mismatch)
                 for s in current["scenarios"]]
    report.update(invested=_ratio(invested, nav), trade=_ratio(trade, nav), uncovered_ratio=uncovered_ratio,
                  correlations=correlations, scenarios=scenarios, warnings=list(dict.fromkeys(warnings)))
    report["budgets"] = _budgets(report, current["limits"], mismatch)
    return report
