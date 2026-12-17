"""按原综合条件复判本机已存的证券日，再独立查后续价格。仅作历史诊断。"""
from collections import Counter
from datetime import date, timedelta
from statistics import fmean

import company_model as model
import company_store as store
import monitor_windows
import decision_policy as policy
import research_records
import simulation_calendar as clock
from company_feeds import identify, need

WINDOWS=(5,10,20,60,120)


def _rows(r,request,asof):
    import research_inputs
    fields=("stock_csv","market_csv")
    need(all(request.get(k) for k in fields),"标的和基准日线须一起提供")
    need(request.get("symbol")==r["symbol"] and request.get("benchmark")==r["benchmark"]
         and request.get("basis")==r["basis"],"请确认补充日线的证券、基准和价格口径与原件一致")
    bars={}
    for code,k in zip((r["symbol"],r["benchmark"]),fields):
        for x in research_inputs.read_csv(request[k],asof,code,r["basis"]):
            bars[code,x["date"]]=dict(date=x["date"],open=x["o"],close=x["c"],high=x["h"],low=x["l"])
    return [(bars,store.digest([request[k] for k in fields]),None)]


def _batches(root,r,instant,calendar):
    if r["basis"]!="split" or not r["benchmark"]:
        return []
    tables=[]
    for b in store.history(root,identify(r["symbol"])):
        stamp=store.decode_time(b["collected"])
        if stamp>instant or b["benchmark"]!=r["benchmark"]:
            continue
        if not all(k in b["sources"] and store.decode_time(b["sources"][k]["received"])<=stamp
                   for k in ("quotes","market")):
            continue
        last=str(clock.localday(r["market"],stamp))
        bars={(sym,row["date"]):row for sym,k in ((r["symbol"],"quotes"),(r["benchmark"],"market"))
              for row in model.bars(b,k,last,calendar)}
        tables.append((bars,store.digest(b),b["collected"]))
    # 最早可完整计价的批次。不能用两个批次拼接同一窗口。
    return tables[::-1]


def _path(r,horizon,calendar):
    day=date.fromisoformat(r["day"])
    need(clock.session(r["market"],day,calendar),"信号日缺年表或休市")
    days=[]
    for _ in range(370):
        day+=timedelta(days=1)
        session=clock.session(r["market"],day,calendar)
        if session is None:
            break
        if session:
            days.append((str(day),session[1]))
        if len(days)==horizon:
            break
    return days


def anchored(bars,day,anchors):
    return len(anchors)==2 and all(abs(bars.get((code,day),{}).get("close",-1)-prior)<=max(1e-8,abs(prior)*1e-7)
                                   for code,prior in anchors.items())


def _outcome(r,rule,tables,horizon,bps,now,calendar):
    if rule["triggered"] is None:
        return dict(status="缺项")
    try:
        path=_path(r,horizon,calendar)
    except ValueError:
        return dict(status="信号日待核")
    if len(path)!=horizon:
        return dict(status="缺年表")
    end=dict(entry_day=path[0][0],exit_day=path[-1][0])
    if path[-1][1]>now:
        return dict(status="未到期",**end)
    for bars,key,received in tables:
        if received and store.decode_time(received)<path[-1][1]:
            continue
        # 接续日线至少应包含原日两侧价格，防止身份、拆股或复权版本跳变。
        if not anchored(bars,r["day"],r["rule_facts"]["anchors"]):
            continue
        result=dict(symbol=r["symbol"],benchmark_symbol=r["benchmark"])
        state,_=monitor_windows._measure(result,path,bars,bps/10000)
        if state=="ok":
            return dict(status="已计价",batch=key,received=received,**end,**result)
    return dict(status="缺完整同口径行情",**end)


def replay(root,p):
    chosen=research_records.read(root,p.get("id"))
    h=p.get("horizon",20)
    bps=p.get("cost_bps",20)
    need(type(h) is int and h in WINDOWS and type(bps) is int and 0<=bps<=1000,"期限或费用不在允许范围")
    need(chosen["symbol"]!=chosen["benchmark"] and chosen["benchmark"],"请选择有市场基准的报告")
    now=store.now()
    calendar={}
    book=None
    plan_id=chosen["assumptions"].get("prospect_id")
    if plan_id:
        import prospect_ledger as ledger
        log=ledger.load(root,plan_id)
        book=ledger.unpack(log)
        calendar=book["calendar"]
    groups={}
    blocked=set()
    unknown_scope=False
    damaged=0
    excluded=Counter()
    selection=policy.history_group(chosen)
    for key,r,ticket,saved in policy.pairs(root):
        if r is None:
            damaged+=1
            unknown_scope |= policy.unlocated(key,r,ticket)
            if (ticket and ticket["symbol"]==chosen["symbol"] and ticket["method"]==policy.identity()
                    and ticket["mode"]=="integrated" and ticket["company"]==bool(chosen.get("global_review"))
                    and ticket.get("group",selection)==selection):
                blocked.add(ticket["day"])
            continue
        if r["symbol"]!=chosen["symbol"]:
            continue
        if policy.history_group(r)!=selection:
            excluded["口径或计划不同"]+=1
            continue
        if r.get("policy",{}).get("mode")!="integrated" or r["policy"]["method"]!=policy.identity():
            excluded["动态观察或旧报告"]+=1
            continue
        try:
            need(saved and saved<=now,"缺可核回执")
            if book:
                need(ledger.calendar_matches(log, book["plan"], r["day"], saved,
                     r["global_review"]["report"].get("session_calendar"), calendar), "原计划年表无法核对")
            trial=policy.checked(r)
        except policy.PAIR_ERRORS:
            blocked.add(r["day"])
            continue
        groups.setdefault(r["day"],[]).append((saved,key,r,trial))
    # 计划已封存时只找指定原件，后存快照破损不影响原判。未封存的同组同日不改选。
    if unknown_scope:
        blocked.update(groups)
    for day in blocked:
        if not book or day not in book["dates"] or day not in groups:
            groups.pop(day,None)
            excluded["首份判断待核的日期数（请复查原件、回执与年表）"]+=1
    csv=bool(p.get("stock_csv") or p.get("market_csv"))
    tables=(_rows(chosen,p,clock.localday(chosen["market"],now)) if csv else
            _batches(root,chosen,now,calendar))
    rows=[]
    last_exit={}
    for day,items in sorted(groups.items()):
        entry=book["dates"].get(day) if book else None
        frozen=None
        if entry:
            original=next((x for x in entry["rows"] if x["symbol"]==chosen["symbol"]),{})
            original_id=original.get("evidence",{}).get("snapshot")
            frozen=next((x for x in items if x[1]==original_id),None)
            if frozen is None:
                excluded["计划封存原件不在本组"]+=len(items)
                continue
        try:
            stamp,key,r,rule=frozen or policy.first_saved(items)
        except ValueError:
            excluded["首份判断有同一时刻的多份回执"]+=1
            continue
        settled=book["outcomes"].get(f"{day}/{r['symbol']}/{h}") if frozen else None
        if settled and not csv and bps==book["plan"]["cost_bps"]:
            path=_path(r,h,calendar)
            result=dict(settled,status="已计价",entry_day=path[0][0],exit_day=path[-1][0],frozen=True)
        else:
            result=_outcome(r,rule,tables,h,bps,now,calendar)
        decision=rule["decision"]
        overlap=last_exit.get(decision,"")>=result.get("entry_day","9999")
        if result.get("exit_day") and not overlap:
            last_exit[decision]=result["exit_day"]
        rows.append(dict(day=day,snapshot=key,report=r["fingerprint"],saved=stamp.isoformat(),
                         decision=decision,selection=rule["selection"],timing=rule["timing"],
                         reason=rule["reason"],duplicates=len(items)-1,overlap=overlap,**result))
    summary=[]
    for kind in ("入选","拒绝","缺项"):
        group=[row for row in rows if row["decision"]==kind]
        priced=[x for x in group if x["status"]=="已计价"]
        distinct=[x["excess"] for x in priced if not x["overlap"]]
        summary.append(dict(decision=kind,total=len(group),priced=len(priced),independent_windows=len(distinct),
                            mean_excess=fmean(distinct) if distinct else None))
    return dict(symbol=chosen["symbol"],benchmark=chosen["benchmark"],basis=chosen["basis"],
                as_of=now.isoformat(),method=policy.identity(),horizon=h,cost_bps=bps,rows=rows,summary=summary,
                source="用户补充日线" if csv else "已存公司批次",excluded=dict(excluded),
                damaged=damaged,note="事后复核同股、同行业参照、同口径综合快照。同日优先首份完整判断，未齐时保留首份缺项，不代表全市场或前瞻样本。"
                "次日开盘至窗口末收盘，标的扣双边总成本，基准不扣费。按组排除重叠窗口，未模拟可成交性。")
