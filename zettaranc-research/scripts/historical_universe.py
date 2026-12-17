"""全球历史验证。无参数读取随版实证。显式 --fetch 才联网。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError

from source_layout import archive_modules
from universe_sources import BATCH, BENCH, US_NOTICES, END, LIMIT, LINKS, SEED, START, address, digest, read_source
from universe_sources import require, selection, stamp, universe
from universe_recovery import files, supplement
from universe_metrics import COST, CUTS, CUT_LINKS, REASONS, WINDOW, evaluate, parse, states


ROOT=Path(__file__).resolve().parents[2]
PUBLIC=Path("zettaranc-research/data/historical-universe.json")
MARKETS={"CN":"深市 A 股","SH":"沪市 A 股","US":"美国标普历史池","HK":"香港指定证券","TW":"台湾上市证券",
         "JP":"东京月表","KR":"韩国有价证券市场"}
METHODOLOGY={
    "SH":"上交所主板 A 股、科创板和终止上市库按日期回推。单列沪市，基准 510050.SS。",
    "CN":"深交所上市与终止上市名册，按上市和终止日期还原。仅含深市 0 和 3 开头的 A 股。",
    "US":"fja05680 历史成分重建，使用 2024 年 12 月 23 日一版。按 12 月 6 日、18 日两次标普公告核对 23 日开盘前调整。另查两笔合并终止上市事项。",
    "HK":"港交所 2024 年 11 月 29 日指定证券表，四位代码且不勾选豁免。部分长期停牌另查主板月报。",
    "TW":"证交所 2024 年 12 月 31 日收盘表，四位非零开头代码。另查终止上市名册。",
    "JP":"JPX 2024 年 12 月证券月表，含月内可能离场的公司。另核 2025、2026 年摘牌表。",
    "KR":"KIND 上市表按上市日期回推。两期摘牌记录按五位公司号推普通股，须复核身份及原上市日。"
}
DISCLAIMER=("只观察固定历史名单，不补入后来上市者。使用事后取得的调整价和名册，代码复用、"
            "停牌、交易单位、税费和股息资料不全。缺少独立逐日交易状态时只能假定成交。"
            "未结不填零。共同起点筛选使用了后续路径，仅供敏感性检查。")


def manifest():
    return dict(start=START,end=END,seed=SEED,horizon=WINDOW,
                scripts={k:digest(Path(__file__).with_name(k+".py").read_bytes()) for k in
                         ("historical_universe","universe_metrics","universe_sources","universe_recovery","cohort_data","metrics","engine","price_math")},
                extra_sources=dict(CUT_LINKS,**{"SP"+item[0]:item[-1] for item in US_NOTICES}))


def public(root):
    document=json.loads((root/PUBLIC).read_text("utf8"))
    current = manifest()
    if current != document["plan"]:
        from archive_rules import historical_inputs
        archived = historical_inputs(current["scripts"], "historical_universe")
        previous = archive_modules(archived) if archived else None
        require(previous is not None, "历史验证源码与迁移记录不符")
        current["scripts"] = previous
    require(document["plan"]==current and document["sha256"]==stamp(document["markets"]),
            "公开验证摘要与程序不匹配，请使用同一版本")
    return document


def describe(result):
    lines=["# 全球历史验证","",DISCLAIMER,"",
           "|市场|区间|原池|抽样|有日线|有效行|B1 触发|按假设计价|亏损|同窗超额（百分点）|",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k,r in result["markets"].items():
        for period,label in (("early","2025"),("late","2026 前九个月")):
            b1=r[period]["D"]["summary"]
            pp="未知" if b1["excess"] is None else f"{b1['excess']:.3f}"
            lines.append(f"|{MARKETS[k]}|{label}|{r['pool']}|{r['instruments']}|{r['active']}|{r['rows']}|"
                         f"{b1['signals']}|{b1['observed']}|{b1['losses']}|{pp}|")
    lines.extend(["","含预热和基准。两期使用相同的输入行数，不重复相加。","",
                  "市场结果 SHA-256 "+result["sha256"]])
    for k,r in result["markets"].items():
        lines.extend(["","## "+MARKETS[k],"",METHODOLOGY[k],"",
                      f"单边总摩擦 {r['cost']} 基点，严格成交状态核对{'开启' if r['strict'] else '关闭'}。",
                      "缺全部价格 "+"、".join(r["missing_prices"]) if r["missing_prices"] else "全名单有价格，不代表交易路径齐全。",
                      "","资料来源",""])
        for key,row in r["sources"].items():
            lines.append(f"- [{key}]({row['url']}) · {row['received']} · {row['sha256']}")
        for tag in ("early","late"):
            part=r[tag]
            lines.extend(["",("2025" if tag=="early" else "2026 前九个月")+" · "+
                          "，".join(REASONS[name]+str(num) for name,num in part["D"]["summary"]["counters"].items())])
    return "\n".join(lines)+"\n"


def prepare(folder,region,amount,online,ca):
    data={}
    sources={}
    for key in BATCH[region]:
        data[key],sources[key]=read_source(folder,key,LINKS[key],fetch=online,ca=ca)
    pool,exits,review=universe(region,data)
    exits.update(CUTS.get(region,{}))
    chosen=selection(pool,amount)
    plan=dict(market=region,benchmark=BENCH[region],pool=len(pool),pool_hash=stamp(pool),
              members=chosen,exits={s:d for s,d in exits.items() if s in chosen and d<=END},
              cut_count=sum(1 for s,d in exits.items() if d<=END and s in pool),
              uncertain=sorted(set(chosen)&set(review)),sources=sources)
    return plan


def fixed(root,region):
    # 随版只分发已登记名单及其核对摘要。直接使用名单无需安装 PDF 读取器。
    plan=public(root)["markets"][region]
    return {k:plan[k] for k in ("market","benchmark","pool","pool_hash","members","exits",
                                "cut_count","uncertain","sources")}


def quotes(folder,symbol,online,ca):
    path=symbol+".json"
    url=address(symbol)
    if not (folder/path).exists():
        url=url.split("?")[0]+"?period1=1703980800&period2=1790812800&interval=1d"
    else:
        info=folder/(path+".info")
        if info.is_file() and info.stat().st_size<=8192 and "period1=" in info.read_text("utf8"):
            url=url.split("?")[0]+"?period1=1703980800&period2=1790812800&interval=1d"
    if online and not (folder/path).exists():
        time.sleep(1.25)
    try:
        return read_source(folder,path,url,fetch=online,ca=ca)
    except HTTPError as ex:
        if ex.code in (404,410):
            return None,None
        raise
    except FileNotFoundError:
        # 残缺原件不当作未取得。
        if (folder/path).exists() or (folder/(path+".info")).exists():
            raise ValueError("行情原件与采集记录缺一，请另开目录")
        if online:
            raise
        return None,None


def candles(folder,region,symbol,online,ca,recover):
    if recover and files(symbol):
        series,sources=supplement(folder,symbol,online,ca)
        if series is not None:
            return series,sources
    blob,info=quotes(folder,symbol,online,ca)
    return (parse(blob,region,symbol) if blob else dict(prices={},dates=[])),info


def replay(folder,plan,online=False,ca=None,cost=COST,strict=False,status="",log=None,recover=True):
    region=plan["market"]
    symbols=[plan["benchmark"]]+plan["members"]
    records=states(status,set(symbols))
    panel={}
    sources={}
    for symbol in symbols:
        panel[symbol],sources[symbol]=candles(folder,region,symbol,online,ca,recover)
    require(any(panel[s]["prices"] for s in plan["members"]),"没有可复核的股票日线，请补齐原件")
    data=evaluate(region,panel,plan["exits"],records,cost,strict,log)
    return dict(plan,**data,quotes=sources,status_hash=digest(status.encode()))


def package(markets):
    return dict(plan=manifest(),markets=markets,sha256=stamp(markets),version="2.15.0")


def response(doc):
    return dict(doc,labels=MARKETS,methods=METHODOLOGY,reasons=REASONS,
                caution=DISCLAIMER,markdown=describe(doc))


def local_folder(root,create):
    folder=root/"local"/"universe215"
    require(folder.resolve()==root.resolve()/"local"/"universe215","请移除指向其他目录的缓存链接")
    if create:
        folder.mkdir(parents=True,exist_ok=True)
    require(folder.is_dir(),"尚无缓存，先取得历史资料")
    require(not any(p.is_symlink() or p.resolve().parent!=folder.resolve() for p in folder.iterdir()),
            "历史缓存含外部链接")
    return folder


def dispatch(root,action,obj):
    root=Path(root)
    if action=="universe215.published":
        return response(public(root))
    region=obj.get("market")
    require(obj.get("demo") is False and region in BENCH,"个人研究模式方可使用本地缓存")
    require(action in ("universe215.fetch","universe215.replay"),"未知操作")
    online=action=="universe215.fetch"
    require(not online or obj.get("confirmed") is True,"联网须明确确认")
    folder=local_folder(root,online)
    plan=fixed(root,region)
    if online:
        offset=obj.get("offset",0)
        require(type(offset) is int and 0<=offset<=LIMIT,"无效批次")
        symbols=[plan["benchmark"]]+plan["members"]
        skipped=[]
        chunk=symbols[offset:offset+3]
        for name in chunk:
            series,meta=candles(folder,region,name,True,None,obj.get("recover",True))
            if not series["prices"]:
                skipped.append(name)
        return dict(next=offset+len(chunk),total=len(symbols),missing=skipped)
    text=obj.get("status","")
    require(isinstance(text,str) and len(text)<=5_000_000,"交易状态文件过大或格式不符")
    result=replay(folder,plan,cost=obj.get("cost",COST),strict=obj.get("strict",False),status=text,recover=obj.get("recover",True))
    return response(package({region:result}))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path,help="名册与行情原件目录")
    cli.add_argument("--fixed",action="store_true",help="直接使用随版抽取名单，跳过交易所名册重建")
    cli.add_argument("--fetch",action="store_true",help="确认从固定市场来源和行情站点获取原件")
    cli.add_argument("--primary-only",action="store_true",help="关闭补充退市行情，单独复核主来源")
    cli.add_argument("--region",choices=list(BENCH))
    cli.add_argument("--limit",type=int,default=LIMIT,help="每地抽样数，0 为全量")
    cli.add_argument("--cost",type=float,default=COST,help="单边手续费及滑点之和，基点")
    cli.add_argument("--strict",action="store_true",help="缺独立交易状态不模拟计价")
    cli.add_argument("--status",type=Path,help="单一市场的逐日交易状态 CSV")
    cli.add_argument("--export",type=Path,help="新的输出目录，含结果和逐证券日明细")
    cli.add_argument("--expect",help="核对预期的市场结果摘要")
    cli.add_argument("--ca-file",help="可信 CA 证书文件")
    args=cli.parse_args()
    try:
        if args.folder is None:
            require(not (args.primary_only or args.fixed or args.fetch or args.region or args.strict or args.status or args.export or
                         args.cost!=COST or args.limit!=LIMIT or args.ca_file),"复算请指定 --folder")
            doc=public(ROOT)
        else:
            require(not args.status or args.region,"交易状态按地区核对，须指定 --region")
            if args.fetch:
                args.folder.mkdir(parents=True,exist_ok=True)
            if args.export:
                args.export.mkdir(parents=True,exist_ok=False)
            markets={}
            for region in [args.region] if args.region else BENCH:
                require(not args.fixed or args.limit==LIMIT,"随版名单固定 60 个代码")
                plan=fixed(ROOT,region) if args.fixed else prepare(args.folder,region,args.limit,args.fetch,args.ca_file)
                status=args.status.read_text("utf-8-sig") if args.status else ""
                def run(log=None):
                    return replay(args.folder,plan,args.fetch,args.ca_file,args.cost,args.strict,status,log,not args.primary_only)
                if args.export:
                    with (args.export/(region+".jsonl")).open("x",encoding="utf8") as stream:
                        markets[region]=run(lambda r:stream.write(json.dumps(r,ensure_ascii=False)+"\n"))
                else:
                    markets[region]=run()
            doc=package(markets)
            if args.export:
                for name,body in (("summary.json",json.dumps(doc,ensure_ascii=False,sort_keys=True)),
                                  ("report.md",describe(doc))):
                    with (args.export/name).open("x",encoding="utf8",newline="\n") as f:
                        f.write(body+"\n")
        print(describe(doc))
        require(not args.expect or args.expect==doc["sha256"],"复算摘要不符，请检查批次及规则")
    except (KeyError,ValueError,OSError,TypeError,IndexError) as error:
        cli.error(str(error))


if __name__=="__main__":
    main()
