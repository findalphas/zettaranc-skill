"""已按截点筛选的连续复权日线。比较四种研究假设，不改变正式复盘信号。"""
from decimal import Decimal
from math import isfinite


NAMES = ("建仓", "洗盘", "拉升", "出货")


def _ratio(end, start, offset=0):
    if end is None or start is None or start <= 0:
        return None
    value = float(Decimal(str(end)) / Decimal(str(start)) - offset)
    if not isfinite(value):
        raise ValueError("量价比值超出范围，请检查复权和成交量单位")
    return value


def _reference(rows, periods, field, aggregate):
    # 不让当日新高、低点或成交量改变本来要跨越的门槛。
    prior = [r.get(field) for r in rows[-periods-1:-1]]
    if len(prior) == periods and None not in prior:
        return aggregate(prior)
    return None


def _mean(values):
    return sum(Decimal(str(x)) for x in values) / len(values)


def _features(rows):
    today = rows[-1] if rows else {}
    close = today.get("close")
    change = _ratio(close, rows[-2]["close"], 1) if len(rows) >= 2 else None
    rise = _ratio(rows[-2]["close"], rows[-12]["close"], 1) if len(rows) >= 12 else None
    support = _reference(rows, 5, "low", min)
    resistance = _reference(rows, 10, "high", max)
    valid_volume = len(rows) >= 6 and all((r.get("volume") or 0) > 0 for r in rows[-6:])
    volume_ratio = _ratio(today["volume"], _reference(rows, 5, "volume", _mean)) if valid_volume else None
    closes = [r["close"] for r in rows[-11:]]
    width = _ratio(max(closes), min(closes), 1) if len(closes) == 11 else None
    hot = rise is not None and rise >= .08
    heavy = volume_ratio is not None and volume_ratio >= 1.5
    light = volume_ratio is not None and volume_ratio <= .7
    broken = support is not None and close < support
    above = resistance is not None and close > resistance
    held = support is not None and today.get("low") is not None and today["low"] >= support
    breakout = above and heavy and today.get("open") is not None and close > today["open"]
    pullback = hot and held and light and -.05 <= change < 0
    breakdown = broken and heavy and today.get("open") is not None and close < today["open"]
    known_range = support is not None and resistance is not None
    stall = known_range and hot and heavy and abs(change) <= .01 and not above and not broken
    base = (known_range and width is not None and width <= .05 and held and not above
            and volume_ratio is not None and not heavy)
    metrics = dict(change=change, trend_gain=rise, width=width, volume_ratio=volume_ratio,
                   support=support, resistance=resistance)
    return dict(breakout=breakout, pullback=pullback, breakdown=breakdown, stall=stall, base=base,
                hot=hot, heavy=heavy, light=light, held=held, broken=broken, above=above, metrics=metrics)


def _position(rows, warnings):
    """筹码区间是复权价格上下沿，不与旧版两价区的占比混用。"""
    today = rows[-1] if rows else {}
    old = rows[-6] if len(rows) >= 6 else {}
    comparable = bool(today.get("method")) and old.get("method") == today["method"]
    fields = ("chip_low", "chip_high")
    shift = "不可比"
    holders = None
    if comparable and all(r.get(k) is not None for r in (today, old) for k in fields):
        low, high = (today[k] - old[k] for k in fields)
        if low > 0 and high > 0:
            shift = "双沿上移"
        elif low < 0 and high < 0:
            shift = "双沿下移"
        elif low == high == 0:
            shift = "双沿持平"
        else:
            shift = "双沿未同步"
    else:
        warnings.append("缺同口径的当日与五个交易日前筹码区间，不能用换手率或成交量推算迁移。")
    if comparable:
        holders = _ratio(today.get("holders"), old.get("holders"), 1)
    if holders is None:
        warnings.append("股东户数缺少同口径五日对照，未沿用旧值。")
    flow = today.get("net_flow")
    if flow is None:
        warnings.append("缺当日同口径资金净额，未用成交量或 ETF 申赎替代。")
    return dict(chip_shift=shift, holder_change=holders, flow_ratio=_ratio(flow, today.get("turnover")))


def _cards(metrics):
    def level(key, name):
        n = metrics[key]
        return f"{name} {n:.4f}" if n is not None else name + "（待补）"

    floor = level("support", "前五日低点")
    ceiling = level("resistance", "前十日高点")
    tests = [
        ("低波动也可能来自需求不足或交易清淡。", f"放量收破{floor}，撤销区间承接假设。"),
        ("缩量回落也可能是买盘消失或趋势衰退。", f"若收盘跌破{floor}，撤销守位回踩假设。"),
        ("上涨可能来自板块普涨、短期回补或一次性消息。", f"若突破后收盘回到{ceiling}或以下，撤销拉升假设。"),
        ("放量回落也可能来自市场冲击、指数调仓或正常换手。", f"放量收复{ceiling}且资金净额转正，重估出货风险。"),
    ]
    return [dict(name=name, support=[], against=[], alternative=alternative, invalidation=invalidation)
            for name, (alternative, invalidation) in zip(NAMES, tests)]


def _weigh(cards, current, metrics, flow, context, failed, weakened):
    def evidence(names, text, against=False):
        for card in cards:
            if card["name"] in names:
                card["against" if against else "support"].append(text)

    if current["base"]:
        evidence(("建仓",), f"近十一日收盘极差相对最低价为 {metrics['width']:.2%}，未放量破位。")
    if current["hot"]:
        evidence(("洗盘", "出货"), f"截至前一日的十日涨幅 {metrics['trend_gain']:.2%}，存在前期推进段。")
        evidence(("建仓",), "前期已有明显涨幅，低位整理的解释减弱。", True)
    elif metrics["trend_gain"] is not None:
        evidence(("洗盘", "出货"), "此前十日缺少至少 8% 的推进背景。", True)
    if current["held"]:
        evidence(("建仓", "洗盘"), "当日最低价守住前五日低点。")
        evidence(("出货",), "此前支撑仍未失守。", True)
    if current["broken"]:
        evidence(("建仓", "洗盘", "拉升"), "收盘已跌破前五日低点。", True)
    if current["pullback"]:
        evidence(("洗盘",), f"回落 {abs(metrics['change']):.2%}，量比 {metrics['volume_ratio']:.2f}，支撑未破。")
    if current["breakout"]:
        evidence(("拉升",), f"收阳并突破前十日高点，量比 {metrics['volume_ratio']:.2f}。")
        evidence(("洗盘", "出货"), "放量收阳突破，不符合当前回撤或卖压占优的解释。", True)
    elif current["above"]:
        evidence(("拉升",), "收盘高于前十日高点。")
        evidence(("拉升",), "未得到放量收阳的完整确认。", True)
    if current["breakdown"] or current["stall"]:
        evidence(("出货",), "放量收阴破位。" if current["breakdown"] else "前期上涨后放量滞涨。")
        evidence(("洗盘",), "成交量放大，与缩量回踩不符。", True)
    if failed or weakened:
        note = "前一日突破未能守住。" if failed else "前一日缩量回踩的防线已被收盘跌破。"
        evidence(("出货",), note)
        evidence(("洗盘", "拉升"), note, True)
    if flow:
        evidence(("建仓", "拉升") if flow > 0 else ("出货",), "当日样本资金净流入。" if flow > 0 else "当日样本资金净流出。")
        evidence(("出货",) if flow > 0 else ("建仓", "拉升", "洗盘"), "资金净额方向与该解释相反。", True)
    shift = metrics["chip_shift"]
    if shift in ("双沿上移", "双沿下移"):
        up = shift == "双沿上移"
        note = "较五个交易日前筹码区间" + shift + "。"
        evidence(("建仓", "洗盘", "拉升") if up else ("出货",), note)
        evidence(("出货",) if up else ("建仓", "洗盘", "拉升"), note, True)
    elif shift == "双沿持平" and current["pullback"]:
        evidence(("洗盘",), "回踩中筹码区间双沿仍持平。")
    holders = metrics["holder_change"]
    if holders:
        evidence(("建仓",) if holders < 0 else ("出货",), f"同口径股东户数五日变化 {holders:+.2%}，需核查登记范围。")
        evidence(("建仓",) if holders > 0 else ("出货",), "户数变化不支持该解释。", True)
    for key, description in (("sector_excess", "板块"), ("excess", "标的")):
        value = context.get(key)
        if value:
            note = f"{description}五日相对基准差值 {value * 100:+.2f} 个百分点。"
            evidence(("拉升", "洗盘"), note, value < 0)
            evidence(("出货",), note, value > 0)
    breadth, etf = context.get("breadth"), context.get("etf_flow")
    if breadth is not None and breadth < .4:
        evidence(("拉升",), f"样本中上涨占比仅 {breadth:.2%}，扩散不足。", True)
        evidence(("出货",), "整体广度偏弱，系统性回撤也能解释个股下跌。", True)
    if breadth is not None and breadth >= .6:
        evidence(("拉升",), f"上涨占比 {breadth:.2%}，有较广的市场配合。")
        evidence(("拉升",), "上涨较普遍，个股独立走强仍需核对相对表现。", True)
    if etf:
        evidence(("出货",) if etf < 0 else ("拉升",),
                 "基准 ETF 净赎回，需排除系统性压力。" if etf < 0 else "基准 ETF 净申购，需排除被动配置影响。", True)
    for card in cards:
        if not card["support"]:
            card["support"].append("暂无直接支持，等待补充同口径量价和筹码资料。")
        if not card["against"]:
            card["against"].append("未见直接反证，仍需检验替代解释与失效条件。")


def analyze(rows, context, *, use_prior=True):
    """只消费给定的升序、连续、截至研究日的数据。量比与结构参考位固定排除当日。"""
    if any(a["date"] >= b["date"] for a, b in zip(rows, rows[1:])):
        raise ValueError("阶段日线须按日期升序且不重复")
    current, prior = _features(rows), _features(rows[:-1])
    metrics = current["metrics"]
    warnings = []
    metrics.update(_position(rows, warnings))
    last = rows[-1] if rows else {}
    flow = last.get("net_flow")
    anchor = prior["metrics"]
    failed = use_prior and prior["breakout"] and last["close"] <= anchor["resistance"]
    weakened = use_prior and prior["pullback"] and last["close"] < anchor["support"]
    metrics.update(anchor_date=rows[-2]["date"] if failed or weakened else None,
                   anchor_price=anchor["resistance"] if failed else anchor["support"] if weakened else None)
    cards = _cards(metrics)
    if failed or weakened:
        ref = f"{metrics['anchor_date']} 的参考位 {metrics['anchor_price']:.4f}"
        if failed:
            cards[2]["invalidation"] = f"已回到 {ref} 或以下。原突破失效，重新上破需另行确认。"
        else:
            cards[1]["invalidation"] = f"已收破 {ref}。原回踩防线失守，不能下移观察位维持原解释。"
    _weigh(cards, current, metrics, flow, context, failed, weakened)
    complete = len(rows) >= 12 and all(metrics[k] is not None for k in ("volume_ratio", "support", "resistance"))
    complete = complete and all(last.get(k) is not None for k in ("open", "high", "low"))
    if not complete:
        warnings.append("至少需要十二根连续可比日线、当日开高低收、此前高低点及最近六日正成交量，资料不全保留待辨。")
    shift, holders = metrics["chip_shift"], metrics["holder_change"]
    up, down = shift == "双沿上移", shift == "双沿下移"
    incoming, outgoing = flow is not None and flow > 0, flow is not None and flow < 0
    stage, pattern = "待辨", "信号未齐"
    if failed:
        pattern = "假突破"
    elif weakened:
        pattern = "洗盘转弱"
    elif current["breakout"]:
        pattern = "放量突破"
    elif current["pullback"]:
        pattern = "缩量回踩"
    elif current["breakdown"]:
        pattern = "放量破位"
    elif current["stall"]:
        pattern = "放量滞涨"
    elif current["base"]:
        pattern = "窄幅整理"

    if complete:
        if current["breakdown"] or current["stall"]:
            if (current["hot"] or failed or weakened) and (outgoing or down) and not (incoming or up):
                stage = "出货"
        elif not (failed or weakened or outgoing or down):
            if current["breakout"] and (incoming or up):
                stage = "拉升"
            elif current["pullback"] and (incoming or up or shift == "双沿持平"):
                stage = "洗盘"
            elif current["base"] and incoming and (up or (holders is not None and holders < 0)):
                stage = "建仓"
    conflict = (incoming and down) or (outgoing and up)
    if conflict:
        warnings.append("资金净额与筹码区间移动方向冲突，保留待辨。")
    if not rows:
        pattern = "缺当日报价"
    if failed or weakened:
        warnings.append(f"核验前一交易日 {metrics['anchor_date']} 的原始观察位 {metrics['anchor_price']:.4f}，不按今日低点移动。")
    if stage != "待辨":
        summary = f"{pattern}，当前证据偏向{stage}假设，仍需核对反证与失效条件。"
    elif not complete:
        summary = f"{pattern}，缺完整连续量价对照，阶段待辨。"
    elif conflict:
        summary = f"{pattern}，样本资金与筹码双沿方向相反，阶段待辨。"
    elif failed or weakened:
        summary = (f"{pattern}，前次观察位 {metrics['anchor_price']:.4f} 已失守，"
                   "出货的量价和资金佐证尚不充分，阶段待辨。")
    elif pattern == "信号未齐":
        summary = "未满足区间整理、缩量回踩、放量突破或高位转弱的组合条件，阶段待辨。"
    else:
        summary = f"{pattern}，资金或筹码尚未形成一致佐证，阶段待辨。"
    warnings.append("阶段是可证伪的研究假设，不代表已识别具体交易者意图或真实持仓。")
    return dict(stage=stage, pattern=pattern, summary=summary, metrics=metrics,
                hypotheses=cards, warnings=warnings)
