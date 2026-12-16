"""六地历史池。只读取固定域名、来源和证券代码，缓存绝不覆盖。"""
import csv
from collections import defaultdict
from datetime import date, datetime, timezone
from hashlib import sha256
import html
import io
import json
from pathlib import Path
import re
import ssl
import time
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from xml.etree import ElementTree as ET
from zipfile import ZipFile

START, END = "2025-01-01", "2026-09-30"
BENCH = dict(CN="510300.SS", SH="510050.SS", US="SPY", HK="2800.HK", TW="0050.TW", JP="1306.T", KR="069500.KS")
# 先固定名单规则和样本数。后续停牌、摘牌、缺行情、无信号不补位。
LIMIT = 60
SEED = "V2.15|2024-12-31|"
BATCH = {
    "CN": ("sz", "h"),
    "SH": ("sh1", "sh8", "shd"),
    "US": ("ussp",),
    "HK": ("hk", "hkdel"),
    "TW": ("c", "twdel"),
    "JP": ("jp202412","f","jpdl"),
    "KR": ("k","krd","krde"),
}
LINKS = {
    "sh1": "https://query.sse.com.cn/sseQuery/commonQuery.do?STOCK_TYPE=1&REG_PROVINCE=&CSRC_CODE=&STOCK_CODE=&sqlId=COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L&COMPANY_STATUS=2%2C4%2C5%2C7%2C8&type=inParams&isPagination=true&pageHelp.cacheSize=1&pageHelp.beginPage=1&pageHelp.pageSize=5000&pageHelp.pageNo=1&pageHelp.endPage=1",
    "sh8": "https://query.sse.com.cn/sseQuery/commonQuery.do?STOCK_TYPE=8&REG_PROVINCE=&CSRC_CODE=&STOCK_CODE=&sqlId=COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L&COMPANY_STATUS=2%2C4%2C5%2C7%2C8&type=inParams&isPagination=true&pageHelp.cacheSize=1&pageHelp.beginPage=1&pageHelp.pageSize=5000&pageHelp.pageNo=1&pageHelp.endPage=1",
    "shd": "https://query.sse.com.cn/commonQuery.do?STOCK_TYPE=1%2C2%2C8&REG_PROVINCE=&CSRC_CODE=&STOCK_CODE=&sqlId=COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L&COMPANY_STATUS=3&type=inParams&isPagination=true&pageHelp.cacheSize=1&pageHelp.beginPage=1&pageHelp.pageSize=5000&pageHelp.pageNo=1&pageHelp.endPage=1",
    "sz": "https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID=1110&TABKEY=tab1",
    "h": "https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID=1793_ssgs&TABKEY=tab2",
    "ussp": "https://raw.githubusercontent.com/fja05680/sp500/master/S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv",
    "hk": "https://www.hkex.com.hk/eng/market/sec_tradinfo/ds20241129.htm",
    "hkdel": "https://di.hkex.com.hk/di/NSDelistedStockList.aspx?lang=EN",
    "c": "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20241231&type=ALLBUT0999&response=json",
    "twdel": "https://www.twse.com.tw/company/suspendListingCsvAndHtml?lang=en&type=html",
    "k": "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13",
    "krd": "https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanySub&currentPageSize=300&fromDate=2025-01-01&toDate=2025-12-31&pageIndex=1",
    "krde": "https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanySub&currentPageSize=300&fromDate=2026-01-01&toDate=2026-12-15&pageIndex=1",
    "jp202412": "https://www.jpx.co.jp/english/markets/statistics-equities/price/dh3otn000000p9x4-att/st_202412.pdf",
    "f": "https://www.jpx.co.jp/english/listing/stocks/delisted/archives-01.html",
    "jpdl": "https://www.jpx.co.jp/english/listing/stocks/delisted/index.html",
}


def digest(data):
    return sha256(data).hexdigest()


def stamp(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",",":")).encode())


def require(cond, reason):
    if not cond:
        raise ValueError(reason)


def asday(d):
    require(date.fromisoformat(d).isoformat()==d, "日期格式错误")
    return d


def selection(issuers, n=LIMIT):
    require(isinstance(n,int) and n>=0,"样本数需非负")
    ordered=sorted(issuers,key=lambda k:digest((SEED+k).encode()))
    return ordered[:n] if n else ordered


def rows(data):
    # 交易所网站 HTML 表格，仅提取单元格正文。
    for raw in re.findall(r"<tr\b[^>]*>(.*?)</tr>", data, re.S|re.I):
        cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>",raw,re.S|re.I)
        yield raw, [" ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split()) for s in cells]


def excel(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        name="xl/worksheets/sheet1.xml"
        require(z.getinfo(name).file_size<30_000_000,"名册过大")
        xml=z.read(name)
        require(b"<!DOCTYPE" not in xml,"名册声明有异")
        for row in ET.fromstring(xml).findall(".//{*}row"):
            yield {c.attrib["r"].rstrip("0123456789"): "".join(c.itertext()).strip()
                   for c in row.findall("{*}c")}


US_NOTICES = (
    ("2024-12-06","2024-12-23",("APO","WDAY"),("QRVO","AMTM"),
     "https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20241206-1475790/1475790_dec2024apowday.pdf"),
    ("2024-12-18","2024-12-23",("LII",),("CTLT",),
     "https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20241218-1475819/1475819_ctlt5.pdf"),
)


def us_rebalance(previous,day):
    # 公告与实际纳入日期分离，不在发布日调换成分。
    current=set(previous)
    for notice,effective,added,removed,_ in US_NOTICES:
        if max(notice,effective)<=day:
            require(set(removed)<=current and not current.intersection(added),"美股调整前名单与发布者公告冲突")
            current.difference_update(removed)
            current.update(added)
    return current


def universe(region, raw):
    pool=set()
    exits={}
    uncertain=set()
    if region=="CN":
        for r in excel(raw["sz"]):
            if re.fullmatch(r"[03]\d{5}",r.get("E","")) and asday(r["G"])<START:
                pool.add(r["E"]+".SZ")
        for r in excel(raw["h"]):
            if not re.fullmatch(r"[03]\d{5}",r.get("A","")):
                continue
            if asday(r["C"])<START<=asday(r["D"]):
                pool.add(r["A"]+".SZ")
                exits[r["A"]+".SZ"]=r["D"]
    elif region=="SH":
        for key in BATCH["SH"]:
            page=json.loads(raw[key])
            require(len(page["result"])==int(page["pageHelp"]["total"]),"上交所名册分页不完整")
            for r in page["result"]:
                code=r["A_STOCK_CODE"]
                if not re.fullmatch(r"6\d{5}",code):
                    continue
                listing=datetime.strptime(r["LIST_DATE"],"%Y%m%d").date().isoformat()
                ending=(datetime.strptime(r["DELIST_DATE"],"%Y%m%d").date().isoformat()
                        if key=="shd" else "9999")
                if listing<START<=ending:
                    pool.add(code+".SS")
                    if key=="shd":
                        exits[code+".SS"]=ending
    elif region=="US":
        # 只使用基准日或此前的最后一期，不把后来调出当作摘牌。
        records=csv.reader(io.StringIO(raw["ussp"].decode("utf-8-sig")))
        valid=[r for r in records if len(r)==2 and "2024-01-01"<=r[0]<START]
        snap,codes=max(valid)
        require(snap=="2024-12-23","基准日成分已修订")
        previous=max(r for r in valid if r[0]<snap)
        require(previous[0]=="2024-11-26" and us_rebalance(previous[1].split(","),snap)==set(codes.split(",")),
                "记录与标普两次公告不一致")
        pool={s.replace(".","-") for s in codes.split(",")}
        require(len(pool)==503 and all(re.fullmatch("[A-Z-]{1,8}",k) for k in pool),"美股名单范围变化")
    elif region=="HK":
        source=raw["hk"].decode("latin1")
        require("Effective Date:29/11/2024" in source,"港交所名单日期错误")
        for _,x in rows(source):
            if len(x)==4 and x[1].isdigit() and int(x[1])<10000 and not x[3]:
                pool.add(x[1].zfill(4)+".HK")
        # 披露易无日期列表只作复核提示，不能据此模拟清算或推测交易日。
        uncertain={str(int(x[0])).zfill(4)+".HK" for _,x in rows(raw["hkdel"].decode("utf8"))
                   if len(x)==2 and x[0].isdigit()} & pool
    elif region=="TW":
        doc=json.loads(raw["c"])
        require(doc["date"]=="20241231" and doc["stat"]=="OK","台湾历史截面无效")
        for t in doc["tables"]:
            if t.get("fields",[])[:2]==["證券代號","證券名稱"]:
                pool.update(x[0]+".TW" for x in t["data"] if re.fullmatch("[1-9][0-9]{3}",x[0]))
        for _,x in rows(raw["twdel"].decode("utf8")):
            if len(x)==3 and x[2]+".TW" in pool:
                year,month,day=map(int,re.findall("[0-9]+",x[0]))
                when=date(year+1911,month,day).isoformat()
                if when>=START:
                    exits[x[2]+".TW"]=when
    elif region=="KR":
        for _,x in rows(raw["k"].decode("cp949")):
            if len(x)>=6 and x[1]=="유가" and re.fullmatch(r"\d{5}0",x[2]) and asday(x[5])<START:
                pool.add(x[2]+".KS")
        # KIND 的摘牌页仅列五位公司标识。以普通股 0 结尾构造待核代码，单列风险。
        for key in ("krd","krde"):
            for line,x in rows(raw[key].decode("utf8")):
                code=re.search(r"companysummary_open\('(\d{5})'\)",line)
                if code and "유가증권" in line and len(x)>=3 and START<=asday(x[2]):
                    symbol=code.group(1)+"0.KS"
                    uncertain.add(symbol)
                    pool.add(symbol)
                    exits[symbol]=x[2]
    elif region=="JP":
        pool.update(japanese(raw["jp202412"]))
        for key,year in (("f","2025"),("jpdl","2026")):
            data=raw[key].decode("utf8")
            tally=0
            for _,x in rows(data):
                if len(x)<3 or not re.fullmatch(r"[0-9]{3}[A-Z0-9]",x[2]):
                    continue
                found=re.match(r"^([A-Za-z]{3})\.? (\d{1,2}), (20\d\d)$",x[0])
                if found:
                    m,d,y=found.groups()
                    if y!=year:
                        continue
                    month="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(m)+1
                    when=date(int(y),month,int(d)).isoformat()
                    tally+=1
                    if x[2]+".T" in pool:
                        exits[x[2]+".T"]=when
            require(tally>=40,"JPX 摘牌列表不足")
    else:
        raise ValueError("未知市场")
    require(len(pool)>=400 and set(exits)<=pool and all(re.fullmatch(r"[0-9A-Z.-]{1,12}",k) for k in pool),
            region+" 历史名单无法核实")
    return sorted(pool), exits, sorted(uncertain)


def japanese(blob):
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError as e:
            raise ValueError("直接读取 JPX 月报需先安装 PyMuPDF") from e
    codes=set()
    with pymupdf.open(stream=blob,filetype="pdf") as pdf:
        require(1<=len(pdf)<=100 and "2024/12" in pdf[0].get_text(),"JPX 月报月份错误")
        for page in pdf:
            # 月报的固定代码列。检查同一行的日期锚点，避免把交易单位当作代码。
            words=page.get_text("words")
            days={round(y,1) for x,y,_,_,v,*_ in words if 40<x<50 and v=="2024/12"}
            codes.update(t+".T" for x,y,_,_,t,*_ in words if 55<x<62 and round(y,1) in days
                         and re.fullmatch(r"\d{3}[A-Z0-9]",t))
    require(len(codes)>3000 and "7203.T" in codes,"JPX 代码列位置发生变化")
    return codes


def address(symbol):
    require(re.fullmatch(r"[0-9A-Z-]{1,8}(\.(T|SS|SZ|KS|HK|TW))?",symbol),"代码异常")
    return "https://query1.finance.yahoo.com/v8/finance/chart/"+symbol+"?interval=1d&range=5y"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("来源发生跳转，需要人工核对")


def read_source(folder, name, url, *, fetch=False, ca=None):
    require(re.fullmatch(r"[A-Za-z0-9.-]+",name) and not name.startswith("."),"文件名异常")
    path=folder/name
    info=folder/(name+".info")
    if not path.is_file() and fetch:
        context=ssl.create_default_context()
        if ca:
            context.load_verify_locations(ca)
        else:
            try:
                import certifi
                context.load_verify_locations(certifi.where())
            except ImportError:
                pass
        client=build_opener(HTTPSHandler(context=context),NoRedirect())
        headers={"User-Agent":"Mozilla/5.0"}
        if url.startswith("https://query.sse.com.cn/"):
            headers["Referer"]="https://www.sse.com.cn/assortment/stock/list/share/"
        with client.open(Request(url,headers=headers),timeout=28) as r:
            raw=r.read(12_000_001)
            require(len(raw)<=12_000_000 and r.url==url,"输入过大或跳转")
            meta=dict(url=url,received=datetime.now(timezone.utc).isoformat(),http=r.headers.get("Date"),sha256=digest(raw))
        with path.open("xb") as stream:
            stream.write(raw)
        with info.open("x",encoding="utf8") as stream:
            json.dump(meta,stream)
    require(path.stat().st_size<=12_000_000 and info.stat().st_size<=8192,"原件过大")
    meta=json.loads(info.read_text("utf8"))
    raw=path.read_bytes()
    require(meta["url"]==url and meta["sha256"]==digest(raw),"来源或指纹不符")
    when=datetime.fromisoformat(meta["received"])
    require(when.tzinfo is not None and when<=datetime.now(timezone.utc),"采集时间错误")
    return raw,meta
