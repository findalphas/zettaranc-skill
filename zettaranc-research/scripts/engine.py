"""日线研究引擎。只使用当前行及已完成的历史行。参数与来源见 references/rules.md。"""
import csv
import math
from datetime import date
from metrics import ema
from price_math import decimal_value, pct


PROFILES = {
    "base": "V1.2 基线",
    "volume": "B2 量增至少20%",
    "relative": "B1 个股低区",
    "dual30": "B1 累计双30",
    "lines": "B1 双线上行",
    "midpoint": "B3 守B2实体中点",
}


def load_bars(path, end):
    if not path:
        return []
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            t = date.fromisoformat(row["date"])
            if t > end:
                continue
            if out and t.isoformat() <= out[-1]["date"]:
                raise ValueError(f"{path} 第{n}行日期重复或逆序")
            def num(k):
                x = float(row[k])
                if not math.isfinite(x):
                    raise ValueError(f"{path} 第{n}行非有限值")
                return x
            o,h,l,c,v = map(num, "open high low close volume".split())
            if min(l,v) <= 0 or l > min(o,c) or h < max(c,o):
                raise ValueError(f"{path} 第{n}行价量异常或非交易日")
            rec = dict(date=str(t), o=o,h=h,l=l,c=c,v=v)
            late = bool(row.get("observed_on") and date.fromisoformat(row["observed_on"]) > t)
            rec["late"] = late
            for key in ("turnover","breadth","amv","needle","yellow","white","chip_low","chip_high","holders"):
                x = num(key) if row.get(key) and not late else None
                if x is not None:
                    if (key == "turnover" and x < 0 or key == "breadth" and not 0 <= x <= 100
                        or key in ("white","yellow") and x <= 0 or key == "needle" and x not in (0,20,30)
                        or key in ("chip_low","chip_high") and not 0 <= x <= 100
                        or key == "holders" and (x <= 0 or not x.is_integer())):
                        raise ValueError(f"{path} 第{n}行{key}超范围")
                rec[key] = x
            if (rec["chip_low"] or 0)+(rec["chip_high"] or 0)>100.000001:
                raise ValueError("高低两个互斥价格区间的筹码占比之和超过100%")
            out.append(rec)
    return out


def _average(values):
    """内部序列已转换为十进制，均值保留到最终输出。"""
    return sum(values) / len(values)


def indicators(rows):
    prices, weeks = [], []
    k = d = 50.
    w = a = b = dea = w2 = week = None
    valid = False
    for i,r in enumerate(rows):
        c = r["c"]
        now = date.fromisoformat(r["date"]).isocalendar()[:2]
        if week and now != week:
            weeks.append(prices[-1])
        week = now
        r["patch"] = None
        if len(weeks) >= 233:
            x,y,z = [_average(weeks[-n:]) for n in (55,144,233)]
            r["patch"] = x > y > z and all(weeks[-1] > weeks[-n-1] for n in (55,144))
        prices.append(decimal_value(c))
        a,b = ema(a,c,12),ema(b,c,26)
        dif = a-b
        dea = ema(dea,dif,9)
        w = ema(w,c,10)
        w2 = ema(w2,w,10)
        r.update(dif=dif,dea=dea,ema2=w2,chg=pct(c,prices[-2]) if i else 0)
        for n in (20,60):
            if i >= n-1:
                r["ma"+str(n)] = float(_average(prices[-n:]))
        if i >= 23:
            r["bbi"] = float(_average([_average(prices[-n:]) for n in (3,6,12,24)]))
        if i >= 8:
            lo = min(x["l"] for x in rows[i-8:i+1])
            hi = max(x["h"] for x in rows[i-8:i+1])
            if hi > lo:
                k = (2*k+100*(c-lo)/(hi-lo))/3
                d = (2*d+k)/3
                valid = True
        r["j"] = 3*k-2*d if valid else None
        if i < 60:
            continue
        r["flows"] = [x["amv"] for x in rows[i-2:i+1]]
        prior = rows[i-20:i]
        floor,cap = min(x["l"] for x in prior),max(x["h"] for x in prior)
        volume = decimal_value(r["v"])
        v5 = _average([decimal_value(x["v"]) for x in prior[-5:]])
        r.update(floor=floor, cap=cap, ratio=float(volume/v5), dayvol=float(volume/decimal_value(prior[-1]["v"])),
                 r5=pct(c,prices[-6]),r20=pct(c,prices[-21]),slope=pct(r["ma20"],rows[i-5]["ma20"]),
                 dd=pct(c,max(cap,r["h"])),bias=pct(c,r["ma20"]))
        r["trend"] = (1 if c > r["ma20"] > r["ma60"] and r["slope"] > 0 else
                      -1 if c < r["ma20"] < r["ma60"] and r["slope"] < 0 else 0)
    return {r["date"]:r for r in rows[60:]}


def environment(m,s,mode):
    if not m:
        return "未知","缺同日基准或不足61根","补同市场基准，禁止由单股反推"
    breadth,amv = m["breadth"],m["amv"] if mode == "cn" else None
    weak = breadth is not None and breadth < 40
    strong = breadth is not None and breadth >= 60
    outflow = amv is not None and amv <= -2.3
    inflow = amv is not None and amv >= 4
    rs = s["r20"]-m["r20"] if s else None
    shock = m["r5"] <= -5 or m["chg"] <= -3
    if outflow or shock or m["trend"] == -1:
        tag = "防守"
    elif m["trend"] == 1 and strong and inflow and rs is not None and rs > 0:
        tag = "扩散进攻候选"
    elif m["trend"] == 1 and not weak:
        tag = "偏强待核"
    else:
        tag = "分化或震荡"
    def num(x):
        return "缺" if x is None else f"{x:+.2f}%"
    flow = num(amv) if mode == "cn" else "跨市场禁用"
    val_rs = "缺数据" if rs is None else f"{rs:+.2f}个百分点"
    msg = (f"基准收{m['c']:.3f}，MA20/60 {m['ma20']:.3f}/{m['ma60']:.3f}，20线五日斜率{num(m['slope'])}，"
           f"当日/5日/20日 {num(m['chg'])}/{num(m['r5'])}/{num(m['r20'])}，量/前五均{m['ratio']:.2f}，"
           f"上涨占比{num(breadth)}，0AMV {flow}，板块20日超额{val_rs}")
    counter = []
    if m["trend"] == 1 and weak: counter.append("指数强但宽度弱，查权重贡献")
    if tag == "防守" and (strong or inflow or m["trend"] == 1): counter.append("仍有强势分项，检查局部修复")
    if rs is not None and rs <= 0: counter.append("板块落后")
    if breadth is None or amv is None or rs is None: counter.append("存在缺项，不能确认增量扩散")
    counter.append("若宽度回升、资金回流且重站双均线则重审防守" if tag=="防守" else "若宽度收窄、资金转负或放量失守前低则降级")
    if mode=="cn" and amv is not None:
        recent=m["flows"]
        msg+="，近三次0AMV "+"/".join("缺" if v is None else f"{v:g}%" for v in recent)
        if any(v is None for v in recent): counter.append("缺连续性数据")
        elif recent[-1]<recent[-2]: counter.append("增量指标较前日转弱")
    return tag,msg,"，".join(counter)


def _turnover(rows):
    if not rows or any(x["turnover"] is None for x in rows):
        return None
    return float(sum(decimal_value(x["turnover"]) for x in rows))


def structure(rows,i):
    r = rows[i]
    c = r["c"]
    wave = rows[i-30:i]
    peak = max(range(30),key=lambda j:wave[j]["h"])
    leg = wave[:peak+1]
    base = min(range(len(leg)), key=lambda j:leg[j]["l"])
    leg = leg[base:]
    top,low = leg[-1]["h"],leg[0]["l"]
    rise = pct(top,low)
    impulse = [x for x in leg if x["chg"] >= 3 and x["c"] > x["o"]]
    flow = _turnover(impulse)
    main3=sorted(impulse,key=lambda x:-x["v"])[:3]
    three = _turnover(main3) if len(main3)==3 else None
    r.update(three=three,dual30=three<=30 and rise<=30 if three is not None else None,
             wave_start=leg[0]["date"],wave_peak=leg[-1]["date"],
             impulse_days=[x["date"] for x in impulse],
             all30=flow<=30 and rise<=30 if flow is not None else None)
    move = rise >= 8 and len(leg)>=2 and any(x["ratio"]>=1.25 and x["c"]>x["o"] for x in leg)
    retreat = wave[peak+1:]+[r]
    recent = retreat[-3:]
    dry = (len(retreat)>=2 and
           sum(decimal_value(x["v"]) for x in recent) * len(leg) * 5 <
           sum(decimal_value(x["v"]) for x in leg) * len(recent) * 4)
    held = min(x["l"] for x in retreat) > low
    hot = rise>40 or (flow is not None and flow>40)
    high_price = decimal_value(r["h"])
    span = high_price - decimal_value(r["l"])
    upper = float((high_price - decimal_value(max(c, r["o"]))) / span) if span else 0.
    amplitude = pct(r["cap"],r["floor"])
    high = high_price * 100 >= decimal_value(r["cap"]) * 95 and amplitude>=15
    s1 = high and r["ratio"] >= 2
    breakout = c>r["cap"] and c>r["o"] and r["ratio"]>=1.2
    red = c<r["o"] and r["chg"]<0
    heavy = red and r["ratio"]>=1.3
    prior = rows[i-1]
    trap = (prior.get("breakout",False) and red and
            decimal_value(r["v"]) * 4 >= decimal_value(prior["v"]) * 3)
    failed = trap and r["chg"]<=-3 and r["ratio"]>1
    dist = sum(x["chg"]<-1 and x["ratio"]>1.2 for x in rows[i-4:i+1])
    danger = failed or (high and (heavy or (s1 and (upper>=.35 or r["chg"]<1)))) or (rise>=15 and dist>=2 and c<r["ma20"])
    wash = move and held and dry and -20 <= r["dd"] <= -3 and not heavy and not hot and not trap
    base_ok = amplitude<18 and abs(r["slope"])<2 and c>=r["floor"]
    hits = sum(x["ratio"]>=1.35 and x["c"]>x["o"] and x["chg"]>1 for x in rows[i-19:i+1])
    ref = r["cap"] if breakout else r["ma20"]
    line_test = f"已收至{ref:.3f}或以下，拉升依据削弱" if c<=ref else f"若收至{ref:.3f}或以下则重评"
    tests = {
        "建仓": (base_ok and hits>=2 and not breakout and dist<2, f"前20日振幅{amplitude:.1f}%，20日放量阳{hits}次，均线斜率{r['slope']:.1f}%","或为滞涨换手，"+(f"已跌破{r['floor']:.3f}" if c<r["floor"] else f"收破{r['floor']:.3f}否决")),
        "洗盘": (wash, f"起涨低{low:.3f}到峰{top:.3f}涨{rise:.1f}%，有量推进{move}，缩量{dry}，守低{held}，过热{hot}",f"也可能买盘枯竭，放量破{low:.3f}或反弹落后则推翻"),
        "拉升": (breakout or (r["trend"]==1 and r["r5"]>2 and r["dd"]>-4),f"量价突破{breakout}，5日{r['r5']:+.1f}%，距近期高{r['dd']:.1f}%","警惕假突破，"+line_test),
        "出货": (danger,f"高区{high}，S1预警{s1}，上影占{upper:.0%}，5日放量跌{dist}次，首阴量警报{trap}",f"可能是分歧换手，放量收复{max(top,r['h']):.3f}重评")
    }
    if wash:
        extra = ("收盘仍低于20日均线" if c<r["ma20"] else
                 "动量仍在零轴下" if r["dif"]<0 else
                 "近五日仍为负收益" if r["r5"]<0 else "尚未越过本轮高点" if c<=top else "需排除反弹末段")
        tests["洗盘"] = (wash, tests["洗盘"][1],extra+"。"+tests["洗盘"][2])
    if danger and c>r["ma20"]:
        tests["出货"]=(danger,tests["出货"][1],"仍守20日线。"+tests["出货"][2])
    if tests["拉升"][0] and (r["ratio"]<1 or upper>.35):
        tests["拉升"]=(True,tests["拉升"][1],("量低于前五均" if r["ratio"]<1 else "上影偏长")+"。"+tests["拉升"][2])
    if tests["建仓"][0] and r["r20"]<0:
        tests["建仓"]=(True,tests["建仓"][1],"二十日收益仍负。"+tests["建仓"][2])
    matches = [key for key,(ok,*_) in tests.items() if ok]
    label = "出货风险" if danger else "待辨" if not matches else "/".join(matches)+"候选"
    r.update(tests=tests,stage=label,upper=upper,s1=s1,trap=trap,failed=failed,breakout=breakout,
             hot=hot,turn=flow,move=move,held=held,dry=dry,wash=wash,low=low,rise=rise,danger=danger)


def signals(rows, market, sector, mode, profile="base", *, j_floor=13, volume_floor=None, dual_limit=30):
    if profile not in PROFILES:
        raise ValueError("未知规则版本")
    active = broken = None
    journal = []
    for i in range(90,len(rows)):
        r,p = rows[i],rows[i-1]
        structure(rows,i)
        m,s = market.get(r["date"]),sector.get(r["date"])
        r["env"] = environment(m,s,mode)
        r["excess"] = r["r20"]-m["r20"] if m else None
        c,j = r["c"],r["j"]
        up = c > r["o"] and c>p["c"]
        today = []
        def event(label,level):
            journal.append(dict(date=r["date"],event=label,line=level))
            today.append(journal[-1])
        prev = active
        if active:
            age = i-active["i"]
            if c <= active["line"] or r["failed"] or r["danger"]:
                event(active["type"]+"失效",active["line"])
                if active["type"]=="B1 缩量回撤" and c<=active["line"]:
                    broken = dict(i=i,old=active,low=r["l"],high=r["h"],v=r["v"],shock=r["ratio"]>=1.4 and r["chg"]<=-3)
                active = None
            elif age > {1:5,2:2,3:10}[active["step"]]:
                event(active["type"]+"观察到期",active["line"])
                active = None
        def mark(step,name,line):
            nonlocal active,broken
            event(name,line)
            active = dict(step=step,type=name,date=r["date"],i=i,line=line)
            broken = None
        clean = not (r["danger"] or r["s1"] or r["trap"])
        history = [x["j"] for x in rows[i-60:i] if x["j"] is not None]
        j_limit = sorted(history)[11] if len(history)==60 else None
        r["j_limit"] = j_limit
        low_j = j is not None and j<j_floor
        if profile=="relative":
            low_j = j is not None and j_limit is not None and j <= j_limit
        stable = r["l"]>=p["l"] or c>=p["c"]
        line_ready = None not in (r["white"],r["yellow"],p["white"],p["yellow"])
        rising = (r["white"]>r["yellow"] and r["white"]>p["white"] and
                  r["yellow"]>=p["yellow"] and c>r["yellow"]) if line_ready else None
        b1_checks = {"回撤结构":r["wash"],"J低区":low_j if j is not None and
                     (profile!="relative" or j_limit is not None) else None,
                     "企稳":stable,"量不超五均":r["ratio"]<=1,"无风险形态":clean,
                     "序列窗口空闲":not broken and not prev}
        if profile=="dual30":
            total = r["turn"]
            b1_checks["推进段累计双30"] = (total<=dual_limit and r["rise"]<=dual_limit
                                      if total is not None else None)
        if profile=="lines":
            b1_checks["双线上行"] = rising
        b1 = all(b1_checks.values())
        threshold = volume_floor if volume_floor is not None else (1.2 if profile=="volume" else None)
        close = decimal_value(c)
        volume, prior_volume = decimal_value(r["v"]), decimal_value(p["v"])
        b2_checks = {"有效B1":active is not None and active["step"]==1,
                     "收阳上涨":up,"涨幅至少4%":close * 100 >= decimal_value(p["c"]) * 104,
                     f"量增至少{threshold-1:.0%}" if threshold is not None else "量增":
                         volume >= prior_volume * decimal_value(threshold) if threshold is not None else volume > prior_volume,
                     "J回升且低于55":p["j"]<j<55 if None not in (j,p["j"]) else None,
                     "无风险形态":clean}
        b2 = all(b2_checks.values())
        parent = rows[active["i"]] if active and active["step"]==2 else None
        b3_checks = {"有效B2":parent is not None,"收阳上涨":up,
                     "实体不超3%":c > r["o"] and close * 100 <= decimal_value(r["o"]) * 103,
                     "收盘越过B2":bool(parent and c>parent["c"]),"无风险形态":clean}
        b3 = all(b3_checks.values())
        r["checks"] = {"B1":b1_checks,"B2":b2_checks,"B3":b3_checks}
        reclaim = special = False
        if broken and i > broken["i"]:
            if i-broken["i"]>3 or r["l"]<broken["low"]:
                broken = None
            elif clean:
                reclaim = up and c>max(broken["high"],broken["old"]["line"]) and r["v"]>max(p["v"],broken["v"])
                special = (broken["shock"] and j is not None and j<0 and c>=p["c"]
                           and volume * 10 < decimal_value(broken["v"]) * 7 and c>=r["o"])
        if b3:
            line = float((decimal_value(parent["o"]) + decimal_value(parent["c"])) / 2) if profile=="midpoint" else r["l"]
            mark(3,"B3 中继",line)
        elif b2:
            subtype = "双口径" if volume * 5 >= prior_volume * 6 else "仅增量版"
            mark(2,"B2 "+subtype+("·平台突破" if r["breakout"] else "·回升确认"),min(x["l"] for x in rows[active["i"]:i+1]))
        elif reclaim or special:
            mark(1,"SB1 放量反包" if reclaim else "超级B1 二次企稳",broken["low"])
        elif b1:
            mark(1,"B1 缩量回撤",r["l"])
        pit = min(range(i-15,i-2),key=lambda a:rows[a]["l"])
        second = (up and p["l"]>rows[pit]["l"] and p["l"]==min(x["l"] for x in rows[pit+1:i])
                  and p["l"]<rows[i-2]["l"] and r["l"]>=p["l"] and c>p["h"] and clean)
        shock = bool(m and (m["r5"]<=-5 or m["chg"]<=-3))
        deep = shock and r["dd"]<=-10
        r.update(active=active,prior=prev,second=second,pit=rows[pit]["l"],deep=deep,stable=stable,today=today,
                 b1=b1,b2=b2,b3=b3,reclaim=reclaim,special=special,broken=broken)
    return journal
