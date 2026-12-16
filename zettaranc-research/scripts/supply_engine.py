"""同一厂商、同一产品的月度量价、库存和压力测试。输入须先经质量中心按截点取版。"""
from copy import deepcopy
from decimal import Decimal, localcontext
from math import isfinite

from quality_engine import SUPPLY, _supply


FIELDS = tuple(SUPPLY.split())
NAMES = ("价跌量增", "量价齐跌")
DIMENSIONS = (("spec", "规格"), ("volume_unit", "数量单位"), ("currency", "币种"))


def defaults():
    """两种压力假设，供对照演示；不代表对下一期的预测。"""
    return [dict(price=-.2, volume=.3, cost=0), dict(price=-.2, volume=-.1, cost=0)]


def _settings(assumptions):
    if assumptions is None:
        return defaults()
    if not isinstance(assumptions, list) or len(assumptions) != 2:
        raise ValueError("请分别填写价跌量增、量价齐跌两组假设")
    for i, row in enumerate(assumptions):
        if not isinstance(row, dict) or set(row) != {"price", "volume", "cost"}:
            raise ValueError("每组假设仅含 price、volume、cost 三项")
        if not all(type(x) in (int, float) for x in row.values()):
            raise ValueError("价格、出货量和单位成本的变化须用小数表示")
        if not -1 < row["price"] < 0:
            raise ValueError("两组售价变化须大于 -100% 且小于 0%")
        if not -1 <= row["cost"] <= 10:
            raise ValueError("单位成本变化须在 -100% 至 1000% 之间")
        if i == 0 and not 0 < row["volume"] <= 10:
            raise ValueError("价跌量增的出货增幅须大于 0% 且不超过 1000%")
        if i == 1 and not -1 <= row["volume"] < 0:
            raise ValueError("量价齐跌的出货变化须在 -100% 至 0% 之间，不能为零")
    return deepcopy(assumptions)


def _series(rows):
    if not isinstance(rows, (list, tuple)):
        raise ValueError("需要同一厂商、同一产品的月度记录")
    required = {"date", "product", "id", "spec", "volume_unit", "currency", *FIELDS}
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") != "supply" or not required <= row.keys():
            raise ValueError("供需记录字段不完整或类型错误")
        _supply(row)
        if (row["id"], row["product"]) != (rows[0]["id"], rows[0]["product"]):
            raise ValueError("不能把不同厂商或不同产品拼接成同一条时间序列")
    if len({r["date"] for r in rows}) != len(rows):
        raise ValueError("同月存在重复版本，请先按资料截止时间选择当时可见的整表")
    return deepcopy(sorted(rows, key=lambda r: r["date"]))


def _month(row):
    return int(row["date"][:4]) * 12 + int(row["date"][5:7])


def _gap(previous, latest):
    if not latest:
        return "未见该产品的供需月报"
    if not previous:
        return "只有一期月报，缺少上月对照"
    if _month(latest) - _month(previous) != 1:
        return "供需月份不连续，未跨缺口计算环比"
    mismatch = [label for key, label in DIMENSIONS if latest[key] != previous[key]]
    return "、".join(mismatch) + "变化，不能直接比较" if mismatch else ""


def _lead_check(history):
    """只在连续且可比的三个月间计数，末月没有下一期时不把它记成未跟跌。"""
    counts = dict(eligible=0, drops=0, followed=0, flat=0, rose=0)
    for a, b, c in zip(history, history[1:], history[2:]):
        if _gap(a, b) or _gap(b, c) or None in (a["spot"], b["spot"], b["contract"], c["contract"]):
            continue
        counts["eligible"] += 1
        if a["spot"] > b["spot"]:
            counts["drops"] += 1
            if b["contract"] > c["contract"]:
                counts["followed"] += 1
            elif b["contract"] == c["contract"]:
                counts["flat"] += 1
            else:
                counts["rose"] += 1
    return counts


def _decimal(x):
    return Decimal(str(x)) if x is not None else None


def _number(x):
    if x is None:
        return None
    value = float(x)
    if not isfinite(value) or (x and value == 0):
        raise ValueError("供需计算超出数值范围，请核对价格、成本和数量单位")
    return value


def _ratio(x, base):
    return x / base if x is not None and base is not None and base > 0 else None


def _change(x, base):
    if x is None or base is None or base <= 0:
        return None
    return (x - base) / base


def _amounts(price, volume, cost):
    revenue = None if None in (price, volume) else price * volume
    profit = None if revenue is None or cost is None else (price - cost) * volume
    return dict(revenue=revenue, gross_profit=profit, margin=_ratio(profit, revenue))


def _point(row):
    data = {k: _decimal(row[k]) if row else None for k in FIELDS}
    data.update(_amounts(data["asp"], data["shipments"], data["unit_cost"]))
    data.update(spot_premium=_change(data["spot"], data["contract"]),
                inventory_months=_ratio(data["inventory"], data["shipments"]))
    return data


def _bridge(old, new):
    """收入变化 = 原量 × 价差 + 原价 × 量差 + 价差 × 量差。"""
    if old["revenue"] is None or new["revenue"] is None:
        return dict(price=None, volume=None, interaction=None, total=None)
    dp, dq = new["asp"] - old["asp"], new["shipments"] - old["shipments"]
    return dict(price=_number(dp * old["shipments"]), volume=_number(dq * old["asp"]),
                interaction=_number(dp * dq), total=_number(new["revenue"] - old["revenue"]))


def _stress(current, params, name):
    def move(field, key):
        base = current[field]
        return None if base is None else base * (1 + _decimal(params[key]))

    price, volume, cost = move("asp", "price"), move("shipments", "volume"), move("unit_cost", "cost")
    data = _amounts(price, volume, cost)
    reason = []
    if price is None:
        reason.append("缺实际均价，未以现货或合约价代替")
    if volume is None:
        reason.append("缺实际出货量")
    elif current["shipments"] == 0:
        reason.append("原出货为零，收入和毛利额缺少正基数")
    if cost is None:
        reason.append("缺单位成本，毛利额和毛利率停算")
    if volume == 0:
        reason.append("情景出货为零，毛利率无定义")
    shortfall = None
    if None not in (volume, current["capacity"], current["inventory"]):
        shortfall = max(Decimal(0), volume - current["capacity"] - current["inventory"])
        if shortfall:
            reason.append("情景出货超过本月产能与期末库存之和，若下月产能不变且没有外部供货，数量假设难以成立")
    revenue_threshold = gross_threshold = None
    if current["revenue"] is not None and current["revenue"] > 0:
        revenue_threshold = _change(current["asp"], price)
        if cost is not None:
            if current["gross_profit"] <= 0:
                reason.append("原毛利额非正，毛利额变化率和保毛利门槛停算")
            elif price <= cost:
                reason.append("情景单位毛利非正，单靠增加出货量无法保住原正毛利额")
            else:
                gross_threshold = _change(current["asp"] - current["unit_cost"], price - cost)
    data.update(asp=price, shipments=volume, unit_cost=cost, supply_shortfall=shortfall,
                revenue_change=_change(data["revenue"], current["revenue"]),
                profit_change=_change(data["gross_profit"], current["gross_profit"]),
                break_even_volume=revenue_threshold, gross_break_even_volume=gross_threshold)
    return dict(name=name, reason="。".join(reason), **{k: _number(v) for k, v in data.items()})


def _direction(x):
    return "上升" if x > 0 else ("下降" if x < 0 else "持平")


def _observations(current, changes, gap, lead):
    signals, warnings = [], []
    if gap:
        warnings.append(gap)
    if lead["eligible"]:
        signals.append(f"连续可比的三个月窗口共 {lead['eligible']} 个，现货下跌 {lead['drops']} 次，"
                       f"其中次月合约跌 {lead['followed']} 次、平 {lead['flat']} 次、升 {lead['rose']} 次")
        warnings.append("窗口可能重叠，按本截点可见的修订值统计，只作描述，不能推定现货变化导致次月合约变化")
    else:
        warnings.append("缺少连续可比的三个月报价，不能检验现货下跌后次月合约是否跟跌")

    spot, contract = changes["spot"], changes["contract"]
    price, volume = changes["asp"], changes["shipments"]
    if None not in (spot, contract):
        signals.append(f"本月现货价{_direction(spot)}，合约价{_direction(contract)}")
        if spot < 0 <= contract:
            warnings.append("本月合约尚未跟跌。若续约价和实际均价继续持稳，现货下跌传导至收入的判断需重估")
        elif spot < 0 and contract < 0:
            warnings.append("两种报价同月下跌不代表存在先后关系，须另核厂商实际售价和合同重定价时点")
    elif not gap:
        warnings.append("现货或合约价格缺项，不能比较两种报价的变化方向")
    if None not in (price, volume):
        signals.append(f"实际均价{_direction(price)}，出货量{_direction(volume)}，"
                       f"按均价乘出货量估算的产品收入{_direction(changes['revenue'])}")
        if price < 0 and volume > 0:
            warnings.append("价跌量增也可能来自集中备货或产品组合变化，若后续库存上升且出货转弱，需重估需求弹性")
        elif price < 0 and volume < 0:
            warnings.append("量价齐跌削弱了增量抵消降价的解释，若后续出货回升且库存下降，需复核下行是否持续")
    elif not gap:
        warnings.append("实际均价或出货量缺项、前期出货为零时，不判定量价组合")
    inv, capacity, capex = changes["inventory"], changes["capacity"], changes["capex"]
    if inv is not None:
        signals.append(f"期末库存{_direction(inv)}，库存月数按期末库存除当月出货量估算")
        if inv > 0 and volume is not None and volume <= 0:
            warnings.append("库存增加而出货未增长，供给紧张的判断需要下游消化数据支持")
        if inv < 0 and volume is not None and volume > 0:
            warnings.append("出货增长且库存下降，需求持续转弱的判断需复核渠道是否补库")
    if capacity is not None and capex is not None:
        signals.append(f"月产能{_direction(capacity)}，资本开支{_direction(capex)}")
    if capex is not None and capex > 0:
        warnings.append("资本开支增加并不等于当期有效产能增加，需核实投产时点、良率和产品切换")
    if capacity is not None and volume is not None and capacity > max(volume, 0):
        warnings.append("产能增速超过出货增速，若新增供应不能被吸收，需重估稀缺性")
    if current["gross_profit"] is not None and current["gross_profit"] <= 0:
        warnings.append("按实际均价和单位成本计算的产品毛利额非正，放量未必改善利润")
    if changes["revenue"] is not None and changes["gross_profit"] is not None:
        if changes["revenue"] >= 0 and changes["gross_profit"] < 0:
            warnings.append("产品收入未降而毛利额下降，增量不足以抵消单位毛利压缩")
    return signals, warnings


def analyze(rows, assumptions=None):
    """按截点可见的单一产品月报计算。金额用原币，数量用行内基础单位，所有比例均为小数。"""
    params = _settings(assumptions)
    history = _series(rows)
    latest = history[-1] if history else None
    previous = history[-2] if len(history) > 1 else None
    gap = _gap(previous, latest)
    if gap:
        previous = None
    lead = _lead_check(history)
    with localcontext() as ctx:
        ctx.prec = 48
        old, current = _point(previous), _point(latest)
        changes = {k: _change(current[k], old[k]) for k in (*FIELDS, "revenue", "gross_profit")}
        signals, warnings = _observations(current, changes, gap, lead)
        if latest and latest.get("reason"):
            warnings.append("当月资料说明 · " + latest["reason"])
        if previous and previous.get("reason"):
            warnings.append("上月资料说明 · " + previous["reason"])
        if old["gross_profit"] is not None and old["gross_profit"] <= 0:
            warnings.append("上月毛利额非正，毛利额环比不适用")
        if latest and current["shipments"] == 0:
            warnings.append("当月无出货，库存月数与毛利率留空")
        if latest:
            warnings.append("产品收入和毛利额按售价、出货和单位成本估算，不能代替公司净利润、现金流或股东回报")
        scenarios = [_stress(current, p, name) for p, name in zip(params, NAMES)]
        return dict(history=history, latest=latest, previous=previous, comparable=not gap,
                    comparison_reason=gap, assumptions=params, scenarios=scenarios, lead_check=lead,
                    bridge=_bridge(old, current), signals=signals, warnings=warnings,
                    changes={k: _number(v) for k, v in changes.items()},
                    **{k: _number(current[k]) for k in ("revenue", "gross_profit", "margin",
                                                        "inventory_months", "spot_premium")})
