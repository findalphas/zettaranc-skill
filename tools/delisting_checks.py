"""V2.15 历史样本增补复算。保留原实验，默认不联网，外部原件仅在本机使用。"""
import argparse
import csv
from datetime import date, datetime, timezone
import html
import io
import json
import math
from pathlib import Path
import re
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"zettaranc-research"/"scripts"))
import historical_universe as u
from source_layout import matches_tool

US={"JNPR":"Juniper Networks","DFS":"Discover Financial Services"}
JP={
    "1712.T":("m=300","y=2024-09-27&m=300"),
    "3458.T":("","y=2024-12-30","y=2024-09-30&m=300"),
    "260A.T":("m=300",),
}
DELIST="https://www.jpx.co.jp/news/1021/20250127-18.html"
INTERVALS={
    "JNPR":("2024-01-09","2025-07-01"),"DFS":("2024-01-02","2025-05-16"),
    "1712.T":("2024-01-04","2025-12-18"),"3458.T":("2024-01-04","2025-05-28"),
    "260A.T":("2024-10-11","2025-08-29")
}
FIRST="2024-01-01"


def files(symbol):
    if symbol in US:
        return [(symbol+".html","https://chartexchange.com/symbol/nyse-"+symbol.lower()+"/historical/")]
    return [(symbol+str(i)+".html","https://irbank.net/"+symbol[:-2]+"/chart"+("?" + query if query else ""))
            for i,query in enumerate(JP[symbol])]


def require(ok,message):
    if not ok:
        raise ValueError(message)


def cells(row):
    return [html.unescape(re.sub("<[^>]*>","",c)).strip() for c in
            re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>",row,re.S)]


def prices(symbol,raw):
    text=raw.decode("utf8")
    if symbol in US:
        require(symbol+" Historical Prices - "+US[symbol] in text,"美股代码或公司名称不符")
        rows=re.findall(r'<tr id="(\d{4}-\d{2}-\d{2})">(.*?)</tr>',text,re.S)
        start=text.find('<tr id="'+rows[0][0]+'"') if rows else -1
        require(start>0 and cells(text[text.rfind("<tr",0,start):start])[1:7]==
                ["Open","High","Low","Close","Change","Volume"],"美股列名异常")
        for day,row in rows:
            cols=cells(row)
            require(len(cols)==8 and day==cols[0],"美股日期或列数异常")
            yield day,cols
    else:
        title=re.search(r"<title>(.*?)</title>",text,re.S)
        require(title and "（"+symbol[:-2]+"）の株価チャート" in title[1],"日股代码不符")
        active=False
        year=None
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>",text,re.S):
            cols=cells(row)
            if not cols:
                continue
            if cols[0]=="日付":
                require(cols[:7]==["日付","始値","高値","安値","終値","前日比","出来高"],"日股列名异常")
                year=None
                active=True
            elif active and cols[0]=="年度":
                break
            elif active and len(cols)==1 and re.fullmatch("20[0-9]{2}",cols[0]):
                year=cols[0]
            elif active and re.fullmatch(r"\d{2}/\d{2}",cols[0]):
                require(year and len(cols)>=7,"日股年份或列数异常")
                yield year+"-"+cols[0].replace("/","-"),cols


def parse(symbol,pages,stop,calendar):
    require(len(pages)==len(files(symbol)),"缺少来源页")
    merged={}
    excluded=set()
    for raw in pages:
        before=None
        found=False
        for day,c in prices(symbol,raw):
            require(date.fromisoformat(day).isoformat()==day and (before is None or before>day),"日期异常或重复")
            before=day
            if day<FIRST:
                continue
            if day>=stop:
                excluded.add(day)
                continue
            values=[float(c[i].replace(",","")) for i in (1,2,3,4,6)]
            o,h,l,close,v=values
            require(all(math.isfinite(n) for n in values) and 0<l<=min(close,o)<=max(close,o)<=h
                    and v>0 and v.is_integer(),"量价字段异常")
            require(merged.setdefault(day,values)==values,"分页重叠日行情不一致")
            found=True
        require(found,"没有可用记录")
    left,right=INTERVALS[symbol]
    days=sorted(merged)
    require((days[0],days[-1])==(left,right) and set(days)=={d for d in calendar if left<=d<=right},
            "与已核实的日期范围或基准交易日不符，需复核")
    bars={}
    for d in days:
        o,h,l,c,v=merged[d]
        bars[d]=dict(date=d,o=o,h=h,l=l,c=c,v=v,late=False,status="",amv=None,turnover=None,breadth=None)
    return dict(prices=bars,dates=days),dict(first=left,last=right,excluded=sorted(excluded),
                                             rows=len(bars),sha256=u.stamp(merged))


def table_url(day):
    return ("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date="+day.replace("-","")+
            "&type=ALLBUT0999&response=json")


def twtable(raw,day):
    doc=json.loads(raw)
    require(doc["stat"]=="OK" and doc["date"]==day.replace("-",""),"收盘表日期不符")
    expected=["證券代號","證券名稱","成交股數","成交筆數","成交金額","開盤價","最高價","最低價","收盤價"]
    table,=[t for t in doc["tables"] if t.get("fields",[])[:9]==expected]
    require("每日收盤行情" in table["title"],"台湾收盘表不符")
    rows={x[0]:x for x in table["data"]}
    require(len(rows)==len(table["data"]) and "0050" in rows,"缺少对照或存在重复证券")
    return rows


def evidence(rec):
    """仅凭已发生普通交易的价格和成交笔数，不能证明个别订单可成交。"""
    try:
        v,n,amt,o,h,l,c=[float(str(x).replace(",","")) for x in rec[2:9]]
    except (ValueError,TypeError):
        return False
    return (all(math.isfinite(x) for x in (v,n,amt,o,h,l,c)) and v>0 and n>0 and n.is_integer()
            and amt>0 and 0<l<=min(o,c)<=max(o,c)<=h and h>l)


def load(work,key,url,fetch,ca):
    if fetch and not (work/key).exists():
        time.sleep(3)
    return u.read_source(work,key,url,fetch=fetch,ca=ca)


def price_panel(root,folder,region):
    plan=u.fixed(root,region)
    panel={s:u.candles(folder,region,s,False,None,True)[0] for s in [plan["benchmark"]]+plan["members"]}
    return plan,panel


def rerun(base,extra,region,fetch=False,ca=None):
    plan,panel=price_panel(ROOT,base,region)
    cuts=plan["exits"].copy()
    ref=plan["benchmark"]
    original=u.evaluate(region,panel,cuts,{},u.COST,False)
    frozen=u.public(ROOT)["markets"][region]
    require(original["data"]==frozen["data"],"基准输入与随版实验不一致，不能归因于增补")
    proof={}
    if region=="JP":
        cuts["7125.T"]="2025-02-26"
    for symbol in (US if region=="US" else JP):
        require(not panel[symbol]["prices"],"原序列已有行情，不允许覆盖")
        raw=[]
        sources=[]
        for name,url in files(symbol):
            blob,source=load(extra,name,url,fetch,ca)
            raw.append(blob)
            sources.append(source)
        panel[symbol],evidence_row=parse(symbol,raw,cuts[symbol],panel[ref]["dates"])
        proof[symbol]=dict(evidence_row,stop=cuts[symbol],sources=sources)
    events=[]
    updated=u.evaluate(region,panel,cuts,{},u.COST,False,events.append)
    changed=[x for x in events if x["symbol"] in proof and x["kind"]=="window" and x["group"]=="D"]
    return dict(base=original["data"],updated=updated["data"],rows=updated["rows"],
                active=updated["active"],missing=updated["missing_prices"],proof=proof,
                periods={p:{k:dict(before=original[p][k]["summary"],after=updated[p][k]["summary"])
                            for k in ("C","D")} for p in ("early","late")},events=changed)

def taiwan(base,extra,fetch=False,ca=None):
    plan,panel=price_panel(ROOT,base,"TW")
    windows=[]
    prior=u.evaluate("TW",panel,plan["exits"],{},u.COST,False,windows.append)
    require(prior["data"]==u.public(ROOT)["markets"]["TW"]["data"],"台股输入已变，请先核对")
    d=[w for w in windows if w.get("group")=="D" and w["outcome"]=="priced"]
    dates=sorted({w[k] for w in d for k in ("start","end")})
    index=plan["benchmark"]
    table={}
    proof={}
    skipped=[]
    for day in dates:
        raw,source=load(extra,day+".json",table_url(day),fetch,ca)
        table[day]=twtable(raw,day)
        proof[day]=source
    # 用交易所开盘价对照，非价格序列拼接。拆股调整造成两端价比不可比时保留差异。
    records={}
    changes=[]
    for w in d:
        for name in (w["symbol"],index):
            code=name[:-3]
            factors=[]
            for day in (w["start"],w["end"]):
                r=table[day].get(code,[])
                if not evidence(r):
                    skipped.append([name,day,"交易所报价或成交不足"])
                    continue
                factors.append(float(r[5].replace(",",""))/panel[name]["prices"][day]["o"])
                # 未取得原始发布时间时，以本次归档日为保守证据日期。
                received=datetime.fromisoformat(proof[day]["received"]).astimezone(timezone.utc)
                records[name,day]=[name,day,"open",str(received.date()),proof[day]["url"]]
            if len(factors)==2 and abs(factors[1]/factors[0]-1)>.002:
                changes.append([name,w["start"],w["end"],round(100*(factors[1]/factors[0]-1),5)])
    output=io.StringIO()
    writer=csv.writer(output,lineterminator="\n")
    writer.writerow(["symbol","date","state","known_on","source"])
    writer.writerows(records[k] for k in sorted(records))
    status=output.getvalue()
    limits=u.states(status,set(panel))
    results=[]
    updated=u.evaluate("TW",panel,plan["exits"],limits,u.COST,True,results.append)
    verified=[x for x in results if x.get("group")=="D" and x["outcome"]=="priced"]
    require(all(x["verified"] for x in verified) and len(verified)<=len(d),"状态核验范围不符")
    return dict(data=prior["data"],days=len(dates),total=len(d),accepted=len(verified),skipped=skipped,
                differing_open_ratios=changes,states=len(records),sources=proof,
                status_hash=u.digest(status.encode()),periods={p:dict(before=prior[p]["D"]["summary"],
                after=updated[p]["D"]["summary"]) for p in ("early","late")}),status


PUBLIC=Path("zettaranc-research/data/delisting-checks.json")
STATUS=Path("zettaranc-research/data/tw-trading-status.csv")


def published(root):
    root=Path(root)
    archive=json.loads((root/PUBLIC).read_bytes())
    data=archive["review"]
    raw=u.public(root)
    require(archive["sha256"]==u.stamp(data) and raw["sha256"]==data["original"],
            "增补版本与原始历史实验不符")
    status=(root/STATUS).read_bytes()
    require(data["TW"]["status_hash"]==u.digest(status),"逐日状态记录指纹不符")
    require(matches_tool(__file__, data["tool"]),"核对程序版本不符")
    return archive


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",required=True,type=Path,help="V2.15 固定样本原件目录")
    parser.add_argument("--work",required=True,type=Path,help="增补原件目录，建议放在 local 内")
    parser.add_argument("--market",choices=["TW","JP","US"],required=True)
    parser.add_argument("--fetch",action="store_true",help="联网获取缺少的指定增补来源，默认关闭")
    parser.add_argument("--ca-file",type=Path,help="附加可信 CA")
    parser.add_argument("--out",required=True,type=Path,help="新建复算结果目录")
    args=parser.parse_args()
    try:
        require(args.base.is_dir() and args.base.resolve()==args.base.absolute(),"原件目录缺失或含链接")
        require(not args.out.exists() and args.out.resolve()==args.out.absolute(),"输出应为新建本机目录")
        require(args.work.resolve()==args.work.absolute(),"增补目录不应为链接")
        args.work.mkdir(exist_ok=True,parents=True)
        require(all(not p.is_symlink() and p.is_file() and p.resolve().parent==args.work.resolve()
                    for p in args.work.iterdir()),"请将增补原件放在独立目录")
        ca=str(args.ca_file) if args.ca_file else None
        if args.market=="TW":
            result,status=taiwan(args.base,args.work,args.fetch,ca)
            print("B1 完成首尾双边核对",result["accepted"],"/",result["total"])
        else:
            result=rerun(args.base,args.work,args.market,args.fetch,ca)
            print("已有日线",result["active"],"只，日线",result["rows"],"根")
        args.out.mkdir(parents=True,exist_ok=False)
        if args.market=="TW":
            (args.out/"tw-status.csv").write_bytes(status.encode("utf8"))
        (args.out/"review.json").write_bytes(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False).encode())
        for key in ("early","late"):
            r=result["periods"][key]
            values=r if args.market=="TW" else r["D"]
            print(key,"B1 计价前后",values["before"]["observed"],values["after"]["observed"],
                  "超额前后",values["before"]["excess"],values["after"]["excess"])
    except (ValueError,TypeError,KeyError,OSError,IndexError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
