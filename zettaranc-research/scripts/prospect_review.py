"""连续观察窗口与按信号月分组的月报。未登记、补录、失去行情和未触发各自统计。"""
from collections import Counter
from statistics import fmean

import company_store as store
import monitor_stats
import monitor_windows
from prospect_ledger import HORIZONS
import prospect_ledger as ledger

LABEL=dict(absent="缺观察",pending="未到期",calendar="缺年表",missing="缺完整行情",
           ok="可计价",overlap="重叠",purged="跨分界",late="补录",missed="漏登",waiting="待登记")
CAUSES=("假设变化","数据质量","环境判断","择时","执行偏差","风险预算","无法判断")


def reached(book,instant):
    p=book["plan"]
    days=[]
    for item in book["schedule"][:p["days"]]:
        ready=store.decode_time(item["ready"])
        if ready>instant or book["stopped"] and ready>store.decode_time(book["stopped"]):
            break
        days.append(item)
    return days


def open_state(book,i,instant):
    path=book["schedule"]
    if i+1>=len(path):
        return "calendar"
    return "waiting" if instant<store.decode_time(path[i+1]["open"]) else "missed"


def opportunities(book,instant):
    for i,day in enumerate(reached(book,instant)):
        d=day["day"]
        if d in book["dates"]:
            entry=book["dates"][d]
            yield i,d,entry["timing"],entry["rows"]
        else:
            yield i,d,open_state(book,i,instant),[]


def observations(book,instant):
    p=book["plan"]
    for i,d,timing,rows in opportunities(book,instant):
        by_symbol={x["symbol"]:x for x in rows}
        for symbol in p["symbols"]:
            signal=by_symbol.get(symbol) or dict(symbol=symbol,decision="缺观察",triggered=None,
                                                   reason=LABEL[timing],evidence={})
            yield i,dict(signal,date=d,timing=timing)


def windows(book,instant):
    p=book["plan"]
    sessions=book["schedule"]
    occupied={}
    for i,signal in observations(book,instant):
        day=signal["date"]
        symbol=signal["symbol"]
        for horizon in HORIZONS:
            chain=sessions[i+1:i+1+horizon]
            entry=chain[0]["day"] if chain else None
            full=len(chain)==horizon
            final=chain[-1]["day"] if full else None
            key=f"{day}/{symbol}/{horizon}"
            timely=signal["timing"]=="on_time"
            triggered=signal["triggered"] if timely else None
            period="reference" if i<p["split"] else "recent"
            track=(symbol,triggered,horizon)
            trial=book["outcomes"].get(key)
            # 登记时间决定能否进入前瞻。所有实际判断均保留原始窗口，汇总再排重。
            if signal["triggered"] is None:
                raw="absent"
            elif not full:
                raw="calendar"
            elif store.decode_time(chain[-1]["ready"])>instant:
                raw="pending"
            else:
                raw="ok" if trial else "missing"
            status=raw
            if not timely:
                status=signal["timing"]
            elif triggered is not None and full:
                if period=="reference" and i+horizon>=p["split"]:
                    status="purged"
                elif track in occupied and i+1<=occupied[track]:
                    status="overlap"
                else:
                    occupied[track]=i+horizon
            row=dict(key=key,rule=p["rule"],market=p["market"],environment="全部环境",
                     context=signal.get("environment"),horizon=horizon,period=period,symbol=symbol,
                     triggered=triggered,date=day,entry_day=entry,exit_day=final,
                     decision=signal["decision"],raw=raw,status=status,reason=LABEL[status])
            if trial and raw=="ok":
                row.update(trial)
            yield row


def settle(book,instant,get_prices):
    """一次结算用同一批次中的标的及基准、同一拆股口径，不用后来更正覆盖既有结算。"""
    results={}
    pending={}
    dates=[x["day"] for x in book["schedule"]]
    benchmark=book["plan"]["benchmark"]
    policy=book["plan"]["rule"]=="POLICY"
    if policy:
        import decision_history
    for w in windows(book,instant):
        if w["raw"]!="missing":
            continue
        code=w["symbol"]
        start=dates.index(w["entry_day"])
        path=dates[start:start+w["horizon"]]
        anchors=end=None
        if policy:
            original=next(row for row in book["dates"][w["date"]]["rows"] if row["symbol"]==code)
            anchors=original["evidence"]["anchors"]
            end=store.decode_time(book["schedule"][start+w["horizon"]-1]["ready"])
        pending.setdefault(code,{})[w["key"]]=(w["date"],path,anchors,end)
    # 一个批次只读一次。普通规则优先最近完整批次，综合研究沿用最早可计价批次。
    for code,remaining in pending.items():
        data=get_prices(code)
        if not data:
            continue
        if isinstance(data,tuple):  # 单批次教学样例
            data=[data]
        for bars,digest,received in data:
            for key,(day,path,anchors,end) in list(remaining.items()):
                if policy and (store.decode_time(received)<end or set(anchors)!={code,benchmark}
                               or not decision_history.anchored(bars,day,anchors)):
                    continue
                outcome=dict(symbol=code,benchmark_symbol=benchmark)
                status,_=monitor_windows._measure(outcome,[(d,None) for d in path],bars,
                                                  book["plan"]["cost_bps"]/10000)
                if status!="ok":
                    continue
                detail=[bars[k,d] for d in path for k in (code,benchmark)]
                outcome.update(batch=digest,received=received,closed=instant.isoformat(),
                               path_sha256=store.digest(detail),benchmark_open=bars[benchmark,path[0]]["open"],
                               benchmark_close=bars[benchmark,path[-1]]["close"])
                results[key]=outcome
                del remaining[key]
            if not remaining:
                break
    return results


def performance(rows):
    valid=[x for x in rows if x["status"]=="ok"]
    def avg(key):
        return fmean(x[key] for x in valid) if valid else None
    return dict(total=len(rows),observed=len(valid),wins=sum(x["excess"]>0 for x in valid),
                net=avg("net"),excess=avg("excess"),benchmark=avg("benchmark"),mae=avg("mae"),mfe=avg("mfe"),
                reasons=dict(Counter(x["reason"] for x in rows)))


def monthly(observations,rows,comments):
    selected=[x for x in rows if x["horizon"]==20]
    reasons=Counter()
    for x in observations:
        if x["timing"]!="on_time":
            reasons[LABEL[x["timing"]]]+=1
        elif x["triggered"] is None:
            reasons["判断时缺数据"]+=1
    for x in selected:
        if x["status"]=="missing":
            reasons["到期缺行情"]+=1
        if x["status"]!="ok":
            continue
        if x["triggered"]:
            if x["excess"]<=0:
                if x["gross"]>x["benchmark"]:
                    reasons["扣费后落后"]+=1
                elif x["gross"]<0:
                    reasons["下跌且落后"]+=1
                else:
                    reasons["上涨或持平但落后"]+=1
        elif x["excess"]>0:
            reasons["拒绝后跑赢"]+=1
    slices=[]
    for h in HORIZONS:
        group=[x for x in rows if x["horizon"]==h]
        slices.append(dict(days=h,selected=performance([x for x in group if x["triggered"] is True]),
                           rejected=performance([x for x in group if x["triggered"] is False]),
                           excluded=dict(Counter(x["reason"] for x in group if x["status"]!="ok"))))
    touches = sum(x["timing"]=="on_time" and bool(x.get("line_touch")) for x in observations)
    return dict(touches=touches,reasons=dict(reasons),windows=slices,causes=dict(Counter(x["cause"] for x in comments)),
                coverage=dict(Counter(x["decision"] if x["timing"]=="on_time" else LABEL[x["timing"]] for x in observations)))


def report(book,instant,day=None,month=None,demo=False,export=False):
    p=book["plan"]
    epochs=[dict(date=d,timing=t,counts=dict(Counter(x["decision"] for x in rec))) for _,d,t,rec in opportunities(book,instant)]
    all_days=[x["date"] for x in epochs]
    months=sorted({d[:7] for d in all_days},reverse=True)
    if month not in months:
        month=day[:7] if day in all_days else (months[0] if months else None)
    dates=[d for d in all_days if d[:7]==month]
    day=day if day in dates else (dates[-1] if dates else None)
    rows=list(windows(book,instant))
    filtered=[x for x in rows if x["date"][:7]==month]
    seen=[x for _,x in observations(book,instant) if x["date"][:7]==month]
    current=[]
    for x in seen:
        if x["date"]==day:
            key=day+"/"+x["symbol"]
            current.append(dict(x,comment=book["comments"].get(key),
                                windows=[v for v in filtered if v["date"]==day and v["symbol"]==x["symbol"]]))
    stats=monitor_stats.summarize(dict(p,rules={p["rule"]:dict(signal=p["rule"],version=p["version"])}),rows)
    compatible=ledger.current(p)
    legacy=ledger.legacy(p)
    for x in stats:
        if demo or not compatible:
            x.update(state="insufficient",reason="演练不预警" if demo else "规则版本变化，仅保留旧结果")
    manual=[v for k,v in book["comments"].items() if k[:7]==month]
    schedule=book["schedule"]
    result=dict(demo=demo,plan=p,legacy=legacy,id=book["id"],head=book["head"],stopped=book["stopped"],compatible=compatible,
                first=schedule[0]["day"],last=schedule[min(p["days"],len(schedule))-1]["day"],
                calendar_end=schedule[-1]["day"],need_calendar=len(schedule)<p["days"]+max(HORIZONS),
                months=months,month=month,day=day,days=epochs,current=current,stats=stats,
                recorded=book["dates"].get(day,{}).get("recorded"),comment_types=list(CAUSES),
                monthly=monthly(seen,filtered,manual),available=len(epochs),as_of=instant.isoformat(),
                unsettled=sum(x["raw"]=="missing" for x in rows),settled=len(book["outcomes"]))
    if day and day not in book["dates"] and not book["stopped"] and compatible:
        pos=all_days.index(day)
        if open_state(book,pos,instant)=="waiting":
            result["deadline"]=schedule[pos+1]["open"]
    if export:
        result.update(observations=[x for _,x in observations(book,instant)],windows=rows,schedule=schedule)
    result["fingerprint"]=store.digest(result)
    return result
