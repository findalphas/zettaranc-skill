"""同一资料截面下的量价基线、动量与均值回归。外部视角不参与基线信号计算。"""
from datetime import timedelta
from math import fsum, sqrt
from statistics import fmean

from casebook import check
import engine
import quality_engine as qe
import quotes
import trading_calendar


def _usable(value):
    # 限制极端倍数，避免原始价格、复权乘数或成交量在除法中溢出或下溢。
    return value is not None and 1e-12 <= value <= 1e20


class _Series:
    """从请求日倒查同一稳定编号的连续复权收盘，不越过缺项拼接。"""

    def __init__(self, view, obj, day, limit):
        self.name = obj["symbol"]
        self.prices, self.sources = [], []
        self.stopped = []
        self.split = None
        market = obj["market"]
        bars, identities = {}, {}
        for r in view["records"]:
            if r["id"] != obj["id"] or r["date"] > day or qe._instant(r["known"]) > limit:
                continue
            if r["kind"] in ("bar", "identity"):
                index = bars if r["kind"] == "bar" else identities
                check(r["date"] not in index, "日线比较需要每个自然键的唯一可见版本")
                index[r["date"]] = r
            elif r["kind"] == "action" and r["action"] == "split":
                if not self.split or r["date"] > self.split["date"]:
                    self.split = r

        sequence = sorted(identities)
        cursor = qe._day(day)
        while True:
            d = cursor.isoformat()
            self.stopped = []
            if not trading_calendar.covered(market, cursor.year):
                reason = "未覆盖交易所年表"
                break
            ready = quotes.available(market, cursor)
            bar = bars.get(d)
            if not ready:
                if bar and bar["status"] == "trading":
                    self.stopped = [bar]
                    reason = "休市日与成交记录冲突"
                    break
                if d == day:
                    reason = "当日休市，未用此前收盘代替"
                    break
                cursor -= quotes.DAY
                continue
            if limit < ready:
                reason = "未至当地收市后数据可用时刻"
                break
            while sequence and sequence[-1] > d:
                sequence.pop()
            if not sequence:
                reason = "无当时生效的证券身份"
                break
            identity = identities[sequence[-1]]
            self.stopped = [identity]
            if identity["state"] != "listed" or identity["market"] != market:
                reason = "缺同市场在市身份"
                break
            if not bar:
                reason = "缺可见日线"
                break
            self.stopped.append(bar)
            if bar["status"] != "trading":
                reason = "停牌或报价缺失"
                break
            if qe._instant(bar["known"]) < ready - timedelta(minutes=30):
                reason = "报价早于当地收市"
                break
            if not _usable(bar["adjusted"]):
                reason = "缺复权收盘或超出计算范围"
                break
            self.prices.append(bar)
            self.sources.append((identity, bar))
            cursor -= quotes.DAY
        self.gap = f"{self.name} {d} {reason}"

    def closes(self):
        refs = [r for pair in self.sources[:21] for r in pair]
        if len(self.prices) < 21:
            refs.extend(self.stopped)
        return [r["adjusted"] for r in self.prices[:21][::-1]], refs

    def candles(self):
        """量价只使用拆并股后可比的非零成交量，不用价格复权因子调整股数。"""
        rows, refs = [], []
        for ident, bar in self.sources:
            d = bar["date"]
            if self.split and d < self.split["date"]:
                refs.append(self.split)
                return rows[::-1], refs, f"{self.name} 从 {self.split['date']} 拆并股日起重积量价"
            refs.extend((ident, bar))
            if not all(_usable(bar.get(k)) for k in ("open", "high", "low", "close", "volume")):
                return rows[::-1], refs, f"{self.name} {d} 缺完整开高低收和正成交量，或超出计算范围"
            o, h, low = (bar[k] / bar["close"] * bar["adjusted"] for k in ("open", "high", "low"))
            rows.append(dict(date=d, o=o, h=h, l=low, c=bar["adjusted"], v=bar["volume"],
                             turnover=None, breadth=None, amv=None, white=None, yellow=None))
        return rows[::-1], refs + self.stopped, self.gap


def _hashes(records):
    return list(dict.fromkeys(x["sha256"] for x in records))


def _missing(key, reason, refs):
    return dict(key=key, stance="insufficient", summary="证据不足，暂不判断",
                facts=[reason], counter=["缺项可能遮蔽反向变化，不能据残缺样本判断强弱。"],
                invalidation="补齐同一截面的可比资料后重新核对。", refs=_hashes(refs), metrics={})


def _performance(stock, market, cost):
    closes, refs = stock.closes()
    bench, other = market.closes()
    n = max(0, min(len(closes), len(bench)) - 1)
    perf = dict(n=n, start=None, end=None, gross=None, benchmark=None, net=None, excess=None,
                drawdown=None, reason="")
    if n < 20:
        gaps = [s.gap for s in (stock, market) if len(s.prices) < 21]
        perf["reason"] = "；".join(gaps + [f"仅有 {n}/20 个完整区间，需连续 21 个同日收盘"])
    else:
        gross, base = closes[-1] / closes[0] - 1, bench[-1] / bench[0] - 1
        dd = min(c / max(closes[:i+1]) - 1 for i, c in enumerate(closes))
        perf.update(start=stock.prices[20]["date"], end=stock.prices[0]["date"],
                    gross=round(gross, 12), benchmark=round(base, 12), net=round(gross - cost, 12),
                    excess=round(gross - base - cost, 12), drawdown=round(dd, 12))
    return perf, closes, bench, refs + other


def _momentum(closes, bench, cost, perf, refs):
    delta = closes[-1] / closes[-6] - 1
    r5 = round(delta - (bench[-1] / bench[-6] - 1) - cost, 12)
    r20 = perf["excess"]
    if min(r5, r20, perf["net"]) > 0:
        stance, summary = "support", "两段扣费后均跑赢基准，20 日净收益为正"
    elif max(r5, r20, perf["net"]) < 0:
        stance, summary = "oppose", "两段扣费后均落后基准，20 日净收益为负"
    else:
        stance, summary = "neutral", "近端相对强度与中段表现未给出一致方向"
    counter = ("相对走强可能来自基准下跌或个别交易日跳涨，核对超额来源。" if r5 > 0
               else "反转初期动量仍可能落后，检查近期是否出现止跌或突发催化。")
    return dict(key="momentum", stance=stance, summary=summary, refs=_hashes(refs),
                facts=[f"5 日净超额 {r5:+.2%}，20 日净超额 {r20:+.2%}，20 日标的净收益 {perf['net']:+.2%}。",
                       f"各期独立扣一次往返成本 {cost:.2%}，两个区间相交，不合计重复样本。"],
                counter=[counter, f"持有过程仍有波动，20 日收盘最大回撤 {perf['drawdown']:.2%}。"],
                invalidation="任一净超额转向或与 20 日净收益方向不再一致时重审。",
                metrics=dict(excess5=r5, excess20=r20, net20=perf["net"]))


def _reversion(closes, bench, cost, refs):
    sample, current = closes[:-1], closes[-1]
    mean = fmean(sample)
    scale = sqrt(fsum((x - mean) ** 2 for x in sample) / len(sample))
    if scale == 0 or min(sample) == max(sample):
        return _missing("reversion", "此前 20 个复权收盘无波动，标准化偏离不可算。", refs)
    z = round((current - mean) / scale, 12)
    gap = round(mean / current - 1, 12)
    shock = bench[-1] <= .97 * bench[-2] or bench[-1] <= .95 * bench[-6]
    steady = current >= closes[-2]
    if z >= 2 and abs(gap) > cost:
        stance, summary = "oppose", "收盘显著高于历史均值，需防回落"
    elif z <= -2 and gap > cost and steady and not shock:
        stance, summary = "support", "收盘显著偏低且未继续下跌，保留回归假设"
    else:
        stance, summary = "neutral", "标准化偏离、成本空间或企稳条件不足"
    return dict(key="reversion", stance=stance, summary=summary, refs=_hashes(refs),
                facts=[f"复权收盘 {current:.3f}，此前 20 日均值 {mean:.3f}，总体标准差 {scale:.3f}，偏离 {z:+.2f} 倍。",
                       f"若回到均值，毛变化 {gap:+.2%}，按绝对幅度比较成本 {cost:.2%}。"
                       f"收盘{'未低于' if steady else '低于'}昨日，基准{'出现' if shock else '未见'}急跌。"],
                counter=["趋势延续时偏高可能持续，不能据此确认顶部。" if z > 0 else
                         "连续走弱可能反映均值下移，单日企稳不足以证明见底。"],
                invalidation="偏离不足两倍标准差、回归幅度不抵费用或价格中枢改变时重审。",
                metrics=dict(mean=mean, deviation=scale, z=z, gap=gap, shock=shock, steady=steady))


def _z(stock, market, sector, mode):
    prices, sources, gap = stock.candles()
    idx, actual, idx_gap = market.candles()
    refs = sources + actual
    if len(prices) < 91 or len(idx) < 61:
        reasons = []
        if len(prices) < 91:
            reasons.append(f"标的 {len(prices)}/91 根。{gap}")
        if len(idx) < 61:
            reasons.append(f"基准 {len(idx)}/61 根。{idx_gap}")
        return _missing("z", "；".join(reasons), refs)
    sector_map, sector_issue = {}, "未提供同市场行业 ETF，板块相对强度待核。"
    if sector:
        industry, more, sector_gap = sector.candles()
        refs += more
        if len(industry) >= 61:
            sector_map = engine.indicators(industry)
        else:
            sector_issue = f"行业 {len(industry)}/61 根。{sector_gap}。"
    engine.indicators(prices)
    market_map = engine.indicators(idx)
    engine.signals(prices, market_map, sector_map, mode, profile="base")
    last = prices[-1]
    state, explanation, caveat = last["env"]
    active = last["active"]
    signal = active["type"] if active else "无有效序列买点"
    line = active["line"] if active else None
    phase = last["stage"]
    details = [explanation, f"复权收盘 {last['c']:.3f}，量比 {last['ratio']:.2f}，阶段 {phase}。"]
    counter = [caveat, "日线基线未接入市场宽度、专属资金和个股换手。阶段只是假设，量价不能证明交易者意图。"]
    sector_rs = None
    if sector_map:
        ind = sector_map[last["date"]]["r20"]
        sector_rs = (ind - market_map[last["date"]]["r20"]) / 100
        details.append(f"行业相对基准 {sector_rs:+.2%}，个股相对行业 {(last['r20']-ind)/100:+.2%}，均为 20 日毛超额。")
    else:
        counter.append(sector_issue)
    for label, (match, support, opposite) in last["tests"].items():
        if match:
            details.append(label + "假设 · " + support.replace("True", "是").replace("False", "否"))
            counter.append(opposite)
    if active:
        details.append(f"{active['date']} 出现 {signal}，复权结构防线 {line:.3f}。")
    else:
        missing = [k for k, v in last["checks"]["B1"].items() if not v]
        details.append("当前无有效序列买点。B1 未通过项包括" + "、".join(missing) + "。")
    if last["today"]:
        details.append("当日信号记录 " + "、".join(f"{x['event']}（防线 {x['line']:.3f}）" for x in last["today"]))
    if last["s1"] or last["trap"]:
        counter.append("出现高位量能或突破后首阴风险，留意假突破。")
    if last["danger"] or any(x["event"].endswith("失效") for x in last["today"]):
        stance = "oppose"
    elif (active and state != "防守" and not last["s1"] and not last["trap"]
          and sector_rs is not None and sector_rs > 0):
        stance = "support"
    else:
        stance = "neutral"
    details.append("仅当存在有效买点、未进入防守、无高位量能和首阴警报且行业领先基准时支持。"
                   "当日买点失效或出现出货风险时反对。")
    condition = f"复权收盘触及或跌破 {line:.3f}，或" if active else ""
    return dict(key="z", stance=stance, summary=f"{state} · {phase} · {signal}", facts=details, counter=counter,
                invalidation=condition + "出现风险结构、序列到期或市场与行业环境改变时，按基线复核。",
                refs=_hashes(refs), metrics=dict(profile="base", environment=state, stage=phase,
                                                 signal=signal, line=line, sector_excess=sector_rs, j=last["j"]))


def evaluate(view, target, benchmark, sector, day, at, cost_bps):
    """输入为质量中心单版本可见截面。仅使用当日及此前的实际可用日线。"""
    check(type(cost_bps) is int and 0 <= cost_bps <= 1000, "往返成本须为 0 至 1000 个整数基点")
    market = target["market"]
    peers = [benchmark] + ([sector] if sector else [])
    check(all(p and p["asset"] == "etf" and p["market"] == market and p["currency"] == target["currency"]
              for p in peers), "基准与行业必须是同市场同币种的 ETF")
    participants = [target] + peers
    for k in ("id", "symbol"):
        check(len({x[k] for x in participants}) == len(participants), "标的、基准和行业不能重复")
    cutoff = qe._instant(at)
    stock = _Series(view, target, day, cutoff)
    index = _Series(view, benchmark, day, cutoff)
    industry = _Series(view, sector, day, cutoff) if sector else None
    cost = cost_bps / 10000
    perf, closes, bench, refs = _performance(stock, index, cost)
    cards = [_z(stock, index, industry, market.lower())]
    if perf["reason"]:
        cards.extend(_missing(key, perf["reason"], refs) for key in ("momentum", "reversion"))
    else:
        cards.append(_momentum(closes, bench, cost, perf, refs))
        cards.append(_reversion(closes, bench, cost, refs))
    return cards, perf
