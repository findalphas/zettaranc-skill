"""连续模拟的市场、交易时段和输入检查。年度休市日的出处见 docs/simulation-account.md。"""
import csv
from datetime import date, datetime, timedelta, timezone
import io
import re

import paper
import quotes
import trading_calendar as tc
from paper_store import check

CURRENCIES = {"US":"USD", "CN":"CNY", "HK":"HKD", "KR":"KRW", "TW":"TWD", "JP":"JPY"}
CLOSED = {
    "TW": {
        2025: "0101 0123 0124 0127 0128 0129 0130 0131 0228 0403 0404 0501 0530 0929 1006 1010 1024 1225",
        2026: "0101 0212 0213 0216 0217 0218 0219 0220 0227 0403 0406 0501 0619 0710 0925 0928 1009 1023 1026 1225",
        2027: "0101 0202 0203 0204 0205 0208 0209 0210 0301 0405 0406 0430 0609 0915 0928 1011 1025 1224 1231",
    },
    "JP": {
        2025: "0101 0102 0103 0113 0211 0224 0320 0429 0505 0506 0721 0811 0915 0923 1013 1103 1124 1231",
        2026: "0101 0102 0112 0211 0223 0320 0429 0504 0505 0506 0720 0811 0921 0922 0923 1012 1103 1123 1231",
        2027: "0101 0111 0211 0223 0322 0429 0503 0504 0505 0719 0811 0920 0923 1011 1103 1123 1231",
    }
}
DEFAULT_LOT = {"US":1, "CN":100, "KR":1, "HK":None, "JP":100, "TW":1000}
DAY = timedelta(days=1)


def symbol(market, code):
    check(isinstance(code, str), "缺少证券代码")
    code = code.strip().upper()
    if market in CLOSED:
        pattern = r"[0-9]{4,6}[A-Z]?\.TW" if market == "TW" else r"[0-9][0-9A-Z]{3}\.T"
        check(re.fullmatch(pattern, code), "台股如 2330.TW，日股如 8035.T")
        return code
    check(not re.search(r"\.(T|TW)$", code), "请核对证券所属市场")
    name, region, _ = quotes.identity(code)
    check(market == region, "账户只接受同市场、同币种标的")
    return name


def rows(raw, limit=25000):
    check(isinstance(raw, str) and 0 < len(raw) <= 6000000, "请检查 CSV，最多 6 MB")
    try:
        source = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
        fields = source.fieldnames
        check(fields and all(fields) and len(set(fields)) == len(fields), "CSV 表头缺失或重复")
        for i, r in enumerate(source, 1):
            check(i <= limit and None not in r and None not in r.values(), "CSV 行数或列数异常")
            yield {k:v.strip() for k,v in r.items() if v.strip()}
    except csv.Error as exc:
        raise ValueError("CSV 格式无效") from exc


def custom(market, csv_text):
    """自备完整年度日历，一天一行，不允许把少数有报价的日期默认为全年。"""
    years = {}
    if not csv_text:
        return years
    for r in rows(csv_text, 5000):
        d = paper._day(r.get("date"))
        y = str(d.year)
        check(set(r) <= {"date","open","available","source"} and
              re.fullmatch(r"https://[A-Za-z0-9.-]+/[^\s@]{0,400}", r.get("source","")),
              "会话表需提供公开 HTTPS 来源，空白开盘和可用时间代表休市")
        check(2007 <= d.year <= 2099 and r["date"] not in years.get(y,{}), "日期重复或超出支持年份")
        times = []
        if "open" in r or "available" in r:
            for field in ("open","available"):
                value = quotes.instant(r.get(field,""))
                check(localday(market, value)==d, "会话时间跨当地日期")
                times.append(value.isoformat())
            check(times[0]<times[1], "会话开收盘顺序无效")
        years.setdefault(y,{})[str(d)] = [times,r["source"]]
    check(years, "日历缺少内容")
    for y, entries in years.items():
        check(len(entries) == (date(int(y)+1,1,1)-date(int(y),1,1)).days and any(v[0] for v in entries.values()),
              "自备表每年须含全年逐日资料，休市也须有行")
    return years


def localday(market, stamp):
    if market in CLOSED:
        return stamp.astimezone(timezone(timedelta(hours=8 if market=="TW" else 9))).date()
    return quotes.localday(market, stamp)


def session(market, d, calendars):
    """None 表示无年表，空元组表示休市。时刻统一 UTC。"""
    y = str(d.year)
    if y in calendars:
        return tuple(quotes.instant(x) for x in calendars[y][str(d)][0])
    if market in CLOSED:
        if d.year not in CLOSED[market]:
            return None
        if d.weekday() >= 5 or d.strftime("%m%d") in CLOSED[market][d.year].split():
            return ()
        tz = timezone(timedelta(hours=8 if market=="TW" else 9))
        return tuple(datetime(d.year,d.month,d.day,h,tzinfo=tz).astimezone(quotes.UTC)
                     for h in (9,14 if market=="TW" else 16))
    if not tc.covered(market, d.year):
        return None
    ready = quotes.available(market, d)
    return (paper._open(market,d),ready) if ready else ()


def next_day(market, d, calendars):
    for _ in range(370):
        d += DAY
        pair = session(market,d,calendars)
        if pair is None:
            return None, None
        if pair:
            return d,pair[0]
    return None,None


def years():
    return dict(tc.identity()["years"], **{m:sorted(v) for m,v in CLOSED.items()})
