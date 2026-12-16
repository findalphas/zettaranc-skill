"""历史截面的事件与等额资金复算。未知路径不当作可成交。"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
import json
import math
from statistics import mean, median
from urllib.parse import urlsplit

from cohort_data import features
from universe215_sources import START, END, BENCH, require, asday, stamp

FIRST = "2024-01-01"
COST = 10
WINDOW = 20
ZONES = dict(CN=("Asia/Shanghai","CNY",8), SH=("Asia/Shanghai","CNY",8), US=("America/New_York","USD",-5),
             HK=("Asia/Hong_Kong","HKD",8), TW=("Asia/Taipei","TWD",8),
             KR=("Asia/Seoul","KRW",9), JP=("Asia/Tokyo","JPY",9))
REASONS = {
    "post":"摘牌、停牌或合并后", "unknown":"预热或日线不足", "high":"J 未进低区",
    "c":"仅低 J", "d":"低 J 且 B1", "young":"未满观察期", "gap":"缺价格路径",
    "exit":"跨越退市、停牌或合并", "halt":"停牌或一字价风险", "limit":"交易限制",
    "unverified":"交易状态未证实", "priced":"按假设计价",
}
# 逐份核对停止交易的证据。25-NSE 日期仅用作合并停牌的保守边界，不推测清算。
CUTS = {
    "US": {"JNPR":"2025-07-02", "DFS":"2025-05-19"},
    "HK": {"0468.HK":"2025-02-19", "1448.HK":"2026-03-20", "0754.HK":"2026-04-01",
           "1558.HK":"2025-08-05","0489.HK":"2026-03-11"}
}
CUT_LINKS = {
    "JNPR":"https://www.sec.gov/Archives/edgar/data/1043604/000119312525154400/d912160d8k.htm",
    "DFS":"https://www.sec.gov/Archives/edgar/data/1393612/000119312525122107/d928199d8k.htm",
    "0489.HK":"https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0212/2026021201453_c.pdf",
    "1558.HK":"https://www1.hkexnews.hk/listedco/listconews/sehk/2025/0805/2025080500008_c.pdf",
    "HK":"https://www2.hkexnews.hk/-/media/HKEXnews/Homepage/Exchange-Reports/Prolonged-Suspension-Status-Report/psuspenrep_mb.pdf",
}


def parse(raw, region, symbol):
    data=json.loads(raw)["chart"]
    require(not data.get("error") and len(data["result"])==1,"行情返回非唯一")
    item=data["result"][0]
    meta=item["meta"]
    zone,currency,offset=ZONES[region]
    require(meta["symbol"]==symbol and meta["currency"]==currency and meta["exchangeTimezoneName"]==zone
            and meta["dataGranularity"]=="1d","代码、币种或时区不符")
    stamps=item["timestamp"]
    q=item["indicators"]["quote"][0]
    fields=("open","high","low","close","volume")
    require(all(len(q[k])==len(stamps) for k in fields),"行情列长度不匹配")
    prices={}
    dates=[]
    for i,t in enumerate(stamps):
        require(type(t) is int and 0<t<4102444800,"时间戳越界")
        day=datetime.fromtimestamp(t,timezone(timedelta(hours=offset))).date().isoformat()
        if not FIRST<=day<=END:
            continue
        if region=="US":
            dt=datetime.fromtimestamp(t,timezone.utc)
            require(dt.hour in (13,14) and dt.minute==30,"美股日线锚点异常")
        require(not dates or dates[-1]<day,"日期逆序或重复")
        dates.append(day)
        numbers=[q[k][i] for k in fields]
        if None in numbers:
            continue
        require(all(type(v) in (float,int) and math.isfinite(v) for v in numbers),"非法价格")
        o,h,l,c,v=numbers
        if not 0<l<=min(o,c)<=max(o,c)<=h or v<=0:
            continue
        prices[day]=dict(date=day,o=o,h=h,l=l,c=c,v=v,late=False,status="",
                         amv=None,turnover=None,breadth=None)
    return dict(prices=prices,dates=dates)


def states(text, names):
    """成交事实只参与事后核对，不用于生成信号。"""
    if not text:
        return {}
    reader=csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    require(reader.fieldnames==["symbol","date","state","known_on","source"], "请核对交易状态 CSV 表头")
    result={}
    for r in reader:
        key=r["symbol"],asday(r["date"])
        require(key[0] in names and r["state"] in ("open","halt","no_buy","no_sell","delist")
                and key not in result and None not in r and FIRST<=key[1]<=END,"代码、日期、状态或重复行有误")
        url=urlsplit(r["source"])
        require(url.scheme=="https" and url.hostname and not url.username and not url.password
                and len(r["source"])<1200, "每条状态需公开 HTTPS 出处")
        require(asday(r["known_on"])<=datetime.now(timezone.utc).date().isoformat(),"状态可知日超前")
        result[key]=r
    return result


def net(first,last,cost):
    side=cost/20000
    return (last/first*((1-side)/(1+side))**2-1)*100


def crosscheck(prices, days, rate, actual):
    """用一单位本金分步扣除两边费用与滑点，独立检查首尾计价。"""
    impact=Decimal(str(rate))/Decimal(20000)
    value=Decimal(1)*(1-impact)
    units=value/(Decimal(str(prices[days[0]]["o"]))*(1+impact))
    gross=units*Decimal(str(prices[days[-1]]["o"]))/(1+impact)
    expected=100*(gross*(1-impact)-1)
    require(math.isclose(actual,float(expected),abs_tol=1e-9,rel_tol=1e-10),"费用独立复算不一致")


def observe(symbol, index, prices, market, days, limits, exits, strict, cost):
    if len(days)<WINDOW+1:
        return {"outcome":"young"}
    if exits.get(symbol,"9999")<=days[-1] or exits.get(index,"9999")<=days[-1]:
        return {"outcome":"exit"}
    missing=False
    for name,quotes in ((symbol,prices),(index,market)):
        if any(limits.get((name,d),{}).get("state") in ("halt","delist") for d in days[1:-1]):
            return {"outcome":"limit"}
        for day in (days[0],days[-1]):
            info=limits.get((name,day))
            if info and info["state"] in ("halt","delist","no_buy" if day==days[0] else "no_sell"):
                return {"outcome":"limit"}
            if info is None:
                missing=True
            if day in quotes and quotes[day]["h"]==quotes[day]["l"]:
                return {"outcome":"halt"}
    if any(day not in prices or day not in market for day in days):
        return {"outcome":"gap"}
    if strict and missing:
        return {"outcome":"unverified"}
    def leg(series,rate):
        result=net(series[days[0]]["o"],series[days[-1]]["o"],rate)
        crosscheck(series,days,rate,result)
        return result
    # 期间开盘进入、末日开盘卖出。最差盘中价格只反映单笔压力。
    first=prices[days[0]]["o"]
    return dict(outcome="priced",start=days[0],end=days[-1],net=leg(prices,cost),
                reference=leg(market,cost),stress=leg(prices,cost+20),
                verified=not missing,mae=min(0,min(prices[d]["l"] for d in days[:-1])/first-1)*100)


def summarize(events):
    counts=Counter(r["outcome"] for r in events)
    done=[r for r in events if r["outcome"]=="priced"]
    excess=[r["net"]-r["reference"] for r in done]
    unique=[r["net"]-r["reference"] for r in done if r["first"]]
    return dict(signals=len(events),observed=len(done),counters=dict(counts),
                losses=sum(r["net"]<0 for r in done),checked=sum(r["verified"] for r in done),
                average=mean(r["net"] for r in done) if done else None,
                stress=mean(r["stress"] for r in done) if done else None,
                excess=mean(excess) if done else None,median=median(excess) if done else None,
                independent_n=len(unique),independent=mean(unique) if unique else None,
                worst=min((r["mae"] for r in done),default=None))


def account(days, events, common=False):
    """21 个初始等额子组合。各组合每 21 日独立轮转。缺失窗口不假设回款。"""
    by_day=defaultdict(list)
    for e in events:
        if e["outcome"]!="young":
            by_day[e["day"]].append(e)
    balances=[1.0]*(WINDOW+1)
    ref=balances[:]
    stress=balances[:]
    count=0
    unknown=0
    peak=1.0
    dd=0.0
    for i, day in enumerate(days):
        subset=by_day.get(day,[])
        if not subset:
            continue
        count+=1
        unresolved=[e for e in subset if e["outcome"]!="priced"]
        if unresolved:
            unknown+=len(unresolved)
            continue
        j=i%len(balances)
        for values,key in ((balances,"net"),(ref,"reference"),(stress,"stress")):
            values[j]*=1+mean(r[key] for r in subset)/100
        level=mean(balances)
        peak=max(peak,level)
        dd=min(dd,level/peak-1)
    return dict(origin_days=count, pending=unknown, matched=common,
                net=None if unknown else (mean(balances)-1)*100,
                reference=None if unknown else (mean(ref)-1)*100,
                # 只在到期时更新，不是全部持仓逐日盯市回撤。
                exit_dd=None if unknown else dd*100, stress=None if unknown else (mean(stress)-1)*100)


def period(region, symbols, prices, calendar, feats, limits, exits, strict, cost, begin, end, log):
    index=BENCH[region]
    days=[d for d in calendar if begin<=d<=end]
    by_group={"C":[],"D":[]}
    reasons=Counter()
    rows={}
    triggers=Counter()
    for sym in symbols:
        next_free={"C":0,"D":0}
        hist=Counter()
        for i,d in enumerate(days):
            feat=feats[sym].get(d)
            if d>=exits.get(sym,"9999"):
                reason="post"
            elif not feat or feat["j"] is None:
                reason="unknown"
            elif feat["j"]>=13:
                reason="high"
            else:
                reason="d" if feat["b1"] else "c"
            reasons[reason]+=1
            hist[reason]+=1
            if log:
                log(dict(symbol=sym,date=d,kind="screen",reason=reason,failed=feat["failed"] if feat else []))
            if reason not in ("c","d"):
                continue
            window=observe(sym,index,prices[sym],prices[index],days[i+1:i+2+WINDOW],limits,exits,strict,cost)
            for name in (("C","D") if reason=="d" else ("C",)):
                take=next_free[name]<=i
                if take:
                    next_free[name]=i+WINDOW+1
                rec=dict(symbol=sym,day=d,first=take,group=name,**window)
                by_group[name].append(rec)
                if log:
                    log(dict(kind="window",**rec))
            if reason=="d":
                triggers[window["outcome"]]+=1
                hist[window["outcome"]]+=1
        rows[sym]=dict(hist)
    require(sum(reasons.values())==len(days)*len(symbols),"候选总数不符")
    require(sum(triggers.values())==reasons["d"],"B1 去向不完整")
    eligible={g:{r["day"] for r in events if r["outcome"]!="young"} for g,events in by_group.items()}
    both=eligible["C"]&eligible["D"]
    partial={r["day"] for events in by_group.values() for r in events if r["outcome"]!="priced"}
    common=both-partial
    out=dict(sessions=len(days), candidates=sum(reasons.values()), reasons=dict(reasons),
             full_windows=max(0,len(days)-WINDOW-1),both=len(both),complete_both=len(common),
             securities=rows,events=stamp(by_group))
    for g, events in by_group.items():
        out[g]=dict(summary=summarize(events),all=account(days,events),
                    common=account(days,[r for r in events if r["day"] in common],True))
    return out


def evaluate(region, panel, exits, limits, cost=COST, strict=False, log=None):
    require(type(cost) in (int,float) and math.isfinite(cost) and 0<=cost<=500 and type(strict) is bool,
            "单边总成本需在 0 到 500 个基点之间")
    exits=dict(exits)
    for (s,d),rec in limits.items():
        if rec["state"]=="delist":
            exits[s]=min(d,exits.get(s,"9999"))
    index=BENCH[region]
    require(index in panel and len(panel[index]["prices"])>220,"基准日线无法覆盖预热期")
    calendar=sorted({d for series in panel.values() for d in series["dates"]})
    require(calendar[0]<"2024-01-15" and calendar[-1]>="2026-09-28","源文件已滚动或覆盖不足")
    # 交易限制只用于事后核实成交，不将迟报的停牌与摘牌带入指标计算。
    prices={s:series["prices"] for s,series in panel.items()}
    use="CN" if region=="SH" else region
    ref=features(prices[index],calendar,use)
    symbols=sorted(set(prices)-{index})
    feats={s:features(prices[s],calendar,use,ref) for s in symbols}
    result=dict(rows=sum(len(v) for v in prices.values()), total_dates=len(calendar),
                active=sum(bool(prices[s]) for s in symbols), instruments=len(symbols),
                missing_prices=[s for s in symbols if not prices[s]],cost=cost,strict=strict,
                data=stamp({s:stamp(d) for s,d in panel.items()}))
    for tag,begin,end in (("early",START,"2025-12-31"),("late","2026-01-01",END)):
        result[tag]=period(region,symbols,prices,calendar,feats,limits,exits,strict,cost,begin,end,log)
    return result
