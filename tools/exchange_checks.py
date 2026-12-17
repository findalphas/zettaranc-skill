"""三地交易证据与费用敏感性。默认只核对随版摘要，不联网，不改冻结实验。"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
import json
import math
from pathlib import Path
from statistics import mean
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"zettaranc-research"/"scripts"))
import historical_universe as u
from source_layout import matches_tool
from universe_recovery import series
from universe_metrics import ZONES

PUBLIC=ROOT/"zettaranc-research"/"data"/"exchange-checks.json"
MONTHS="""sjcobq000000m4xf sjcobq00000108rl sjcobq0000013qhd sjcobq000001g42r sjcobq000001npcy
sjcobq000001rcoc sjcobq000001v8kp sjcobq00000250yh sjcobq0000028moh vk0khi0000003gpq
vk0khi000000b8iv vk0khi000000ldqt vk0khi000000qwo2 vk0khi000000ut94 vk0khi00000154re
vk0khi000001dgdg vk0khi000001pn71 vk0khi000001vdhm vk0khi0000025drn vk0khi000002b6op
vk0khi000002ly6h""".split()
SOURCES={
    "HK":["https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-%28Hong-Kong%29/Trading/Transaction?sc_lang=en",
          "https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/HKSCC/2025/ce_HKSCC_SET_022_2025.pdf",
          "https://www.hkex.com.hk/-/media/hkex-market/services/circulars-and-notices/participant-and-members-circulars/sehk/2015/ct00615e",
          "https://www.hkex.com.hk/Global/Exchange/FAQ/Securities-Market/Trading/VCM?sc_lang=en"],
    "JP":["https://www.jpx.co.jp/english/equities/trading/domestic/06.html",
          "https://www.jpx.co.jp/english/equities/improvements/unit/",
          "https://nextfunds.jp/news/2026/pd_260330a.html"],
    "KR":["https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T6.jsp",
          "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=280901",
          "https://p.tossinvest.com/ko/post?category=52&id=18410&type=notice",
          "https://securities.miraeasset.com/bbs/board/message/view.do?categoryId=66&messageId=2336448&selectedId=1000000202&selectedId=1000000203&selectedId=1000003101"]
}


def require(ok,message):
    if not ok:
        raise ValueError(message)


def monthly_links():
    for i,code in enumerate(MONTHS):
        month=str(2025+i//12)+f"{i%12+1:02d}"
        yield month,"https://www.jpx.co.jp/english/markets/statistics-equities/price/"+code+"-att/st_"+month+".pdf"


def parse_pdf(raw,month,symbols):
    # PyMuPDF is needed only for an optional local audit of original JPX PDFs.
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError("重读 JPX 月表原件需要可选的 PyMuPDF") from exc
    period=month[:4]+"/"+month[4:]
    observations={}
    with pymupdf.open(stream=raw,filetype="pdf") as pdf:
        require(len(pdf)<80 and period in pdf[0].get_text(),"JPX 月表月份错误")
        for page in pdf:
            column=int(page.rotation==0)
            words=page.get_text("words")
            for x in words:
                s=x[4]+".T"
                if s not in symbols:
                    continue
                row=[w[4] for w in words if abs(w[column]-x[column])<0.8]
                if row[:2]!=[period,x[4]]:
                    continue
                if row[-12:]==["－"]*12:
                    observations.setdefault(s,[])
                    continue
                if len(row)<19 or row[-17]!="100":
                    continue
                try:
                    op,close=[float(row[k].replace(",","")) for k in (-16,-10)]
                    first,last,n=[int(row[k]) for k in (-15,-9,-1)]
                except ValueError:
                    continue
                require(1<=first<=last<=31 and 0<n<=31 and op>0 and close>0,"月表字段异常")
                part=dict(first=f"{month[:4]}-{month[4:]}-{first:02}",
                                     last=f"{month[:4]}-{month[4:]}-{last:02}",
                          days=n,open=op,close=close,page=page.number+1)
                group=observations.setdefault(s,[])
                require(not group or group[-1]["last"]<part["first"],"月表区间重叠")
                group.append(part)
    require(len(observations)>=45,"可辨识的样本数不足，请核对月表格式")
    return observations


def read_cached(folder,name,url,fetch):
    if not (folder/name).exists() and fetch:
        time.sleep(1.4)
    return u.read_source(folder,name,url,fetch=fetch)


def jpx_evidence(folder,symbols,fetch):
    evidence={}
    for month,url in monthly_links():
        name="jpx"+month
        info=folder/(name+".info")
        # 兼容独立复核时留存的原件与首次采集记录。
        source=json.loads(info.read_bytes()) if info.is_file() else None
        if isinstance(source,list):
            require(len(source)==3 and source[1]==url,"JPX 旧快照地址不一致")
            raw=(folder/name).read_bytes()
            proof=dict(url=url,sha256=u.digest(raw),received=source[2])
        else:
            raw,proof=read_cached(folder,name,url,fetch)
        evidence[month]=(parse_pdf(raw,month,symbols),proof)
    return evidence


def event_url(s):
    return "https://query1.finance.yahoo.com/v8/finance/chart/"+s+"?interval=1d&range=5y&events=div%2Csplits"


def alt_url(s,m):
    if m=="HK":
        return s+".qq","https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk0"+s[:4]+",day,2024-01-01,2026-09-30,800,qfq"
    return s+".naver","https://fchart.stock.naver.com/sise.nhn?symbol="+s[:6]+"&timeframe=day&count=1100&requestType=0"


def parse_actions(blob,m,s):
    prices=u.parse(blob,m,s)["prices"]
    record=json.loads(blob)["chart"]["result"][0]
    zone=timezone(timedelta(hours=ZONES[m][-1]))
    result=dict(dividends={},splits={})
    for kind,events in record.get("events",{}).items():
        require(kind in result,"未知公司行动类型")
        for e in events.values():
            day=datetime.fromtimestamp(e["date"],zone).date().isoformat()
            if day<"2025-01-01":
                continue
            value=e["amount"] if kind=="dividends" else e["numerator"]/e["denominator"]
            require(0<value and math.isfinite(value) and day not in result[kind],"公司行动字段或日期冲突")
            result[kind][day]=value
    scale={}
    if m=="KR" and s==u.BENCH[m]:
        closes=record["indicators"]["quote"][0]["close"]
        corrected=record["indicators"]["adjclose"][0]["adjclose"]
        require(len(corrected)==len(closes),"基准复权列不全")
        for t,c,a in zip(record["timestamp"],closes,corrected):
            day=datetime.fromtimestamp(t,zone).date().isoformat()
            if day in prices and a and c and math.isfinite(a) and a>0:
                scale[day]=a/c
    return dict(prices=prices,scale=scale,**result)


def partner(blob,s):
    prices={}
    for day,op,_,_,close,v in series(s,[blob],broad=True):
        if not "2025-01-01"<=day<=u.END:
            continue
        require(day not in prices,"第二行情源日期重复")
        try:
            qty,opening,last=float(v),float(op),float(close)
        except ValueError:
            continue
        if all(x>0 and math.isfinite(x) for x in (qty,opening,last)):
            prices[day]=(opening,last)
    return prices


def factor(e,day):
    # Yahoo 的 quote 已按拆股调整，成交和派息收益计算不再乘拆股比例。
    # 与按当时股数显示的月表和日限价作比较时才折回原单位。
    return math.prod(v for d,v in e["splits"].items() if d>day)


def matches(a,b,tolerance=.001):
    return a>0 and b>0 and abs(a/b-1)<=tolerance


def check_months(evidence,books):
    totals=Counter()
    checks=[]
    supports=set()
    for month,(observations,_) in evidence.items():
        for s,parts in observations.items():
            totals["rows"]+=1
            if not parts:
                totals["untraded"]+=1
                continue
            if s not in books:
                totals["no_series"]+=1
                continue
            e=books[s]
            bars=e["prices"]
            totals["compared"]+=1
            keys=sorted(d for d in bars if d.replace("-","").startswith(month))
            days=sum(v["days"] for v in parts)
            op,cl=parts[0],parts[-1]
            dates=bool(keys and op["first"]==keys[0] and cl["last"]==keys[-1])
            prices=dates and all(
                part["first"] in bars and part["last"] in bars
                and matches(part["open"],bars[part["first"]]["o"]*factor(e,part["first"]),.0001)
                and matches(part["close"],bars[part["last"]]["c"]*factor(e,part["last"]),.0001)
                for part in parts)
            aligned=prices and days==len(keys)
            totals["days_match"]+=days==len(keys)
            totals["prices_match"]+=prices
            totals["matched"]+=aligned
            totals["segments"]+=len(parts)
            if aligned:
                supports.add((s,month))
            checks.append((s,month,op["page"],dates,prices,days==len(keys)))
    discrepancies=[(s,m,p) for s,m,p,dates,prices,days in checks if not (dates and prices and days)]
    return dict(totals,check_sha256=u.stamp(checks),discrepancies=discrepancies),supports


def cents(value):
    return value.quantize(D("0.01"),rounding=ROUND_HALF_UP)


def levies(m,day,amount,sell,etf=False):
    """假设普通成交的交易环节费税，不含经纪商佣金或投资者所得税。"""
    if m=="HK":
        duty=0 if etf else (amount*D(".001")).to_integral_value(rounding=ROUND_CEILING)
        clearing=(min(D(100),max(D(2),cents(amount*D(".00002")))) if day<"2025-06-30"
                  else cents(amount*D(".000042")))
        return duty+clearing+sum(cents(amount*D(v)) for v in (".0000565",".000027",".0000015"))
    if m=="KR" and sell and not etf:
        return amount*(D(".0015") if day<"2025-12-29" else D(".002"))
    require(m in ("KR","JP"),"市场不支持")
    return D(0)


def net(m,e,start,end,etf=False,bps=5):
    # 使用固定名义成交金额以隔离最低费用的影响，不模拟整手或保证成交。
    amount=D({"HK":100000,"JP":1000000,"KR":10000000}[m])
    enter=D(str(e["prices"][start]["o"]))
    exit_price=D(str(e["prices"][end]["o"]))
    spread=D(bps)/10000
    spent=amount*(1+spread)
    sold=amount*exit_price/enter*(1-spread)
    debit=spent*(1+spread)+levies(m,start,spent,False,etf)
    credit=sold*(1-spread)-levies(m,end,sold,True,etf)
    income=amount/enter*sum(D(str(v)) for day,v in e["dividends"].items() if start<day<=end)
    return float((credit/debit-1)*100),float(((credit+income)/debit-1)*100)


def jp_band(base):
    for boundary,limit in [(100,30),(200,50),(500,80),(700,100),(1000,150),(1500,300),
                           (2000,400),(3000,500),(5000,700),(7000,1000),(10000,1500),
                           (15000,3000),(20000,4000),(30000,5000),(50000,7000),
                           (70000,10000),(100000,15000),(150000,30000),(200000,40000),
                           (300000,50000),(500000,70000),(700000,100000),(1000000,150000)]:
        if base<boundary:
            return limit
    return None


def risk(m,e,day,prior,buy):
    a,b=e["prices"].get(prior),e["prices"].get(day)
    if not a or not b or b["h"]==b["l"]:
        return True
    if m=="HK":
        return False  # 日线无法复原动态价格冷静期
    units=factor(e,day)
    base=a["c"]*units
    width=jp_band(base) if m=="JP" else base*.30
    diff=(b["o"]-a["c"])*units
    # 仅作保守筛查，不能代替特殊报价、除权基准和交易资格。
    return not width or (diff if buy else -diff)>=width*.99


def valid_pair(e,series,start,end):
    return e and all(d in e["prices"] and d in series and
                     matches(e["prices"][d]["o"],series[d]["o"],.000001)
                     and matches(e["prices"][d]["c"],series[d]["c"],.000001)
                     for d in (start,end))


def avg(records,key):
    values=[v[key] for v in records]
    return round(mean(values),6) if values else None


def period(m,events,benchmark,baseline,books,partners,months):
    observed=[v for v in events if v["outcome"]=="priced"]
    kept=[]
    index=sorted(baseline[benchmark])
    unmatched=Counter()
    proof=Counter(dict.fromkeys(("dividend_windows","split_windows","action_windows","benchmark_dividends",
                                "benchmark_splits","limit_risk","supported","raw_supported"),0))
    for row in observed:
        s,start,end=row["symbol"],row["start"],row["end"]
        e,b=books.get(s),books.get(benchmark)
        if not all(valid_pair(books.get(k),baseline[k],start,end) for k in (s,benchmark)):
            unmatched[s]+=1
            continue
        cash,div=net(m,e,start,end)
        _,ref=net(m,b,start,end,True)
        _,stress=net(m,e,start,end,bps=15)
        def contains(kind,item):
            return any(start<d<=end for d in item[kind])
        restricted=False
        supported=raw_supported=True
        for d in (start,end):
            prev=index[index.index(d)-1]
            restricted|=risk(m,e,d,prev,d==start)
            if m=="JP":
                supported&=(s,d[:7].replace("-","")) in months
            else:
                # 双源量为正，开盘误差不超过千分之一，量的单位不要求相同。
                for k in (s,benchmark):
                    alt=partners.get(k,{}).get(d)
                    p=books[k]["prices"][d]
                    # 韩国基准的 Naver 日线另含分派调整。仅用于事后交叉核对。
                    scale=books[k]["scale"].get(d) if m=="KR" and k==benchmark else 1
                    supported&=bool(alt and scale and matches(alt[0],p["o"]*scale) and matches(alt[1],p["c"]*scale))
                    raw_supported&=bool(alt and matches(alt[0],p["o"]) and matches(alt[1],p["c"]))
        split=contains("splits",e)
        income=contains("dividends",e)
        proof.update(dict(dividend_windows=income,split_windows=split,action_windows=income or split,
                          benchmark_dividends=contains("dividends",b),benchmark_splits=contains("splits",b),
                          limit_risk=restricted,supported=supported,raw_supported=raw_supported and m!="JP"))
        kept.append(dict(symbol=s,day=row["day"],ordinary=row["net"],fee=cash,div=div,excess=div-ref,
                         stress=stress,supported=supported,risk=restricted))
    screen=[r for r in kept if not r["risk"] and r["supported"]]
    return dict(signals=len(events),priced=len(observed),paired=len(kept),unpaired=dict(unmatched),
                ordinary_net=avg(kept,"ordinary"),fee_net=avg(kept,"fee"),dividend_net=avg(kept,"div"),
                excess=avg(kept,"excess"),stress_net=avg(kept,"stress"),screen_count=len(screen),
                after_screen=avg(screen,"excess"),check_sha256=u.stamp(kept),**proof)


def collect(m,folder,extras,monthlies,fetch):
    plan=u.fixed(ROOT,m)
    events=[]
    def log(x):
        if x["kind"]=="window" and x["group"]=="D":
            events.append(x)
    result=u.replay(folder,plan,log=log)
    frozen=u.public(ROOT)["markets"][m]
    benchmark=plan["benchmark"]
    books,partners,baseline,receipts={},{},{},{}
    for s in [benchmark]+plan["members"]:
        prices=u.candles(folder,m,s,False,None,True)[0]["prices"]
        baseline[s]=prices
        if not prices or not (folder/(s+".json")).is_file():
            continue
        name=s+".ev"
        raw,meta=read_cached(extras,name,event_url(s),fetch)
        receipts[name]=meta
        books[s]=parse_actions(raw,m,s)
        if m!="JP":
            name,url=alt_url(s,m)
            src=folder if (folder/name).is_file() else extras
            raw,meta=read_cached(src,name,url,fetch)
            partners[s]=partner(raw,s)
            receipts[name]=meta
    require(benchmark in books,"缺少基准公司行动")
    approved=set()
    monthly=None
    if m=="JP" and monthlies:
        monthly,approved=check_months(monthlies,books)
        receipts.update({"jpx"+k:proof for k,(_,proof) in monthlies.items()})
    coverage=Counter()
    for s,e in books.items():
        for d,p in e["prices"].items():
            if d<u.START:
                continue
            coverage["rows"]+=1
            if d in baseline[s]:
                other=baseline[s][d]
                coverage["frozen_match"]+=all(matches(other[k],p[k],.000001) for k in ("o","c"))
            alt=partners.get(s,{}).get(d)
            if alt:
                coverage["other_rows"]+=1
                coverage["other_match"]+=matches(p["o"],alt[0]) and matches(p["c"],alt[1])
                scale=e["scale"].get(d) if m=="KR" and s==benchmark else 1
                coverage["aligned_match"]+=bool(scale and matches(p["o"]*scale,alt[0]) and matches(p["c"]*scale,alt[1]))
        for key in ("dividends","splits"):
            coverage[key]+=sum(day<=u.END for day in e[key])
    exits={s:dict(cut=d,last=max((t for t in baseline[s] if t<d),default=None),
                  after=sum(t>=d for t in baseline[s]),paired=s in books) for s,d in plan["exits"].items()}
    periods={key:period(m,[x for x in events if x["day"].startswith(yr)],benchmark,baseline,books,partners,approved)
             for key,yr in (("early","2025"),("late","2026"))}
    # 原口径单列退市和停牌证券，不能把缺少分派记录的样本当成零收益。
    extra=[]
    if m=="JP" and result["data"]==frozen["data"]:
        doc=json.loads((PUBLIC.parent/"delisting-checks.json").read_bytes())
        jp=doc["review"]["JP"]
        require(doc["sha256"]==u.stamp(doc["review"]) and jp["base"]==result["data"],"退市样本与基线不匹配")
        extra=jp["events"]
        for s in exits:
            exits[s]["additional_last"]=jp["proof"].get(s,{}).get("last")
    def old_excess(rows):
        return round(mean(x["net"]-x["reference"] for x in rows),6) if rows else None
    for key,part in periods.items():
        year="2025" if key=="early" else "2026"
        priced=[v for v in events if v["outcome"]=="priced" and v["day"].startswith(year)]
        expanded=priced+[v for v in extra if v["day"].startswith(year)]
        cut=[v for v in expanded if v["symbol"] in exits]
        part.update(original_excess=old_excess(priced),expanded_count=len(expanded),
                    expanded_price_excess=old_excess(expanded),exit_count=len(cut),exit_price_excess=old_excess(cut))
        expected=result[key]["D"]["summary"]
        require((part["signals"],part["priced"])==(expected["signals"],expected["observed"]),"原始窗口对照不符")
    return dict(coverage=dict(coverage),periods=periods,exits=exits,benchmark=benchmark,
                members=len(plan["members"]),event_feeds=len(books),monthly=monthly,
                same_baseline=all(result[k]==frozen[k] for k in ("data","early","late")),
                supported_basis=("JPX 个股月表首末价及有成交日数" if m=="JP" else
                                 "四端点量价比对，基准按分派调整" if m=="KR" else "四端点双源量价"),
                baseline=result["data"],sources=SOURCES[m],receipts=receipts)


def published():
    doc=json.loads(PUBLIC.read_bytes())
    payload={k:v for k,v in doc.items() if k!="sha256"}
    require(doc["sha256"]==u.stamp(payload) and matches_tool(__file__, doc["tool"])
            and doc["baseline"]==u.public(ROOT)["sha256"],"三地证据、工具或原样本校验失败")
    return doc


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path,help="已采集的三地全球历史缓存，须含原始行情及元数据")
    cli.add_argument("--extras",type=Path,help="公司行动与第二行情源缓存")
    cli.add_argument("--jp-months",type=Path,help="可选 JPX 月份 PDF 缓存，需 PyMuPDF")
    cli.add_argument("--fetch",action="store_true",help="仅下载缺失的补充证据，复用已有缓存")
    cli.add_argument("--output",type=Path,help="新建摘要文件，禁止覆盖")
    args=cli.parse_args()
    if args.folder:
        require(args.folder.is_dir() and args.extras and args.output,"请提供已存在的行情目录、补充缓存和新输出文件名")
        require(not args.output.exists(),"请改用尚不存在的新输出文件")
        if args.fetch:
            args.extras.mkdir(parents=True,exist_ok=True)
            if args.jp_months:
                args.jp_months.mkdir(parents=True,exist_ok=True)
        for path in (args.folder,args.extras,args.jp_months):
            if path:
                require(path.is_dir() and not path.is_symlink() and
                        all(not x.is_symlink() and x.resolve().parent==path.resolve() for x in path.iterdir()),
                        "请核对缓存目录及链接")
        months=jpx_evidence(args.jp_months,set(u.fixed(ROOT,"JP")["members"]),args.fetch) if args.jp_months else {}
        result=dict(schema="exchange-216-v1",baseline=u.public(ROOT)["sha256"],tool=u.digest(Path(__file__).read_bytes()),
                    markets={m:collect(m,args.folder,args.extras,months,args.fetch) for m in SOURCES})
        result["sha256"]=u.stamp(result)
        with args.output.open("x",encoding="utf8",newline="\n") as f:
            json.dump(result,f,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)
            f.write("\n")
    else:
        require(not any([args.output,args.extras,args.fetch,args.jp_months]),"离线查看无需参数，复算请先指定 --folder")
        result=published()
    print("三地证据",result["sha256"])
    for m,summary in result["markets"].items():
        for k,p in summary["periods"].items():
            print(m,k,"配对",p["paired"],"/",p["priced"],"测算超额",p["excess"],
                  "证据筛查后",p["screen_count"],p["after_screen"])


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError) as exc:
        sys.exit("复核未完成 · "+str(exc))
