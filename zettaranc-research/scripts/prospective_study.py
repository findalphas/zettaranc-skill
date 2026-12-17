"""独立于 2027 预登记的本机连续观察。仅使用本地全球数据批次，不发起网络请求。"""
from datetime import datetime,timezone
import json
import math

import company_research
import company_model as model
import company_report
import company_store as store
from company_feeds import need,identify
import sector_research
import prospect_ledger as ledger
import prospect_review as review
from prospect_ledger import LOCK

UTC=timezone.utc


def has_pair(batch,day,calendar):
    """两侧必须出自同批，并且各自的采集时刻均已达到计划日历指定的收盘可用时刻。"""
    for key in ("quotes","market"):
        bars=batch["data"].get(key,{}).get("bars",[])
        if not any(x["date"]==day for x in bars):
            return False
        if not model.completed(batch,key,day,calendar):
            return False
    return True


def choose_batch(root,code,day,instant,late=False,calendar=None):
    """先取当天最近的完整双边批次。仅补录可用其后最早覆盖目标日的一份。"""
    fallback=partial=None
    identity=identify(code)
    for b in store.history(root,identity):
        collected=store.decode_time(b["collected"])
        if collected>instant:
            continue
        stamp=company_report.day_of(b)
        if stamp<day:
            break
        if stamp>day and not late:
            continue
        if b["benchmark"]!=store.BENCH[identity["region"]]:
            continue
        if any(store.decode_time(src["received"])>collected for src in b["sources"].values()):
            continue
        if has_pair(b,day,calendar):
            if stamp==day:
                return b
            fallback=b
        elif stamp==day and partial is None:
            # 手动登记时保留缺项原因，不能用不完整的批次挤掉可复原的完整行情。
            partial=b
    return fallback or partial


def plan_batch(root,plan,code,day,instant,late,calendar):
    """综合观察跟随第一份有效快照的原批次，不能被后来重采或新假设替换。"""
    if plan["rule"]=="POLICY" and not late:
        import decision_policy
        key=decision_policy.first_batch(root,plan,code,day,instant,calendar or {})
        if key is not None:
            need(isinstance(key,str) and key,"综合研究快照缺少批次编号")
            b=store.find(root,identify(code),day,True,key)
            need(store.digest(b)==key and b["benchmark"]==plan["benchmark"]
                 and company_report.day_of(b)==day and store.decode_time(b["collected"])<=instant
                 and all(store.decode_time(x["received"])<=store.decode_time(b["collected"])
                         for x in b["sources"].values()) and has_pair(b,day,calendar),
                 "首份综合判断的双边收盘批次不可用")
            return b
    return choose_batch(root,code,day,instant,late,calendar)


def ready(root,plan,code,day,instant,calendar):
    try:
        b=plan_batch(root,plan,code,day,instant,False,calendar)
    except (ValueError,OSError,KeyError,IndexError,TypeError):
        return False
    if not b or not has_pair(b,day,calendar):
        return False
    if plan["rule"]=="POLICY":
        import decision_policy
        return decision_policy.ready(root,plan,code,day,instant,b,calendar)
    return True


def judge(state,plan,day):
    if state.get("last")!=day:
        return None,"缺当日已收盘日线"
    if state.get("environment") in (None,"待核","未知"):
        return None,"缺完整同日市场对照"
    if not state.get("conditions"):
        return None,"标的连续量价不足，无法判定"
    rule=plan["rule"]
    if rule=="J13":
        if state.get("j") is None:
            return None,"缺 J 值"
        passed=state["j"]<13
        why=f"J 为 {state['j']:.2f}，要求小于 13"
    else:
        flags=state["conditions"].get(rule,{})
        if not flags or any(x is None for x in flags.values()):
            return None,"买点必要字段不齐"
        passed=any(x["day"]==day and x["label"].startswith(rule+" ") for x in state["events"])
        failed=[k for k,v in flags.items() if not v]
        why=("当日新触发 "+rule) if passed else "未触发 · "+("、".join(failed) or "序列未产生当日新信号")
    if plan["guard"] and state["environment"]=="防守":
        return False,"市场防守过滤 · "+why
    return passed,why


def candidate(plan,code,day,state,evidence):
    flag,reason=judge(state,plan,day)
    # 量价计划只登记形态。防线必须取本次事件，不能沿用此前尚存的旧线。
    event = next((e for e in state.get("events", ()) if e["day"] == day
                  and e["label"].startswith(plan["rule"] + " ")), None)
    line = event.get("line") if event else None
    close = state.get("close")
    distance = None if line is None or close is None else close - line
    touch = distance is not None and distance <= 0
    if touch:
        reason += "。形态触发但收盘未高于防线，不允许新增"
    return dict(symbol=code,line_distance=distance,line_touch=touch,triggered=flag,decision={True:"入选",False:"拒绝",None:"缺项"}[flag],
                reason=reason,environment=state.get("environment"),stage=state.get("stage"),
                signal=state.get("signal"),line=state.get("line"),close=state.get("close"),
                conditions=state.get("conditions",{}).get(plan["rule"],{}),evidence=evidence)


def attach_sector(root,code,day,instant,evidence):
    """只附同一发行人当时可知的披露，资料缺项不改变原量价决策。"""
    if evidence["replay"]:
        return
    try:
        item=sector_research.record(root,code,day,strict=True)
        if not item:
            return
        need(item["strict"] is True and item["day"]==day,"产业资料截点不符")
        if not item["sources"]:
            evidence["sector"]=evidence.get("sector") or item["topic"]+" · 截点前未见可核实的披露"
            return
        refs={}
        for x in item["sources"]:
            received=store.decode_time(x["collected"])
            need(x["period"]<=x["published"]<day and received<=instant
                 and received.astimezone(UTC).date().isoformat()<day,"产业证据超出可见日期")
            refs["产业 · "+x["key"]+" · "+x["title"]]=dict(
                received=x["collected"],published=x["published"],period=x["period"],
                sha256=x["sha256"],url=x["url"])
        # 与存储产业专题兼容。以后同一家公司同时有两类记录时保留两个原始指纹。
        if evidence.get("industry"):
            evidence["memory_fingerprint"]=evidence["industry"]
            evidence["industry"]=store.digest([evidence["industry"],item["fingerprint"]])
        else:
            evidence["industry"]=item["fingerprint"]
        evidence["sector_record"]=item
        evidence["sector"]=" · ".join(v for v in (evidence.get("sector"),item["topic"],item["status"]) if v)
        evidence["sources"].update(refs)
        evidence["risks"].extend(item["risks"][:2])
    except (ValueError,OSError,KeyError,TypeError,IndexError,ArithmeticError):
        evidence["risks"].append("产业专题缺失或可见性校验未通过，未纳入该组证据。")


def freeze_candidate(root,plan,code,day,instant,late,calendar=None):
    try:
        b=plan_batch(root,plan,code,day,instant,late,calendar)
        if not b:
            return dict(symbol=code,triggered=None,decision="缺项",reason="无对应日期的已采集批次",evidence={})
        need(b["benchmark"]==plan["benchmark"],"对照基金与计划不符")
        replay=company_report.day_of(b)>day
        older=None
        for prior in store.history(root,identify(code)):
            if store.decode_time(prior["collected"])>=store.decode_time(b["collected"]) or company_report.day_of(prior)>day:
                continue
            if any(prior["data"].get(k) and b["data"].get(k) and
                   store.decode_time(prior["sources"][k]["received"])<store.decode_time(b["sources"][k]["received"])
                   for k in ("forecast","estimates")):
                older=prior
                break
        r=company_report.report(root,b,day,strict=not replay,older=older,calendar=calendar)
        sources={k:dict(sha256=x["sha256"],received=x["received"]) for k,x in r["source"].items()
                 if company_report.day_of(b,k)<=day}
        available=r["annual"] or r["quarterly"]
        industry=r.get("industry") or {}
        evidence=dict(batch=r["batch"],collected=r["collected"],report=r["fingerprint"],replay=replay,
                      calendar=r.get("session_calendar"),late=late,
                      sources=sources,previous=r["comparison"],
                      financial=store.digest([r["annual"],r["quarterly"],r["supplements"],r["facts"]])
                                if available and not replay else None,
                      period=available[-1]["period"] if available and not replay else None,
                      expectations=store.digest(r["estimates"]) if r["estimates"] and not replay else None,
                      revisions=[dict(provider=x["provider"],target=x["target"],delta=x["change30"],currency=x["currency"])
                                 for x in r["estimates"] if "change30" in x and not replay],
                      industry=industry.get("fingerprint") if not replay else None,
                      sector=industry.get("status") if not replay else None,
                      issues=sorted(r["issues"]),risks=r["risks"][:6] if not replay else ["补录只复原历史量价"])
        attach_sector(root,code,day,instant,evidence)
        if plan["rule"]=="POLICY":
            import decision_policy
            return decision_policy.candidate(root,plan,code,day,instant,b,r,calendar or {},evidence)
        return candidate(plan,code,day,r["signal"],evidence)
    except (ValueError,OSError,KeyError,TypeError,IndexError,ArithmeticError) as exc:
        reason=str(exc)[:160] if type(exc) is ValueError else type(exc).__name__
        return dict(symbol=code,triggered=None,decision="缺项",reason="资料待核 · "+reason,evidence={})


def capture(root,key,day,auto=False,expect=None):
    log=ledger.load(root,key)
    book=ledger.unpack(log)
    plan=book["plan"]
    need(ledger.current(plan) and not book["stopped"],"计划已停止或规则变更，请另建名单")
    need(not expect or book["head"]==expect,"计划已变化，请重新查看")
    instant=store.now()
    days=review.reached(book,instant)
    need(days,"尚无已到收盘可用时刻的计划日")
    day=day or days[-1]["day"]
    need(day not in book["dates"],"该交易日已封存，不能覆盖")
    pos=next((i for i,d in enumerate(days) if d["day"]==day),None)
    need(pos is not None,"资料日不在已到达的计划交易日内")
    status=review.open_state(book,pos,instant)
    need(status!="calendar","缺下一交易日年表，补表后再登记")
    if auto and status!="waiting":
        return False
    calendar=book["calendar"]
    if auto and not all(ready(root,plan,code,day,instant,calendar) for code in plan["symbols"]):
        return False
    rows=[freeze_candidate(root,plan,code,day,instant,status=="missed",calendar) for code in plan["symbols"]]
    # 登记前再核实完整判读。缺失可能来自预热、对照缺口、快照或资料校验失败。
    if auto and any(row["triggered"] is None for row in rows):
        return False
    stamp=store.now()
    need(stamp>=instant,"采集期间本机时钟回退")
    timely=review.open_state(book,pos,stamp)=="waiting"
    if auto and (not timely or not authorized(root,key)):
        return False
    data=dict(day=day,timing="on_time" if timely else "late",recorded=stamp.isoformat(),auto=auto,rows=rows)
    ledger.append(root,log,"capture",data,stamp)
    return True


def prices(root,plan,code,instant,calendar=None):
    """按采集时间从新到旧逐批提供，是否覆盖完整窗口由结算端逐窗判断。"""
    for b in store.history(root,identify(code)):
        if store.decode_time(b["collected"])>instant or b["benchmark"]!=plan["benchmark"]:
            continue
        if not all(b["data"].get(k,{}).get("bars") for k in ("quotes","market")):
            continue
        if any(store.decode_time(b["sources"][k]["received"])>store.decode_time(b["collected"]) for k in ("quotes","market")):
            continue
        last=company_report.day_of(b)
        bars={(symbol,x["date"]):x for symbol,k in ((code,"quotes"),(plan["benchmark"],"market"))
              for x in model.bars(b,k,last,calendar)}
        yield bars,store.digest(b),b["collected"]


def follow(root,key,auto=False):
    log=ledger.load(root,key)
    book=ledger.unpack(log)
    p=book["plan"]
    legacy=ledger.legacy(p)
    need(ledger.current(p) or (not auto and legacy),"实验方法不匹配，仅保留历史，请另建新实验")
    now=store.now()
    def market_data(code):
        if p["rule"]=="POLICY":
            import decision_history
            source=dict(symbol=code,market=p["market"],benchmark=p["benchmark"],basis="split")
            return decision_history._batches(root,source,now,book["calendar"])
        return prices(root,p,code,now,book["calendar"])
    outcomes=review.settle(book,now,market_data)
    if legacy:
        for item in outcomes.values():
            item.update(original_method=p["method"],settled_by=ledger.VERSION)
    if outcomes and (not auto or authorized(root,key)):
        ledger.append(root,log,"settle",outcomes,store.now())
    return len(outcomes)


def auth_path(root,key):
    ledger.path(root,key)
    return store.safe(root,"private","prospect216",key+".json")


def authorized(root,key):
    p=auth_path(root,key)
    if not p.exists():
        return False
    doc=json.loads(p.read_bytes())
    if not doc.get("enabled"):
        return False
    expected=dict(enabled=True,id=key,method=ledger.method(),approved=doc.get("approved"),version=ledger.VERSION)
    need(doc==dict(expected,scope=store.digest(expected)) and store.decode_time(doc["approved"])<=store.now(),
         "授权发生变化，请停用后重新确认")
    return True


def configure(root,key,enabled):
    need(type(enabled) is bool,"请选择启用或停用")
    b=ledger.unpack(ledger.load(root,key))
    config=dict(enabled=False)
    if enabled:
        need(not b["stopped"] and ledger.current(b["plan"]),"规则版本已变化或计划已停止")
        config=dict(enabled=True,id=key,method=ledger.method(),approved=store.now().isoformat(),version=ledger.VERSION)
        config["scope"]=store.digest(config)
    store.atomic(auth_path(root,key),config)


def tick(root):
    """工作台调用。未授权无写入。优先等名单对应收盘价齐备，不追回错过的记录。"""
    base=store.safe(root,"private","prospect216")
    for auth in base.glob("*.json"):
        key=auth.stem
        try:
            if not authorized(root,key):
                continue
            book=ledger.unpack(ledger.load(root,key))
            if book["stopped"] or not ledger.current(book["plan"]):
                continue
            now=store.now()
            available=review.reached(book,now)
            if not available:
                continue
            day=available[-1]["day"]
            if day not in book["dates"] and review.open_state(book,len(available)-1,now)=="waiting":
                capture(root,key,day,auto=True)
            # 没到新的交易日时无需逐笔重算，缺价更新可手动补核。
            done=store.safe(root,"private","prospect216","marks",key+".json")
            arrived=[d["day"] for d in book["schedule"] if store.decode_time(d["ready"])<=now]
            marker=arrived[-1]
            if not done.exists() or json.loads(done.read_bytes()).get("day")!=marker:
                follow(root,key,auto=True)
                if authorized(root,key):
                    store.atomic(done,dict(day=marker))
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            continue


def simulate():
    """仅虚构材料。用确定的模拟 J、环境和缺项测试边界，真实窗口按生产公式计算。"""
    start=datetime(2025,5,1,tzinfo=UTC)
    seed=ledger.create(dict(symbols="SIM.US EXAMPLE.US DEMO.US",rule="J13",days=180),start)
    plan=seed["plan"]
    book=dict(id="demo",head=store.digest(seed),dates={},outcomes={},comments={},stopped=None,**seed)
    data=company_research.sample()["data"]
    active=plan["symbols"]+[plan["benchmark"]]
    bars={}
    for j,symbol in enumerate(active):
        lines=data["market" if symbol==plan["benchmark"] else "quotes"]["bars"]
        for i,x in enumerate(lines):
            factor=1+.14*math.sin((i+j*11)/17) if j in (1,2) else 1
            bars[symbol,x["date"]]=dict(x,**{f:x[f]*factor for f in ("open","close","low","high")})
    for i,item in enumerate(seed["schedule"][:plan["days"]]):
        if i in (5,92):
            continue
        day=item["day"]
        rows=[]
        for j,symbol in enumerate(plan["symbols"]):
            score=(i*7+j*37)%100
            state=dict(last=day,j=score,environment="防守" if i%23==10 else "分化或震荡",
                       conditions={"J13":{"J 小于 13":score<13}},signal="低 J 对照",close=bars[symbol,day]["close"])
            if j==2 and i%11==3:
                state.pop("last")
            proof=store.digest([symbol,day,state])
            rows.append(candidate(plan,symbol,day,state,dict(batch=proof,report=proof,
                                  financial=store.digest([proof,"财报"]),expectations=store.digest([proof,"预期"]),
                                  industry=None,collected=item["ready"],risks=["虚构演练，J 为预设测试值。"])))
        late=i in (6,93)
        book["dates"][day]=dict(rows=rows,timing="late" if late else "on_time",
                                recorded=seed["schedule"][i+1 if late else i]["ready"])
    now=store.decode_time(seed["schedule"][-1]["ready"])
    book["outcomes"]=review.settle(book,now,lambda c:(bars,store.digest([c,"示例结算"]),now.isoformat()))
    return book,now


def dispatch(root,action,obj):
    need(isinstance(obj,dict) and type(obj.get("demo")) is bool,"请选择研究模式")
    demo=obj["demo"]
    export=action=="prospect216.export"
    if demo:
        need(action in ("prospect216.state","prospect216.report","prospect216.export"),"演练不写入个人资料")
        book,now=simulate()
        if action=="prospect216.state":
            return dict(items=[dict(id="demo",market="US",rule="J13",start=book["schedule"][0]["day"],count=3)])
        return review.report(book,now,obj.get("day"),obj.get("month"),True,export)
    if action=="prospect216.state":
        return dict(items=ledger.catalog(root))
    key=obj.get("id")
    if action in ("prospect216.report","prospect216.export"):
        log=ledger.load(root,key)
        result=review.report(ledger.unpack(log),store.now(),obj.get("day"),obj.get("month"),False,export)
        try:
            result["scheduled"]=result["compatible"] and authorized(root,key)
        except (ValueError,OSError,KeyError,TypeError):
            result.update(scheduled=False,warning="授权异常，请重新核对计划")
        if export:
            result["events"]=log
        return result
    need(obj.get("confirmed") is True,"操作前请先确认本机范围")
    if action=="prospect216.create":
        now=store.now()
        payload=ledger.create(obj,now)
        return dict(id=ledger.append(root,[],"plan",payload,now))
    log=ledger.load(root,key)
    need(obj.get("head")==log[-1]["hash"],"本机记录已更新，请刷新复核")
    book=ledger.unpack(log)
    now=store.now()
    if action=="prospect216.capture":
        capture(root,key,obj.get("day"),expect=book["head"])
        follow(root,key)
    elif action=="prospect216.follow":
        follow(root,key)
    elif action=="prospect216.configure":
        configure(root,key,obj.get("enabled"))
    elif action=="prospect216.extend":
        need(ledger.current(book["plan"]) or ledger.legacy(book["plan"]),"方法不匹配，不能追加年表")
        ledger.append(root,log,"append_calendar",ledger.extend(book,obj.get("calendar","")),now)
    elif action=="prospect216.stop":
        need(not book["stopped"],"该计划已停止")
        configure(root,key,False)
        ledger.append(root,log,"stop",{},now)
    elif action=="prospect216.comment":
        d=obj.get("day")
        code=obj.get("symbol")
        reason=obj.get("cause")
        note=obj.get("note","")
        need(d in book["dates"] and code in book["plan"]["symbols"] and reason in review.CAUSES,
             "请选择已登记的日期、证券和复核类别")
        need(type(note) is str and len(note.strip())<=500,"复核内容最多 500 个字")
        ledger.append(root,log,"comment",dict(key=d+"/"+code,cause=reason,note=note.strip(),at=now.isoformat()),now)
    else:
        raise ValueError("未知前瞻操作")
    return dict(id=key)
