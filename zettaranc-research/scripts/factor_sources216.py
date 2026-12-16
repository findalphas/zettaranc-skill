"""历年财务与估值截面。保留首次披露、更新日期和实际采集时间。"""
from datetime import date, timedelta
import json
import math
import time
from urllib.parse import urlencode, quote

from universe215_sources import asday, read_source, require


def dates(days):
    """每月第一与第十一观察日收盘。时间表只依赖当地日期。"""
    count = {}
    for day in sorted(days):
        if not "2024-12" <= day[:7] <= "2026-09":
            continue
        month = day[:7]
        count[month] = count.get(month, 0) + 1
        if count[month] in (1, 11):
            yield day


def requests(region, symbols, calendar):
    if region == "TW":
        for day in dates(calendar):
            name = day.replace("-", "")
            yield name, day, ("https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date=" +
                              name + "&selectType=ALL&response=json")
    elif region in ("CN", "SH"):
        group = sorted(symbols)
        for i in range(0, len(group), 20):
            codes = group[i:i+20]
            filt = ("(REPORTDATE>='2023-12-31')(REPORTDATE<='2026-06-30')(SECURITY_CODE in (" +
                    ",".join('"'+s[:6]+'"' for s in codes) + "))")
            params = dict(reportName="RPT_LICO_FN_CPD", columns="ALL", pageNumber=1, pageSize=500, filter=filt)
            url = "https://datacenter-web.eastmoney.com/api/data/v1/get?" + urlencode(params, quote_via=quote)
            yield region+str(i), codes, url
            flash = dict(params, reportName="RPT_FCI_PERFORMANCEE", filter=filt.replace("REPORTDATE","REPORT_DATE"))
            yield region+"flash"+str(i), codes, ("https://datacenter-web.eastmoney.com/api/data/v1/get?" +
                                                 urlencode(flash,quote_via=quote))


def value(raw):
    if raw in (None, "—", "--", "-", ""):
        return None
    num = float(str(raw).replace(",", ""))
    require(math.isfinite(num), "财务字段非有限数")
    return num


def observations(market, key, symbols, raw):
    obj = json.loads(raw)
    if market == "TW":
        require(obj.get("stat") == "OK" and obj["date"] == key.replace("-", "")
                and obj["fields"][:2] == ["證券代號", "證券名稱"]
                and obj["fields"][5:8] == ["本益比", "股價淨值比", "財報年/季"], "台股日期或列序不符")
        for row in obj["data"]:
            symbol = row[0]+".TW"
            if symbol not in symbols:
                continue
            pe, pb = value(row[5]), value(row[6])
            yield dict(symbol=symbol, period=key, filing=key, revised=key, sector="", vintage=row[7],
                       pe=pe, pb=pb, yield_pct=value(row[3]), known=key)
    else:
        require(obj.get("success") and obj["result"]["pages"] in (0,1) and
                len(obj["result"]["data"]) == obj["result"]["count"], "季度数据不足或分页，请核对名单")
        for row in obj["result"]["data"]:
            sym = row["SECUCODE"]
            if market == "SH" and sym.endswith(".SH"):
                sym = sym[:-3] + ".SS"
            require(sym in key, "季度证券不符")
            if not row.get("NOTICE_DATE") or not row.get("UPDATE_DATE"):
                continue
            is_flash = "REPORTDATE" not in row
            date_key = "REPORT_DATE" if is_flash else "REPORTDATE"
            per, filed, changed = [asday(row[k][:10]) for k in (date_key,"NOTICE_DATE","UPDATE_DATE")]
            require(per <= filed and row["SECURITY_CODE"] == sym[:6], "披露时间或证券不符")
            yield dict(symbol=sym, period=per, filing=filed, revised=changed, known=max(filed, changed),
                       flash=is_flash, sector=row.get("PUBLISHNAME") or "", roe=value(row["WEIGHTAVG_ROE"]),
                       sales_growth=value(row["YSTZ"]), income_growth=value(row["JLRTBZCL" if is_flash else "SJLTZ"]),
                       profit=value(row["PARENT_NETPROFIT"]), recurring=value(row.get("DEDUCT_BASIC_EPS")),
                       revenue=value(row["TOTAL_OPERATE_INCOME"]))


def load(folder, market, symbols, calendar, fetch=False, ca=None):
    if fetch and not ca:
        try:
            from pip._vendor import certifi
            ca = certifi.where()
        except ImportError:
            pass
    data, proof, seen = [], {}, set()
    for name, key, url in requests(market, symbols, calendar):
        path = name+".json"
        if fetch and not (folder/path).exists():
            time.sleep(3.5 if market=="TW" else 1.2)
        raw, proof[name] = read_source(folder, path, url, fetch=fetch, ca=ca)
        for r in observations(market, key, symbols, raw):
            ident = (r["symbol"],r["period"],r.get("flash",False))
            require(ident not in seen,"同一证券报告期重复")
            seen.add(ident)
            data.append(dict(r, source=name, collected=proof[name]["received"]))
    return data, proof
