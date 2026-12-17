"""连续账户第二版的资金约束、执行限制和逐日复核。所有金额按账户币种。"""
from collections import defaultdict
from decimal import Decimal as D

from paper_store import check
from paper_engine import has_signal, pressure_stop

ZERO = D(0)


def locked(book, lot):
    """尚未离开的持仓即使已跌破防线也有风险。"""
    s = lot["symbol"]
    bar = book.bars.get(s, {})
    flag = bar.get("flag") if book.opening else bar.get("close_flag",bar.get("flag"))
    if flag == "halt":
        return "停牌"
    if flag == "limit_down":
        return "跌停"
    if not flag and book.cfg["strict"]:
        return "交易状态待核"
    if s in book.deferred:
        return "退出受阻"
    if lot["mark"] <= lot["stop"]:
        return "已到防线"
    return ""


def liquidity(book, s, opening):
    """参与率为零表示未启用。开盘禁止使用当天尚未发生的全日成交量。"""
    pct = book.cfg["participation"]
    if not pct:
        return None
    volume = book.previous_volume if opening else book.volume
    return int(volume.get(s, ZERO) * pct / 100)


def capacity(book, order, price, opening):
    cfg = book.cfg
    symbol, lot = order["symbol"], order["lot"]
    equity, _, risk = book.values()
    same = sum((x["mark"]*x["qty"] for x in book.held(symbol)), ZERO)
    sector = sum((x["mark"]*x["qty"] for x in book.lots
                  if book.sector(x["sector"]) == book.sector(order["sector"])), ZERO)
    rooms = {"可用现金":book.cash - equity*cfg["reserve"]/100,
             "单股上限":equity*cfg["cap"]/100 - same,
             "行业上限":equity*cfg["sector_cap"]/100 - sector}
    budget = equity*cfg["risk"]/100 - risk
    buy = book.execution(price, False)
    # 旧批次仍按原上限重演。成交前仅允许读取开盘时可核的状态。
    revised = book.closing_status
    status = book.bars.get(symbol,{}).get("flag") if opening else None
    stressed = revised and status == "limit_down"
    stop = pressure_stop(price,order["stop"],cfg["blocked_shock"]) if stressed else order["stop"]
    floor = book.execution(stop, True)
    volume = liquidity(book, symbol, opening)
    link = order.get("link") or {}
    personal = link.get("limits")
    frozen = bool(cfg["strict"] and any(locked(book,x) for x in book.lots))
    # 旧版关联订单曾只记录计划股数。如果不能证明原额度，拒绝继续该笔新增。
    missing = link.get("channel") == "一键研究" and not personal
    ceiling = order["qty"]

    def binding(qty):
        if price <= order["stop"]:
            return "开盘不高于防线"
        if frozen:
            return "受阻持仓未退出，严格模式暂停新增"
        if stressed and cfg["strict"]:
            return "开盘已知跌停，严格模式暂停新增"
        if missing:
            return "旧计划缺个人预算，请另行核实"
        if book.verified_close and link and not has_signal(link.get("signal"),record=link):
            return "关联买点缺失或无法确认"
        if volume is not None and qty > volume:
            return "前一日成交量不足或缺失" if opening else "成交量不足或缺失"
        cost = qty*buy + book.fee(qty*buy, False)
        loss = cost - qty*floor + book.fee(qty*floor, True)
        if personal:
            # 原计划和连续账户的费用设置可能不同，两种口径均须满足。
            fee = D(str(personal.get("cost_bps",0))) / 10000
            ask = qty*price*(1+fee)
            original = ask - qty*stop*(1-fee)
            if max(cost,ask) > D(str(personal["allocation"])):
                return "个人剩余配置金额"
            if max(loss,original) > D(str(personal["budget"])):
                return "个人剩余风险"
        for name, amount in rooms.items():
            if cost > amount:
                return name
        if loss > budget:
            return "共享风险预算"
        return ""

    lo, hi = 0, ceiling//lot
    while lo < hi:
        mid = (lo+hi+1)//2
        if binding(mid*lot):
            hi = mid-1
        else:
            lo = mid
    result = lo*lot
    reason = binding(result+lot) if result < ceiling else ("不足一手" if not result else "")
    order["open_check" if opening else "close_check"] = dict(
        price=price, shares=result, risk_left=budget, cash_left=rooms["可用现金"],
        stock_left=rooms["单股上限"], sector_left=rooms["行业上限"], volume_limit=volume,
        personal=personal, reason=reason)
    if opening and revised:
        gross = result*buy
        exit_gross = result*floor
        estimated = (gross + book.fee(gross,False) - exit_gross +
                     book.fee(exit_gross,True)) if result else ZERO
        order["open_check"].update(open_flag=status or "未知", stressed=stressed,
                                   risk_price=stop, estimated_loss=estimated)
    return result


def execute_sale(book, order, price, assume):
    """手数变化后重新核验。只能整手部分卖出，全清允许零股。"""
    s, n = order["symbol"], order["qty"]
    held = book.held(s)
    count = sum(x["qty"] for x in held)
    lot = held[0]["lot"]
    check(0 < n <= count, "调整后卖单数量与持仓不符")
    if n != count and n % lot:
        # 用户仍可在收盘取消手动委托，自动退出顺延并与后续触发批次合并。
        if "ids" not in order:
            book.pending.pop(s)
            order.update(state="拆合股后不足整手，部分卖单取消")
        else:
            order.update(state="自动退出不足整手，待核")
            book.deferred.add(s)
        book.note(s,order["state"])
        return
    cap = liquidity(book,s,True)
    fill = n if cap is None or cap >= n else cap//lot*lot
    if not fill:
        order.update(state="前日成交量不足或缺失，顺延")
        book.deferred.add(s)
        book.note(s,order["state"])
        return
    book.sell(order,fill,price,assume)
    if fill < n:
        kwargs = {}
        if "ids" in order:
            kwargs["ids"] = [x["id"] for x in book.held(s) if x["id"] in order["ids"]]
        order.update(state="参与上限部分成交，余量顺延")
        book.order(s,"sell",n-fill,order["reason"],parent=order["id"],**kwargs)
        book.deferred.add(s)
        book.note(s,order["state"])


def _observe(row, bar, verified_close):
    flag = bar.get("flag")
    tradable = not verified_close or bar.get("close_flag") != "halt"
    change = None
    if bar.get("o") and bar.get("c") and flag not in ("halt","limit_up") and tradable:
        change = (bar["c"]/bar["o"]-1)*100
    row.update(flag=flag or "未知", change=change)
    if verified_close and bar.get("close_flag") == "halt":
        row["flag"] = "收盘停牌"


def complete_missed(book, symbol, bar):
    """同日首份行情只补旁观指标。既不重新撮合，也不把后日行情填回前日。"""
    for row in book.unpriced.pop(symbol, ()):
        _observe(row,bar,True)


def review_missed(book):
    """只观察下一交易日开收盘，不假定可执行，不使用收盘价决定成交。"""
    for order in book.observe:
        if order["side"] != "buy" or order["state"] in ("已成交","主动取消"):
            continue
        s = order["symbol"]
        bar = book.bars.get(s,{})
        row = dict(order=order["id"], symbol=s, date=book.day, state=order["state"])
        _observe(row,bar,book.verified_close)
        book.missed.append(row)
        if book.verified_close and not bar:
            book.unpriced[s].append(row)
    book.observe=[]


def weights(book, nav):
    stocks, sectors = defaultdict(D), defaultdict(D)
    for x in book.lots:
        value = x["mark"]*x["qty"]
        stocks[x["symbol"]] += value
        sectors[book.sector(x["sector"])] += value

    def by_value(items, cap):
        return [dict(name=k, amount=v, weight=v/nav*100 if nav else None,
                     cap=cap, over=v>nav*cap/100)
                for k,v in sorted(items.items(),key=lambda kv:(-kv[1],kv[0]))]

    return by_value(stocks,book.cfg["cap"]), by_value(sectors,book.cfg["sector_cap"])


def daily(book):
    end = book.curve[-1]
    prev = book.curve[-2] if len(book.curve)>1 else None
    start = prev["nav"] if prev else book.start
    gain = end["nav"]-end["flow"]-start
    nav = end["nav"]
    bench = drag = None
    if (prev and prev["benchmark"] is not None and prev["benchmark"]>-100
            and end["benchmark"] is not None):
        bench = ((100+end["benchmark"])/(100+prev["benchmark"])-1)*100
        drag = prev["cash"]*bench/100
    held = sum((x["mark"]*x["qty"] for x in book.lots if locked(book,x)),ZERO)
    stocks,sectors = weights(book,nav)
    end.update(gain=gain, day_pct=gain/start*100, cash_pct=book.cash/nav*100 if nav else None,
               held_back=held, pending=len(book.pending), day_benchmark=bench, cash_gap=drag,
               concentration=sum(i["over"] for i in stocks+sectors))
    if end["concentration"]:
        book.note("","单股或行业权重超过上限，复核集中度明细。不会自动减仓")
    if book.cash<nav*book.cfg["reserve"]/100:
        book.note("","现金低于保留比例，复核现金流及退出限制")


def summary(book):
    nav, exposure, risk = book.values()
    stocks, sectors = weights(book,nav)
    locked_value = sum((x["qty"]*x["mark"] for x in book.lots if locked(book,x)),ZERO)
    hypothetical = []
    for pct in sorted({D(10),D(20),D(30),D(50),book.cfg["blocked_shock"]}):
        loss = exposure*pct/100
        hypothetical.append(dict(drop=pct, loss=loss, nav=nav-loss,
                                 blocked_loss=locked_value*pct/100))
    obs = [r["change"] for r in book.missed if r["change"] is not None]
    gaps = [r["cash_gap"] for r in book.curve if r.get("cash_gap") is not None]
    return dict(stocks=stocks,sectors=sectors,blocked=locked_value,
                benchmark_block=book.benchmark_block,benchmark_income=book.benchmark_income,
                benchmark_units=book.benchmark_units,
                cash_min=nav*book.cfg["reserve"]/100,risk_left=nav*book.cfg["risk"]/100-risk,
                stress=hypothetical,missed=book.missed,unobserved=len(book.observe),
                observed=len(obs),up=sum(n>0 for n in obs),down=sum(n<0 for n in obs),
                mean=sum(obs,ZERO)/len(obs) if obs else None,
                gap_days=len(gaps),cash_gap=sum(gaps,ZERO) if gaps else None)


def audit_lines(r,show):
    controls=r["controls"]
    lines=["","## 预算与成交复核","",
           f"受阻或触线市值 {show(controls['blocked'])}，压力跌幅 {show(r['config']['blocked_shock'])}%，风险余量 {show(controls['risk_left'])}。",
           f"成交参与上限 {show(r['config']['participation'])}%（0 表示未启用）。未结订单 {len(r['pending'])} 笔。",
           f"现金相对基准少赚金额合计 {show(controls['cash_gap'])}，有上下端点 {controls['gap_days']} 天。负值表示少亏。",
           f"未完全买入的计划中 {controls['observed']}/{len(controls['missed'])} 笔可观察次日开收盘，平均毛变化 {show(controls['mean'])}%。只作旁观对照。",
           "", "|日期|当日损益|当日变化 %|现金占比 %|受阻或触线市值|未结订单|现金少赚|",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for v in r["curve"]:
        lines.append("|"+v["date"]+"|"+"|".join(show(v.get(k)) for k in
                     ("gain","day_pct","cash_pct","held_back","pending","cash_gap"))+"|")
    lines+=["","|对象|市值|权重 %|上限 %|超限|","|---|---:|---:|---:|---|"]
    for k in ("stocks","sectors"):
        for v in controls[k]:
            name=v["name"].replace("|","／")
            lines.append(f"|{name}|{show(v['amount'])}|{show(v['weight'])}|{show(v['cap'])}|{'是' if v['over'] else '否'}|")
    lines+=["","|假定跌幅 %|受阻部分损失|全部在持损失|压力后净值|","|---|---:|---:|---:|"]
    for v in controls["stress"]:
        lines.append("|"+"|".join(show(v[k]) for k in ("drop","blocked_loss","loss","nav"))+"|")
    lines.append("")
    for x in r["orders"]:
        for key,title in (("close_check","收盘"),("open_check","开盘")):
            detail=x.get(key)
            if detail and detail.get("stressed"):
                lines.append(f"- {x['symbol']} 计划 {x['id']} 开盘已知跌停，压力与防线取较低价 {show(detail['risk_price'])}，预计新增风险含买卖成本 {show(detail['estimated_loss'])}。")
            if detail and detail["reason"]:
                lines.append(f"- {x['symbol']} 计划 {x['id']} {title}上限 {detail['shares']} 股，受{detail['reason']}限制。")
    if controls["benchmark_block"]:
        lines.append("基准从 "+controls["benchmark_block"]+" 起异常待核，暂停相对比较。")
    if r["legacy"] or r["legacy_batches"]:
        lines.append("包含旧协议，原记录沿用旧版预算和交易规则，旧期未统计的数据留空。")
    return lines
