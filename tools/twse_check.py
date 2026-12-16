"""可选的台湾证券交易所双月价量核验，复用六地基线。本地运行，不自动更新基线。"""
import argparse
from datetime import date, datetime, timezone
import json
import math
from hashlib import sha256
from pathlib import Path
import ssl
import sys
from time import sleep
from urllib.request import Request, urlopen

import public_markets as pm
from public_exchanges import compare

MONTHS = ("20250801", "20250901")


def twse_month(raw, month, symbol):
    doc = json.loads(raw)
    require = pm.require
    require(month in MONTHS and symbol in pm.SAMPLES["TW"], "证券或月份不在复核范围内")
    require(doc["stat"] == "OK" and doc["date"] == month and symbol[:4] in doc["title"].split(),
            "交易所标的或日期不符")
    require(doc["fields"][:7] == ["日期","成交股數","成交金額","開盤價","最高價","最低價","收盤價"], "字段版本变化")
    out = {}
    for row in doc["data"]:
        y, m, d = map(int, row[0].split("/"))
        day = date(y+1911, m, d)
        require(day.strftime("%Y%m") == month[:6] and str(day) not in out, "交易日期重复或跨月")
        volume = int(row[1].replace(",",""))
        o, h, low, close = [float(col.replace(",","")) for col in row[3:7]]
        require(math.isfinite(h) and 0 < low <= min(o, close) <= max(o, close) <= h and volume > 0, "无效行情")
        out[str(day)] = dict(date=str(day), o=o,h=h,l=low,c=close,v=volume,
                             turnover=None, breadth=None, amv=None, late=False,status="")
    require(len(out) >= 15, "交易所数据不全")
    return out


def official(folder, month, key, fetch, context):
    pm.require(key in pm.SAMPLES["TW"] and month in MONTHS, "未批准的标的或日期")
    code = key[:4]
    url = ("https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date="
           + month + "&stockNo=" + code + "&response=json")
    path = folder/("twse-"+code+"-"+month+".json")
    log = path.with_suffix(".json.info")
    if fetch and not path.exists() and not log.exists():
        with urlopen(Request(url, headers={"User-Agent":"Public data historical research"}),
                     context=context, timeout=25) as r:
            pm.require(r.geturl() == url, "来源发生跳转")
            raw = r.read(1_000_001)
            pm.require(len(raw)<=1_000_000, "交易所原件异常大")
            stamp = r.headers.get("Date")
        twse_month(raw, month, key)
        with path.open("xb") as out:
            out.write(raw)
        with log.open("x", encoding="utf8") as out:
            json.dump([datetime.now(timezone.utc).isoformat(timespec="seconds"),stamp,
                       url,sha256(raw).hexdigest()],out)
        sleep(1)
    pm.require(path.stat().st_size<=1_000_000 and log.stat().st_size<=4096, "资料文件过大")
    raw = path.read_bytes()
    acquired, stamp, source, fingerprint = json.loads(log.read_text("utf8"))
    pm.require(source == url and fingerprint == sha256(raw).hexdigest(),"原件指纹或来源变化")
    return twse_month(raw, month, key), dict(url=source, sha256=fingerprint,
                                              collected_utc=acquired, http_date=stamp)


def audit(folder, download=False, cafile=None):
    context = None
    if download:
        context = ssl.create_default_context(cafile=cafile)
        if cafile is None:
            try:
                import certifi
            except ImportError:
                pass
            else:
                context.load_verify_locations(cafile=certifi.where())
    base, alternate, provenance, counts = {}, {}, [], {}
    for key in pm.SAMPLES["TW"]:
        source = base[key] = pm.read(folder,"TW", key)
        rows = {}
        for month in MONTHS:
            data, evidence = official(folder, month, key, download, context)
            rows.update(data)
            provenance.append(evidence)
        counts[key] = compare(source["prices"], rows)
        dates = set(source["dates"])
        expected = {d for d in dates if "2025-08-01" <= d < "2025-10-01"}
        pm.require(set(rows) == expected, "两份来源的双月日历不一致，暂停替换")
        prices = {**source["prices"], **rows}
        alternate[key] = dict(prices=prices, dates=source["dates"], source=dict(normalized_sha256=pm.digest(prices)))
    before, _ = pm.calculate("TW",base)
    after, _ = pm.calculate("TW",alternate)
    return dict(comparison=counts, before=before["test"], after=after["test"], sources=provenance,
                batch=after["batch"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder",type=Path)
    cli.add_argument("--fetch",action="store_true")
    cli.add_argument("--ca-file",help="可选，已信任的 CA 证书包路径")
    cli.add_argument("--expect",help="替换分支标准化日线 SHA-256")
    args = cli.parse_args()
    try:
        result = audit(args.folder,args.fetch,args.ca_file)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        pm.require(not args.expect or result["batch"] == args.expect,"替换分支来源或日期有变")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as err:
        cli.error(str(err))
