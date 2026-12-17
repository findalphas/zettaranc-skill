"""独立核对六地逐事件计价，并用其他报价来源测试结论。默认离线。"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D
import json
from pathlib import Path
from statistics import mean
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"zettaranc-research"/"scripts"))

from historical_universe import ROOT, fixed, candles, public
from universe_metrics import evaluate
from universe_recovery import KOREA, parse_extra
from universe_sources import BENCH, read_source, require, stamp


def verify_events(path, data, expected):
    # 不复用主程序的成本、净收益、累计净值或分组方法。按逐笔输出重建。
    reference=expected["benchmark"]
    friction=D(str(expected["cost"]))/20000
    fee_factor=(1-friction)*(1-friction)/((1+friction)*(1+friction))
    seen=set()
    totals=Counter()
    returns=defaultdict(list)
    sessions=sorted(set(day for series in data.values() for day in series["dates"]))
    with path.open(encoding="utf8") as rows:
        for line in rows:
            r=json.loads(line)
            if r["kind"]=="screen":
                continue
            day=r["day"]
            period="early" if day<"2026" else "late"
            group=r["group"]
            identifier=day,r["symbol"],group
            require(identifier not in seen,"逐条记录重复")
            seen.add(identifier)
            totals[period,group,r["outcome"]]+=1
            if r["outcome"]!="priced":
                continue
            start,end=r["start"],r["end"]
            position=sessions.index(day)
            require(start==sessions[position+1] and end==sessions[position+21] and day[:4]==end[:4],
                    "成交日期或窗口错位")
            def net(k):
                row=data[k]["prices"]
                return 100*(D(str(row[end]["o"]))/D(str(row[start]["o"]))*fee_factor-1)
            equity=net(r["symbol"])
            market=net(reference)
            require(abs(float(equity)-r["net"])<1e-8 and abs(float(market)-r["reference"])<1e-8,
                    "独立费用核算不符")
            returns[period,group].append(equity-market)
    for label in ("early","late"):
        for group in ("C","D"):
            a=expected[label][group]["summary"]
            require({k:n for (t,g,k),n in totals.items() if t==label and g==group}==a["counters"],
                    "逐信号去向不符")
            values=returns[label,group]
            require(len(values)==a["observed"] and (not values or abs(float(mean(values))-a["excess"])<1e-8),
                    "独立超额复算不符")
    return dict(windows=len(seen),priced=sum(map(len,returns.values())))


def alt_url(region,s):
    if region=="HK":
        return s+".qq","https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk0"+s[:4]+",day,2024-01-01,2026-09-30,800,qfq"
    if region=="KR":
        return s+".naver","https://fchart.stock.naver.com/sise.nhn?symbol="+s[:6]+"&timeframe=day&count=1100&requestType=0"
    if region=="TW":
        return "TW"+s,"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date="+s+"&type=ALLBUT0999&response=json"
    raise ValueError("暂无该市场异源整段替换")


def compare(folder, region, plan, baseline, online, ca):
    origin={}
    def take(s):
        name,url=alt_url(region,s)
        if online and not (folder/name).exists():
            time.sleep(1.25)
        raw,proof=read_source(folder,name,url,fetch=online,ca=ca)
        origin[s]=proof
        return raw
    if region=="TW":
        snapshots={}
        for d in ("20250731","20250801","20250804"):
            data=json.loads(take(d))
            require(data["date"]==d and data["stat"]=="OK","台湾证交所日期不匹配")
            day=datetime.strptime(d,"%Y%m%d").date().isoformat()
            rows={r[0]+".TW":r for t in data["tables"] if t.get("fields",[])[:2]==["證券代號","證券名稱"]
                  for r in t["data"]}
            a=Counter()
            for name,b in baseline.items():
                price=b["prices"].get(day)
                if name not in rows or "--" in rows[name][5:9]:
                    continue
                a["available"]+=1
                if price is not None:
                    a["paired"]+=1
                    if abs(price["c"]/float(rows[name][8].replace(",",""))-1)<.0001:
                        a["close_match"]+=1
            snapshots[day]=dict(a)
        return dict(origin=origin,days=snapshots)
    alternate={s:parse_extra(s,[take(s)],broad=True) for s in baseline}
    summary=evaluate(region,alternate,plan["exits"],{})
    compact={key:dict(reasons=summary[key]["reasons"],D=summary[key]["D"]["summary"])
             for key in ("early","late")}
    return dict(origin=origin,rows=summary["rows"],periods=compact)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder",type=Path)
    cli.add_argument("--events",type=Path,help="主程序 --export 生成的目录")
    cli.add_argument("--alternative",action="store_true",help="复算香港、韩国，核对台湾缺价日")
    cli.add_argument("--fetch",action="store_true",help="同意联网获取第二来源")
    cli.add_argument("--ca-file")
    cli.add_argument("--export",type=Path)
    try:
        args=cli.parse_args()
        require(args.events or args.alternative,"请至少选择一项复核")
        require(not args.fetch or args.alternative,"仅补充核查需要联网")
        doc=public(ROOT)
        report={}
        for region in BENCH:
            plan=fixed(ROOT,region)
            names=plan["members"]+[BENCH[region]]
            data={s:candles(args.folder,region,s,False,None,True)[0] for s in names}
            require(stamp({s:stamp(v) for s,v in data.items()})==doc["markets"][region]["data"],
                    region+" 归一化价格批次与随版记录不同")
            record=report[region]={}
            if args.events:
                record["audit"]=verify_events(args.events/(region+".jsonl"),data,doc["markets"][region])
            if args.alternative and region in ("HK","KR","TW"):
                record.update(compare(args.folder,region,plan,data,args.fetch,args.ca_file))
        print("复核摘要",stamp(report))
        for region,r in report.items():
            print(region,json.dumps({k:v for k,v in r.items() if k!="origin"},ensure_ascii=False))
        if args.export:
            with args.export.open("x",encoding="utf8") as f:
                json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    except (ValueError,KeyError,IndexError,TypeError,OSError) as error:
        cli.error(str(error))


if __name__=="__main__":
    main()
