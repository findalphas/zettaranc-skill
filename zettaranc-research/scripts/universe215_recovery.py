"""退市证券二次核对。逐只整段替换，不把异源日线拼成一套价格。"""
from datetime import date, datetime
import json
import math
import re
import time

from universe215_sources import END, read_source, require, asday
from universe215_calc import FIRST

KOREA={"005390.KS","019440.KS","012600.KS","450140.KS","010620.KS"}


def files(symbol):
    if symbol in KOREA:
        return [(symbol+".naver","https://fchart.stock.naver.com/sise.nhn?symbol="+symbol[:6]+
                 "&timeframe=day&count=1100&requestType=0")]
    if symbol in ("0489.HK","1558.HK"):
        return [(symbol+".qq","https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk0"+symbol[:4]+
                 ",day,2024-01-01,2026-09-30,800,qfq")]
    if symbol=="300391.SZ":
        return [(symbol+".qq","https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sz300391,day,2024-01-01,2026-09-30,800,qfq")]
    if symbol=="6288.TW":
        return [(symbol+"."+day,"https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date="+day+
                 "&stockNo=6288&response=json")
                for day in (str(x)+"01" for x in list(range(202401,202413))+list(range(202501,202509)))]
    return []


def series(symbol, data, broad=False):
    if symbol in KOREA or (broad and symbol.endswith(".KS")):
        content=data[0].decode("ascii","ignore")
        require('symbol="'+symbol[:6]+'"' in content and 'timeframe="day"' in content,"韩股行情代码不符")
        for v in re.findall(r'<item data="([^"]+)"',content):
            day,o,h,l,c,volume=v.split("|")
            yield datetime.strptime(day,"%Y%m%d").date().isoformat(),o,h,l,c,volume
    elif symbol in ("0489.HK","1558.HK") or (broad and symbol.endswith(".HK")):
        doc=json.loads(data[0])
        require(doc["code"]==0,"腾讯港股行情异常")
        for d,o,c,h,l,v,*_ in doc["data"]["hk0"+symbol[:4]]["day"]:
            yield asday(d),o,h,l,c,v
    elif symbol=="300391.SZ":
        doc=json.loads(data[0])
        require(doc["code"]==0,"腾讯行情异常")
        for d,o,c,h,l,v,*_ in doc["data"]["sz300391"]["qfqday"]:
            yield asday(d),o,h,l,c,v
    elif symbol=="6288.TW":
        require(len(data)==len(files(symbol)),"缺少台湾月表")
        for (key,_),raw in zip(files(symbol),data):
            month=key[-8:]
            doc=json.loads(raw)
            require(doc["stat"]=="OK" and doc["date"]==month and "6288" in doc["title"].split()
                    and doc["fields"][:7]==["日期","成交股數","成交金額","開盤價","最高價","最低價","收盤價"],
                    "台湾月表月份、标的或字段错误")
            for d,v,_,o,h,l,c,*_ in doc["data"]:
                y,m,day=map(int,d.split("/"))
                when=date(1911+y,m,day)
                require(when.strftime("%Y%m")==month[:6],"月表跨月")
                yield str(when),o,h,l,c,v


def parse_extra(symbol, data, broad=False):
    dates=[]
    prices={}
    for d,*row in series(symbol,data,broad):
        if not FIRST<=d<=END:
            continue
        require(not dates or dates[-1]<d,"补充行情日期重复或逆序")
        dates.append(d)
        if any(x.strip() in ("","-","--","---") for x in row):
            continue
        o,h,l,c,v=values=[float(x.replace(",","")) for x in row]
        require(all(math.isfinite(x) for x in values),"补充行情非有限")
        if 0<l<=min(o,c)<=max(o,c)<=h and v>0:
            prices[d]=dict(date=d,o=o,h=h,l=l,c=c,v=v,late=False,status="",
                           amv=None,turnover=None,breadth=None)
    require(prices,"补充行情无有效日线")
    return dict(prices=prices,dates=dates)


def supplement(folder,symbol,online,ca):
    sources=files(symbol)
    if not sources:
        return None, None
    if not online and not any((folder/name).exists() for name,url in sources):
        return None, None
    blobs,proof=[],[]
    for name,url in sources:
        if online and not (folder/name).exists():
            time.sleep(1.25)
        blob,source=read_source(folder,name,url,fetch=online,ca=ca)
        blobs.append(blob)
        proof.append(source)
    return parse_extra(symbol,blobs),proof
