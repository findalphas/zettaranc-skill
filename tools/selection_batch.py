"""用固定股票池和外部缓存重算四组实验。仅 --fetch 取公开数据。"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"zettaranc-research/scripts"))
import selection_timing as core
import selection_sources as facts
import historical_universe as archive
from universe_sources import stamp, require


def public(region, folder, quotes_dir, fetch=False, ca=None, detail=None):
    plan = archive.fixed(ROOT, region)
    names = plan["members"]
    panel, proof = {}, {}
    for sym in [plan["benchmark"]]+names:
        panel[sym],proof[sym] = archive.candles(quotes_dir,region,sym,fetch,ca,True)
    calendar = core.timeline.archive(region,panel[plan["benchmark"]]["dates"])
    items, filings = facts.load(folder,region,names,panel[plan["benchmark"]]["dates"],fetch,ca)
    policy = core.financials(items, region)
    payload = {s:x["prices"] for s,x in panel.items()}
    data = stamp({s:stamp(d) for s,d in panel.items()})
    result = dict(sources=filings,records=len(items), firms=len({x["symbol"] for x in items}),
                  financial_hash=stamp(items),data=data,quotes=stamp(proof),
                  original_prices=data==archive.public(ROOT)["markets"][region]["data"],parts=[])
    for a,b in (("2025-01-01","2025-12-31"),("2026-01-01","2026-09-30")):
        entry=core.experiment(region,plan["benchmark"],names,payload,plan["exits"],policy,a,b,
                              calendar=calendar,detail=detail)
        result["parts"].append(entry)
    return result


def us(folder, detail=None):
    prices=(folder/"bars.csv").read_text("utf-8-sig")
    pool=(folder/"pool.csv").read_text("utf-8-sig")
    fixed=core.csv_data(prices,pool,"2017-11-10")
    calendar = core.timeline.archive("US",fixed[3][fixed[1]])
    sources={"prices":stamp(prices),"pool":stamp(pool)}
    result=dict(sources=sources,parts=[])
    for a,b in (("2014-01-02","2015-12-31"),("2016-01-04","2017-11-10")):
        entry=core.experiment(*fixed,a,b,detail=detail,calendar=calendar)
        result["parts"].append(entry)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("market",choices=["CN","SH","TW","US"])
    p.add_argument("folder",type=Path,help="财务缓存或旧美国面板目录")
    p.add_argument("--quotes",type=Path,help="全球历史验证行情缓存目录")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--events",type=Path,help="可选，写出候选与订单明细，仅限本机")
    p.add_argument("--fetch",action="store_true")
    p.add_argument("--ca")
    args=p.parse_args()
    if args.output.exists() or (args.events and (args.events.exists() or args.output.resolve()==args.events.resolve())):
        p.error("请选择独立的新输出文件")
    if args.market!="US" and args.quotes is None:
        p.error("须指定 --quotes")
    if args.market=="US" and args.fetch:
        p.error("美国实验仅重算历史面板")
    if args.fetch:
        for folder in [args.folder,args.quotes]:
            folder.mkdir(exist_ok=True,parents=True)
    stream=args.events.open("x",encoding="utf8") if args.events else None
    def log(item):
        stream.write(json.dumps(item,ensure_ascii=False,allow_nan=False)+"\n")
    cb=log if stream else None
    try:
        result=us(args.folder,cb) if args.market=="US" else public(
            args.market,args.folder,args.quotes,args.fetch,args.ca,cb)
    finally:
        if stream:
            stream.close()
    with args.output.open("x",encoding="utf8") as out:
        json.dump(result,out,ensure_ascii=False,sort_keys=True,allow_nan=False)
    print(args.market, stamp(result))
