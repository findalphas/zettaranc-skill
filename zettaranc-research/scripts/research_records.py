"""Offline, content-addressed research reports. Saving is explicit, local and independent of trading."""
from collections import OrderedDict
import json
import re
import threading
import decision_policy

_SAVE=threading.RLock()

from company_store import safe, atomic, enc, digest, need

_CACHE = OrderedDict()
_LIMIT = 24
_PATTERN = r"[0-9a-f]{64}"


def verify(r):
    need(isinstance(r,dict) and r.get("schema")=="dossier-1" and type(r.get("demo")) is bool,
         "缺少研究报告类型。")
    base={k:v for k,v in r.items() if k not in ("receipt","recorded","markdown","fingerprint")}
    need(r.get("fingerprint")==digest(base),"研究输入或结论已更改，无法核实研究指纹。")
    need(isinstance(r.get("markdown"),str) and r["markdown"],"缺少原始报告。")
    return r


def remember(root,report):
    raw=enc(verify(report))
    key=(str(root.resolve()),report["demo"],report["fingerprint"])
    _CACHE[key]=raw
    _CACHE.move_to_end(key)
    while len(_CACHE)>_LIMIT:
        _CACHE.popitem(last=False)


def cached(root,p):
    key=(str(root.resolve()),p["demo"],p.get("fingerprint"))
    need(isinstance(key[-1],str) and key in _CACHE,"预览已过期，请重新研究或从已保存的快照打开。")
    return json.loads(_CACHE[key])


def path(root,key):
    need(isinstance(key,str) and re.fullmatch(_PATTERN,key),"快照编号无效。")
    return safe(root,"local","records216",key+".json")


def read(root,key):
    file=path(root,key)
    need(file.is_file() and file.stat().st_size<=16000000,"快照遗失或过大。")
    r=verify(json.loads(file.read_bytes()))
    need(not r["demo"] and digest(r)==key,"快照内容有改动，请保留原文件并从备份恢复。")
    return r


def summary(r):
    return dict(id=digest(r),symbol=r["symbol"],day=r["day"],at=r["at"],version=r["version"],
                mode="严格" if r["strict"] else "回看",fingerprint=r["fingerprint"],
                state=r.get("decision",{}).get("state") or "旧版报告",registered=bool(r.get("receipt") or r.get("recorded")))


def catalog(root):
    folder=safe(root,"local","records216")
    rows=[]
    bad=[]
    for file in folder.glob("*.json"):
        try:
            rows.append(summary(read(root,file.stem)))
        except (ValueError,KeyError,TypeError,AttributeError,OSError,UnicodeError):
            bad.append(file.name[:80])
    return dict(items=sorted(rows,key=lambda x:(x["day"],x["at"],x["id"]),reverse=True),damaged=bad)


def values(r):
    d=r.get("decision") or {}
    val=r.get("valuation") or {}
    g=(r.get("global_review") or {}).get("report",{})
    out={"版本":r.get("version"),"资料日":r["day"],"截止时间":r["at"],"严格采集":r["strict"],
         "价格口径":r["basis"],"计价币种":r["currency"],"价格":r["price"],"行情与资料版本":r["revision"],
         "研究来源":r["source"],"基准":r.get("benchmark"),"行业":r.get("sector"),
         "估值":val.get("value"),"估值限制":val.get("blocked"),"公司资料批次":g.get("batch"),
         "公司报告":g.get("fingerprint"),"公司原件":d.get("origin"),"下一步":d.get("next_check"),
         "基金组合":r.get("fund"),"事件":d.get("events"),"采集记录":r.get("captures"),
         "来源变动":r.get("sources"),"模拟登记":r.get("receipt")}
    if r.get("policy"):
        out.update({"综合规则":r["policy"]["method"],"综合结论":r["policy"]["decision"],"条件核对":r["policy"]["reason"]})
    for title,data in (("公司参数",d.get("parameters")),("输入",r.get("assumptions")),
                       ("执行",r.get("gates")),("持仓",r.get("position"))):
        if isinstance(data,dict):
            out.update({title+" · "+k:v for k,v in data.items()})
        else:
            out[title]=data
    for item in r.get("themes",[]):
        out[item["topic"]+" · 指纹"]=item["fingerprint"]
        out[item["topic"]+" · 依据"]=item.get("facts")
    for item in r.get("sections",[]):
        out["结论 · "+item["title"]]=item.get("fact")
        out["反证 · "+item["title"]]=item.get("counter")
    return out


def compare(a,b):
    need(a["symbol"]==b["symbol"] and a["asset"]==b["asset"],"需要同一证券、同一类型的两份快照。")
    x,y=values(a),values(b)
    changes=[dict(field=k,before=x.get(k),after=y.get(k)) for k in dict.fromkeys([*x,*y])
             if enc(x.get(k))!=enc(y.get(k))]
    return dict(before=summary(a),after=summary(b),changes=changes,
                comparable=all(a[k]==b[k] for k in ("currency","basis","strict","benchmark")))


def dispatch(root,action,p):
    need(type(p.get("demo")) is bool,"请选择模式。")
    if action=="records216.export":
        return dict(document=enc(cached(root,p)).decode())
    need(not p["demo"],"演练不读写个人快照。")
    if action=="records216.review":
        import upgrade_review
        return upgrade_review.review(root)
    if action=="records216.history":
        import decision_history
        return decision_history.replay(root,p)
    if action=="records216.list":
        return catalog(root)
    if action=="records216.open":
        r=read(root,p.get("id"))
        remember(root,r)
        return dict(report=r,document=enc(r).decode())
    if action=="records216.diff":
        return compare(read(root,p.get("before")),read(root,p.get("after")))
    if action=="records216.save":
        need(p.get("confirmed") is True,"请确认保存完整研究。")
        r=cached(root,p)
        file=path(root,digest(r))
        need(len(enc(r))<=16000000,"报告过大，请直接导出。")
        with _SAVE:
            if not file.exists():
                need(not decision_policy.receipt_path(root,file.stem).exists(),"快照原件缺失，已有回执，请核对备份。")
                atomic(file,r)
                decision_policy.seal(root,file.stem,r)
            saved=read(root,file.stem)
            if saved.get("policy"):
                try:
                    need(decision_policy.receipt(root,file.stem,saved),"缺少首次保存回执")
                except decision_policy.PAIR_ERRORS as exc:
                    raise ValueError(decision_policy.REVIEW_REQUIRED) from exc
            return summary(saved)
    raise ValueError("未知快照操作")


def main():
    """Read only. A command-line query never creates, registers or updates a study."""
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description="只读本机研究快照。不给编号时列出摘要。")
    switch=parser.add_mutually_exclusive_group()
    switch.add_argument("--open",metavar="ID")
    switch.add_argument("--history",metavar="ID",help="复判同一证券、基准和价格口径的综合研究快照")
    switch.add_argument("--diff",nargs=2,metavar=("OLD","NEW"))
    parser.add_argument("--json",action="store_true")
    options=parser.parse_args()
    root=Path(__file__).resolve().parents[2]
    try:
        if options.history:
            r=dispatch(root,"records216.history",dict(demo=False,id=options.history))
        elif options.open:
            r=read(root,options.open)
            if not options.json:
                print(r["markdown"])
                return
        elif options.diff:
            r=compare(*(read(root,k) for k in options.diff))
        else:
            r=catalog(root)
        print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    except (ValueError,OSError) as error:
        parser.error(str(error))


if __name__=="__main__":
    main()
