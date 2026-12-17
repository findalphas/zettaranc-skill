"""选择、时机、环境、执行与仓位的增量检验。规则先于观察窗。"""
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
from statistics import mean, median, pstdev

import cohort_data as panels
import factor_calendar216 as timeline
import factor_control216 as control
from engine import indicators, signals, environment
from universe215_sources import require, stamp
from factor_book216 import HORIZON, N, Account, LABELS, compare, legs, pair_book


def slices(series, calendar):
    seq = []
    for d in calendar:
        row = series.get(d)
        if not row or row.get("late"):
            if seq:
                yield seq
                seq = []
        elif row.get("status") != "halt":
            seq.append(dict(row, white=None, yellow=None))
    if seq:
        yield seq


def chart(series, days, market, region):
    """独立重跑三个阈值的完整状态机。不能对既成 B1 结果二次截断。"""
    values = {}
    for bars in slices(series, days):
        if len(bars) < 91:
            continue
        indicators(bars)
        for cutoff in (13, 10, 16):
            seq = [dict(x) for x in bars]
            signals(seq, market, {}, "cn" if region in ("CN", "SH") else "other", j_floor=cutoff)
            for i in range(90, len(seq)):
                v = seq[i]
                day = v["date"]
                if cutoff == 13:
                    values[day] = dict(low=v["l"], last=v["c"], r20=v["r20"], b1=v["b1"],
                                       b2=v["b2"], b3=v["b3"], j=v["j"],
                                       vol=pstdev(t["chg"] for t in seq[i-19:i+1]))
                else:
                    values[day]["j"+str(cutoff)] = v["b1"]
    return values


def financials(observations, region):
    """按披露和修订两个日期截断。没有当时存档的截面仍只属事后研究。"""
    by_symbol = defaultdict(list)
    for row in observations:
        by_symbol[row["symbol"]].append(row)
    for entries in by_symbol.values():
        entries.sort(key=lambda r:(r["period"],not r.get("flash",False),r["known"]),reverse=True)

    def at(sym, day, close):
        r = next((x for x in by_symbol.get(sym, ()) if x["known"] < day and x["period"] < day),None)
        if not r:
            return None,"", "未见可用批次"
        gap = (date.fromisoformat(day)-date.fromisoformat(r["period"])).days
        if gap > (38 if region=="TW" else 190):
            return None, "", "财务过期"
        if region == "TW":
            pe,pb = r["pe"],r["pb"]
            if not pe or not pb or min(pe,pb) <= 0:
                return None,"","缺有效正倍数"
            # 估值截面代理。PB/PE 是隐含账面回报，非公告 ROE。
            return pe <= 25 and pb/pe >= .08, "", "台股倍数 "+r["period"]
        need = ("profit","sales_growth","income_growth","roe")
        if any(r[k] is None for k in need):
            return None,r["sector"],"缺利润或同比"
        good = (r["profit"] > 0 and r["sales_growth"] > 0 and
                r["income_growth"] > 0 and r["roe"] > 0)
        return good,r["sector"],("快报 " if r.get("flash") else "季报 ")+r["period"]
    return at


def csv_data(prices, pool, end):
    groups = panels.pool_records(pool, end)
    require(len(groups)==1, "请单市场检验，跨市场不能共用交易日历")
    region, group = next(iter(groups.items()))
    quotes = panels.prices(prices,end)
    bench = group["benchmark"]
    members = {rows[0]["symbol"]: rows for rows in group["members"].values()}
    require(bench in quotes, "缺本地基准")
    relevant = {bench,*members} | {r["sector"] for values in members.values() for r in values if r["sector"]}
    quotes = {s: rows for s,rows in quotes.items() if s in relevant}
    exits, visible = {}, {}
    for s, hist in members.items():
        for v in group["delistings"].get(hist[0]["id"], []):
            # 物理退出约束计价。只有当时已知的退出才能改变选择。
            exits[s] = min(exits.get(s,"9999"),v["since"])
            visible[s] = min(visible.get(s,"9999"),max(v["since"],v["known_on"]))
    def at(sym, day, close):
        r, state = panels.at(members[sym],day)
        if state not in ("watch","focus"):
            return None,"","名单外或待核"
        sector = r["sector"]
        if any(r[k] is None for k in ("quality","leader","fair_value")) or not r["source"]:
            return None,sector,"缺质量、龙头、公允价或依据"
        return r["quality"] and r["leader"] and close <= r["fair_value"],sector,"名单 "+r["since"]
    at.visible_exits = visible
    at.teaching = (bench=="MKT.US" and sorted(members)==["AAA.US","BBB.US","CCC.US","DDD.US"]
                   and all(rows[0]["source"]=="模拟名单" for rows in members.values()))
    return region, bench, list(members), quotes, exits, at


def selections(members, quotes, bench, region, calendar, lookup, exits, begin, end, detail=None):
    """第一遍仅按收盘可见条件截面选股。名单后的路径由第二遍另行计价。"""
    market = panels.features(quotes[bench], calendar, region)
    universe = defaultdict(dict)
    reasons = Counter()
    days = [d for d in calendar if begin<=d<=end]
    for sym in sorted(members):
        tech = chart(quotes.get(sym,{}),calendar,market,region)
        for d in days:
            rec = tech.get(d)
            if d >= getattr(lookup,"visible_exits",exits).get(sym,"9999"):
                if detail:
                    detail(dict(kind="candidate",day=d,symbol=sym,reason="已退出",orders=[]))
                reasons["已退出"] += 1
                continue
            if not rec or rec["j"] is None:
                if detail:
                    detail(dict(kind="candidate",day=d,symbol=sym,reason="缺行情或连续预热",orders=[]))
                reasons["缺行情或连续预热"] += 1
                continue
            selected, sector, why = lookup(sym,d,rec["last"])
            if why == "名单外或待核":
                if detail:
                    detail(dict(kind="candidate",day=d,symbol=sym,reason=why,orders=[]))
                reasons[why] += 1
                continue
            reasons[why if selected is None else ("筛选通过" if selected else "筛选未过")] += 1
            universe[d][sym] = dict(rec, selected=selected, sector=sector, why=why)
    sector_data = {}
    strata = {}
    plan, controls_by_day = {}, {}
    for d in days:
        ref = market.get(d)
        env = environment(ref,None,"cn" if region in ("CN","SH") else "other")[0]
        conditions = env not in ("防守","未知")
        sectors = defaultdict(list)
        group = universe[d]
        for sym, rec in group.items():
            if rec["sector"]:
                sectors[rec["sector"]].append(rec["r20"])
        orders = {k:[] for k in LABELS}
        for s,v in group.items():
            sec = v["sector"]
            if sec and sec in quotes and sec != bench:
                if sec not in sector_data:
                    sector_data[sec] = panels.features(quotes[sec],calendar,region)
                strength = sector_data[sec].get(d,{}).get("r20")
            elif sec and len(sectors[sec])>=3:
                strength = (sum(sectors[sec])-v["r20"])/(len(sectors[sec])-1)
            else:
                strength = None
            eligible = v["selected"] is not None
            selected = bool(v["selected"])
            b1 = v["b1"]
            both = b1 and selected
            sector_ok = strength is not None and ref is not None and strength > ref["r20"]
            base = both and conditions and sector_ok
            flags = dict(A=eligible,B=selected,C=eligible and b1,D=both,E=both and conditions,
                         F=base,G=base,H=base and v["low"]<v["last"],I=selected and v["b2"],
                         J=selected and v["b3"],K=eligible and v["j"]<13,L=selected and v["j10"],
                         M=selected and v["j16"],U=b1)
            for key, flag in flags.items():
                if flag:
                    orders[key].append(s)
            if detail:
                detail(dict(kind="candidate",day=d,symbol=s,reason=v["why"],selected=v["selected"],
                            env=env,sector=sec,relative=None if strength is None or ref is None else strength-ref["r20"],
                            orders=[k for k, flag in flags.items() if flag]))
        for k, chosen in orders.items():
            if not chosen:
                continue
            weight = 1/len(chosen)
            basket = []
            for s in chosen:
                v = group[s]
                ratio = 1-v["low"]/v["last"]
                size = min(weight,.25,.01*weight/ratio) if k=="H" else weight
                basket.append((s,size,v["low"] if k in ("G","H") else None))
            orders[k] = basket
        # D 与 A 内未通过选股且未触发的同行业、同历史波动档对照。仅事前匹配。
        peers = defaultdict(list)
        def cell(v):
            return (v["sector"], min(4,int(v["vol"])))
        for sym,v in group.items():
            if v["sector"] and v["selected"] is False and not v["b1"]:
                peers[cell(v)].append(sym)
        controls = [(s,peers[cell(group[s])][:]) for s,_,_ in orders["D"] if peers.get(cell(group[s]))]
        # 四个互斥格共同存在才对比。同一格成员等权，格间等权，先按日合并。
        strata[d] = {}
        for sym,v in group.items():
            if v["selected"] is None:
                continue
            key = (v["sector"], min(4, int(v["vol"])), env)
            arm = 2*int(bool(v["selected"])) + int(bool(v["b1"]))
            strata[d].setdefault(key, [[],[],[],[]])[arm].append(sym)
        plan[d] = orders,controls
        controls_by_day[d] = control.peers(group,orders)
    require(sum(reasons.values())==len(days)*len(members), "候选对账失败")
    return dict(plan=plan, controls=controls_by_day, strata=strata, reasons=dict(reasons), days=days, symbols=len(members),
                candidates=len(days)*len(members), selection=stamp(plan))

def evaluate(scan, quotes, benchmark, exits, cost=10, tax=0, strict=False, detail=None):
    require(all(type(v) in (int, float) and 0<=v<=500 for v in (cost,tax)) and type(strict) is bool,
            "成本与卖出税需在 0 到 500 基点")
    days = scan["days"]
    require(len(days)>N, "区间不足一个完整观察窗")
    books = {k:Account(days) for k in LABELS}
    diagnostic = control.Diagnostic(scan)
    matched, match_n, missing, skipped = [], 0, 0, 0
    four, cells, incomplete = [], 0, 0
    breakdown=defaultdict(list)
    for i, day in enumerate(days):
        subset, peers = scan["plan"][day]
        span = days[i+1:i+2+HORIZON]
        @lru_cache(None)
        def reference(n):
            # 同仓参照只核对实际持有区间。基准以相同费率、相同进出点模拟。
            ref = quotes[benchmark]
            if not span or n >= len(span):
                return None
            seq = span[:n+1]
            for t in seq:
                row = ref.get(t)
                if not row or row.get("late") or row.get("status") in ("halt","delist"):
                    return None
            for t in (seq[0],seq[-1]):
                row = ref[t]
                if row["h"] == row["l"] or (strict and not row.get("status")):
                    return None
                if row.get("status") in (("limit_up","no_buy") if t==seq[0] else ("limit_down","no_sell")):
                    return None
            fee = cost/20000
            factor = (1-fee)/(1+fee)
            initial = ref[seq[0]]["o"]
            last = ref[seq[-1]]["o"]/initial*factor**2
            return [ref[d]["c"]/initial*factor for d in seq[:-1]] + [last]*(N-n)
        @lru_cache(None)
        def price(symbol, line):
            reason, leg = legs(quotes[symbol], span, line, cost, tax, strict, exits.get(symbol))
            if not leg:
                return reason,None,None
            ref = reference(leg[1])
            if not ref:
                return "benchmark",None,None
            return "done",leg,ref
        for key, orders in subset.items():
            books[key].add(i, orders, price, reference(HORIZON))
            if detail:
                for s,weight,line in orders:
                    reason, leg, ref = price(s,line)
                    detail(dict(kind="order",group=key,day=day,symbol=s,weight=weight,stop=line,
                                outcome=reason,exit=span[leg[1]] if leg else None,
                                net=(leg[0][-1]-1)*100 if leg else None,reference=(ref[-1]-1)*100 if ref else None))
        diagnostic.add(i,day,subset,price,reference(HORIZON),detail)
        if i+N>=len(days):
            continue
        daily=[]
        for (sector, vol, env), groups in scan.get("strata",{}).get(day,{}).items():
            for s in groups[3]:
                state,leg,index = price(s,None)
                value=(leg[0][-1]-index[-1])*100 if leg else None
                for label in ("行业 · "+(sector or "未核"),"环境 · "+env,"波动档 · "+str(vol)):
                    breakdown[label].append(value)
            if not sector or not all(groups):
                continue
            calc=[[price(s,None)[1] for s in subset_] for subset_ in groups]
            if any(not all(group) for group in calc):
                incomplete+=1
                continue
            neither, timing, pick, both = [mean(item[0][-1] for item in group) for group in calc]
            daily.append(100*((both-pick)-(timing-neither)))
            cells+=1
        four.append(mean(daily) if daily else None)
        good = []
        skipped += len(subset["D"])-len(peers)
        for s,controls in peers:
            compared = [price(code,None)[1] for code in [s]+controls]
            if not all(compared):
                missing += 1
                continue
            good.append((compared[0][0][-1]-mean(item[0][-1] for item in compared[1:]))*100)
            match_n += 1
        matched.append(mean(good) if good else None)
    stats = {k:v.finish() for k,v in books.items()}
    breakdown_table={}
    for k, vals in breakdown.items():
        observed=[x for x in vals if x is not None]
        breakdown_table[k]=dict(count=len(vals),priced=len(observed),mean=mean(observed) if observed else None,
                                worst=min(observed,default=None))
    return dict(groups=stats, diagnostic=diagnostic.finish(books,stats),
                strata=breakdown_table, matched_interaction=dict(pair_book(four),cells=cells,
                incomplete=incomplete), differences=compare(books,stats), pairs=dict(pair_book(matched),
                priced=match_n, missing=missing, no_match=skipped),cost=cost,tax=tax,strict=strict)


def experiment(region, benchmark, members, prices, exits, lookup, first, last,
               cost=10, tax=0, strict=False, detail=None, calendar=None, pressure=True, year_csv=""):
    panels.day(first)
    panels.day(last)
    require(first<last and benchmark in prices and prices[benchmark], "缺参照或日期顺序错误")
    calendar, clock = timeline.timeline(region,benchmark,prices,first,last,lookup,calendar,year_csv)
    scan = selections(members,prices,benchmark,region,calendar,lookup,exits,first,last,detail)
    result = evaluate(scan,prices,benchmark,exits,cost,tax,strict,detail)
    if pressure and cost<=480:
        shock = evaluate(scan,prices,benchmark,exits,cost+20,tax,strict)
        result["pressure"] = {k:{f:p[f] for f in ("net","event","excess")} for k,p in shock["groups"].items()}
    result.update({k:v for k,v in scan.items() if k not in ("plan","days","strata","controls")})
    result.update(calendar=clock,first=scan["days"][0], last=scan["days"][-1], sessions=len(scan["days"]),
                  market=region, benchmark=benchmark)
    control.validate(result)
    return result


def dispatch(root,action,p):
    from factor_view216 import handle
    return handle(root,action,p)
