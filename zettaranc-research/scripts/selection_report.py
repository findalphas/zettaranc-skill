"""可离线重算的互斥对照、研究摘要校验和用户自定义实验。"""
from collections import defaultdict,Counter
import csv
import gzip
from hashlib import sha256
import json
from statistics import mean,median

from source_layout import archive_paths
import selection_timing as model
from selection_timing import stamp, require
from selection_book import LABELS, PAIRS, N

FILES=("zettaranc-research/scripts/selection_timing.py","zettaranc-research/scripts/selection_book.py",
       "zettaranc-research/scripts/selection_sources.py","zettaranc-research/scripts/engine.py",
       "zettaranc-research/scripts/price_math.py",
       "zettaranc-research/scripts/cohort_data.py","tools/selection_batch.py","tools/us_share_units.py",
       "zettaranc-research/data/selection-events.json.gz","zettaranc-research/scripts/selection_calendar.py",
       "zettaranc-research/scripts/selection_controls.py","zettaranc-research/scripts/selection_report.py",
       "zettaranc-research/scripts/simulation_calendar.py","zettaranc-research/scripts/trading_calendar.py",
       "zettaranc-research/data/trading-calendar.json")
ORIGINAL="92cad43abaf5252d4b5d8b88137e2537df787964466a4c012d5854b3d2419940"


def digests(root):
    return {key:sha256((root/key).read_bytes()).hexdigest() for key in FILES}


def disjoint(groups):
    chosen={(v["symbol"],v["day"]) for v in groups["D"]}
    days=defaultdict(list)
    for v in groups["C"]:
        days[v["day"]].append(v)
    for day,batch in sorted(days.items()):
        if any(v["outcome"]!="priced" for v in batch):
            continue
        a,b=[],[]
        for v in batch:
            (a if (v["symbol"],day) in chosen else b).append(v["net"]-v["reference"])
        if not a or not b:
            continue
        require(len({v["reference"] for v in batch})==1,"同日参照不一致")
        yield (len(a),len(b),mean(a),mean(b))


def summarize(rows):
    delta=[x-y for _,_,x,y in rows]
    return dict(days=len(rows),signals=sum(v[0] for v in rows),others=sum(v[1] for v in rows),
                wins=sum(x>0 for x in delta),mean=mean(delta),median=median(delta),
                signal_mean=mean(x[2] for x in rows),other_mean=mean(x[3] for x in rows))


def review(root):
    """复算七组旧样本的事件指纹、退出补证和互斥低 J 对照。"""
    folder=root/"zettaranc-research"/"data"
    with gzip.open(folder/"selection-events.json.gz","rt",encoding="utf8") as source:
        windows=json.load(source)
    old=json.loads((folder/"historical-universe.json").read_bytes())
    extra=json.loads((folder/"delisting-checks.json").read_bytes())
    require(len(windows)==14 and old["sha256"]==stamp(old["markets"]) and
            extra["sha256"]==stamp(extra["review"]),"历史档案不匹配")
    pairs,events={},[]
    for key,groups in sorted(windows.items()):
        market,year=key.split("-")
        prev=old["markets"][market]["early" if year=="2025" else "late"]
        require(stamp(groups)==prev["events"],"历史事件已变化")
        events.extend(groups["D"])
        if year=="2026":
            pairs[market]=list(disjoint(groups))
    events.extend(extra["review"]["JP"]["events"])
    require(len({(v["symbol"],v["day"]) for v in events})==len(events),"事件重复")
    outcome=Counter(v["outcome"] for v in events)
    priced=[v for v in events if v["outcome"]=="priced"]
    return dict(outcomes=dict(outcome),n=len(events),losses=sum(v["net"]<0 for v in priced),
                wins=sum(v["net"]>v["reference"] for v in priced),
                markets={k:summarize(v) for k,v in pairs.items()},
                total=summarize([v for rows in pairs.values() for v in rows]))


def validate(doc):
    require(set(doc["experiments"])=={"US","CN","SH","TW"},"四组实验缺市场")
    for region,report in doc["experiments"].items():
        require(len(report["parts"])==2 and report["parts"][0]["last"]<report["parts"][1]["first"],"实验区段重叠")
        for p in report["parts"]:
            require(p["market"]==region and p["sessions"]*p["symbols"]==p["candidates"]==sum(p["reasons"].values()),
                    "候选数不符")
            require(set(p["groups"])==set(LABELS)==set(p["pressure"]) and
                    set(p["differences"])==set(PAIRS)|{"interaction"},"分组不完整")
            for v in p["groups"].values():
                require(v["orders"]==v["priced"]+v["pending"] and
                        v["priced"]==v["reasons"].get("done",0) and
                        v["entries"]+v["no_order"]==p["sessions"]-N,"账本计数不一致")
                require((v["net"] is None)==bool(v["pending"] or not v["priced"]),"不完整交易不可计入净值")
            require(sum(p["pairs"][k] for k in ("priced","missing","no_match"))==p["groups"]["D"]["orders"],
                    "配对计数不一致")
            for axis in ("行业","环境","波动档"):
                require(sum(v["count"] for k,v in p["strata"].items() if k.startswith(axis))==p["groups"]["D"]["orders"],
                        "分层计数不一致")
    adjusted=doc["experiments"]["US"]
    previous=doc["us_previous"]
    require(previous["sources"]["prices"]==adjusted["sources"]["prices"] and
            previous["sources"]["pool"]!=adjusted["sources"]["pool"] and
            len(previous["parts"])==2,"美国名单修正缺原对照")
    for old,new in zip(previous["parts"],adjusted["parts"]):
        require(old["groups"]["U"]==new["groups"]["U"] and old["first"]==new["first"]
                and old["last"]==new["last"],"修正改变了不依赖估值的对照")
    return doc


def _archived(root,check=False):
    data=root/"zettaranc-research"/"data"
    payload=json.loads((data/"selection-timing.json").read_bytes())
    require(payload["sha256"]==stamp({k:v for k,v in payload.items() if k!="sha256"})
            and payload["sha256"]==ORIGINAL,"原实验资料已变化，请先复核。")
    if check:
        require(review(root)==payload["review"],"互斥对照与原事件不一致")
    return validate(payload)


def supplement(root, folder):
    """仅从完整重算结果提取新增字段。旧实验任何字段有变动都不允许套用补充说明。"""
    old=_archived(root,True)
    extra={}
    for key,report in old["experiments"].items():
        rerun=json.loads((folder/(key+".json")).read_bytes())
        rows=[]
        for part in rerun["parts"]:
            model.control.validate(part)
            rows.append({k:part.pop(k) for k in ("diagnostic","calendar")})
        require(rerun==report,"重算与原实验不一致 · "+key)
        extra[key]=rows
    values=dict(schema="calibration-2161",original=ORIGINAL,files=digests(root),extra=extra)
    return dict(values,sha256=stamp(values))


def _load(root,check=False):
    old=_archived(root,check)
    side=json.loads((root/"zettaranc-research"/"data"/"selection-controls.json").read_bytes())
    actual = digests(root)
    if side["files"] != actual:
        from archive_rules import historical_inputs
        prior = historical_inputs(actual, "selection_report", paths=True)
        actual = archive_paths(prior) if prior else None
        require(actual is not None, "实验数据或算法已变化，请先复核。")
    require(side["sha256"]==stamp({k:v for k,v in side.items() if k!="sha256"}) and
            side["original"]==ORIGINAL and side["schema"]=="calibration-2161" and
            side["files"]==actual and set(side["extra"])==set(old["experiments"]),
            "实验数据或算法已变化，请先复核。")
    return old,side


def published(root,check=False):
    """v2.16.0 历史结果原件，保留旧算法摘要。"""
    return _load(root,check)[0]


def current(root,check=False):
    old,side=_load(root,check)
    for key,rows in side["extra"].items():
        require(len(rows)==2,"补充实验区段缺失")
        for p,add in zip(old["experiments"][key]["parts"],rows):
            require(set(add)=={"diagnostic","calendar"},"禁止改写原实验")
            p.update(add)
    old.update(schema="factor-2161", original=ORIGINAL, supplement=side["sha256"],
               files=side["files"], coverage=model.control.summary(old["experiments"]))
    old["sha256"]=stamp({k:v for k,v in old.items() if k!="sha256"})
    return old


def custom(p):
    if p["demo"]:
        inputs=model.panels.demo()
        inputs["calendar"]=""
    else:
        inputs={k:p.get(k) for k in ("pool","prices","source","start","end","basis")}
        require(all(isinstance(v,str) and v.strip() for v in inputs.values()) and
                inputs["basis"] in ("split","qfq","raw","total"),"需两份 CSV、来源、口径和日期。")
        inputs["calendar"]=p.get("calendar","")
        require(len(inputs["prices"].splitlines())<=50001 and len(inputs["pool"].splitlines())<=10001,
                "大批次请使用离线脚本。")
    first=inputs["start"]
    last=inputs["end"]
    model.panels.day(first)
    model.panels.day(last)
    try:
        data=model.csv_data(inputs["prices"],inputs["pool"],last)
    except csv.Error as err:
        raise ValueError("CSV 异常，请核对引号和逗号") from err
    require(len({d for series in data[3].values() for d in series})*len(data[2])<=200000,
            "证券数与观察天数的乘积过大，请按市场分批运行。")
    require({s for s in data[2]} & set(data[3]),"没有一只名单证券匹配日线。")
    result=model.experiment(*data,first,last,cost=float(p.get("cost",10)),tax=float(p.get("tax",0)),
                            strict=p.get("strict",False),year_csv=inputs["calendar"])
    meta=dict(source=inputs["source"],basis=inputs["basis"],input_hash=stamp(inputs),demo=p["demo"])
    result.update(meta)
    result["sha256"]=stamp(result)
    return result


def handle(root,action,p):
    require(type(p.get("demo")) is bool,"请指定模式")
    if action=="factor216.run":
        payload=custom(p)
        return dict(result=payload,document=json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False))
    if action=="factor216.info":
        from tools import exchange_checks
        return dict(archive=json.dumps(current(root),ensure_ascii=False,allow_nan=False,indent=2),
                    exchange=json.dumps(exchange_checks.published(),ensure_ascii=False,allow_nan=False,indent=2),
                    labels=LABELS)
    raise ValueError("未知实验")


if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description="复核四地重跑文件并另存校准数据")
    parser.add_argument("folder",type=Path,help="需有 US、CN、SH、TW 四个 JSON 文件，按大写代码命名")
    parser.add_argument("output",type=Path,help="新的文件路径")
    args=parser.parse_args()
    report=supplement(Path(__file__).resolve().parents[2],args.folder)
    with args.output.open("x",encoding="utf8",newline="\n") as out:
        json.dump(report,out,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        out.write("\n")
