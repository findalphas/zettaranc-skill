"""交易所日期、Yahoo 日线解析与快照。全部交易日按当地日期记录。"""
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import tempfile
import urllib.request
from urllib.parse import urlsplit
import trading_calendar

UTC = timezone.utc
DAY = timedelta(days=1)
MARKETS = {"CN": ("Asia/Shanghai", "CNY", "510300.SH"),
           "HK": ("Asia/Hong_Kong", "HKD", "2800.HK"),
           "KR": ("Asia/Seoul", "KRW", None),
           "US": ("America/New_York", "USD", "SPY.US")}


def __getattr__(name):
    # 兼容旧脚本读取 2026 年的月日字符串。新代码均按实际年份查询。
    if name not in ("CLOSED", "SHORT"):
        raise AttributeError(name)
    days = [date(2026, 1, 1) + i*DAY for i in range(365)]
    kinds = ("short",) if name == "SHORT" else ("closed", "exceptional")
    return {r: " ".join(d.strftime("%m%d") for d in days if trading_calendar.session(r, d) in kinds)
            for r in MARKETS}


def identity(code):
    name = code.strip().upper()
    if re.fullmatch(r"\d{6}\.(SH|SS|SZ)", name):
        return name.replace(".SS", ".SH"), "CN", name.replace(".SH", ".SS")
    if re.fullmatch(r"\d{1,5}\.HK", name):
        ticker = f"{int(name[:-3]):04d}.HK"
        return ticker, "HK", ticker
    if re.fullmatch(r"[0-9]{6}\.(KS|KQ)", name):
        return name, "KR", name
    base = name[:-3] if name.endswith(".US") else name
    if re.fullmatch(r"[A-Z][A-Z0-9]{0,7}([.-][A-Z])?", base):
        base = base.replace(".", "-")
        return base+".US", "US", base
    raise ValueError("代码格式应为 601138.SH、300750.SZ、0700.HK、DRAM.US 或六位数字加 .KS、.KQ")


def instant(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("时间须含时区偏移")
    return dt.astimezone(UTC)


def zone(region, day):
    if region == "KR":
        return timezone(timedelta(hours=9))
    if region != "US":
        return timezone(timedelta(hours=8))
    if day.year < 2007:
        raise ValueError("美股日历从 2007 年起支持")
    # 只用于日线和交易时段。夏令时切换日为休市周日。
    def sunday(month, start):
        d = date(day.year, month, start)
        return d + (6-d.weekday())*DAY
    summer = sunday(3, 8) <= day < sunday(11, 1)
    return timezone(timedelta(hours=-4 if summer else -5))


def localday(region, dt):
    utc = dt.astimezone(UTC)
    return utc.astimezone(zone(region, utc.date())).date()


def available(region, day):
    status = trading_calendar.session(region, day)
    if region == "KR":
        if status == "unverified":
            raise trading_calendar.MissingCalendar(trading_calendar.warning(region, day, day))
        if status in ("regular", "late_open", "late_close"):
            # 常规 15:30 KST 收盘，保留 30 分钟等待数据。考试日收盘也推迟。
            return datetime(day.year, day.month, day.day, 17 if status == "late_close" else 16,
                            tzinfo=zone(region, day)).astimezone(UTC)
        return None
    if status in ("weekend", "closed", "exceptional"):
        return None
    short = status == "short"
    hour = {"CN": 15, "HK": 12 if short else 16, "US": 13 if short else 16}[region]
    end = datetime(day.year, day.month, day.day, hour, 10 if region == "HK" else 0,
                   tzinfo=zone(region, day))
    return (end+timedelta(minutes=30)).astimezone(UTC)


def cutoff(region, requested, at):
    day = min(requested, localday(region, at))
    while not available(region, day) or available(region, day) > at:
        day -= DAY
    return day


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def parse(code, result, start, end):
    symbol, region, ticker = identity(code)
    meta = result["meta"]
    tz, currency, _ = MARKETS[region]
    if (meta["symbol"].upper(), meta["exchangeTimezoneName"], meta["currency"]) != (ticker, tz, currency):
        raise ValueError(symbol+" 代码、交易所时区或币种不一致")
    kind = meta["instrumentType"]
    name = meta.get("longName") or meta.get("shortName") or symbol
    if kind == "EQUITY" and re.search(r"\bETF\b", name, re.I):
        kind = "ETF"
    if kind not in ("EQUITY", "ETF"):
        raise ValueError("仅支持股票与 ETF")
    inds, stamps = result["indicators"], result["timestamp"]
    quote = inds["quote"][0]
    adj = inds.get("adjclose", [{}])[0].get("adjclose", [None]*len(stamps))
    fields = [quote[k] for k in "open high low close volume".split()]+[adj]
    if not all(len(v) == len(stamps) for v in fields):
        raise ValueError(symbol+" 接口列不齐")
    bars, skipped = [], {}
    last = None
    for i, stamp in enumerate(stamps):
        d = localday(region, datetime.fromtimestamp(stamp, UTC))
        if not start <= d <= end:
            continue
        if last and d <= last:
            raise ValueError(symbol+" 日期重复或逆序 "+str(d))
        last = d
        o,h,l,c,v,a = [col[i] for col in fields]
        if not available(region, d):
            skipped[str(d)] = "非交易日记录"
            continue
        if None in (o,h,l,c,v) or v == 0:
            skipped[str(d)] = "缺价量或零成交"
            continue
        if (not all(math.isfinite(x) and x > 0 for x in (o,h,l,c,v))
                or l > min(o,c) or h < max(o,c) or a is not None and (a <= 0 or not math.isfinite(a))):
            skipped[str(d)] = "价量异常，隔离该行"
            continue
        bars.append([str(d),o,h,l,c,v,a])
    if not bars:
        raise ValueError(symbol+" 没有可用交易日")
    return dict(symbol=symbol, name=name, kind=kind, currency=currency, timezone=tz,
                provider="Yahoo Finance", volume_unit="股或份",
                bars=bars, skipped=skipped)


AUTOMATIC_LIVE = ContextVar("automatic_live", default="")


class ScopeError(ValueError):
    pass


class MarketUnavailable(OSError):
    pass


def _authorized(url):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc != AUTOMATIC_LIVE.get():
        raise ScopeError("行情地址超出已确认范围")


class _MarketRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _authorized(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    open_url = urllib.request.urlopen
    if AUTOMATIC_LIVE.get():
        _authorized(url)
        open_url = urllib.request.build_opener(_MarketRedirect()).open
    with open_url(urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"}), timeout=20) as response:
        raw = response.read(16000001)
    if len(raw) > 16000000:
        raise ValueError("行情响应过大")
    return raw


def tencent(code, start, end):
    symbol,region,ticker = identity(code)
    if region != "CN":
        raise ValueError("腾讯前复权仅支持沪深股票和 ETF")
    key = symbol[-2:].lower()+symbol[:6]
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={key},day,{start},{end},600,qfq"
    raw = fetch(url)
    data = json.loads(raw)["data"][key]
    info = data["qt"][key]
    if info[2] != symbol[:6] or not data.get("qfqday"):
        raise ValueError("缺少已确认的腾讯前复权序列，请核对代码或改用其他口径")
    stamps = []
    cols = {k:[] for k in "open close high low volume".split()}
    for row in data["qfqday"]:
        d = date.fromisoformat(row[0])
        stamps.append(datetime.combine(d, datetime.min.time(), tzinfo=UTC).timestamp())
        for k,value in zip(cols,row[1:6]):
            cols[k].append(float(value))
    result = dict(meta=dict(symbol=ticker, exchangeTimezoneName=MARKETS[region][0], currency="CNY",
                            instrumentType="ETF" if "ETF" in info[1].upper() else "EQUITY",longName=info[1]),
                  timestamp=stamps, indicators=dict(quote=[cols]))
    item = parse(code,result,start,end)
    item.update(url=url,provider="腾讯行情",volume_unit="接口原量（手）",response_sha256=sha256(raw).hexdigest(),
                fetched_at=datetime.now(UTC).isoformat())
    return item


def download(code, start, end):
    _, region, ticker = identity(code)
    if region == "KR":
        raise ValueError("韩国行情仅支持自备 CSV，未启用联网采集")
    def midnight(d):
        return int(datetime.combine(d, datetime.min.time(), tzinfo=zone(region,d)).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
           f"?period1={midnight(start)}&period2={midnight(end+DAY)}&interval=1d&events=div%2Csplits")
    raw = fetch(url)
    chart = json.loads(raw)["chart"]
    if not chart["result"]:
        raise ValueError(code+" 无数据，请检查代码与日期")
    item = parse(code, chart["result"][0], start, end)
    item.update(url=url, response_sha256=sha256(raw).hexdigest(),
                fetched_at=datetime.now(UTC).isoformat())
    return item


def prices(item, end, basis):
    rows = [r for r in item["bars"] if r[0] <= str(end)]
    if not rows:
        raise ValueError(item["symbol"]+" 截面无历史")
    adjusted = basis == "total"
    if adjusted and any(r[6] is None for r in rows):
        raise ValueError("缺复权因子，可改用 --basis split")
    anchor = rows[-1][6]/rows[-1][4] if adjusted else 1
    out = []
    for d,o,h,l,c,v,a in rows:
        f = a/c/anchor if adjusted else 1
        out.append([d, *(round(x*f, 8) for x in (o,h,l,c)), v])
    return out


def weekly(rows, end, region, missing):
    groups = {}
    for r in rows:
        d = date.fromisoformat(r[0])
        groups.setdefault(d-d.weekday()*DAY, []).append(r)
    out = []
    for monday, group in groups.items():
        sessions = [monday+i*DAY for i in range(5) if available(region, monday+i*DAY)]
        if not sessions or sessions[-1] > end or any(str(d) in missing for d in sessions):
            continue
        actual = {r[0] for r in group}
        if any(trading_calendar.covered(region, d.year) and str(d) not in actual for d in sessions):
            continue
        if monday == min(groups) and group[0][0] > str(sessions[0]):
            continue
        out.append([group[-1][0],group[0][1],max(x[2] for x in group),min(x[3] for x in group),
                    group[-1][4],sum(x[5] for x in group)])
    return out


def compare(old, new):
    diff = {}
    for role, item in new.items():
        before = {r[0]:r[1:] for r in old[role]["bars"]}
        after = {r[0]:r[1:] for r in item["bars"]}
        left, right = max(min(before),min(after)), min(max(before),max(after))
        changed = {day:[k for k,x,y in zip("open high low close volume adjclose".split(),
                                             before[day],after[day]) if x != y]
                   for day in sorted(before.keys() & after.keys()) if before[day] != after[day]}
        diff[role] = dict(changed=changed, removed=sorted(d for d in before.keys()-after.keys() if left<=d<=right),
                          added=sorted(d for d in after.keys()-before.keys() if left<=d<=right))
    return diff


def save(folder, payload):
    folder.mkdir(exist_ok=True, parents=True)
    path = folder/(digest(payload)+".json")
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode())
        Path(tmp.name).replace(path)
    read(path)
    return path


def read(path):
    payload = json.loads(path.read_bytes())
    if path.stem != digest(payload) or payload["schema"] != 1:
        raise ValueError("行情快照校验失败 "+path.name)
    return payload
