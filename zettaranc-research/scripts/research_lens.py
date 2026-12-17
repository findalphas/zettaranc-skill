"""长期配置与动态交易分别取证。方向、反证、限制不能互相抵销。"""

from datetime import date
from casebook import check
import engine
from decision_policy import quality_label
from paper_engine import exact
from price_math import decimal_value, price_product, per_share
from research_inputs import number


def fmt(x, suffix=""):
    return "缺" if x is None else f"{x:.2f}"+suffix


def _cycle(price, volume, stock):
    if None in (price, volume, stock) or price <= -100:
        return "证据不足"
    if price > 0 and volume > 0:
        return "扩张" if stock <= 0 else "扩张伴随累库"
    if price < 0 and volume < 0:
        return "收缩" if stock >= 0 else "收缩去库"
    if price < 0 < volume and stock < 0:
        return "降价去库"
    if price >= 0 > volume and stock > 0:
        return "量缩累库"
    return "分化待核"


def _growth(now, then):
    return 100*(now/then-1) if now is not None and then and then > 0 else None


def industry(s, a):
    product = a.get("product") or ("DRAM" if s.get("demo", True) else "other")
    check(product in ("DRAM","HBM","NAND","other"), "请选择产品类别")
    label = "所选行业" if product == "other" else product
    if s.get("asset")=="etf":
        return dict(stage="基金待穿透", history=[], summary="先查当期成分和未覆盖权重。",
                    counter="单一公司的量价、库存和盈利不能直接替代整只基金。", revenue_change=None)
    rows = sorted((r for r in s["evidence"] if r["kind"] == "supply" and r["product"] == product),
                  key=lambda r:r["date"])
    if rows and (date.fromisoformat(s["day"])-date.fromisoformat(rows[-1]["date"])).days > 62:
        return dict(stage="证据不足", history=[], summary="最近供需月报已超过 62 天。",
                    counter="补充可比新月报后再判断周期。", revenue_change=None)
    history = []
    for p, q in zip(rows, rows[1:]):
        month = lambda d: int(d[:4])*12 + int(d[5:7])
        if (month(q["date"]) != month(p["date"])+1 or
                (p["spec"],p["currency"],p["volume_unit"]) != (q["spec"],q["currency"],q["volume_unit"])):
            history = []
            continue
        changes = [_growth(q[k],p[k]) for k in ("asp","shipments","inventory")]
        history.append(dict(start=p["date"],end=q["date"],stage=_cycle(*changes),changes=changes))
    if not history and s["mode"] in ("live","csv","kr_public","global215"):
        changes = [number(a.get(k),k,-100,10000) for k in ("asp","volume","inventory")]
        if any(x is not None for x in changes):
            history.append(dict(start="手录",end="情景",stage=_cycle(*changes),changes=changes))
    changes = history[-1]["changes"] if history else [None]*3
    stage = history[-1]["stage"] if history else "证据不足"
    transition = " → ".join(v["stage"] for v in history[-4:]) or stage
    effect = None if None in changes[:2] else (1+changes[0]/100)*(1+changes[1]/100)*100-100
    text = (f"{label} · {transition}。均价、出货、库存依次变化 " +
            " / ".join(fmt(x,"%") for x in changes) + f"。量价推算收入变化 {fmt(effect,'%')}。")
    counter = "需要同规格连续两期均价、出货和库存。量价无法替代成本、竞争和现金流。"
    if history:
        text += f" 最近区间 {history[-1]['start']} 至 {history[-1]['end']}。"
    if changes[0] is not None and changes[0] <= -100:
        counter += " 均价降至零或更低，需核对是否停产或口径错误，无法作为有效降价。"
    if changes[0] == 0:
        counter += " 均价持平，不能据此判断降价。"
    if changes[2] == 0:
        counter += " 库存持平，不能据此判断去库。"
    if changes[0] is not None and -100 < changes[0] < 0:
        text += f" 若均价下跌，保收入需出货增加 {100/(1+changes[0]/100)-100:.2f}%。"
        if changes[1] is not None and changes[1] > 0 and effect < -1e-8:
            counter += " 出货增长未抵消均价下降，量价推算收入仍下降，需核对利润率和估值假设。"
    if rows:
        q = rows[-1]
        spread = _growth(q.get("spot"),q.get("contract"))
        counter += f" 期末现货相对合约 {fmt(spread,'%')}，单期价差不能证明合约必然跟跌。"
    return dict(stage=stage, history=history, summary=text, counter=counter, revenue_change=effect)


def valuation(s, a, close):
    if s["asset"] == "etf":
        fund = s["fund"]
        cover = 100*(1-fund["uncovered"]) if fund else None
        top = sorted(fund["weights"].items(),key=lambda kv:-kv[1])[:5] if fund else []
        return dict(summary=f"基金成分覆盖 {fmt(cover,'%')}，已知主要成分 "+
                    ("、".join(f"{k} {v:.1%}" for k,v in top) or "待补当期持仓表"),
                    counter="未覆盖权重不摊回其他成分。请检查调仓、集中度和成分盈利。", scenarios=[],
                    value=None, implied=None, quality="基金使用穿透", eps=None)
    reports = sorted([r for r in s["evidence"] if r["kind"]=="statement" and r["period"]=="FY"],
                     key=lambda r:r["date"])
    estimates = sorted([r for r in s["evidence"] if r["kind"]=="estimate" and r["date"]>s["day"]],
                       key=lambda r:r["date"])
    eps = forecast = cash = margin = None
    projected = None
    note = "缺少同口径盈利和现金流"
    if reports and (date.fromisoformat(s["day"])-date.fromisoformat(reports[-1]["date"])).days>550:
        reports = []
        note = "年度财务资料已超过 550 天，暂停估值"
    if reports:
        r = reports[-1]
        unit = r["unit"]
        usable = (r["currency"] == s["currency"] and r["shares"] and r["shares"] > 0 and
                  not any(x["kind"]=="action" and x.get("action")=="split" and x["date"]>r["date"]
                          for x in s["evidence"]))
        if usable:
            eps = r["net_income"]/r["shares"] if r["net_income"] is not None else None
            if (estimates and estimates[0]["net_income"] is not None and
                    all(estimates[0][k] == r[k] for k in ("currency","standard","scope")) and
                    (date.fromisoformat(s["day"])-date.fromisoformat(estimates[0]["known"][:10])).days<=180):
                e = estimates[0]
                projected = (decimal_value(e["net_income"]) * decimal_value(e["unit"]),
                             decimal_value(unit) * decimal_value(r["shares"]))
                forecast = per_share(*projected)
            note = r["date"]+" 财年，按当期股数折算"
        else:
            note = "股本变化、币种或单位待核，停用每股换算"
        if (r["net_income"] or 0) > 0 and r.get("cfo") is not None:
            cash = float(100 * decimal_value(r["cfo"]) / decimal_value(r["net_income"]))
        if (r["revenue"] or 0) > 0 and r["net_income"] is not None:
            margin = 100*r["net_income"]/r["revenue"]
    elif s["mode"] in ("csv","live","kr_public"):
        eps = number(a.get("eps"), "每股收益")
        forecast = number(a.get("forecast"), "预测每股收益")
        cash = number(a.get("cash"), "现金覆盖率")
        margin = number(a.get("margin"), "净利率")
        note = "手录假设，须核实币种、当期股本和披露日期"
    pe = number(a.get("pe"), "情景倍数", .01, 1000)
    if pe is None and s["demo"]:
        pe = 18
    multiple = close/eps if close and eps and eps > 0 else None
    implied = close/pe if close and pe else None
    scenarios = []
    if forecast is not None and forecast > 0 and pe:
        for key, factor in (("悲观",.8),("基准",1.),("乐观",1.2)):
            price = (per_share(*projected,factor,pe) if projected else price_product(forecast,factor,pe))
            scenarios.append(dict(name=key,eps=price_product(forecast,factor),multiple=pe,value=price,gap=_growth(price,close)))
    summary = (f"{note}。净利率 {fmt(margin,'%')}，经营现金流/净利润 {fmt(cash,'%')}，"
               f"每股收益 {fmt(eps)}，预测 {fmt(forecast)}，历史 PE {fmt(multiple)}。"
               f" 假设 {fmt(pe)} 倍，对应当前价格需要每股收益 {fmt(implied)}。")
    return dict(summary=summary, counter="亏损停用历史 PE。情景依赖预测和倍数，周期利润、增发或减值可改变结果。",
                quality=quality_label(cash),cash_pct=cash,positive_income=bool(eps and eps>0),
                value=scenarios[1]["value"] if scenarios else None, scenarios=scenarios, eps=eps, implied=implied)


def environment(s, a):
    stock, idx, sector = s["series"]
    market, group = engine.indicators(idx), engine.indicators(sector)
    mode = "cn" if s["market"]=="CN" else "other"
    last = market.get(s["day"])
    local = engine.environment(last,group.get(s["day"]),mode)
    trail = [engine.environment(m,group.get(d),mode)[0] for d,m in list(market.items())[-20:]]
    regimes = [x for i,x in enumerate(trail) if not i or x!=trail[i-1]]
    broad = number(a.get("global_return"), "全球参照变化", -100, 10000)
    conflict = bool(last and broad is not None and broad * last["r20"] < 0)
    result = dict(status=local[0], fact=local[1], counter=local[2], states=regimes,
                  global_return=broad, conflict=conflict)
    engine.indicators(stock)
    if len(stock) < 91:
        return result, {}, [], []
    variants = []
    original = [dict(r) for r in stock]
    for profile, title in engine.PROFILES.items():
        data = stock if profile=="base" else [dict(r) for r in original]
        engine.signals(data,market,group,mode,profile=profile)
        row = data[-1]
        signal = row["active"]
        variants.append(dict(profile=profile,label=title,name=signal["type"] if signal else "无",
                             line=signal["line"] if signal else None, checks=row["checks"]))
    # 距离只用当日特征。候选至少早 21 根，事后涨跌不能参与排序。
    today, scored = stock[-1], []
    for i in range(90,len(stock)-21):
        r = stock[i]
        diff = sum(abs(r[k]-today[k])/scale for k,scale in
                   (("r5",5),("r20",10),("dd",10),("ratio",1)))
        diff += float(r["stage"] != today["stage"])
        diff += float(r["env"][0] != today["env"][0])
        if bool(r["active"]) != bool(today["active"]):
            diff += 2
        scored.append((diff,i))
    cases = []
    for dist,i in sorted(scored):
        old, start, end = stock[i],stock[i+1],stock[i+20]
        if dist > 5:
            break
        change = engine.pct(end["c"],start["o"])
        cases.append(dict(day=old["date"], stage=old["stage"], distance=round(dist,2),
                          signal=old["active"]["type"] if old["active"] else "无",
                          start=start["date"], end=end["date"], gross=change))
    chosen = cases[:3]
    for negative in (True,False):
        match = next((r for r in cases if (r["gross"] < 0)==negative),None)
        if match and match not in chosen:
            chosen.append(match)
    return result, stock[-1], variants, chosen


def holding_cap(nav, limit, exposure, price, used, risk, stop):
    """未计费用的总股数上界，与后续整手及费用核算共用十进制输入。"""
    nav, limit, exposure, price, used, risk, stop = map(
        exact, (nav, limit, exposure, price, used, risk, stop))
    if price <= stop or stop <= 0 or nav <= 0:
        return 0
    by_value = max(0, nav*limit/100 - exposure) // price
    by_risk = max(0, nav*risk/100 - used) // (price-stop)
    return min(by_value, by_risk, nav // price)


def holding(s, a, price, line):
    cost = number(a.get("cost"),"持仓均价",1e-8)
    units = number(a.get("shares"),"持仓数量",0,1e10)
    nav = number(a.get("nav"),"组合净值",1e-8)
    risk = number(a.get("risk_pct"),"风险预算百分比",0,100)
    limit = number(a.get("cap_pct"),"单股上限百分比",0,100)
    existing = number(a.get("used_risk"),"其他风险占用",0)
    exposure = number(a.get("overlap"),"同标的间接持有市值",0)
    explicit = number(a.get("stop"),"预设防线",1e-8)
    stop = explicit if explicit is not None else line
    if s["demo"] and all(x is None for x in (cost,units,nav,risk,limit,existing,exposure,stop)):
        cost, units, nav, risk, limit, existing, exposure, stop = 42, 300, 100000, 1, 20, 200, 1000, 45
    cap = loss = weight = None
    if price and units is not None and nav and exposure is not None:
        weight = 100*(units*price+exposure)/nav
        if stop and price>stop and risk is not None and existing is not None and limit is not None:
            loss = float((exact(price)-exact(stop))*exact(units))
            cap = holding_cap(nav,limit,exposure,price,existing,risk,stop)
    passed = cap is not None and cap>0 and cap>=units
    state = ("已触线" if price and stop and price<=stop else "缺资料" if cap is None else
             "预算内" if passed else "超预算")
    return dict(cost=cost, shares=units, nav=nav, pnl_pct=_growth(price,cost), risk_pct=risk, cap_pct=limit,
                stop=stop, line=line, weight_pct=weight, loss=loss, cap=cap, state=state,
                summary=f"成本 {fmt(cost)}，浮动 {fmt(_growth(price,cost),'%')}，含间接敞口 {fmt(weight,'%')}。"
                        f"防线 {fmt(stop)}，直接仓到线损失 {fmt(loss)}，预算内总股数上界 {cap if cap is not None else '待核'}。",
                counter="需同币种同复权、其他风险和间接敞口。上界未计跳空、费用、汇率及交易单位，不能直接下单。")
