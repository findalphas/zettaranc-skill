"""当地独立来源。公告、业绩与预测分开存储，不将报告期当成公告日。"""
from datetime import date, datetime, timezone
import html
import json
import re
from urllib.parse import quote

from company_feeds import calendar_day, need, number, tables


def roc(raw):
    s=str(raw).replace("/","")
    need(re.fullmatch(r"\d{7}",s),"民国日期不完整")
    return calendar_day(str(1911+int(s[:3]))+"-"+s[3:5]+"-"+s[5:])


def topic(day,title,link,kind="公告"):
    return dict(day=calendar_day(day),title=" ".join(title.split())[:245],url=link,kind=kind)


def sec(raw,s):
    data=json.loads(raw)
    need(s["region"]=="US" and s["code"] in data["tickers"],"SEC 文件与证券代码不符")
    cik=str(int(data["cik"]))
    feed=data["filings"]["recent"]
    rows=[]
    for i,day in enumerate(feed["filingDate"][:250]):
        doc=feed["primaryDocument"][i]
        acc=feed["accessionNumber"][i].replace("-","")
        need(re.fullmatch("[0-9]{18}",acc),"SEC 申报编号无效")
        need(doc and ".." not in doc and re.fullmatch(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*",doc),"SEC 文件名无效")
        link="https://www.sec.gov/Archives/edgar/data/"+cik+"/"+acc+"/"+doc
        title=feed["form"][i]+" "+(feed["primaryDocDescription"][i] or "")
        rows.append(topic(day,title,link,"SEC"))
    return rows


# 逐项摘录 JPX 第 2 页普通股表。单位为股，不调整也不替换行情商记录。
SHARE_FILINGS=(
    dict(symbol="6723.T",period="2026-09-30",published="2026-10-29",provider="JPX · 瑞萨电子三季报第 2 页",
         url="https://www2.jpx.co.jp/disc/67230/140120261028557610.pdf#page=2",unit="shares",kind="ordinary_end",
         issued=1870614885,treasury=40410807,average_ytd=1822159499,
         received="2026-12-16T16:47:00.443865+00:00",
         sha256="2ea1c4bbf3c4a809a8096193177654a1fa850d29f2fd82e0fe31cd32983abb32"),
)


def sec_id(raw,s):
    match={int(r["cik_str"]) for r in json.loads(raw).values() if r["ticker"]==s["code"]}
    need(len(match)==1,"未匹配到唯一 CIK")
    return str(match.pop()).zfill(10)


def sec_facts(raw,s,cik,identity):
    """保留损益的原币、累计区间和修订。异常期间也交由报告核对，不当作未披露。"""
    doc=json.loads(raw)
    need(s["region"]=="US" and s["code"] in identity["tickers"] and
         int(doc["cik"])==int(cik)==int(identity["cik"]),"SEC 发行人不一致")
    names={"RevenueFromContractWithCustomerExcludingAssessedTax":"sales","Revenues":"alt_sales",
           "NetIncomeLoss":"income","NetIncomeLossAvailableToCommonStockholdersBasic":"common",
           "EarningsPerShareDiluted":"eps","InventoryNet":"inventory",
           "CommonStockSharesOutstanding":"ordinary_end","WeightedAverageNumberOfDilutedSharesOutstanding":"diluted_mean",
           "OperatingIncomeLoss":"operating","Assets":"assets","StockholdersEquity":"equity",
           "NetCashProvidedByUsedInOperatingActivities":"ocf","PaymentsToAcquirePropertyPlantAndEquipment":"capex"}
    rows=[]
    for key,tag in names.items():
        units=doc["facts"].get("us-gaap",{}).get(key,{}).get("units",{})
        flow=tag in ("income","common","sales","alt_sales","eps","operating")
        if not flow:
            unit="shares" if tag in ("ordinary_end","diluted_mean") else "USD"
            units={unit:units.get(unit,[])}
        for unit,x in ((unit,item) for unit,items in units.items() for item in items):
            if x.get("form") not in ("10-K","10-K/A","10-Q","10-Q/A"):
                continue
            if x.get("start"):
                days=(date.fromisoformat(x["end"])-date.fromisoformat(x["start"])).days+1
                if 75<=days<=105:
                    interval="Q"
                elif 345<=days<=380:
                    interval="FY"
                elif flow:
                    interval="YTD" if 165<=days<=200 or 250<=days<=295 else "unknown"
                else:
                    continue
            else:
                interval="point"
            value=number(x.get("val"))
            if value is not None or flow and interval!="FY":
                rows.append(dict(tag=tag,unit=unit,value=value,symbol=s["symbol"],cik=str(int(cik)).zfill(10),
                    start=calendar_day(x["start"]) if x.get("start") else None,period=calendar_day(x["end"]),
                    filed=calendar_day(x["filed"]),form=x["form"],interval=interval,accession=x["accn"].strip() if isinstance(x.get("accn"),str) else ""))
    need(rows,"未找到适用的 US GAAP 披露")
    return rows


def tw_source(raw,s,kind,url):
    rows=[]
    for x in json.loads(raw.decode("utf-8-sig")):
        if x["公司代號"]!=s["code"]:
            continue
        if kind=="notice":
            rows.append(topic(roc(x["發言日期"]),x["主旨 " if "主旨 " in x else "主旨"],url,"TWSE"))
        elif kind=="monthly":
            period=x["資料年月"]
            need(re.fullmatch(r"\d{5}",period),"资料月份有误")
            sales=number(x["營業收入-當月營收"])
            rows.append(dict(period=str(int(period[:3])+1911)+"-"+period[3:],kind="月营收",
                published=roc(x["出表日期"]),currency="TWD",sales=sales*1000 if sales is not None else None,
                yoy=number(x["營業收入-去年同月增減(%)"])))
        else:
            period=str(int(x["年度"])+1911)+"Q"+x["季別"]
            item=dict(period=period,kind="本年累计" if kind=="income" else "期末",currency="TWD",published=roc(x["出表日期"]))
            pairs={"營業收入":"sales","營業利益（損失）":"operating","淨利（淨損）歸屬於母公司業主":"income","基本每股盈餘（元）":"basic_eps"} if kind=="income" else {"資產總計":"assets","負債總計":"liabilities","權益總計":"equity"}
            for col,label in pairs.items():
                v=number(x.get(col))
                if v is not None:
                    item[label]=v*(1 if label=="basic_eps" else 1000)
            rows.append(item)
    if kind!="notice":
        need(rows,"当期一般业或月度披露未覆盖此公司")
    return rows


def hk_income(raw,s,received):
    """自然年普通企业累计报表。无公告日字段，按收到资料的当地日使用。"""
    need(s["region"]=="HK","港股代码有误")
    table={}
    for x in json.loads(raw)["result"]["data"]:
        need(x["SECUCODE"]==s["code"].zfill(5)+".HK","港股证券不符")
        item={"004001999":"sales","004025002":"income","004027002":"basic_eps"}.get(x["STD_ITEM_CODE"])
        if not item or x.get("FISCAL_YEAR")!="12-31":
            continue
        period=calendar_day(x["REPORT_DATE"][:10])
        if not (x.get("START_DATE") or "").startswith(period[:4]+"-01-01") or period>received:
            continue
        currency=x.get("CURRENCY_CODE") or ""
        need(re.fullmatch("[A-Z]{3}",currency),"港股报表币种不明")
        v=number(x.get("AMOUNT"))
        if v is None:
            continue
        row=table.setdefault(period,dict(period=period,currency=currency,published=received,kind="本年累计",
                                         visibility="采集日",provider="东方财富港股利润表"))
        need(row["currency"]==currency and row.get(item,v)==v,"港股同一报表字段或币种冲突")
        row[item]=v
    result=[v for k,v in sorted(table.items(),reverse=True) if "sales" in v and "income" in v]
    need(result,"没有口径完整的港股自然年报表")
    return result


def east(raw,s,kind,url):
    data=json.loads(raw)
    records=[]
    if kind=="notice":
        c=s["code"].zfill(5) if s["region"]=="HK" else s["code"]
        for x in data["data"]["list"]:
            need(any(v["stock_code"]==c for v in x["codes"]),"公告标的不符")
            need(re.fullmatch(r"AN\d+",x["art_code"]),"公告编号异常")
            link="https://data.eastmoney.com/notices/detail/"+c+"/"+x["art_code"]+".html"
            records.append(topic(x["notice_date"][:10],x["title"],link,"公告索引"))
        return records
    for x in (data.get("result") or {}).get("data",[]):
        need(x["SECUCODE"]==s["symbol"],"公司身份不符")
        if kind=="estimates":
            for i in "1234":
                eps=number(x.get("EPS"+i))
                if x.get("YEAR_MARK"+i)=="E" and eps is not None:
                    records.append(dict(target="FY "+str(x["YEAR"+i]),currency="CNY",eps=eps,
                                        provider="东方财富",institutions=x.get("RATING_ORG_NUM")))
        else:
            published=max(calendar_day(x[k][:10]) for k in ("UPDATE_DATE","NOTICE_DATE") if x.get(k))
            records.append(dict(period=calendar_day(x["REPORTDATE"][:10]),kind="本年累计",published=published,
                announced=x["NOTICE_DATE"][:10],currency="CNY",sales=number(x.get("TOTAL_OPERATE_INCOME")),
                income=number(x.get("PARENT_NETPROFIT")),basic_eps=number(x.get("BASIC_EPS"))))
    need(records,"未找到匹配的业绩或预期")
    return records


def korean(raw,s,kind,url):
    doc=json.loads(raw)
    if kind=="notice":
        need(all(x["itemCode"]==s["code"] for x in doc),"公告代码不符")
        return [topic(x["datetime"][:10],x["title"],url,"Naver 公告索引") for x in doc]
    need(doc["itemCode"]==doc["financeInfo"]["itemCode"]==s["code"] and doc["financePeriodType"]=="annual","财务证券或周期不符")
    fi=doc["financeInfo"]
    by={x["title"]:x["columns"] for x in fi["rowList"]}
    rows=[]
    for period in fi["trTitleList"]:
        if period["isConsensus"]!="Y":
            continue
        def look(k):
            return number(by.get(k,{}).get(period["key"],{}).get("value"))
        value=look("EPS")
        if value is not None:
            rows.append(dict(target="FY "+period["key"],currency="KRW",eps=value,provider="Naver"))
    need(rows,"没有年度 EPS 一致预期")
    return rows


def japan(raw,s,kind,url):
    text=raw.decode("utf8")
    code=s["code"]
    title=re.search("<title>([^<]+)</title>",text)
    need(title and code in title[1],"公告主体不明")
    rows=[]
    if kind=="notice":
        for m in re.finditer(r'title="[^"]*?（(\d{4}/\d\d/\d\d) \d\d:\d\d提出）" href="/'+code+r'/(\d+)">([^<]+)</a>',text):
            rows.append(topic(m[1].replace("/","-"),html.unescape(m[3]),"https://irbank.net/"+code+"/"+m[2],"IR 索引"))
    else:
        for name,head,grid in tables(text):
            if "EPS" not in head:
                continue
            for period,cell in grid.items():
                if re.fullmatch(r"\d{4}/\d{2} 予",period):
                    eps=number(cell[head.index("EPS")-1])
                    if eps is not None:
                        rows.append(dict(target="FY "+period[:7],currency="JPY",eps=eps,provider="IRBANK 业绩预告"))
    need(rows,"未识别公开表格或公告")
    return rows


def us_headlines(raw,s,kind,url):
    content=json.loads(raw)
    records=[]
    for x in content["news"]:
        if s["ticker"] not in x.get("relatedTickers",[]):
            continue
        link=x["link"]
        if not link.startswith("https://finance.yahoo.com/"):
            continue
        day=datetime.fromtimestamp(x["providerPublishTime"],timezone.utc).date().isoformat()
        records.append(topic(day,x["title"],link,"相关新闻 UTC，非正式公告"))
    return records


def plans(s):
    t=s["code"]
    r=s["region"]
    if r=="US":
        return [("news",us_headlines,"https://query1.finance.yahoo.com/v1/finance/search?q="+t+"&quotesCount=1&newsCount=20")]
    if r=="KR":
        prefix="https://m.stock.naver.com/api/stock/"+t+"/"
        return [("notice",korean,prefix+"disclosure?pageSize=20&page=1"),("estimates",korean,prefix+"finance/annual")]
    if r=="JP":
        prefix="https://irbank.net/"+t+"/"
        return [("notice",japan,prefix+"ir"),("estimates",japan,prefix+"results")]
    if r=="TW":
        if s["suffix"]!="TW":
            return []
        return [(k,tw_source,"https://openapi.twse.com.tw/v1/opendata/t187ap"+file+"_L"+("_ci" if len(file)==2 and file in ("06","07") else ""))
                for k,file in (("notice","04"),("monthly","05"),("income","06"),("balance","07"))]
    if r=="HK":
        t=t.zfill(5)
    ann="https://np-anotice-stock.eastmoney.com/api/security/ann?sr=-1&page_size=20&page_index=1&ann_type="+("H" if r=="HK" else "A")+"&stock_list="+t+"&f_node=0&s_node=0"
    result=[("notice",east,ann)]
    if r=="HK":
        from urllib.parse import urlencode
        params=urlencode(dict(reportName="RPT_HKF10_FN_INCOME",columns="ALL",filter='(SECUCODE="'+t+'.HK")',
                              pageSize=400,pageNumber=1,sortColumns="REPORT_DATE",sortTypes="-1"))
        result.append(("income",hk_income,"https://datacenter-web.eastmoney.com/api/data/v1/get?"+params))
    if r=="CN":
        for key,table in (("estimates","RPT_WEB_RESPREDICT"),("income","RPT_LICO_FN_CPD")):
            result.append((key,east,"https://datacenter-web.eastmoney.com/api/data/v1/get?reportName="+table+
                "&columns=ALL&filter="+quote('(SECURITY_CODE="'+t+'")',safe="()")+"&pageSize=40&pageNumber=1"))
    return result
