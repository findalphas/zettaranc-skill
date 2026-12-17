"""独立前瞻名单与追加式记录。每个市场、一份计划、一个不可替换的规则版本。"""
from datetime import date,timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import threading

from casebook import VERSION
from global_feeds215 import identify, need
import global_store215 as store
import global_tasks215
import sim215_clock as clock
import trading_calendar

HORIZONS=(5,10,20,60,120)
BASIC_RULES=("B1","B2","B3","J13")
RULES=BASIC_RULES+("POLICY",)
# 正式 v2.16.0 的日历和方法指纹，旧版只追加原窗口计价，不升级旧判断。
LEGACY_METHOD="c0e5cd74faeaa3f55ecd580965990c040f369b98327af7864289eaf657d93489"
LEGACY_PRICING="10fb66352d4266650d4db525afc80f05cea8c9238a6f30db27696c21592dd321"
LOCK=threading.RLock()


def method():
    names=("engine","global215","global_model215","global_report215","global_feeds215",
           "prospect216","prospect_ledger216","prospect_review216","monitor_stats","monitor_windows",
           "sim215_clock","trading_calendar","policy2161","policy_history2161","records216")
    sources={k:sha256(Path(__file__).with_name(k+".py").read_bytes()).hexdigest() for k in names}
    return store.digest(dict(code=sources,calendar=trading_calendar.identity()["sha256"]))


def current(plan):
    if plan["method"]!=method():
        return False
    if plan["rule"]=="POLICY":
        import policy2161
        return plan["guard"] is True and plan.get("policy")==policy2161.identity()
    return plan["rule"] in BASIC_RULES


def legacy(plan):
    return (plan.get("version")=="2.16.0" and plan.get("method")==LEGACY_METHOD
            and plan.get("rule") in BASIC_RULES and plan.get("horizons")==list(HORIZONS)
            and sha256(Path(__file__).with_name("monitor_windows.py").read_bytes()).hexdigest()==LEGACY_PRICING)


def sessions(plan,custom):
    # 只使用登记时有来源的交易日，不用工作日猜缺表年份。
    market=plan["market"]
    approved=store.decode_time(plan["created"])
    current=date.fromisoformat(plan["start"])
    schedule=[]
    while len(schedule)<plan["days"]+max(HORIZONS):
        pair=clock.session(market,current,custom)
        if pair is None:
            break
        if pair and pair[0]>approved:
            schedule.append(dict(day=current.isoformat(),open=pair[0].isoformat(),ready=pair[1].isoformat()))
        current+=timedelta(days=1)
    return schedule


def extra_year(market,text):
    years=clock.custom(market,text)
    need(not set(map(int,years)).intersection(clock.years()[market]),"自备年表只能补缺，不能改写现有交易日")
    return years


def create(spec,instant):
    codes=global_tasks215.options(dict(symbols=spec.get("symbols","")))["symbols"]
    regions={identify(q)["region"] for q in codes}
    need(len(regions)==1,"每份名单限一个市场，跨市场请另建名单")
    market=regions.pop()
    need(store.BENCH[market] not in codes,"对照基金不能列作自己的候选")
    rule=spec.get("rule","B1")
    guard=spec.get("guard",True)
    count=spec.get("days",120)
    cost=spec.get("cost_bps",20)
    need(rule in RULES and type(guard) is bool,"请选择受支持的规则和市场过滤")
    need(type(count) is int and 1<=count<=500,"观察期应在 1 至 500 个交易日")
    need(type(cost) is int and 0<=cost<=1000,"双边总费用和滑点应在 0 至 1000 个基点")
    start=clock.localday(market,instant)
    if spec.get("start"):
        d=date.fromisoformat(spec["start"])
        need(start<=d<=start+timedelta(days=365),"计划起点应为当地今天至一年内")
        start=d
    plan=dict(created=instant.isoformat(),market=market,symbols=codes,benchmark=store.BENCH[market],
              rule=rule,guard=guard,days=count,cost_bps=cost,start=str(start),horizons=list(HORIZONS),
              split=count//2,method=method(),version=VERSION,decay=.03,min_count=10,min_coverage=.8)
    if rule=="POLICY":
        import policy2161
        need(guard,"同条件研究必须保留市场过滤")
        plan["policy"]=policy2161.identity()
    calendar=extra_year(market,spec.get("calendar",""))
    schedule=sessions(plan,calendar)
    need(schedule,"起点之后缺已知交易日。请补入完整年度日历。")
    return dict(plan=plan,calendar=calendar,schedule=schedule)


def path(root,key):
    need(isinstance(key,str) and re.fullmatch("[0-9a-f]{64}",key),"请选择有效的计划编号")
    return store.safe(root,"local","prospect216",key+".json")


def verify(log):
    need(type(log) is list and bool(log),"记录为空")
    prior=None
    for event in log:
        need(isinstance(event,dict) and event["previous"]==prior
             and event["hash"]==store.digest({k:v for k,v in event.items() if k!="hash"}),"前瞻记录链或内容不一致")
        prior=event["hash"]
    return prior


def load(root,key):
    p=path(root,key)
    need(p.is_file(),"未找到前瞻计划")
    try:
        log=json.loads(p.read_bytes())
        verify(log)
        need(log[0]["hash"]==key,"记录与计划编号不匹配")
        return log
    except (KeyError,IndexError,TypeError) as exc:
        raise ValueError("前瞻记录格式有误，请核对备份") from exc


def append(root,log,kind,payload,instant):
    # 本地单进程锁和跨进程排他文件分别保护读写。更新前比较完整链头。
    previous=log[-1]["hash"] if log else None
    item=dict(previous=previous,kind=kind,at=instant.isoformat(),data=payload)
    item["hash"]=store.digest(item)
    key=log[0]["hash"] if log else item["hash"]
    file=path(root,key)
    lock=store.safe(root,"local","prospect216",key+".lock")
    with LOCK:
        file.parent.mkdir(parents=True,exist_ok=True)
        try:
            lock.touch(exist_ok=False)
        except FileExistsError as exc:
            raise ValueError("本计划正在写入或上次异常退出，请检查锁文件") from exc
        try:
            if previous:
                need(load(root,key)[-1]["hash"]==previous,"计划已更新，请刷新再试")
                need(store.decode_time(log[-1]["at"])<=instant,"本机时钟早于已有记录")
            else:
                need(not file.exists(),"相同计划已存在")
            store.atomic(file,log+[item])
        finally:
            lock.unlink()
    return key


def unpack(log):
    head=log[0]["data"]
    book=dict(id=log[0]["hash"],head=log[-1]["hash"],plan=head["plan"],calendar=dict(head["calendar"]),
              schedule=head["schedule"],dates={},outcomes={},comments={},stopped=None)
    for item in log[1:]:
        v=item["data"]
        if item["kind"]=="capture":
            book["dates"][v["day"]]=v
        elif item["kind"]=="settle":
            book["outcomes"].update(v)
        elif item["kind"]=="append_calendar":
            book["calendar"].update(v["calendar"])
            book["schedule"]=v["schedule"]
        elif item["kind"]=="stop":
            book["stopped"]=item["at"]
        elif item["kind"]=="comment":
            book["comments"][v["key"]]=v
        else:
            raise ValueError("未知前瞻记录类型")
    return book


def extend(book,text):
    years=extra_year(book["plan"]["market"],text)
    need(years and not set(book["calendar"]).intersection(years),"补充年表为空或与原资料重复")
    new=sessions(book["plan"],dict(book["calendar"],**years))
    n=len(book["schedule"])
    need(len(new)>n and new[:n]==book["schedule"],"新日历须接续缺失年份且不改写既有日历")
    return dict(calendar=years,schedule=new)


def catalog(root):
    base=store.safe(root,"local","prospect216")
    items=[]
    for p in base.glob("*.json"):
        try:
            log=load(root,p.stem)
            b=unpack(log)
            cfg=b["plan"]
            items.append(dict(id=b["id"],market=cfg["market"],rule=cfg["rule"],start=b["schedule"][0]["day"],
                              created=cfg["created"],count=len(cfg["symbols"]),records=len(b["dates"]),
                              stopped=bool(b["stopped"]),compatible=current(cfg),legacy=legacy(cfg)))
        except (ValueError,OSError,KeyError,IndexError,TypeError):
            items.append(dict(error="有一份计划的内容或文件名异常，请检查备份"))
    return sorted(items,key=lambda x:x.get("created",""),reverse=True)
