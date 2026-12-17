"""对已按时点筛选的整表做条件估值。无网络、无写入，不改变买点和仓位。"""
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal
from price_math import per_share
from math import fsum, isfinite
from statistics import median

import quotes
from quality_engine import _instant


PERIOD = {"Q": 0, "YTD": 1, "TTM": 2, "FY": 3}
ANNUAL = ("FY", "TTM")
FIELDS = ("revenue", "net_income", "cfo", "capex", "equity", "ebitda", "fcff",
          "cash", "debt", "minority", "preferred", "shares")
NAMES = ("悲观", "基准", "乐观")


def defaults(style="growth"):
    """界面演示的压力参数。与证券、市场及历史收益无关。"""
    if style not in ("growth", "cycle"):
        raise ValueError("选择成长或周期口径")
    return dict(style=style, years=5, scenarios=[
        dict(growth=-.03, wacc=.12, terminal=.01, pe=10),
        dict(growth=.05, wacc=.10, terminal=.02, pe=16),
        dict(growth=.10, wacc=.08, terminal=.03, pe=22),
    ])


def _assumptions(obj):
    if obj is None:
        return defaults()
    if isinstance(obj, dict) and set(obj) == {"style"}:
        return defaults(obj["style"])
    if not isinstance(obj, dict) or set(obj) != {"style", "years", "scenarios"}:
        raise ValueError("请完整填写估值口径、年数及三组情景")
    if obj["style"] not in ("growth", "cycle"):
        raise ValueError("选择成长或周期口径")
    if type(obj["years"]) is not int or not 1 <= obj["years"] <= 10:
        raise ValueError("显式预测年数须为 1 至 10 的整数")
    if not isinstance(obj["scenarios"], list) or len(obj["scenarios"]) != 3:
        raise ValueError("需要悲观、基准、乐观三组情景")
    limits = {"growth": (-1, 1, "FCFF 增速"), "wacc": (0, 1, "WACC"),
              "terminal": (-1, .10, "永续增速"), "pe": (0, 500, "假设 PE")}
    for name, row in zip(NAMES, obj["scenarios"]):
        if not isinstance(row, dict) or set(row) != set(limits):
            raise ValueError(name + "情景必须含 growth、wacc、terminal、pe 四项")
        for key, (low, high, label) in limits.items():
            if type(row[key]) not in (float, int) or not low < row[key] <= high:
                raise ValueError(f"{name}情景的{label}须大于 {low} 且不超过 {high}，比例用小数")
        if row["wacc"] <= row["terminal"]:
            raise ValueError(name + "情景的 WACC 必须大于永续增速")
    return deepcopy(obj)


def _finite(value):
    if not isfinite(value):
        raise ValueError("估值结果超出计算范围，请核对单位、股数、拆股比例与折现率")
    return value


def amount(row, field):
    if not row or row[field] is None:
        return None
    raw = row[field]
    # 先按十进制统一单位。同一金额用元和百万元表示不应触发虚假修订。
    return raw * row["unit"] if type(raw) is int else _finite(float(Decimal(str(raw)) * row["unit"]))


def _ratio(value, base):
    return _finite(value / base) if value is not None and base is not None and base > 0 else None


def _change(value, previous):
    ratio = _ratio(value, previous)
    return None if ratio is None else ratio - 1


def _matching(a, b):
    return a["standard"] != "other" and all(a[k] == b[k] for k in ("currency", "standard", "scope"))


def _days(a, b):
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def _history(statements):
    """数值还原到货币基本单位和股，比较上年同口径同期，不跨缺口。"""
    groups = {k: [] for k in PERIOD}
    result = []
    for row in statements:
        prior = groups[row["period"]]
        data = {k: row[k] for k in ("date", "period", "currency", "standard", "scope", "known")}
        data.update(unit=1, source_unit=row["unit"], **{k: amount(row, k) for k in FIELDS})
        candidates = []
        for other in reversed(prior):
            delta = _days(row["date"], other["date"])
            if delta > 372:
                break
            if delta >= 358:
                candidates.append(other)
        prev = candidates[0] if len(candidates) == 1 and _matching(candidates[0], row) else {}
        sales, profit = data["revenue"], data["net_income"]
        cfo, capex = data["cfo"], data["capex"]
        fcf = None if cfo is None or capex is None else cfo - capex
        data.update(fcf=fcf, margin=_ratio(profit, sales), cash_conversion=_ratio(cfo, profit),
                    capex_ratio=_ratio(capex, sales), fcf_margin=_ratio(fcf, sales),
                    prior_date=prev.get("date"), revenue_growth=_change(sales, prev.get("revenue")),
                    profit_growth=_change(profit, prev.get("net_income")),
                    cfo_growth=_change(cfo, prev.get("cfo")), capex_growth=_change(capex, prev.get("capex")))
        prior.append(data)
        result.append(data)
    return result


def _normalize(history, blocked):
    result = dict(income=None, margin=None, years=[], reason=blocked)
    if blocked:
        return result
    latest = history[-1]
    if latest["revenue"] is None or latest["revenue"] <= 0:
        return dict(result, reason="最新年度或 TTM 收入缺失或非正")
    sample = []
    for row in reversed(history):
        if row["period"] != "FY":
            continue
        gap = _days((sample[-1] if sample else latest)["date"], row["date"])
        if (not _matching(row, latest) or row["margin"] is None or gap > 372
                or (sample and gap < 358)):
            break
        sample.append(row)
        if len(sample) == 5:
            break
    result["years"] = [row["date"] for row in reversed(sample)]
    if len(sample) < 3:
        return dict(result, reason="不足三个连续可比的 FY 净利率样本")
    margin = median(row["margin"] for row in sample)
    income = _finite(latest["revenue"] * margin)
    return dict(result, margin=margin, income=income, reason="正常化净利润非正" if income <= 0 else "")


def _price(bar, calendar, identity):
    if not bar:
        return None, "估值日缺可见报价，未使用其他日期替代"
    if bar["status"] != "trading":
        return None, "估值日停牌或报价缺失"
    if not calendar:
        return None, "缺估值日交易日历，无法核验收市时间"
    if not calendar["open"]:
        return None, "交易日历显示休市，与报价冲突"
    zone = quotes.zone(identity["market"], date.fromisoformat(bar["date"]))
    end = datetime.fromisoformat(bar["date"] + "T" + calendar["close"]).replace(tzinfo=zone)
    if _instant(bar["known"]) < end:
        return None, "报价可见时间早于当地收市"
    return bar["close"], ""


def _multiple(numerator, denominator, label, reason=""):
    if not reason:
        if denominator is None:
            reason = label + "缺失"
        elif denominator <= 0:
            reason = label + "非正"
        elif numerator is None or numerator <= 0:
            reason = "市值或企业价值缺失或非正"
    return dict(value=None if reason else _ratio(numerator, denominator), reason=reason)


def _dcf(model, rates):
    """先算营业资产价值，再扣净债务和非普通股权益。所有现金流均在年末折现。"""
    result = dict(dcf_value=None, enterprise=None, equity=None, terminal_share=None,
                  terminal_value=None, terminal_pv=None, flows=[], dcf_reason=model["blocked"])
    if result["dcf_reason"]:
        return result
    wacc, growth, g = rates["wacc"], rates["growth"], rates["terminal"]
    if not 0 < wacc <= 1 or not -1 < g <= .10 or wacc <= g:
        return dict(result, dcf_reason="折现率或永续增速越界，或 WACC 不高于永续增速")
    flows = result["flows"]
    fcff = model["anchor"]
    for year in range(1, model["years"] + 1):
        if year > 1 or not model["predicted"]:
            fcff = _finite(fcff * (1 + growth))
        discount = (1 + wacc) ** year
        flows.append(dict(year=year, fcff=fcff, pv=fcff / discount))
    terminal = _finite(fcff * (1 + g) / (wacc - g))
    terminal_pv = terminal / discount
    enterprise = _finite(fsum(r["pv"] for r in flows) + terminal_pv)
    result.update(enterprise=enterprise, terminal_value=terminal, terminal_pv=terminal_pv,
                  terminal_share=_ratio(terminal_pv, enterprise))
    if model["bridge"] is None:
        return dict(result, dcf_reason="缺少净债务或非普通股权益，无法还原股权价值")
    equity = enterprise - model["bridge"]
    result["equity"] = equity
    if equity <= 0:
        return dict(result, dcf_reason="折现后的普通股权益价值非正，不列每股价值")
    if model["shares"] is None:
        return dict(result, dcf_reason="缺少可核股数")
    return dict(result, dcf_value=_ratio(equity, model["shares"]))


def _sensitivity(model, base):
    grid = []
    # 百分点变动用十进制，避免两个理论上相等的利率在边界出现微小正差。
    for step in ("-.01", "0", ".01"):
        wacc = float(Decimal(str(base["wacc"])) + Decimal(step))
        for shift in ("-.005", "0", ".005"):
            g = float(Decimal(str(base["terminal"])) + Decimal(shift))
            cell = _dcf(model, dict(base, wacc=wacc, terminal=g))
            grid.append(dict(wacc=wacc, terminal=g, value=cell["dcf_value"], reason=cell["dcf_reason"]))
    return grid


def _comparability(identity, statement):
    if identity["asset"] != "stock":
        return "ETF 不适用单一企业估值，请先穿透持仓"
    if identity["state"] != "listed":
        return "证券已退市"
    if statement is None:
        return "未见结构化财报，不拼接零散指标"
    if statement["currency"] != identity["currency"]:
        return "财报和证券币种不一致，未做汇率假设"
    if statement["standard"] == "other":
        return "会计准则缺少可比依据"
    if statement["scope"] != "consolidated":
        return "非合并财报，不能与整个上市主体比较"
    return ""


def _model(settings, current, estimate, predicted_issue, common, annual, bridge, shares):
    blocked = common
    anchor, predicted = None, False
    if estimate and predicted_issue:
        blocked = predicted_issue
        source = "最近预测不可比，不替换为其他年份"
    elif estimate and estimate["fcff"] is not None:
        predicted = True
        anchor = amount(estimate, "fcff")
        source = f"用 {estimate['date']} 预测 FCFF 代理第 1 年，以后按情景增速递推"
    else:
        anchor = current.get("fcff")
        blocked = annual
        source = "缺首年预测 FCFF，用最新 FY 或 TTM 的 FCFF 增长一次估算第 1 年"
    if not blocked and (anchor is None or anchor <= 0):
        blocked = ("预测" if predicted else "历史") + " FCFF 缺失或非正，恒定增速模型不适用"
    model = dict(blocked=blocked, anchor=anchor, predicted=predicted, years=settings["years"],
                 bridge=bridge, shares=shares)
    return model, source


def _warnings(view, uid, current, estimate, normalized, scenarios, day):
    if current:
        if _days(day, current["date"]) > 372:
            yield "最新财报期末距估值日超过一年，先核实是否缺报"
        if current["net_income"] is not None and current["net_income"] <= 0:
            yield "当期归母净利润非正，任何改善假设都要结合后续披露复核"
        if current["cash_conversion"] is not None and current["cash_conversion"] < 1:
            yield "经营现金流低于归母净利，核对营运资金和非现金损益。两者的少数股东口径可能不同"
        if current["fcf"] is not None and current["fcf"] < 0:
            yield "经营现金流不足以覆盖资本开支，检查扩产回报与融资压力"
        if current["fcff"] is not None and current["fcff"] <= 0 and estimate and (estimate["fcff"] or 0) > 0:
            yield "DCF 依赖 FCFF 由非正转正，若现金回收或资本开支不及预期，需重估"
        if (current["profit_growth"] is not None and current["profit_growth"] > 0 and
                current["cfo_growth"] is not None and current["cfo_growth"] < 0):
            yield "归母利润上升但经营现金流下降，核查利润能否转为现金"
    if estimate:
        revisions = [r for r in view.get("history", []) if r["kind"] == "estimate"
                     and r["id"] == uid and r["date"] == estimate["date"]]
        if len(revisions) > 1:
            previous = revisions[-2]
            if not _matching(estimate, previous):
                yield "预测修订前后口径不同，不能直接判断上调或下调"
            else:
                for field, label in (("net_income", "归母净利"), ("fcff", "FCFF")):
                    old, new = amount(previous, field), amount(estimate, field)
                    if old is not None and new is not None and old > new:
                        yield f"{estimate['date']} 的{label}预测较上一可见版本下调，复核增长假设"
    if normalized["income"] is not None:
        yield "历史净利率中位数是周期代理，样本未必覆盖完整周期，结构性变化会削弱参考意义"
    if (scenarios[1]["terminal_share"] or 0) > .70:
        yield "基准情景的终值现值占比超过 70%，核对折现率与永续增速敏感性"
    for key in ("pe_value", "dcf_value"):
        levels = [s[key] for s in scenarios]
        if None not in levels and levels != sorted(levels):
            yield "情景估值未按悲观、基准、乐观依次上升，检查参数。保留原序展示"
            break


def analyze(view, identity, day, assumptions=None):
    """输入 quality_engine.snapshot 和 resolve 的结果，仅取本证券与对应市场日历。"""
    settings = _assumptions(assumptions)
    uid = identity["id"]
    rows = [r for r in view["records"] if r["id"] == uid and r["kind"] != "calendar"]
    statements = sorted((r for r in rows if r["kind"] == "statement" and r["date"] <= day),
                        key=lambda r: (r["date"], PERIOD[r["period"]]))
    statement = statements[-1] if statements else None
    history = _history(statements)
    current = history[-1] if history else {}
    estimate = min((r for r in rows if r["kind"] == "estimate" and r["date"] > day),
                   key=lambda r: r["date"], default=None)
    bar = next((r for r in rows if r["kind"] == "bar" and r["date"] == day), None)
    calendar = next((r for r in view["records"] if r["kind"] == "calendar"
                     and r["market"] == identity["market"] and r["date"] == day), None)
    price, price_issue = _price(bar, calendar, identity)
    common = _comparability(identity, statement)
    annual = common
    if not annual and statement["period"] not in ANNUAL:
        annual = "最新报表是单季或年初至今，不将流量直接年化"
    predicted_issue = common
    if not predicted_issue:
        if not estimate:
            predicted_issue = "没有可见的未来 FY 预测"
        elif _days(estimate["date"], day) > 372:
            predicted_issue = "最近预测距估值日超过 372 天，不能代替首年预测"
        elif not _matching(statement, estimate):
            predicted_issue = "预测与财报的币种、准则或合并范围不一致"
    normalized = _normalize(history, annual)

    # 报告日之后可见的拆并股只调股数。原始收盘与期末股数本身保持原值。
    shares = current.get("shares")
    split = 1.0
    if statement:
        for row in rows:
            if (row["kind"] == "action" and row["action"] == "split"
                    and statement["date"] < row["date"] <= day):
                split = _finite(split * row["value"])
    shares = None if shares is None or common else _finite(shares * split)
    if shares is not None and shares <= 0:
        raise ValueError("拆并股后股数须大于零，请复核股本和拆并股比例")
    share_issue = common or ("缺少可核股数" if shares is None else "")
    market_cap = _finite(price * shares) if not (share_issue or price_issue) else None
    net_debt = bridge = ev = None
    if not common and current["debt"] is not None and current["cash"] is not None:
        net_debt = current["debt"] - current["cash"]
        if current["minority"] is not None and current["preferred"] is not None:
            bridge = net_debt + current["minority"] + current["preferred"]
            if market_cap is not None:
                ev = _finite(market_cap + bridge)
    market_issue = share_issue or price_issue
    bridge_issue = common or ("债务、现金、少数股东权益或优先股有缺项" if bridge is None else "")
    forward = amount(estimate, "net_income") if not predicted_issue else None
    metrics = dict(
        pe=_multiple(market_cap, current.get("net_income"), "归母净利润", annual or market_issue),
        pb=_multiple(market_cap, current.get("equity"), "归母普通股净资产", market_issue),
        ps=_multiple(market_cap, current.get("revenue"), "营收", annual or market_issue),
        ev_ebitda=_multiple(ev, current.get("ebitda"), "EBITDA", annual or market_issue or bridge_issue),
        forward_pe=_multiple(market_cap, forward, "预测归母净利润", predicted_issue or market_issue),
        normalized_pe=_multiple(market_cap, normalized["income"], "正常化利润", normalized["reason"] or market_issue),
    )

    if settings["style"] == "cycle":
        income, pe_issue = normalized["income"], normalized["reason"]
        pe_basis = "最近 3 至 5 个连续可比 FY 净利率中位数 × 最新 FY 或 TTM 营收"
    else:
        income, pe_issue = forward, predicted_issue
        pe_basis = "最近未来 FY 的预测归母净利润"
    pe_issue = pe_issue or share_issue
    if not pe_issue and (income is None or income <= 0):
        pe_issue = "情景归母利润缺失或非正"
    model, cash_basis = _model(settings, current, estimate, predicted_issue, common, annual, bridge, shares)
    scenarios = []
    for name, params in zip(NAMES, settings["scenarios"]):
        dcf = _dcf(model, params)
        pe_value = None if pe_issue or not shares or shares<=0 else _finite(per_share(income,shares,params["pe"]))
        reason = "。".join(dict.fromkeys(r for r in (pe_issue, dcf["dcf_reason"]) if r))
        scenarios.append(dict(name=name, income=income, pe_value=pe_value, pe_reason=pe_issue,
                              reason=reason, **dcf))
    sensitivity = _sensitivity(model, settings["scenarios"][1])
    notes = [annual, price_issue, share_issue, bridge_issue, predicted_issue, normalized["reason"],
             model["blocked"]]
    if not calendar:
        notes.append("缺估值日交易日历，无法核验收市时间")
    if shares is not None:
        notes.append("按期末在外股数和已知拆并股估算，增发、回购、潜在稀释需另核")
    if statement and statement.get("reason"):
        notes.append("财报说明 · " + statement["reason"])
    if estimate and estimate.get("reason"):
        notes.append("预测说明 · " + estimate["reason"])
    notes.extend(_warnings(view, uid, current, estimate, normalized, scenarios, day))
    basis = (f"PE 情景取{pe_basis}，乘各情景假设 PE 后除以股数。DCF {cash_basis}，"
             "按整年年末折现，未做财年剩余月份调整。终值用次年 FCFF 除以 WACC 与永续增速之差。"
             "情景参数为研究假设，默认值仅供演示，不代表市场共识。")
    return dict(assumptions=settings, statement=deepcopy(statement), estimate=deepcopy(estimate), bar=deepcopy(bar),
                price=price, shares=shares, split_factor=split, market_cap=market_cap, net_debt=net_debt,
                bridge=bridge, ev=ev, metrics=metrics, history=history, normalized=normalized,
                scenarios=scenarios, sensitivity=sensitivity, basis=basis,
                warnings=list(dict.fromkeys(note for note in notes if note)))
