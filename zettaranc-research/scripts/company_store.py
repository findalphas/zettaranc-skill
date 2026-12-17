"""分批冻结公开资料。按证券、时点和报表版本回看，不覆盖旧批次。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

import company_feeds as f
import company_filings as filing
from company_feeds import need, identify, calendar_day, local_day

UTC=timezone.utc
BENCH=dict(CN="510300.SH",US="SPY.US",HK="2800.HK",TW="0050.TW",JP="1306.T",KR="069500.KS")
CODE_NAMES=dict(annual="年度财务",quarterly="单季财务",earnings="每股数据",forecast="预期与修订",
    quotes="日线与公司行动",market="当地对照",notice="公告索引",news="相关报道",monthly="月营收",
    income="累计业绩",balance="资产负债",estimates="当地预期",fx="报表币种折算",sec="SEC 申报",facts="SEC 报表版本",cik="SEC 证券名录")


def enc(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf8")


def digest(value):
    return sha256(enc(value)).hexdigest()


def safe(root,*parts):
    root=Path(root).absolute()
    path=root.joinpath(*parts)
    need(path.resolve()==path and root in path.parents,"资料目录不应链接或跳转")
    if path.exists() and path.is_file():
        need(path.stat().st_nlink==1,"请使用独立的本机文件")
    return path


def atomic(file,value):
    file.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=file.parent,delete=False) as out:
        tmp=Path(out.name)
        out.write(enc(value))
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(tmp,file)
    finally:
        if tmp.exists():
            tmp.unlink()


def now():
    return datetime.now(UTC)


def symbol_key(s):
    return sha256(s["symbol"].encode()).hexdigest()[:24]


def history(root,s):
    folder=safe(root,"local","global215",symbol_key(s))
    if folder.exists():
        for file in sorted(folder.glob("*.json"),reverse=True):
            need(re.fullmatch("[0-9]{20}-[0-9a-f]{64}.json",file.name) and file.resolve()==file and
                 file.is_file() and file.stat().st_nlink==1,"公开批次目录含异常文件")
            data=json.loads(file.read_bytes())
            stamp=decode_time(data["collected"])
            need(file.name==filename(data) and data["identity"]==s and stamp<=now(),"批次身份、采集时间或指纹异常")
            yield data


def decode_time(x):
    val=datetime.fromisoformat(x)
    need(val.tzinfo is not None,"采集时刻必须带时区")
    return val.astimezone(UTC)


def filename(batch):
    return decode_time(batch["collected"]).strftime("%Y%m%d%H%M%S%f")+"-"+digest(batch)+".json"


def save(root,batch):
    symbol=batch["identity"]
    need(identify(symbol["symbol"])==symbol,"批次代码不一致")
    target=safe(root,"local","global215",symbol_key(symbol),filename(batch))
    if not target.exists():
        atomic(target,batch)
    return digest(batch)


def find(root,s,day,strict=False,batch_id=None):
    if batch_id:
        need(isinstance(batch_id,str) and re.fullmatch("[a-f0-9]{64}",batch_id),"批次编号无效")
    for batch in history(root,s):
        if batch_id and digest(batch)!=batch_id:
            continue
        if strict and local_day(decode_time(batch["collected"]).timestamp(),s)>day:
            continue
        return batch
    raise ValueError("没有符合资料日的本地批次，请先获取公开资料或选择已有批次回看")


def chart_url(s,span):
    need(span in ("1y","2y","5y","10y"),"请选择 1、2、5 或 10 年")
    return f.YF+"/v8/finance/chart/"+s["ticker"]+"?range="+span+"&interval=1d&events=div%2Csplits"


def fin_url(s,kind,until):
    types=",".join(kind+key for key in f.METRICS)
    end=int(datetime.combine(until+timedelta(days=1),datetime.min.time(),tzinfo=UTC).timestamp())
    return f.YF+"/ws/fundamentals-timeseries/v1/finance/timeseries/"+s["ticker"]+"?symbol="+s["ticker"]+"&type="+types+"&period1=1451606400&period2="+str(end)


def fx(raw,pair):
    result=json.loads(raw)["chart"]["result"]
    need(len(result)==1,"汇率结果有误")
    item=result[0]
    m=item["meta"]
    need(m["symbol"]==pair+"=X" and m["currency"]==pair[3:] and m["dataGranularity"]=="1d","汇率币对不匹配")
    values=item["indicators"]["quote"][0]["close"]
    need(len(values)==len(item["timestamp"]),"汇率日期数量异常")
    rows=[]
    for stamp,value in zip(item["timestamp"],values):
        if f.number(value) and f.number(value)>0:
            day=datetime.fromtimestamp(stamp,UTC).date().isoformat()
            rows.append(dict(pair=pair,day=day,value=f.number(value)))
    need(rows,"汇率缺失")
    return rows


def collect(s,span="5y",full=True,*,fetch=None,progress=None,sec_access=False):
    """单个步骤失败时记录原因，不用不同批次静默拼接。"""
    fetch=fetch or f.get
    content,issues,sources={},{},{}
    def run(key,url,parser):
        if progress:
            progress(CODE_NAMES[key])
        try:
            raw=fetch(url)
            record=f.source(CODE_NAMES[key],url,raw,now().isoformat())
            result=parser(raw)
            if isinstance(result,list) and not result:
                issues[key]="该次公开索引中没有匹配行"
            sources[key]=record
            content[key]=result
            return raw
        except (KeyError,TypeError,ValueError,IndexError,OverflowError,OSError,ArithmeticError,UnicodeError) as exc:
            info=str(exc) if type(exc)==ValueError and re.match("[\u4e00-\u9fffA-Z]",str(exc)) else type(exc).__name__
            issues[key]="无法核实 · "+info[:120]
        return None

    market=identify(BENCH[s["region"]])
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(run,"quotes",chart_url(s,span),lambda raw:f.parse_chart(raw,s))]
        if market!=s:
            jobs.append(pool.submit(run,"market",chart_url(market,span),lambda raw:f.parse_chart(raw,market)))
        for job in jobs:
            job.result()
    if market==s:
        if "quotes" in content:
            sources["market"]=sources["quotes"]
            content["market"]=content["quotes"]
    equity=content.get("quotes",{}).get("asset")=="EQUITY"
    if full and equity:
        prefix="https://finance.yahoo.com/quote/"+s["ticker"]+"/"
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs=[pool.submit(run,key,fin_url(s,key,now().date()),lambda raw,k=key:f.parse_accounts(raw,s,k))
                  for key in ("annual","quarterly")]
            jobs.append(pool.submit(run,"earnings",prefix+"financials/",lambda raw:f.parse_eps(raw,s)))
            jobs.append(pool.submit(run,"forecast",prefix+"analysis/",lambda raw:f.parse_forecast(raw,s)))
            for job in jobs:
                job.result()
        annual=content.get("annual") or content.get("quarterly")
        if annual and annual[-1]["currency"]!=s["currency"]:
            pair=annual[-1]["currency"]+s["currency"]
            run("fx",f.YF+"/v8/finance/chart/"+pair+"=X?range="+span+"&interval=1d",lambda raw:fx(raw,pair))
    if full:
        for name,parse,url in filing.plans(s):
            if not equity and name not in ("notice","news"):
                continue
            if parse is filing.hk_income:
                run(name,url,lambda raw:parse(raw,s,local_day(now().timestamp(),s)))
            else:
                run(name,url,lambda raw:parse(raw,s,name,url))
        if s["region"]=="US" and sec_access:
            run("cik","https://www.sec.gov/files/company_tickers.json",lambda raw:filing.sec_id(raw,s))
            if content.get("cik"):
                cik=content["cik"]
                base="https://data.sec.gov/"
                filing_bytes=run("sec",base+"submissions/CIK"+cik+".json",lambda raw:filing.sec(raw,s))
                if filing_bytes:
                    run("facts",base+"api/xbrl/companyfacts/CIK"+cik+".json",
                        lambda raw:filing.sec_facts(raw,s,cik,json.loads(filing_bytes)))
    need(any(k in content and content[k] for k in ("quotes","notice","sec","income","monthly")),
         "本轮未取得可用资料。请检查证券代码及来源，之前的批次未改动。"+issues.get("quotes",""))
    return dict(schema=1,identity=s,span=span,full=full,benchmark=market["symbol"],
                data=content,issues=issues,sources=sources,collected=now().isoformat())


def import_sec(batch,submission,company):
    """手动下载的 SEC 文件与原快照分版保存，保留原采集时间。"""
    s=batch["identity"]
    raw=submission.encode("utf8")
    feed=filing.sec(raw,s)
    identity=json.loads(raw)
    cik=str(int(identity["cik"])).zfill(10)
    if "cik" in batch["data"]:
        need(str(batch["data"]["cik"]).zfill(10)==cik,"SEC 名录与补录发行人不一致")
    for name in ("sec","facts"):
        if name in batch["data"]:
            url=batch["sources"].get(name,{}).get("url","")
            need(url.endswith("/CIK"+cik+".json"),"已有 SEC 批次与补录发行人不一致，请核对 CIK")
    args=[("sec",raw,"submissions",feed)]
    if company:
        facts=company.encode("utf8")
        args.append(("facts",facts,"api/xbrl/companyfacts",filing.sec_facts(facts,s,cik,identity)))
    # 只更新索引时保留同一发行人的财务事实、来源和原接收时间，不重签旧金额的时点。
    batch["collected"]=now().isoformat()
    for name,payload,path,data in args:
        url="https://data.sec.gov/"+path+"/CIK"+cik+".json"
        batch["data"][name]=data
        batch["issues"].pop(name,None)
        batch["sources"][name]=f.source(CODE_NAMES[name]+" · 本地导入，原件待核",url,payload,batch["collected"])
    return batch
