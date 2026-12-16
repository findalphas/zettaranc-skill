"""公开资料更新队列。仅用户明确启用时工作，计划授权与研究数据分开存放。"""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import re
import threading

from casebook import VERSION
from global_feeds215 import need, identify, ALLOWED
import global_store215 as store

BEIJING=timezone(timedelta(hours=8))
_guard=threading.RLock()
_tasks={}
MEMORY=("raw.githubusercontent.com","data.sec.gov","query1.finance.yahoo.com","www.roundhillinvestments.com","www.idc.com")


def scope(config):
    fields={k:v for k,v in config.items() if k!="scope"}
    return store.digest(dict(v=VERSION,hosts=sorted(ALLOWED),memory=MEMORY,authorization=fields))


def options(obj):
    raw=obj.get("symbols","")
    need(isinstance(raw,str) and len(raw)<=1200,"代码列表过长")
    codes=list(dict.fromkeys(identify(x)["symbol"] for x in re.split(r"[,，、\s;；]+",raw) if x))
    need(1<=len(codes)<=50,"请输入 1 至 50 个证券代码")
    span=obj.get("span","5y")
    need(span in ("1y","2y","5y","10y"),"历史长度有误")
    check={k:obj.get(k,k=="full") for k in ("full","memory","sec_access")}
    need(all(type(x) is bool for x in check.values()),"资料范围开关有误")
    return dict(symbols=codes,span=span,**check)


def plan_file(root):
    return store.safe(root,"private","global215","schedule.json")


def state_file(root):
    return store.safe(root,"local","global215","latest.json")


def plan(root):
    file=plan_file(root)
    if not file.exists():
        return None
    value=json.loads(file.read_bytes())
    if value=={"enabled":False} and value["enabled"] is False:
        return None
    need(value.get("enabled") is True and isinstance(value.get("approved"),str)
         and store.decode_time(value["approved"])<=store.now()
         and value.get("scope")==scope(value),"授权、资料来源或版本已变更，请停用并重新确认计划")
    clock=value["time"]
    need(isinstance(clock,str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",clock),"运行时间无效")
    normalized=options(dict(value,symbols=" ".join(value["symbols"])))
    need(all(value[k]==v for k,v in normalized.items()),"计划参数无效")
    return value


def configure(root,obj):
    need(not obj["demo"] and obj.get("confirmed") is True and type(obj.get("enabled")) is bool,
         "个人计划需明确确认")
    settings=dict(enabled=False)
    if obj["enabled"]:
        clock=obj.get("time","")
        need(isinstance(clock,str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",clock),"请选择北京时间")
        settings=dict(enabled=True,time=clock,approved=store.now().isoformat(),**options(obj))
        settings["scope"]=scope(settings)
    with _guard:
        store.atomic(plan_file(root),settings)
        if not settings["enabled"]:
            stop(root,scheduled=True)
    return state(root)


def state(root):
    key=str(root)
    with _guard:
        task=_tasks.get(key)
        last=state_file(root)
        if task:
            current=json.loads(store.enc(task["view"]))
            current["running"]=task["thread"].is_alive()
        elif last.is_file():
            current=json.loads(last.read_bytes())
            if current["running"]:
                current.update(running=False,stage="上一次任务中断，仅保留已完成的批次")
        else:
            current=dict(running=False,stage="尚未更新",results=[])
        try:
            p=plan(root)
        except (ValueError,KeyError,TypeError,OSError):
            p=dict(enabled=False,warning="旧授权或配置异常，请重新确认")
        return dict(plan=p,task=current)


def stop(root,scheduled=False):
    with _guard:
        task=_tasks.get(str(root))
        if task and task["thread"].is_alive() and (not scheduled or task["view"].get("slot")):
            task["cancel"].set()
    return dict(stopped=True)


def _work(root,cfg,task,scheduled,stopped):
    view,cancel=task["view"],task["cancel"]
    def cancelled():
        return cancel.is_set() or (stopped and stopped.is_set()) or (scheduled and plan(root)!=cfg)

    def step(name):
        if cancelled():
            raise InterruptedError("已请求停止")
        with _guard:
            view["stage"]=name

    def log(item):
        with _guard:
            view["results"].append(item)
            store.atomic(state_file(root),view)

    try:
        if cfg.get("memory") and not cancelled():
            step("核对存储原件")
            try:
                import memory215_feed
                out=memory215_feed.refresh(root)
                log(dict(symbol="存储专题",ok=not bool(out.get("warnings")),summary=str(out.get("updated",""))[:160],
                         warnings=str(out.get("warnings",[]))[:320]))
            except Exception as exc:
                log(dict(symbol="存储专题",ok=False,error=type(exc).__name__))
        for code in cfg["symbols"]:
            if cancelled():
                break
            try:
                def progress(name):
                    step(code+" · "+name)
                batch=store.collect(identify(code),cfg["span"],cfg["full"],progress=progress,sec_access=cfg["sec_access"])
                if cancelled():
                    break
                key=store.save(root,batch)
                data=batch["data"]
                log(dict(symbol=code,ok=not bool(batch["issues"]),batch=key,
                    summary=f"日线 {len(data.get('quotes',{}).get('bars',[]))} 行，年报 {len(data.get('annual',[]))} 期，缺项 {len(batch['issues'])}",
                    warnings="；".join(store.CODE_NAMES[k]+" "+v for k,v in batch["issues"].items())))
            except InterruptedError:
                cancel.set()
                break
            except Exception as exc:
                message=str(exc) if type(exc)==ValueError else type(exc).__name__
                log(dict(symbol=code,ok=False,error=message[:240]))
        stage="已停止" if cancelled() else "更新结束"
    except Exception as exc:
        stage="更新中断 · "+type(exc).__name__
    with _guard:
        view.update(stage=stage,running=False,finished=store.now().isoformat())
        stamp=store.decode_time(view["started"]).strftime("%Y%m%d%H%M%S%f")
        store.atomic(state_file(root),view)
        store.atomic(store.safe(root,"local","global215","runs",stamp+".json"),view)


def launch(root,cfg,slot=None,stopped=None):
    key=str(root)
    with _guard:
        active=_tasks.get(key)
        need(not active or not active["thread"].is_alive(),"已有更新正在执行，请查看进度")
        view=dict(stage="准备更新",running=True,started=store.now().isoformat(),slot=slot,
                  symbols=cfg["symbols"],span=cfg["span"],results=[])
        current=dict(view=view,cancel=threading.Event())
        thread=threading.Thread(target=_work,args=(root,cfg,current,bool(slot),stopped),daemon=True)
        current["thread"]=thread
        store.atomic(state_file(root),view)
        _tasks[key]=current
        thread.start()
        return state(root)


def tick(root,instant=None,stopped=None):
    p=plan(root)
    if not p or (stopped and stopped.is_set()):
        return
    at=(instant or store.now()).astimezone(BEIJING)
    slot=at.date().isoformat()
    if at.strftime("%H:%M")<p["time"]:
        return
    flag=store.safe(root,"private","global215","ran.json")
    with _guard:
        if flag.is_file() and json.loads(flag.read_bytes())["slot"]>=slot:
            return
        if state(root)["task"]["running"] or p!=plan(root):
            return
        store.atomic(flag,dict(slot=slot))
        launch(root,p,slot,stopped)


def logs(root):
    base=store.safe(root,"local","global215","runs")
    entries=[]
    for key in sorted(base.glob("*.json"),reverse=True)[:120]:
        need(key.resolve()==key and re.fullmatch(r"\d{20}.json",key.name),"日志目录异常")
        entries.append(json.loads(key.read_bytes()))
    return entries
