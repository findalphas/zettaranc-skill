"""全球数据与公司研究。默认只演示，显式授权后才能联网更新到本机。"""
from datetime import date,timedelta
import argparse
import json
import math
from pathlib import Path
import re
from casebook import VERSION
import global_feeds215 as feeds
import global_model215 as model
import global_store215 as store
import global_report215 as reports
import global_tasks215 as tasks
from global_feeds215 import identify,need,calendar_day

ROOT=Path(__file__).resolve().parents[2]


def sample():
    """固定的虚构企业，用于年报、量价、现金流、盈利下修与估值练习。"""
    import sim215_clock as clock
    day=date(2025,1,1)
    shares,market=[],[]
    while day<=date(2026,11,30):
        if clock.session("US",day,{}):
            i=len(shares)
            for out,close in ((shares,32+i*.024+3*math.sin(i/19)+1.3*math.cos(i/5)),(market,85+i*.08+3*math.sin(i/27))):
                v=round(close,2)
                out.append(dict(date=str(day),open=round(v+.3*math.cos(i/7),2),high=round(v+.65,2),
                                low=round(v-.82,2),close=v,volume=int(200000*(1.1+math.sin(i/13)*.5))))
        day+=timedelta(days=1)
    annual=[]
    for i in range(4):
        annual.append(dict(period=str(2022+i)+"-12-31",currency="USD",sales=(720+i*120)*1e6,operating=(86+i*11)*1e6,
                           gross=(225+i*45)*1e6,income=(65+i*9)*1e6,ocf=(125-i*18)*1e6,inventory=(45+i*i*7)*1e6,
                           common=(65+i*9)*1e6,shares=40e6,capex=-25e6,liabilities=300e6,assets=800e6,
                           equity=500e6,cost=(495+i*75)*1e6,rd=48e6))
    forecast=[dict(target="Current Year (2026)",currency="USD",eps=2.4,sales=1120e6,eps_30=2.7,eps_90=2.85,analysts=12,
                   low=1.9,high=2.8,provider="教学预期"),
              dict(target="9/30/2026",currency="USD",prior=.63,actual=.53,provider="教学预期")]
    data=dict(quotes=dict(name="示例科技",asset="EQUITY",bars=shares,actions=[],skipped=[]),
              market=dict(bars=market),forecast=forecast,annual=annual)
    stamp="2026-12-01T01:00:00+00:00"
    source={k:dict(name="教学 "+store.CODE_NAMES[k],sha256=store.digest(v),received=stamp,url="") for k,v in data.items()}
    return dict(identity=identify("SIM.US"),benchmark="DEMO.US",span="2y",full=True,schema=1,data=data,
                sources=source,issues={},collected=stamp)


def catalog(root):
    base=store.safe(root,"local","global215")
    result=[]
    for folder in sorted(base.glob("*")):
        if not re.fullmatch("[0-9a-f]{24}",folder.name):
            continue
        if folder.resolve()!=folder:
            continue
        try:
            entry=max(folder.glob("*.json"),default=None)
            if not entry:
                continue
            need(entry.resolve()==entry and entry.stat().st_nlink==1,"异常批次")
            row=json.loads(entry.read_bytes())
            s=identify(row["identity"]["symbol"])
            need(store.symbol_key(s)==folder.name,"目录与代码不符")
            b=next(store.history(root,s))
            result.append(dict(symbol=s["symbol"],collected=b["collected"],count=len(b["data"].get("quotes",{}).get("bars",[])),
                               problems=len(b["issues"]),batch=store.digest(b)))
        except (OSError,ValueError,KeyError,StopIteration,TypeError):
            result.append(dict(error="批次待核 "+folder.name))
    return sorted(result,key=lambda x:x.get("collected",""),reverse=True)


def batches(root,s):
    return [dict(batch=store.digest(x),collected=x["collected"],span=x["span"],
                 issues=x["issues"],rows=len(x["data"].get("quotes",{}).get("bars",[])))
            for x in store.history(root,s)]


def choose(root,obj):
    strict=obj.get("strict",False)
    need(type(strict) is bool,"截点参数异常")
    if obj["demo"]:
        return sample(),None
    s=identify(obj.get("q"))
    day=calendar_day(obj["day"]) if obj.get("day") else feeds.local_day(store.now().timestamp(),s)
    b=store.find(root,s,day,strict,obj.get("batch"))
    def prior(v):
        if store.decode_time(v["collected"])>=store.decode_time(b["collected"]) or reports.day_of(v)>day:
            return False
        return any(v["data"].get(k) and b["data"].get(k) and
                   store.decode_time(v["sources"][k]["received"])<store.decode_time(b["sources"][k]["received"])
                   for k in ("forecast","estimates"))
    older=next((v for v in store.history(root,s) if prior(v)),None)
    return b,older


def research(root,obj):
    batch,older=choose(root,obj)
    return reports.report(root,batch,obj.get("day") or None,obj.get("strict",False),obj.get("parameters"),
                          older=older,demo=obj["demo"])


def planned_study(root,args):
    """只从已冻结的本机计划读取日历。前端不能替换会话表、市场、标的或资料日。"""
    import prospect216 as observer
    import prospect_ledger216 as ledger
    book=ledger.unpack(ledger.load(root,args["prospect_id"]))
    p=book["plan"]
    need(args.get("demo") is False and args.get("mode")=="global215"
         and args.get("mandate")=="integrated" and not args.get("record"),
         "计划观察仅接受全球资料的综合研究快照，不登记交易")
    need(p["rule"]=="POLICY" and ledger.current(p) and not book["stopped"],"请选择当前版本有效的综合观察计划")
    code=identify(args.get("q"))["symbol"]
    need(code in p["symbols"],"证券不在冻结名单")
    day=calendar_day(args.get("day"))
    now=store.now()
    dates=observer.review.reached(book,now)
    index=next((i for i,d in enumerate(dates) if d["day"]==day),None)
    need(index is not None and day not in book["dates"] and observer.review.open_state(book,index,now)=="waiting",
         "须在该计划的收盘可用至下次开盘前保存未登记日的研究快照")
    b=observer.choose_batch(root,code,day,now,calendar=book["calendar"])
    need(b and observer.has_pair(b,day,book["calendar"]),"请先在全球数据页采集当天完整的标的与基准收盘")
    need(not args.get("batch") or args["batch"]==store.digest(b),"请使用该日最新完整的同批资料重新研究")
    return b,book["calendar"]


def for_study(root,values):
    """将明确选中的公开批次交给原一键研究，避免读取其他股票的缓存。"""
    import research_inputs
    args=dict(values)
    need(not args["demo"],"教学演示不读个人资料")
    need(bool(args.get("sector"))==bool(args.get("sector_csv")),"行业数据与对应代码请同时填写")
    args["q"]=research_inputs.resolve(args["q"])[0]
    b,older=choose(root,args)
    s=b["identity"]
    need(s["region"] in ("CN","HK","US","KR") and s["suffix"]!="KQ","该市场请在全球数据与公司研究中复核")
    target=args.get("day") or reports.day_of(b)
    rows=model.bars(b,"quotes",target)
    need(rows,"所选版本没有符合日期的收盘价")
    day=args.get("day") or rows[-1]["date"]
    need(day==rows[-1]["date"],"该日无已核收盘价，请选实际交易日或留空")
    base=model.bars(b,"market",day)
    auto=b["data"]["quotes"]["asset"]
    args.update(mode="csv",stock_csv=reports.market_csv(rows),basis="split",day=day,
                market_csv=reports.market_csv(base) if base else "",sector_csv=args.get("sector_csv",""),sector=args.get("sector",""),
                asset="etf" if auto=="ETF" else "stock",benchmark=b["benchmark"] if base else "")
    if s["symbol"]==args["benchmark"]:
        args.update(market_csv="",benchmark="")
    args["global_batch_id"]=store.digest(b)
    return args


def handoff(report,parameters):
    """仅传递重放条件，不接受客户端报告正文或估算结果。"""
    return dict(symbol=report["symbol"],batch=report["batch"],day=report["day"],
                strict=report["strict"],parameters=parameters or {},fingerprint=report["fingerprint"])


def attachment(root,values):
    """原件由本地批次验证。收盘日和资料日不同时保留两份，不借用次日数据。"""
    day=values["day"]
    ref=values.get("origin_review")
    request=dict(demo=False,q=values["q"],batch=values["global_batch_id"],day=day)
    original=None
    calendar=None
    if values.get("prospect_id"):
        b,calendar=planned_study(root,values)
        need(store.digest(b)==request["batch"],"观察期间批次已更新，请重新研究")
    if ref is not None:
        need(isinstance(ref,dict) and ref.get("batch")==request["batch"] and ref.get("symbol")==request["q"]
             and type(ref.get("strict")) is bool and isinstance(ref.get("parameters"),dict),
             "公司报告与当前证券或批次不符，请从公司研究页重新带入")
        origin_day=calendar_day(ref.get("day"))
        if ref["strict"] or origin_day!=day:
            need(values.get("confirm_review") is True,"请先确认一键研究按收盘日回看，并单独保存原报告")
        request["parameters"]=ref["parameters"]
        original=research(root,dict(request,day=origin_day,strict=ref["strict"]))
        need(original["fingerprint"]==ref.get("fingerprint") and (
             original["signal"].get("last")==day or (calendar and origin_day==day)),
             "公司报告的参数、日期、数据或版本已变化，请重新生成并核对")
    elif "parameters" in values:
        request["parameters"]=values["parameters"]
    else:
        request["strict"]=values.get("strict",False)
    if calendar:
        # 日历补缺后可用收盘可能变化。保留原件，沿用同一批次和估值假设，另签计划日历版。
        if original:
            request["strict"]=original["strict"]
        b,older=choose(root,request)
        report=reports.report(root,b,day,request.get("strict",False),request.get("parameters"),
                              older=older,calendar=calendar)
    else:
        report=original if original and original["day"]==day else research(root,request)
    result=dict(batch=report["batch"],fingerprint=report["fingerprint"],collected=report["collected"],
                summary=report["markdown"],issues=report["issues"],report=report)
    if original:
        result.update(origin_fingerprint=original["fingerprint"],origin_day=original["day"],
                      origin_strict=original["strict"],review_confirmed=values.get("confirm_review") is True)
        if original is not report:
            result["original"]=original
    return result


def dispatch(root,action,obj):
    need(type(obj.get("demo")) is bool,"请先选择研究模式")
    if action=="global215.package":
        # 由 Python 序列化一次，避免浏览器丢失小数形式或大整数精度，导致导出指纹变化。
        import importlib.util
        module=importlib.util.spec_from_file_location("company_review",ROOT/"tools"/"check_company215.py")
        checker=importlib.util.module_from_spec(module)
        module.loader.exec_module(checker)
        item=research(root,obj)
        return dict(document=json.dumps(item,ensure_ascii=False,indent=2,allow_nan=False),
                    audit=checker.check(item),labels=store.CODE_NAMES,
                    handoff=None if item["demo"] else handoff(item,obj.get("parameters")))
    if action=="global215.report":
        return research(root,obj)
    if action=="global215.csv":
        b,_=choose(root,obj)
        key=obj.get("kind","quotes")
        need(key in ("quotes","market"),"请选择标的或市场")
        rows=model.bars(b,key,calendar_day(obj["day"]) if obj.get("day") else reports.day_of(b))
        need(rows,"没有可导出的行情")
        return dict(content=reports.market_csv(rows),symbol=b["identity"]["symbol"] if key=="quotes" else b["benchmark"])
    need(not obj["demo"],"请切换到个人研究，教学模式不会读取或修改本机资料")
    if action=="global215.update":
        need(obj.get("confirmed") is True,"联网前请确认资料范围")
        return tasks.launch(root,tasks.options(obj))
    if action=="global215.catalog":
        return dict(items=catalog(root))
    if action=="global215.batches":
        return dict(items=batches(root,identify(obj["q"])))
    if action=="global215.status":
        return tasks.state(root)
    if action=="global215.logs":
        return dict(items=tasks.logs(root))
    if action=="global215.stop":
        return tasks.stop(root)
    if action=="global215.configure":
        return tasks.configure(root,obj)
    if action=="global215.sec":
        need(obj.get("confirmed") is True and obj.get("batch"),"请选择批次并确认导入 SEC 文件")
        b,_=choose(root,obj)
        sub,fil=obj.get("submission"),obj.get("company","")
        need(isinstance(sub,str) and isinstance(fil,str) and len(sub)+len(fil)<14000000,"请核对文件，超大公司请用命令行")
        return dict(batch=store.save(root,store.import_sec(b,sub,fil)))
    raise ValueError("未知的研究操作")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    parser.add_argument("--q",help="如 MU.US、2330.TW 或 8035.T")
    for key in ("fetch","strict","sec-access","json","list","prices-only"):
        parser.add_argument("--"+key,action="store_true")
    parser.add_argument("--day")
    parser.add_argument("--span",choices=("1y","2y","5y","10y"),default="5y")
    parser.add_argument("--batch")
    parser.add_argument("--output",type=Path,help="新目录，保存报告、来源、标的和基准 CSV")
    parser.add_argument("--submission",type=Path)
    parser.add_argument("--company",type=Path)
    args=parser.parse_args()
    try:
        if args.list:
            print(json.dumps(catalog(ROOT),indent=2,ensure_ascii=False))
            return
        need(args.q or not any((args.fetch,args.company,args.submission,args.batch,args.sec_access)),
             "请先明确证券代码")
        need(not args.company or args.submission,"需要同一公司的 submissions")
        need(not (args.fetch and args.batch),"联网获取新版本时请勿指定旧版本")
        if args.fetch:
            batch=store.collect(identify(args.q),args.span,not args.prices_only,sec_access=args.sec_access)
            args.batch=store.save(ROOT,batch)
        values=dict(demo=not args.q,q=args.q,batch=args.batch,day=args.day,strict=args.strict)
        if args.submission:
            b,_=choose(ROOT,values)
            values["batch"]=store.save(ROOT,store.import_sec(b,args.submission.read_text("utf8"),
                                              args.company.read_text("utf8") if args.company else ""))
        result=research(ROOT,values)
        if args.output:
            path=args.output
            path.mkdir(parents=True,exist_ok=False)
            (path/"report.md").write_bytes(result["markdown"].encode())
            (path/"report.json").write_bytes(store.enc(result))
            b,_=choose(ROOT,dict(values,batch=result["batch"]))
            for key in ("quotes","market"):
                bars=model.bars(b,key,result["day"])
                if bars:
                    (path/(key+".csv")).write_bytes(reports.market_csv(bars).encode())
        print(json.dumps(result,ensure_ascii=False,allow_nan=False) if args.json else result["markdown"])
    except (KeyError,ValueError,OSError,TypeError,OverflowError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
