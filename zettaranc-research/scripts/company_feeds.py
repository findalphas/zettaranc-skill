"""六地公开行情、公司行动、报表和盈利预期。只接受代码，不接受外部请求地址。"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import html
import json
import math
import os
import re
import ssl
from functools import lru_cache
import threading
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, HTTPSHandler
from urllib.error import HTTPError

UTC = timezone.utc
REGIONS = {
    "SH": ("CN","CNY","Asia/Shanghai",8,"SS"), "SZ": ("CN","CNY","Asia/Shanghai",8,"SZ"),
    "HK": ("HK","HKD","Asia/Hong_Kong",8,"HK"), "TW": ("TW","TWD","Asia/Taipei",8,"TW"),
    "TWO": ("TW","TWD","Asia/Taipei",8,"TWO"), "T": ("JP","JPY","Asia/Tokyo",9,"T"),
    "KS": ("KR","KRW","Asia/Seoul",9,"KS"), "KQ": ("KR","KRW","Asia/Seoul",9,"KQ"),
    "US": ("US","USD","America/New_York",-5,"")
}
UNITS = {"":1,"K":1e3,"M":1e6,"B":1e9,"T":1e12}
METRICS = dict(OperatingRevenue="sales",TotalRevenue="revenue",GrossProfit="gross",
    OperatingIncome="operating",NetIncome="income",NetIncomeCommonStockholders="common",
    OperatingCashFlow="ocf",CapitalExpenditure="capex",FreeCashFlow="fcf",TotalAssets="assets",
    TotalLiabilitiesNetMinorityInterest="liabilities",StockholdersEquity="equity",
    Inventory="inventory",CashAndCashEquivalents="cash",TotalDebt="debt",ResearchAndDevelopment="rd",
    CostOfRevenue="cost",PretaxIncome="pretax",TaxProvision="tax",OrdinarySharesNumber="shares",
    CurrentAssets="current_assets",CurrentLiabilities="current_liabilities",EBIT="ebit",
    ReconciledDepreciation="depreciation",NetDebt="net_debt",NormalizedEBITDA="ebitda")
ALLOWED = frozenset(("query1.finance.yahoo.com","finance.yahoo.com","np-anotice-stock.eastmoney.com",
    "datacenter-web.eastmoney.com","m.stock.naver.com","irbank.net","openapi.twse.com.tw",
    "www.sec.gov","data.sec.gov"))
YF = "https://query1.finance.yahoo.com"
_LOCK = threading.Lock()
_LAST = {}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def identify(symbol):
    need(isinstance(symbol,str) and len(symbol)<=20,"请填写股票或基金代码")
    s = symbol.strip().upper()
    if s.endswith(".SS"):
        s = s[:-2]+"SH"
    if "." not in s and re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}",s):
        need(s!="DRAM","产品请去存储产业研究，基金请填写 DRAM.US")
        s += ".US"
    code,_,suffix = s.rpartition(".")
    need(suffix in REGIONS,"代码示例 600519.SH、MU.US、0700.HK、2330.TW、8035.T、000660.KS")
    region,ccy,zone,hour,extension = REGIONS[suffix]
    if region=="HK":
        need(re.fullmatch(r"\d{1,5}",code) and int(code)>0,"港股代码有误")
        code = str(int(code)).zfill(4)
    pattern = dict(US=r"[A-Z][A-Z0-9]{0,8}(?:-[A-Z])?", CN=r"\d{6}", TW=r"[0-9]{4,6}[A-Z]?",
                   JP=r"[0-9][0-9A-Z][0-9][0-9A-Z]",KR=r"\d{6}",HK=r"\d{4,5}")
    need(re.fullmatch(pattern[region],code,re.ASCII),"代码格式与市场不一致")
    return dict(symbol=code+"."+suffix,code=code,suffix=suffix,region=region,currency=ccy,zone=zone,
                offset=hour,ticker=code+("."+extension if extension else ""))


def calendar_day(x):
    need(isinstance(x,str) and date.fromisoformat(x).isoformat()==x,"日期应为 YYYY-MM-DD")
    return x


def local_day(stamp, security):
    # 美股日线锚点始终在当地白天。区分夏令时的股息和非日线时刻。
    instant = datetime.fromtimestamp(stamp,UTC)
    off = security["offset"]
    if security["region"]=="US":
        year=instant.year
        def sunday(month):
            day = date(year,month,1)
            return 1+(6-day.weekday())%7
        if datetime(year,3,sunday(3)+7,7,tzinfo=UTC)<=instant<datetime(year,11,sunday(11),6,tzinfo=UTC):
            off = -4
    return (instant+timedelta(hours=off)).date().isoformat()


def number(v):
    if v is None or isinstance(v,bool):
        return None
    text = str(v).strip().replace(",","").replace("−","-")
    m = re.fullmatch(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)([KMBT]?)",text)
    if not m:
        return None
    value=float(m[1])*UNITS[m[2]]
    return value if math.isfinite(value) and abs(value)<1e24 else None


def address(url):
    u=urlsplit(url)
    need(u.scheme=="https" and u.netloc in ALLOWED and not u.fragment,
         "请求超出已知资料源")
    return u.netloc


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if (re.fullmatch(r"https://irbank\.net/[0-9A-Z]{4}/results",req.full_url) and
                re.fullmatch(r"https://irbank\.net/E\d{5}/results",newurl)):
            return super().redirect_request(req,fp,code,msg,headers,newurl)
        raise ValueError("资料地址重定向，请核对网站和来源")


@lru_cache(maxsize=1)
def shared_context():
    ctx=ssl.create_default_context()
    try:
        try:
            import certifi
        except ImportError:
            from pip._vendor import certifi
        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    return ctx


def get(url):
    host=address(url)
    agent="Mozilla/5.0 (compatible; EquityResearch/2.15; +https://github.com/findalphas/zettaranc-skill)"
    if host.endswith(".sec.gov"):
        contact=os.environ.get("SEC_USER_AGENT","")
        need(re.fullmatch(r"[\x20-\x7e]{4,160}",contact) and "@" in contact,
             "SEC 直连需设置含联系邮箱的 SEC_USER_AGENT。可改用下载的申报文件")
        agent=contact
    ctx=shared_context()
    opener=build_opener(HTTPSHandler(context=ctx),NoRedirect())
    with _LOCK:
        wait=_LAST.get(host,0)+0.65-time.monotonic()
        if wait>0:
            time.sleep(wait)
        _LAST[host]=time.monotonic()
    headers={"User-Agent":agent,"Accept":"*/*","Accept-Encoding":"identity"}
    try:
        with opener.open(Request(url,headers=headers),timeout=14) as response:
            buf=response.read(24000001)
            need(0<len(buf)<=24000000,"资料为空或超过 24 MB")
            return buf
    except HTTPError as e:
        raise ValueError("来源返回 HTTP "+str(e.code)+"，请稍后重试或使用本地文件") from None


def source(name,url,raw,received):
    return dict(name=name,url=url,received=received,sha256=sha256(raw).hexdigest())


def parse_chart(raw,s):
    top=json.loads(raw)["chart"]
    need(not top.get("error") and len(top["result"])==1,"行情源没有返回唯一证券")
    item=top["result"][0]
    m=item["meta"]
    need(m["symbol"]==s["ticker"] and m["currency"]==s["currency"]
         and m["exchangeTimezoneName"]==s["zone"] and m["dataGranularity"]=="1d","行情证券、币种、时区或周期不一致")
    need(m.get("instrumentType") in ("EQUITY","ETF"),"仅支持普通股票及 ETF")
    stamp=item["timestamp"]
    q=item["indicators"]["quote"][0]
    keys=("open","high","low","close","volume")
    need(all(len(q[k])==len(stamp) for k in keys),"行情各列长度不等")
    rows,skipped,events=[],[],[]
    last=""
    for i,t in enumerate(stamp):
        day=local_day(t,s)
        need(day>last,"重复或倒序行情")
        last=day
        a,b,c,d,v=(number(q[k][i]) for k in keys)
        if None in (a,b,c,d,v) or not (0<c<=min(a,d)<=max(a,d)<=b and v>0):
            skipped.append(day)
        else:
            rows.append(dict(date=day,open=a,high=b,low=c,close=d,volume=v))
    for kind in ("dividends","splits","capitalGains"):
        for x in item.get("events",{}).get(kind,{}).values():
            day=local_day(x["date"],s)
            if kind=="splits":
                top,bottom=number(x["numerator"]),number(x["denominator"])
                need(top and bottom and top>0 and bottom>0,"拆并股比例有误")
                value=top/bottom
            else:
                value=number(x["amount"])
                need(value is not None and value>=0,"分派金额有误")
            events.append(dict(day=day,kind=kind,value=value,currency=x.get("currency") or s["currency"]))
    need(rows,"没有可复核日线")
    return dict(bars=rows,actions=sorted(events,key=lambda e:e["day"]),skipped=skipped,
                asset=m["instrumentType"],name=m.get("longName") or m.get("shortName") or s["symbol"])


def parse_accounts(raw,s,interval):
    series=json.loads(raw)["timeseries"]
    need(not series.get("error"),"财务序列不可用")
    grouped={}
    for line in series["result"]:
        meta=line["meta"]
        need(meta["symbol"]==[s["ticker"]] and len(meta["type"])==1,"财报身份不一致")
        name=meta["type"][0]
        need(name.startswith(interval) and name[len(interval):] in METRICS,"财报字段与请求不符")
        for val in line.get(name,[]):
            if not val:
                continue
            period=calendar_day(val["asOfDate"])
            kind=val.get("periodType") or ""
            need(kind in (("12M","FY") if interval=="annual" else ("3M","6M","9M","12M")),
                 "财报期间无法识别")
            if interval=="quarterly" and kind!="3M":
                continue
            currency=val["currencyCode"]
            need(re.fullmatch("[A-Z]{3}",currency),"财报币种不明")
            row=grouped.setdefault(period,dict(period=period,currency=currency))
            need(row["currency"]==currency,"同一期间财报币种冲突")
            key=METRICS[name[len(interval):]]
            value=number(val["reportedValue"]["raw"])
            if value is not None:
                need(key not in row or row[key]==value,"同一期间财务数据冲突")
                row[key]=value
    need(grouped,"未取得可用财报")
    return sorted(grouped.values(),key=lambda x:x["period"])


def tables(body):
    def clean(cell):
        return " ".join(html.unescape(re.sub("<[^>]+>"," ",cell)).split())
    pattern=r"<table\b[^>]*>(.*?)</table>"
    for m in re.finditer(pattern,body,re.S):
        h=re.findall(r"<h[23]\b[^>]*>(.*?)</h[23]>",body[max(0,m.start()-8000):m.start()],re.S)
        grid=[]
        for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>",m[1],re.S):
            cells=[clean(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>",r,re.S)]
            if cells:
                grid.append(cells)
        if grid:
            yield clean(h[-1]) if h else "",grid[0],{x[0]:x[1:] for x in grid[1:]}


def verified_html(raw,s):
    body=raw.decode("utf8")
    title=re.search(r"<title>(.*?)</title>",body,re.S)
    need(title and "("+s["ticker"]+")" in title[1],"网页未确认证券身份")
    return body


def parse_forecast(raw,s):
    rows={}
    for name,header,grid in tables(verified_html(raw,s)):
        if name not in ("Revenue Estimate","Earnings Estimate","Earnings History","EPS Trend","EPS Revisions"):
            continue
        currency=header[0].split()[-1]
        need(re.fullmatch("[A-Z]{3}",currency),"预测币种不明")
        mapping={
            "Revenue Estimate":{"Avg. Estimate":"sales","No. of Analysts":"sales_n","Low Estimate":"sales_low","High Estimate":"sales_high"},
            "Earnings Estimate":{"Avg. Estimate":"eps","Low Estimate":"low","High Estimate":"high","No. of Analysts":"analysts"},
            "Earnings History":{"EPS Est.":"prior","EPS Actual":"actual"},
            "EPS Trend":{str(i)+" Days Ago":"eps_"+str(i) for i in (7,30,60,90)},
            "EPS Revisions":{"Up Last 30 Days":"up","Down Last 30 Days":"down"}}[name]
        for i,label in enumerate(header[1:]):
            if not label:
                continue
            for source,field in mapping.items():
                cells=grid.get(source,[])
                value=number(cells[i]) if i<len(cells) else None
                if value is None:
                    continue
                row=rows.setdefault((label,currency),dict(target=label,currency=currency,provider="Yahoo"))
                row[field]=value
    need(rows,"没有可核实的分析师预期")
    return list(rows.values())


def parse_eps(raw,s):
    body=verified_html(raw,s)
    out=[]
    for _,titles,g in tables(body):
        for i,k in enumerate(titles[1:]):
            if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}",k):
                continue
            d=datetime.strptime(k,"%m/%d/%Y").date().isoformat()
            def cell(key):
                a=g.get(key,[])
                return number(a[i]) if len(a)>i else None
            if cell("Diluted EPS") is not None and cell("Total Revenue"):
                out.append(dict(period=d,eps=cell("Diluted EPS"),unit_sales=cell("Total Revenue"),
                                unit_shares=cell("Diluted Weighted Average Shares Outstanding")))
    need(out,"没有可核实的稀释每股盈利")
    return out
