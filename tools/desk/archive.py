"""研究工作台的归档索引、报告操作与可复查的行情视图。"""
from datetime import date, datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from casebook import VERSION, check, encoded, sha
from engine import indicators, signals
from review import review
import report_evidence as proof
import workflow

BEIJING = timezone(timedelta(hours=8))
NAME = re.compile(r"(?:(?:week|month)-)?\d{4}-\d{2}-\d{2}")


def safe(root, path):
    if path.resolve() != path or root not in path.parents:
        raise ValueError("本机文件路径异常，无法读取链接或其他目录。")
    return path


def day(value):
    check(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",value), "请选择有效日期")
    check(str(date.fromisoformat(value)) == value, "日期格式错误")
    return value


def starter(root):
    return safe(root,root/"local"/"starter"/("demo-"+VERSION))


def locations(root, demo):
    """客户端只能使用服务器枚举的目录标识，子目录不接受用户路径。"""
    local = root/"local"
    if demo:
        yield "demo",starter(root),"五日模拟复盘"
        for old in sorted(starter(root).parent.glob("demo-*"),reverse=True):
            if (old!=starter(root) and old.resolve()==old and old.is_dir()
                    and re.fullmatch(r"demo-\d+\.\d+\.\d+",old.name)):
                yield old.name,old,"旧版模拟 / "+old.name[5:]
        bases = [local/"workbench"/"demos"]
    else:
        bases = [local/"workbench"/"reports"]
    shared = [local/"review",local/"starter"/"archive",local/"archive"]
    def walk(path, depth):
        if not path.is_dir() or path.resolve()!=path:
            return
        entries = [p for p in path.iterdir() if not p.name.startswith(".") and p.is_dir() and p.resolve()==p]
        if any(NAME.fullmatch(p.name) and (p/"report.json").is_file() for p in entries):
            yield path
        if depth:
            for p in entries:
                if not NAME.fullmatch(p.name):
                    yield from walk(p,depth-1)
    for base in bases+shared:
        for path in walk(base,3):
            if base in shared:
                # 历史命令行输出的路径不约束数据类型，按已核验的最近一期区分。
                dates=[name for name in files(path) if len(name)==10]
                if not dates:
                    continue
                try:
                    candidate=path/dates[0]
                    for name in ("report.json","report.md","digest",proof.INPUTS):
                        safe(root,candidate/name)
                    simulated=bool(proof.archived(candidate).get("synthetic"))
                except (OSError,KeyError,ValueError,TypeError):
                    simulated=False
                if simulated!=demo:
                    continue
            ref = sha256(path.relative_to(local).as_posix().encode()).hexdigest()[:24]
            yield ("demo-" if demo else "p-")+ref,path,path.relative_to(base.parent).as_posix()


def parent(root, key, demo):
    for uid,path,_ in locations(root,demo):
        if key==uid:
            return path
    raise ValueError("未找到该归档，请检查数据模式或刷新页面。")


def folder(root, archive, name):
    check(isinstance(archive,str) and NAME.fullmatch(name), "未知的归档或报告日期")
    return safe(root,parent(root,archive,archive.startswith("demo"))/name)


def files(path):
    if not path.is_dir():
        return []
    return sorted([p.name for p in path.iterdir() if NAME.fullmatch(p.name)
                   and p.resolve()==p and p.is_dir() and (p/"report.json").is_file()],reverse=True)


def read(path, demo):
    for filename in ("report.json","report.md","digest",proof.INPUTS):
        check((path/filename).resolve()==path/filename, "报告文件不允许使用链接")
    report = proof.archived(path,period=True)
    check(demo or not report.get("synthetic"),"该归档为模拟数据，请在模拟研究中查阅。")
    check(not demo or report.get("synthetic") is True,"模拟入口仅接受模拟归档")
    return report


def summary(report):
    rows=report["rows"]
    return dict(day=report["as_of"], symbols=len(rows), failures=len(report["failures"]),
                new=sum(bool(r.get("is_new")) for r in rows),
                invalid=sum(bool(r.get("invalidated")) for r in rows),
                active=sum(bool(r.get("signal")) for r in rows),
                rising=sum(r["change_pct"]>0 for r in rows), markets=report["markets"])


def state(root, data):
    demo=data["demo"]
    choices=[]
    warnings=[]
    for uid,path,name in locations(root,demo):
        entries=files(path)
        dates=[n for n in entries if len(n)==10]
        if not dates:
            continue
        try:
            recent=read(path/dates[0],demo)
            if not demo and path.parent==root/"local/workbench/reports":
                name=" · ".join(list(recent.get("pools") or [])[:2]) or name
                name+= " / "+path.name.rsplit("-",1)[-1].upper()
        except (OSError,ValueError,KeyError,TypeError) as exc:
            warnings.append(f"{name}　{exc}")
        choices.append(dict(id=uid,name=name,dates=dates,files=entries))
    choices.sort(key=lambda x:x["dates"][0],reverse=True)
    chosen=next((c for c in choices if c["id"]==data.get("archive")),None)
    if not chosen and choices:
        chosen=choices[0]
    result=dict(version=VERSION,today=str(datetime.now(BEIJING).date()),archives=choices,
                archive="",day="",report=None,history=[],warnings=warnings,queue=None)
    try:
        from . import library
        result["queue"]=library.handle("library.queue",dict(demo=demo),root)["total"]
    except (ValueError,KeyError,TypeError,OSError) as exc:
        warnings.append("待核清单暂不可用　"+str(exc))
    if not chosen:
        return result
    result["archive"]=chosen["id"]
    selected=data.get("day")
    result["day"]=selected if selected in chosen["dates"] else chosen["dates"][0]
    path=parent(root,chosen["id"],demo)
    for d in [v for v in chosen["dates"] if v<=result["day"]][:10]:
        try:
            obj=read(path/d,demo)
            result["history"].append(summary(obj))
            if d==result["day"]:
                result["report"]=obj
        except (OSError,ValueError,KeyError,TypeError) as exc:
            warnings.append(f"{d} 归档未通过核验　{exc}")
    return result


def chart(path, report, uid):
    row=next((r for r in report["rows"] if r["id"]==uid),None)
    check(row is not None, "该日未覆盖这个标的。")
    lock=report.get("evidence_lock")
    check(lock, "旧版日报没有封存日线，仍可查阅原报告。")
    tables=json.loads(gzip.decompress(proof._check_snapshot(path,lock)))
    bars={}
    for key,token in lock["datasets"][uid]["roles"].items():
        check(sha(encoded(tables[token]))==token, "日线内容指纹不符。")
        bars[key]=[dict(r) for r in tables[token]]
        check(all(r["date"]<=report["as_of"] for r in bars[key]),"封存日线超出报告日期。")
    stock=bars["stock"]
    points=[{k:r[k] for k in ("date","o","h","l","c","v")} for r in stock]
    version=proof.versions()
    if any(lock["versions"][k]!=version[k] for k in ("signal","calendar")):
        return dict(points=points,detail=None,warning="信号程序或日历与归档不一致，只显示原始日线。")
    benchmark=indicators(bars["market"])
    sector=indicators(bars.get("sector",[]))
    indicators(stock)
    mode="cn" if row["region"]=="CN" else "other"
    signals(stock,benchmark,sector,mode,"base")
    check(stock[-1]["active"]==row["signal"],"封存信号与重算结果不一致，请复核归档。")
    view=review(stock,benchmark,sector,mode,"base",False,480)
    for p,r in zip(points[-len(view["replay"]):],view["replay"]):
        p.update(events=r["branches"]["base"]["events"],key=r["key"] if r["key"] and r["key"]["date"]==p["date"] else None,
                 signal=r["branches"]["base"]["signal"],stage=r["stage"],j=r["j"])
    return dict(points=points[-480:],detail=view["current"],warning="")


def generate(root,data):
    from . import pools
    check(not data["demo"],"请切换到个人研究。")
    ident=data["pool"]
    mode=data["mode"]
    as_of=day(data["day"])
    check(mode in ("csv","cache","live"),"请选择数据来源。")
    check(mode!="live" or data.get("confirmed") is True,"联网前需要确认行情请求范围。")
    check(as_of<=str(datetime.now(BEIJING).date()), "不能生成未来日期的报告。")
    check(isinstance(ident,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,90}",ident),"股票池编号无效")
    if mode=="live" or "revision" in data:
        pool=next((p for p in pools.handle("pool.list",dict(demo=False),root)["pools"] if p["id"]==ident),None)
        check(pool and pool["revision"]==data.get("revision"),"股票池或行情已变动，请刷新后重新确认。")
    prefix=ident+"-"+mode
    out=safe(root,root/"local/workbench/reports"/prefix)
    if data.get("separate") is True:
        out=out.with_name(ident+"-"+datetime.now(BEIJING).strftime("%y%m%d%H%M%S%f")+"-"+mode)
    existing=[x for x in files(out) if len(x)==10]
    check(not existing or existing[0]<as_of,"此归档已有同日或更晚的日报。请打开已有报告，或勾选另建归档复算。")
    report=pools.generate(root,ident,as_of,out,mode,data.get("account",""))
    uid=next(k for k,p,_ in locations(root,False) if p==out)
    return dict(archive=uid,day=as_of,failures=report["failures"],count=len(report["rows"]))


def handle(action,data,root):
    demo=data["demo"]
    if action=="desk.state":
        return state(root,data)
    if action=="desk.generate":
        return generate(root,data)
    if action=="desk.demo":
        check(demo,"请切换至模拟研究。")
        out=safe(root,root/"local/workbench/demos"/datetime.now(BEIJING).strftime("%Y%m%d-%H%M%S%f"))
        workflow.demo(out)
        return dict(archive=next(k for k,p,_ in locations(root,True) if p==out),day="2026-06-12")
    key=data["archive"]
    path=parent(root,key,demo)
    if action=="desk.period":
        freq=data["frequency"]
        check(freq in ("week","month"),"只支持周报和月报。")
        as_of=day(data["day"])
        read(safe(root,path/as_of),demo)
        end=date.fromisoformat(as_of)
        start=end-timedelta(days=end.weekday()) if freq=="week" else end.replace(day=1)
        for d in files(path):
            if len(d)==10 and str(start)<=d<=as_of:
                read(path/d,demo)
        name=freq+"-"+as_of
        check(not (path/name).exists(),"本期汇总已生成，请直接打开。")
        workflow.summary(path,as_of,freq)
        return dict(name=name)
    name=data["name"]
    check(name in files(path),"未找到该报告，请刷新归档清单。")
    dest=safe(root,path/name)
    report=read(dest,demo)
    if action=="desk.chart":
        return chart(dest,report,data["id"])
    if action=="desk.report":
        return dict(report=report,text=(dest/"report.md").read_text("utf8"),
                    path=dest.relative_to(root).as_posix())
    if action=="desk.verify":
        if report.get("frequency"):
            for d in report["dates"]:
                read(safe(root,path/day(d)),demo)
        elif report.get("evidence_lock",{}).get("previous"):
            earlier=safe(root,path/day(report["evidence_lock"]["previous"]["day"]))
            if earlier.exists():
                read(earlier,demo)
        return proof.verify(dest,replay=data.get("replay") is True,trace=data.get("trace") or None)
    raise ValueError("未知的报告操作。")
