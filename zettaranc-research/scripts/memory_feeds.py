"""公开存储指标。来源白名单，第三方行情仅计算变化，原始响应保留在本机。"""
from calendar import monthrange
import collections
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import urllib.parse
import urllib.request

import public_facts
from casebook import check

TRACK = "https://raw.githubusercontent.com/gregthomasschuck-cell/memory-price-tracker/main/data/"
SEC = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000723125.json"
KOREA = ("005930.KS", "000660.KS")
YF = "https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
VERSION = 1
PRICE_NAMES = {"d4": "DDR4 8Gb 1G×8 3200 现货", "d5": "DDR5 16Gb 2G×8 4800/5600 现货",
               "tlc": "512Gb TLC 晶圆现货", "pc": "PC DDR4 8Gb 合约", "mlc": "128Gb MLC 合约"}
SPOTS = {"d4", "d5", "tlc"}
ITEM = {("dram_spot", "DDR4 8Gb (1Gx8) 3200"): "d4",
        ("dram_spot", "DDR5 16Gb (2Gx8) 4800/5600"): "d5",
        ("wafer_spot", "512Gb TLC"): "tlc", ("dram_contract", "DDR4 8Gb 1Gx8"): "pc",
        ("flash_contract", "NAND 128Gb 16Gx8 MLC"): "mlc"}
TRACK_FILES = ("history_weekly.csv", "history_contract.csv", "prices.csv")
LINK_HOSTS = {
    "www.idc.com", "docs.nvidia.com", "www.trendforce.com", "www.thelec.kr", "www.ajunews.com", "www.asiae.co.kr", "www.dailian.co.kr",
    "www.dt.co.kr", "www.etoday.co.kr", "www.hankyung.com", "www.newsis.com", "www.seoul.co.kr",
    "www.specialtimes.co.kr", "www.techm.kr", "zdnet.co.kr", "edaily.co.kr", "finance.biggo.com",
    "finance.sina.com.cn", "m.edaily.co.kr", "m.sedaily.com", "news.sbs.co.kr", "www.sec.gov",
    "www.yna.co.kr", "en.sedaily.com", "www.sks.co.kr", "counterpointresearch.com", "images.samsung.com",
    "news.samsung.com", "news.skhynix.com", "data.sec.gov", "query1.finance.yahoo.com",
    "raw.githubusercontent.com", "www.roundhillinvestments.com", "investors.micron.com",
}


def serial(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(x):
    return hashlib.sha256(x).hexdigest()


def number(x, low=0, high=1e9):
    check(not isinstance(x, bool), "数值不能为布尔值")
    y = float(x)
    check(math.isfinite(y) and low <= y <= high, "数值越界")
    return y


def iso(day):
    check(isinstance(day, str) and str(date.fromisoformat(day)) == day, "请用规范日期")
    return day


def instant(stamp):
    x = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    check(x.tzinfo is not None, "取数时间须含时区")
    return x.astimezone(timezone.utc)


def validlink(url):
    u = urllib.parse.urlsplit(url)
    check(u.scheme == "https" and u.netloc in LINK_HOSTS and not u.fragment and
          not any(c in url for c in '\\<>"\r\n') and len(url) < 700, "来源链接未核准")
    return url


def source(title, url, collected, sha256, published=None):
    validlink(url)
    instant(collected)
    if published:
        iso(published)
    check(re.fullmatch("[a-f0-9]{64}", sha256), "来源摘要不全")
    return dict(title=title, url=url, collected=collected, published=published, sha256=sha256)


def month(day, delta=0):
    d = date.fromisoformat(day[:7]+"-01")
    y, m = divmod(d.year*12 + d.month-1 + delta, 12)
    return str(date(y, m+1, monthrange(y, m+1)[1]))


def price_rows(inputs, patch=None):
    """同一规格每月最后一条可核快照，保留日期、缺月及近月采集延迟。"""
    series = collections.defaultdict(dict)
    stats = collections.Counter()
    refs = {}
    by_date = {}
    def put(kind, day, value, cite, earliest, feed, current=False, stamp=""):
        iso(day)
        iso(earliest)
        check(day <= earliest <= str(instant(refs[feed]["collected"]).date()+timedelta(days=1)), "报价日期异常")
        key = (kind, day[:7])
        point = (day, number(value, .0001, 100000), validlink(cite), earliest, feed, stamp)
        check((kind, day, stamp) not in by_date, "报价来源重复")
        by_date[kind, day, stamp] = point
        stats[kind] += 1
        old = series[kind].get(key[1])
        if old and current and kind not in SPOTS and old[4] != feed:
            check(abs(point[1]-old[1]) <= .011, "月均价与下半月报价冲突")
            return
        if not old or (day, stamp) > (old[0], old[5]):
            series[kind][key[1]] = point

    for name in TRACK_FILES:
        data, collected = inputs[name]
        refs[name] = source("公开历史汇编 · "+name, TRACK+name, collected, digest(data))
        rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True)
        for r in rows:
            if name == "history_weekly.csv":
                m = re.match(r"https://www\.trendforce\.com/news/(\d{4})/(\d\d)/(\d\d)/", r["url"])
                check(m, "现货文章日期无法核准")
                known = "-".join(m.groups())
                for k, col in (("d4", "ddr4_8gb"), ("tlc", "tlc512_wafer")):
                    if r[col]:
                        put(k, r["date"], r[col], r["url"], known, name)
            elif name == "history_contract.csv":
                d = month(r["month"])
                for k, col in (("pc", "ddr4_8gb"), ("mlc", "nand_128gb_mlc")):
                    if r[col]:
                        put(k, d, r[col], r["url"], str(instant(collected).date()), name)
            else:
                kind = ITEM.get((r["table"], r["item"]))
                if not kind:
                    continue
                v = number(r["avg"], .0001)
                check(number(r["low"]) <= v <= number(r["high"]), "行情高低冲突")
                stamp = instant(r["updated"])
                d = stamp.astimezone(timezone(timedelta(hours=8))).date().isoformat()
                link = "https://www.trendforce.com/price/"+("dram/dram_spot" if kind in ("pc","d4","d5") else "flash/flash_spot")
                put(kind, d, v, link, r["captured"], name, True, stamp.isoformat())
    if patch:
        for kind, day, value, ref in patch:
            if day[:7] not in series[kind]:
                refs[day] = ref
                put(kind, day, value, ref["url"], ref["published"], day)
    check(set(series) == set(PRICE_NAMES), "行情缺少整列")
    rows = []
    for kind in sorted(series):
        previous = None
        for key, p in sorted(series[kind].items()):
            d, v, cite, known, feed, stamp = p
            rec = dict(kind=kind, period=d, source=feed, url=cite, seen=known, change=None)
            if previous and month(d, -1)[:7] == previous[0][:7]:
                rec["change"] = round((v / previous[1] - 1)*100, 5)
                rec["previous"] = previous[0]
                rec["seen"] = max(known, previous[3])
            rows.append(rec)
            previous = p
    return dict(rows=rows, counts=dict(stats), refs=refs)


def sec_finance(data, collected):
    """按最早对应申报版本读取；第四季用该财年全年减前九月。不同年报中的往期比较值不回填。"""
    blob = json.loads(data)
    check(int(blob["cik"]) == 723125 and "MICRON" in blob["entityName"].upper(), "美光申报主体异常")
    tags = blob["facts"]["us-gaap"]
    fields = {"inventory":"InventoryNet", "sales":"RevenueFromContractWithCustomerExcludingAssessedTax",
              "gross":"GrossProfit", "capex":"PaymentsToAcquirePropertyPlantAndEquipment"}
    columns = collections.defaultdict(dict)
    for code, tag in fields.items():
        for row in tags[tag]["units"]["USD"]:
            if (row["form"] not in ("10-Q","10-K") or row["fp"] not in ("Q1","Q2","Q3","FY") or
                    row["end"] < "2020-10-01"):
                continue
            y = int(row["fy"])
            q = ("Q1","Q2","Q3","FY").index(row["fp"])+1
            dt = date.fromisoformat(row["end"])
            if abs((dt-date(y,1,1)).days - (-31+91*(q-1)))>25:
                continue
            check(dt.isoformat() <= iso(row["filed"]) <= str(instant(collected).date()), "申报日错误")
            if code != "inventory":
                spans = (dt-date.fromisoformat(row["start"])).days+1
                if abs(spans-91*q)>10:
                    continue
            key = (y,q,row["filed"],row["end"],row["accn"])
            v = number(row["val"], -1e13, 1e13)/1e6
            check(code not in columns[key] or columns[key][code] == v, "美光同一报告期有冲突字段")
            columns[key][code] = v
    by_period = {}
    out = []
    for key, values in sorted(columns.items()):
        y,q,filing,end,acc = key
        if set(values) != set(fields) or (y,q) in by_period:
            continue
        check(re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc), "申报号异常")
        by_period[y,q] = values
        quarterly = values.copy()
        if q>1:
            prev = by_period.get((y,q-1))
            if not prev:
                continue
            for k in ("sales", "gross", "capex"):
                quarterly[k] -= prev[k]
        check(quarterly["sales"]>0 and quarterly["capex"]>=0 and quarterly["inventory"]>=0,
              "合并财务数字异常")
        link = "https://www.sec.gov/Archives/edgar/data/723125/"+acc.replace("-","")+"/"+acc+"-index.htm"
        out.append(dict(period=end, published=filing, code="MU.US", unit="百万美元", url=link,
                        quarter=f"FY{y}Q{q}", **quarterly))
    check(out, "未取得完整的美光季度数据")
    return dict(rows=out, ref=source("美光 · SEC XBRL",SEC,collected,digest(data)))


def korean_url(code, day):
    check(code in KOREA, "仅支持已核韩股公司")
    ts = int(datetime.fromisoformat(iso(day)).replace(tzinfo=timezone.utc).timestamp())+86400
    return (YF+code+"?symbol="+code+"&type=quarterlyInventory,quarterlyCapitalExpenditure,"
            "quarterlyTotalRevenue,quarterlyGrossProfit,quarterlyOperatingIncome&period1=1640995200&period2="+str(ts))


def korean(data, code, url, collected):
    check(code in KOREA and url.startswith(YF+code+"?symbol="+code+"&"), "韩股代码不符")
    src = json.loads(data)["timeseries"]
    check(not src.get("error"), "韩股资料服务出错")
    mapping = {"quarterlyInventory":"inventory", "quarterlyCapitalExpenditure":"capex",
               "quarterlyGrossProfit":"gross", "quarterlyOperatingIncome":"operating"}
    by_date = collections.defaultdict(dict)
    for group in src["result"]:
        m = group["meta"]
        check(m["symbol"] == [code] and len(m["type"]) == 1, "韩股来源身份不符")
        key = m["type"][0]
        if key not in mapping:
            continue
        for r in group.get(key, []):
            check(r["periodType"]=="3M" and r["currencyCode"]=="KRW", "韩股单位不符")
            period = iso(r["asOfDate"])
            check(period <= str(instant(collected).date()) and period==month(period) and
                  int(period[5:7])%3==0, "韩股期间不符")
            f = mapping[key]
            val = number(r["reportedValue"]["raw"], -1e19,1e19)/1e9 * (-1 if f=="capex" else 1)
            check(f not in by_date[period] and (val >= 0 or f in ("gross","operating")), "数值重复或方向有误")
            by_date[period][f] = round(val,5)
    out = [dict(period=k, code=code, published=None, unit="十亿韩元", **v)
           for k,v in sorted(by_date.items()) if "inventory" in v and "capex" in v]
    check(out, "韩国库存和资本开支字段缺失")
    return dict(rows=out,ref=source("Yahoo Finance · "+code,url,collected,digest(data)))


DIRECT = {**public_facts.ISSUERS, "2344 TT":"2344.TW", "2408 TT":"2408.TW",
          "2337 TT":"2337.TW","8299 TT":"8299.TWO","603986 C1":"603986.SH","285A JP":"285A.T",
          "WDC":"WDC.US", "STX":"STX.US", "SNDK":"SNDK.US"}
SWAP = {**public_facts.SWAPS, "BTMTQT8":"CXMT"}
NAMES = {"2344.TW":"WINBOND","2408.TW":"NANYA","2337.TW":"MACRONIX","8299.TWO":"PHISON",
         "603986.SH":"GIGADEVICE","285A.T":"KIOXIA","WDC.US":"WESTERN DIGITAL","STX.US":"SEAGATE",
         "SNDK.US":"SANDISK","CXMT":"CXMT","000660.KS":"HYNIX","005930.KS":"SAMSUNG","MU.US":"MICRON"}


def basket(data, ref):
    partial = public_facts.holdings(data)
    parts = {}
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    for r in rows:
        if r["Account"]!="DRAM":
            continue
        ticker = r["StockTicker"]
        instrument = "swap" if " TRS " in ticker else "direct"
        code = SWAP.get(ticker.split()[0]) if instrument=="swap" else DIRECT.get(ticker)
        if code:
            check(NAMES[code] in r["SecurityName"].upper(), "持仓名称与代码不符")
            weight = public_facts.number(r["Weightings"][:-1])
            part = parts.setdefault(code,dict(direct=0.,swap=0.,combined=0.))
            part[instrument] = round(part[instrument] + weight, 5)
            part["combined"] = round(part["combined"]+weight, 5)
    return dict(period=partial["period"], selected=partial["selected"], components=parts,
                count=partial["count"], ref=ref, mapped=round(sum(x["combined"] for x in parts.values()),4))


def fund(day, target):
    for i in range(1,4):
        url = public_facts.FUND+(day-timedelta(days=i)).strftime("%m%d%Y")+".csv"
        try:
            raw, _ = fetch("DRAM.US",url)
            ref = source("Roundhill 持仓",url,datetime.now(timezone.utc).isoformat(),digest(raw))
            data = basket(raw, ref)
        except (ValueError, OSError, KeyError, csv.Error, TypeError):
            continue
        if data["period"]<=str(day):
            (target/"DRAM.US.source").write_bytes(raw)
            (target/"DRAM.US.meta").write_bytes(serial(ref))
            return data
    raise ValueError("最近三个文件没有符合条件的基金日期")


IDC = "https://www.idc.com/promo/smartphone-market-share/"


def mobile(data, collected):
    import html
    raw=data.decode("utf-8-sig")
    txt=re.sub(r"(?is)<(script|style).*?</\1>", " ",raw)
    text=" ".join(html.unescape(re.sub("<[^>]+>", " ", txt)).split())
    m=re.search(r"BOSTON, (\w+) (\d{1,2}), (20\d\d) .{1,8}The global smartphone market "
                r"(shrank|grew|expanded|declined|increased|fell|rose) ([.\d]+) ?% year-on-year to "
                r"([.\d]+) million units in the (first|second|third|fourth) quarter of (20\d\d) "
                r"\(([1-4])Q(\d\d)\), according to the final historical data",text,re.I)
    check(m and "IDC" in text, "IDC 全球手机出货披露格式或口径变化")
    mo=public_facts.MONTHS.index(m[1].title())+1
    published=str(date(int(m[3]),mo,int(m[2])))
    q=("first","second","third","fourth").index(m[7].lower())+1
    period=month(str(date(int(m[8]),3*q,1)))
    check(q==int(m[9]) and m[8][-2:]==m[10] and period<published<=str(instant(collected).date()),
          "IDC 期间或公布日冲突")
    pct=number(m[5],0,100)*(-1 if m[4].lower() in ("shrank","declined","fell") else 1)
    units=number(m[6],10,2000)
    ref=source("IDC · 智能手机季度追踪", IDC,collected,digest(data),published)
    return dict(period=period,ref=ref,segment="手机",scope="全球季度出货",label="统计",
                amount=units,change=pct,text=f"{units:g} 百万部，同比 {pct:+.1f}%",
                caution="终端销量变化与新增库存均会影响出货。")


def merge_mobile(rows, new):
    # 仅替换同口径同季度的较早观测，保留原件供按批次复核。
    old=next((x for x in rows if x.get("scope")==new["scope"] and x["period"]==new["period"]
              and x["segment"]==new["segment"]),None)
    if old and old["ref"]["published"]>new["ref"]["published"]:
        return rows
    return [x for x in rows if x is not old]+[new]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("供应商重定向，拒绝下载")


def fetch(name, url):
    check((name=="mobile" and url==IDC) or (name=="DRAM.US" and re.fullmatch(re.escape(public_facts.FUND)+r"\d{8}\.csv",url)) or
          (name in TRACK_FILES and url==TRACK+name) or (name=="MU.US" and url==SEC) or
          (name in KOREA and url.startswith(YF+name+"?symbol="+name+"&")), "未批准下载站点")
    req = urllib.request.Request(validlink(url),headers={
        "User-Agent":"ZettarancPublicResearch/2.15 (https://github.com/findalphas/zettaranc-skill)"})
    with urllib.request.build_opener(_NoRedirect()).open(req, timeout=8) as r:
        data = r.read(10_000_001)
        check(len(data)<=10_000_000 and r.geturl()==url, "来源或长度异常")
    return data, datetime.now(timezone.utc).isoformat()


def packet(payload):
    return dict(content=payload,sha256=digest(serial(payload)))


def unpack(path):
    check(path.stat().st_size <= 8_000_000, "产业资料体积过大")
    p = json.loads(path.read_text("utf-8"))
    check(p["sha256"] == digest(serial(p["content"])) and p["content"]["schema"]==VERSION,
          "产业批次校验失败，请恢复原文件")
    return p["content"]


def archived(root):
    return unpack(root/"zettaranc-research"/"data"/"memory-industry.json")


def local(root):
    path = root/"local"/"memory215"
    check(path.resolve() == root.resolve()/"local"/"memory215", "拒绝访问外部目录")
    return path


def refresh(root):
    """显式授权后访问固定来源。每个 UTC 日最多启动一轮；未成功的源保留以前版本。"""
    from concurrent.futures import ThreadPoolExecutor
    folder = local(root)
    folder.mkdir(exist_ok=True,parents=True)
    now = datetime.now(timezone.utc)
    tag = now.strftime("%Y%m%dT%H%M%S%fZ")
    target = folder/tag
    today = now.date()
    try:
        with (folder/(str(today)+".attempt")).open("x",encoding="utf8") as out:
            out.write(tag)
    except FileExistsError:
        return dict(batch=str(today),updated=[],warnings=["本日已有存储采集尝试，跳过重复访问。"])
    target.mkdir()
    result, warnings = {}, []
    def download(k, url):
        data, when = fetch(k,url)
        (target/(k+".source")).write_bytes(data)
        (target/(k+".meta")).write_bytes(serial(source(k,url,when,digest(data))))
        return data, when
    def one(k):
        try:
            if k=="prices":
                values = {s:download(s,TRACK+s) for s in TRACK_FILES}
                row = price_rows(values)
            elif k=="mobile":
                row = mobile(*download(k, IDC))
            elif k=="MU.US":
                row = sec_finance(*download(k, SEC))
            elif k=="DRAM.US":
                row = fund(today,target)
            else:
                url = korean_url(k,str(today))
                raw, when = download(k,url)
                row = korean(raw,k,url,when)
            return k, row, None
        except (ValueError, KeyError, IndexError, TypeError, OSError, OverflowError, csv.Error, AttributeError) as exc:
            detail = str(getattr(exc,"code",type(exc).__name__))
            return k, None, k+" 本次未更新（"+detail+"），继续保留既有资料。"
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, row, warning in pool.map(one,["prices","MU.US","DRAM.US","mobile",*KOREA]):
            if warning:
                warnings.append(warning)
            else:
                result[name] = row
    if result:
        p = packet(dict(schema=VERSION, batch=tag, values=result,warnings=warnings))
        tmp = target/"pending.json"
        tmp.write_bytes(serial(p))
        tmp.rename(target/"completed.json")
    return dict(batch=tag, updated=list(result), warnings=warnings)


def merge(root, frozen, day, strict=False):
    """批次仅在领取日后可见；不让后来的批次覆盖此前研究日。"""
    result = dict(frozen, fund=list(frozen.get("fund", [])))
    fresh = {}
    warnings = []
    folder = local(root)
    if not folder.is_dir():
        return result, fresh, warnings
    for p in sorted(folder.glob("*/completed.json")):
        if not re.fullmatch(r"\d{8}T\d{12}Z", p.parent.name) or p.parent.name[:8] > day.replace("-",""):
            continue
        if strict and p.parent.name[:8] >= day.replace("-",""):
            continue
        try:
            check(p.resolve() == p, "拒绝读取外部批次")
            b = unpack(p)
            check(b["batch"] == p.parent.name, "本地批次日期不符")
            for k,v in b["values"].items():
                check(k in ("prices","MU.US",*KOREA,"DRAM.US","mobile"), "未知来源")
                if k=="mobile":
                    result["terminal"] = merge_mobile(result["terminal"],v)
                    fresh[k] = b["batch"]
                elif k=="DRAM.US":
                    if not strict:
                        result.setdefault("fund",[]).append(v)
                        fresh[k] = b["batch"]
                elif k=="prices":
                    # 独立保留新闻补录数据。同期出现新版报价时标记口径变化。
                    old = {(r["kind"],r["period"][:7]):r for r in result[k]["rows"]}
                    new = {(r["kind"],r["period"][:7]):r for r in v["rows"]}
                    if any(not any(a==k for a,b in new) for k in PRICE_NAMES) or any(
                            key not in new and rec["source"] in TRACK_FILES for key,rec in old.items()):
                        warnings.append("行情源删除了历史月份，保留原版本。")
                        continue
                    if max(x["period"] for x in new.values()) < max(x["period"] for x in old.values()):
                        warnings.append("行情源时间倒退，保留此前批次。")
                        continue
                    for key, r in old.items():
                        if r["source"] not in TRACK_FILES and (key not in new or new[key]["period"] < r["period"]):
                            v["refs"][r["source"]] = result[k]["refs"][r["source"]]
                            new[key] = r
                    v["rows"] = sorted(new.values(), key=lambda t:(t["kind"],t["period"]))
                    result[k] = v
                    fresh[k] = b["batch"]
                else:
                    old = {r["period"]:r for r in result[k]["rows"]}
                    new = {r["period"]:r for r in v["rows"]}
                    if max(new) < max(old):
                        warnings.append(k+" 财务资料倒退，保留此前批次。")
                        continue
                    v["rows"] = [{**r,"ref":r.get("ref",result[k]["ref"])} for t,r in old.items() if t not in new] + v["rows"]
                    v["rows"].sort(key=lambda r:r["period"])
                    result[k] = v
                    fresh[k] = b["batch"]
        except (ValueError, KeyError, IndexError, OSError, TypeError, AttributeError):
            warnings.append("跳过损坏的本地批次 "+p.parent.name)
    return result, fresh, warnings
