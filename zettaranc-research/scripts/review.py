"""以日线为序逐根观察，保留每个截面及独立规则分支。"""
from engine import PROFILES, signals


def line_state(r, p):
    w,y = r["white"],r["yellow"]
    prior = p["white"],p["yellow"]
    missing = [name for name,x in zip(("当日白线","当日黄线","昨日白线","昨日黄线"),(w,y,*prior)) if x is None]
    result = dict(white=w,yellow=y,missing=missing,order=None,cross=None,
                  white_change=None,yellow_change=None,events=[])
    if None in (w,y):
        return result
    result["order"] = "白上黄下" if w>y else "白下黄上" if w<y else "双线重合"
    for name,value in (("白线",w),("黄线",y)):
        old = p["white" if name=="白线" else "yellow"]
        if old is not None and p["c"]>old and r["c"]<=value:
            result["events"].append("收盘失守"+name)
        elif old is not None and p["c"]<=old and r["c"]>value:
            result["events"].append("收盘收复"+name)
        elif r["l"]<=value<r["c"]:
            result["events"].append("日低触及"+name+"收盘值且收盘在上")
    if not missing:
        result.update(white_change=w-prior[0],yellow_change=y-prior[1],
                      cross="上穿" if prior[0]<=prior[1] and w>y else
                            "下穿" if prior[0]>=prior[1] and w<y else "未交叉")
    return result


def key_candle(r, previous):
    """只跟踪最近一次关键 K。替换前先判断旧锚，当根不自证。"""
    old = None
    if previous:
        old = dict(previous,age=previous["age"]+1)
        sign = old["direction"]
        if (sign>0 and r["c"]<=old["low"]) or (sign<0 and r["c"]>=old["high"]):
            old["status"] = "失效"
        elif old["age"]>10:
            old["status"] = "到期"
        elif (sign>0 and r["c"]>old["high"]) or (sign<0 and r["c"]<old["low"]):
            old["status"] = "已延续"
        elif (r["c"]-old["pivot"])*sign <= 0:
            old["status"] = "退回原区间"
    kind = None
    if r["c"]<r["floor"] and r["ratio"]>=1.3 and r["c"]<r["o"]:
        kind,sign,pivot = "放量破位",-1,r["floor"]
    elif r["s1"] and (r["upper"]>=.35 or r["chg"]<1):
        kind,sign,pivot = "高区衰竭预警",-1,(r["h"]+r["l"])/2
    elif r["breakout"] and not r["danger"]:
        kind,sign,pivot = "放量突破",1,r["cap"]
    elif r["l"]<r["floor"]<r["c"] and r["c"]>r["o"] and r["ratio"]>=1.3:
        kind,sign,pivot = "破低收复",1,r["floor"]
    if kind:
        current = dict(date=r["date"],kind=kind,direction=sign,pivot=pivot,ratio=r["ratio"],
                       low=r["l"],high=r["h"],age=0,status="待验证")
        return current, old
    if old and old["status"] in ("失效","到期"):
        return None, old
    return old, None


def chips(r, prior):
    changes = {}
    for k in ("chip_low","chip_high","holders"):
        if r.get(k) is None or prior[k] is None:
            changes[k] = None
        else:
            day,value = prior[k]
            changes[k] = dict(since=day,delta=r[k]-value)
        if r.get(k) is not None:
            prior[k] = (r["date"],r[k])
    lo,hi = changes["chip_low"],changes["chip_high"]
    migration = None
    if lo and hi and lo["since"]==hi["since"]:
        migration = ("向上迁移" if lo["delta"]<0<hi["delta"] else
                     "向下迁移" if lo["delta"]>0>hi["delta"] else "未见同向转移")
    return dict(low=r.get("chip_low"),high=r.get("chip_high"),holders=r.get("holders"),
                migration=migration,changes=changes,turnover=r["turn"],three=r["three"],
                all30=r["all30"],three30=r["dual30"],wave_start=r["wave_start"],
                wave_peak=r["wave_peak"],impulse_days=r["impulse_days"])


def verdict(row):
    return dict(signal=row["active"],checks=row["checks"],events=row["today"],
                triggers=[k for k in ("b1","reclaim","special","b2","b3") if row[k]])


def review(rows,market,sector,mode,selected,compare,limit):
    if limit<0:
        raise ValueError("回放根数不可为负")
    start = max(90,len(rows)-max(limit,1))
    tracks = {selected:rows}
    if compare:
        for profile in PROFILES:
            if profile!=selected:
                other = [dict(r) for r in rows]
                signals(other,market,sector,mode,profile)
                tracks[profile] = other
    history = []
    anchor = None
    prior = dict.fromkeys(("chip_low","chip_high","holders"))
    for i,r in enumerate(rows):
        if i<90:
            for k in prior:
                if r.get(k) is not None:
                    prior[k] = (r["date"],r[k])
            continue
        anchor, retired = key_candle(r,anchor)
        change = chips(r,prior)
        if i<start:
            continue
        branches = {k:verdict(track[i]) for k,track in tracks.items()}
        def outcome(v):
            return v["signal"],v["triggers"],v["events"]
        base = branches.get("base",branches[selected])
        diffs = [k for k,v in branches.items() if outcome(v)!=outcome(base)]
        stage = {name:dict(match=match,evidence=why,counter=counter)
                 for name,(match,why,counter) in r["tests"].items()}
        history.append(dict(date=r["date"],close=r["c"],stage=r["stage"],hypotheses=stage,
                            key=anchor,retired=retired,lines=line_state(r,rows[i-1]),chips=change,
                            j=r["j"],j_limit=r["j_limit"],branches=branches,differences=diffs,
                            late=r["late"],position_b2=r["second"],
                            position_b3=r["deep"] if r["date"] in market else None,needle=r["needle"]))
    return dict(profile=selected,profiles={k:PROFILES[k] for k in tracks},
                current=history[-1],replay=history if limit else [])


def fmt(v):
    if isinstance(v,bool):
        return "通过" if v else "未通过"
    return "缺" if v is None else f"{v:.3f}".rstrip("0").rstrip(".")


def short(v):
    s = v["signal"]
    return f"{s['type']} · {s['date']} · {fmt(s['line'])}" if s else "无"


def summary(data,prefix):
    r = data["current"]
    lines = ["## 结构复核　"+PROFILES[data["profile"]],
             f"[版本口径与反例]({prefix}references/comparison.md)　·　[逐日算法]({prefix}scripts/review.py)"]
    for title,key in (("关键 K",r["key"]),("此前关键 K",r["retired"])):
        if key:
            invalid = "收盘不高于 "+fmt(key["low"]) if key["direction"]>0 else "收盘不低于 "+fmt(key["high"])
            lines.append(f"**{title}**　{key['date']} {key['kind']}，量比 {fmt(key['ratio'])}，"
                         f"参考位 {fmt(key['pivot'])}，{key['status']}。失效条件为{invalid}。")
    if not r["key"]:
        lines.append("当前没有在跟踪的关键 K，单根异动不确认趋势。")
    d = r["lines"]
    lines.append("**双线**　"+(d["order"] or "位置待核")+"，"+(d["cross"] or "交叉待核")
                 +"，白线变化 "+fmt(d["white_change"])+"，黄线变化 "+fmt(d["yellow_change"])
                 +"。"+"、".join(d["events"])+("　缺 "+"、".join(d["missing"]) if d["missing"] else ""))
    c = r["chips"]
    delta = lambda k: fmt(c["changes"][k]["delta"] if c["changes"][k] else None)
    lines.append(f"**筹码**　{c['wave_start']} 至 {c['wave_peak']}，全部推进阳线双30 {fmt(c['all30'])}，"
                 f"最大量三根双30 {fmt(c['three30'])}。低区、高区占比变化分别为 {delta('chip_low')}、"
                 f"{delta('chip_high')} 个百分点。户数变化 {delta('holders')}。"
                 +(c["migration"] or "缺可比筹码快照")+"。发行变化或换手也能改变分布，不能据此辨认交易者。")
    lines.append("当日 J "+fmt(r["j"])+"，前60根的第12小 J "+fmt(r["j_limit"])+"。")
    table = ["|独立口径|在途序列 · 触发日 · 防线|下一步|未过或缺项|","|---|---|---|---|"]
    for name,v in r["branches"].items():
        step = (v["signal"] or {}).get("step",0)
        next_step = "B"+str(step+1) if step<3 else "跟踪防线"
        why = [k+("缺数据" if ok is None else "未满足") for k,ok in v["checks"].get(next_step,{}).items() if not ok]
        table.append(f"|{PROFILES[name]}|{short(v)}|{next_step}|{'、'.join(why) if not v['triggers'] else '当日已触发，待下一日'}|")
    lines.append("\n".join(table))
    if data["replay"]:
        grid = ["|交易日|阶段|关键 K|本版序列|当日事件|与基线分歧|","|---|---|---|---|---|---|"]
        for x in data["replay"]:
            k = x["key"] or x["retired"]
            events = "、".join(e["event"] for e in x["branches"][data["profile"]]["events"]) or "无"
            grid.append(f"|{x['date']}|{x['stage']}|{k['kind']+' · '+k['status'] if k else '无'}|"
                        f"{short(x['branches'][data['profile']])}|{events}|{'、'.join(x['differences']) or '无'}|")
        lines.extend(["## 逐日回放", "\n".join(grid)])
    return lines
