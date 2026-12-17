"""一键研究的只读截面。先锁定可用时刻，再计算指标，手录假设不得覆盖已存批次。"""
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
from io import StringIO
import math
from hashlib import sha256
import json

from casebook import check
import compare
import compare_technical
import engine
import quality
import quality_engine as qe
import quotes
import trading_calendar as calendar
from valuation import select_version


ALIASES = {"SK海力士": "000660.KS", "海力士": "000660.KS", "SKHYNIX": "000660.KS",
           "美光": "MU.US", "腾讯": "0700.HK", "英伟达": "NVDA.US"}
FUNDS = {"DRAM.US", "SPY.US", "QQQ.US", "VTI.US", "SOXX.US", "SMH.US", "2800.HK",
         "2828.HK", "3033.HK", "510300.SH", "510500.SH"}
SOURCES = {"csv": "本地 CSV", "live": "本次联网", "kr_public": "韩股公开日线", "quality": "质量中心", "demo": "内置模拟"}


def number(raw, name, low=-1e12, high=1e12):
    if raw in (None, ""):
        return None
    check(not isinstance(raw, bool), name+"须填数值")
    x = float(raw)
    check(math.isfinite(x) and low <= x <= high, name+"超出范围")
    return x


def resolve(text):
    name = text.strip().replace(" ", "").upper()
    check(name != "DRAM", "请区分 DRAM 存储产品和 DRAM.US 基金")
    return quotes.identity(ALIASES.get(name, name))


def read_csv(raw, day, expected=None):
    check(isinstance(raw, str) and len(raw) <= 6000000, "单份日线过大")
    if not raw.strip():
        return []
    header = next(csv.reader(StringIO(raw.lstrip("\ufeff"))))
    check(set("date open high low close volume".split()) <= set(header) and len(header) == len(set(header)),
          "请提供 date,open,high,low,close,volume 且列名唯一")
    if expected:
        names = [k for k in header if k.strip().lower() in ("symbol","ticker","证券代码")]
        if names:
            allowed = {expected, expected.rsplit(".",1)[0]}
            for row in csv.DictReader(StringIO(raw.lstrip("\ufeff"))):
                check(all((row.get(k) or "").strip().upper() in allowed for k in names),
                      "文件内证券代码与所填代码不符或缺失，请核对 "+expected)
    with TemporaryDirectory() as temp:
        p = Path(temp)/"bars.csv"
        p.write_bytes(raw.encode("utf8"))
        try:
            bars = engine.load_bars(p, day)
        except (ValueError, TypeError, KeyError, csv.Error) as exc:
            raise ValueError("CSV 日期、列或价量异常，请检查顺序、缺值和停牌") from exc
    check(len(bars) <= 5000 and all(1e-8 <= r["l"] <= r["h"] <= 1e12 for r in bars), "价格超限或超过五千行")
    return bars


def contiguous(rows, day, region, notes, label):
    if not rows:
        return []
    if rows[-1]["date"] != str(day):
        notes.append(label+" 缺资料日收盘，不沿用旧价")
        return []
    # 未核年表可回看，不能悄悄把断档当作连续交易。
    cursor = day
    for i, r in enumerate(reversed(rows)):
        d = date.fromisoformat(r["date"])
        if not calendar.covered(region, d.year):
            notes.append(label+" 缺交易所年表，仅按所给日期观察，日历连续性未核")
            return rows
        while cursor > d and calendar.covered(region, cursor.year) and not quotes.available(region, cursor):
            cursor -= quotes.DAY
        if cursor != d or not quotes.available(region, d):
            notes.append(f"{label} {cursor} 起存在日历断档或休市冲突，只取其后连续日线")
            return rows[-i:] if i else []
        cursor = d - quotes.DAY
    return rows


def _korean(symbol,day):
    # 本入口单次授权，旧自动化与批量行情接口仍使用本地韩股。
    start = max(day-timedelta(days=550),date(day.year,1,1))
    if calendar.covered("KR",day.year-1):
        start = max(day-timedelta(days=550),date(day.year-1,1,1))
    def epoch(d):
        return int(datetime.combine(d,datetime.min.time(),tzinfo=quotes.zone("KR",d)).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?period1={epoch(start)}&period2={epoch(day+quotes.DAY)}&interval=1d")
    raw = quotes.fetch(url)
    data = json.loads(raw)["chart"]["result"][0]
    result = quotes.parse(symbol, data, start, day)
    result.update(response_sha256=sha256(raw).hexdigest(),fetched_at=datetime.now(quotes.UTC).isoformat())
    return result


def download(symbol, day):
    market = quotes.identity(symbol)[1]
    cn = market == "CN"
    token = quotes.AUTOMATIC_LIVE.set("web.ifzq.gtimg.cn" if cn else "query1.finance.yahoo.com")
    try:
        item = _korean(symbol,day) if market=="KR" else (quotes.tencent if cn else quotes.download)(symbol, day-timedelta(days=550), day)
    finally:
        quotes.AUTOMATIC_LIVE.reset(token)
    stream = StringIO()
    w = csv.writer(stream)
    w.writerow("date open high low close volume".split())
    w.writerows(quotes.prices(item, day, "split"))
    return stream.getvalue(), item


def stored(root, a, day, at, strict, sym, bench, sec):
    demo = a["demo"]
    request = dict(demo=demo, q=sym, benchmark=bench, sector=sec, product=a.get("product","DRAM" if demo else "other"),
                   day=str(day), at=at.isoformat(), strict=strict)
    if request["product"] == "other":
        request["product"] = "未指定"
    if not demo:
        request["vintage"] = at.isoformat() if strict else ""
    rev, batch, _, imported = select_version(root, request, compare.DEMO)
    check(batch is not None, "该截点没有可用的个人质量批次，请改用 CSV 或先保存资料")
    view = qe.snapshot(quality.checked(batch), str(day), at.isoformat(), strict, local_estimates=True)
    target = qe.resolve(view, sym)
    check(target["state"] == "listed", "证券在截点非在市状态")
    series, notes, comparison = [], [], None
    for code in (sym, bench, sec):
        rows = []
        if code:
            try:
                obj = qe.resolve(view, code)
                check(obj["state"] == "listed" and (code == sym or obj["asset"] == "etf"), "参照须为在市基金")
                candles = compare_technical._Series(view, obj, str(day), at)
                rows, _, gap = candles.candles()
                if rows:
                    # 统一锚到资料日原价。防线、盈利和持仓成本使用同日每股单位。
                    mark = candles.prices[0]["close"]
                    anchor = mark / rows[-1]["c"]
                    for bar in rows:
                        for key in ("o", "h", "l", "c"):
                            bar[key] *= anchor
                    rows[-1]["c"] = mark
                if len(rows) < (91 if code == sym else 61):
                    notes.append(gap)
            except ValueError as exc:
                notes.append(str(exc))
        series.append(rows)
    if target["asset"] == "stock" and bench and request["product"] in compare.PRODUCTS:
        request["revision"] = rev
        try:
            comparison = compare.run(root, request)
            notes.extend(comparison["warnings"])
        except ValueError as exc:
            notes.append("七视角未完成，"+str(exc))
    evidence = [r for r in view["records"] if r["id"] == target["id"] and r["kind"] != "bar"]
    fund = qe.lookthrough(view, target["id"]) if target["asset"] == "etf" else None
    return series, target, evidence, fund, comparison, rev, imported, notes


def prepare(root, a):
    demo = a.get("demo")
    check(type(demo) is bool, "需要选择模拟或个人模式")
    mode = "demo" if demo else a.get("mode","csv")
    check(mode in SOURCES and (mode == "demo") == demo, "数据来源与模式不符")
    sym, market, _ = resolve("900091.SH" if demo else a.get("q",""))
    zone, currency, default = quotes.MARKETS[market]
    if mode == "csv" and a.get("market_csv"):
        check(isinstance(a.get("benchmark"), str) and a["benchmark"].strip(),
              "已提供基准 CSV，请填写文件对应的市场基准代码，或移除基准文件")
    bench = "900099.SH" if demo else a.get("benchmark") or default or ""
    if bench == sym and not a.get("benchmark"):
        bench = ""
    sec = "900098.SH" if demo else a.get("sector","")
    bench, sec = (resolve(c)[0] if c else "" for c in (bench, sec))
    refs = [c for c in (sym, bench, sec) if c]
    check(len(set(refs)) == len(refs) and all(quotes.identity(c)[1] == market for c in refs),
          "标的、基准和行业参照要同市场且互不相同")
    now = datetime.now(quotes.UTC)
    requested = a.get("day") or (compare.DAY if demo else "")
    at = quotes.instant(a["at"]) if a.get("at") else now
    check(at <= now, "截止时间不能在未来")
    local_day = quotes.localday(market, at)
    if not requested and mode == "csv" and a.get("stock_csv"):
        values = csv.DictReader(StringIO(a["stock_csv"].lstrip("\ufeff")))
        last = max((date.fromisoformat(row["date"]) for row in values
                    if row.get("date") and row["date"] <= str(local_day)), default=None)
        if last and last < local_day:
            requested = str(last)
    day = date.fromisoformat(requested) if requested else quotes.cutoff(market, local_day, at)
    if not a.get("at") and requested:
        boundary = day + quotes.DAY
        midnight = datetime.combine(boundary, datetime.min.time(), tzinfo=quotes.zone(market,boundary))
        at = min(at, midnight if not calendar.covered(market, day.year) else midnight-timedelta(seconds=1))
    check(day <= quotes.localday(market, at), "截止时刻尚未到资料日")
    notes, evidence, captures = [], [], {}
    strict = a.get("strict", False)
    check(type(strict) is bool, "严格截点应为布尔值")
    if calendar.covered(market, day.year):
        ready = quotes.available(market, day)
        check(ready and ready <= at, "所选日休市或尚未到当地日线可用时刻")
    else:
        check(day < quotes.localday(market,at), "缺交易年表，不能提前使用当日收盘")
        check(mode == "csv","缺交易年表，只可用 CSV 回看，不能生成批次或联网判断")
        notes.append("年份未核定，仅按输入行复盘")
    asset = "etf" if sym in FUNDS else a.get("asset","stock")
    check(asset in ("stock","etf"), "请确认证券类型")
    fund = comparison = None
    basis = a.get("basis","split")
    check(basis in ("split","raw","total","qfq") and (basis!="qfq" or market=="CN"),"请核实市场与价格口径")
    imported = ""
    if mode in ("demo","quality"):
        series, ident, evidence, fund, comparison, rev, imported, extra = stored(
            root,a,day,at,strict,sym,bench,sec)
        check(ident["market"] == market and ident["symbol"] == sym, "批次身份不匹配")
        notes.extend(extra)
        asset, basis = ident["asset"], "adjusted-at-close"
    else:
        check(not strict, "CSV 或本次查询无历史采集凭证。严格模式请使用质量中心")
        if mode in ("live","kr_public"):
            check(a.get("online") is True, "请显式同意向行情源发送证券代码")
            check((market=="KR") == (mode=="kr_public"), "韩股联网须选择专用公开日线入口")
            basis = "qfq" if market == "CN" else "split"
        notes.append("本次取得的日线仅供重建，不能证明当时已采集。请核对复权、停牌和证券身份")
        series = []
        for code, key in zip((sym,bench,sec),("stock_csv","market_csv","sector_csv")):
            raw = a.get(key,"")
            if not code:
                check(not raw, "提供参照日线时请填写对应证券代码")
            if code and mode in ("live","kr_public"):
                try:
                    raw, meta = download(code,day)
                    captures[code] = {k:meta[k] for k in ("provider","response_sha256","fetched_at","kind")}
                    if code == sym and meta["kind"] == "ETF":
                        asset = "etf"
                except (ValueError,KeyError,IndexError,OSError,TypeError) as exc:
                    notes.append(code+" 采集失败，未用模拟行情代替。可改导入本地 CSV。"+type(exc).__name__)
                    raw = ""
            rows = read_csv(raw,day,code if mode=="csv" else None)
            series.append(contiguous(rows,day,market,notes,code))
        rev = quotes.digest([refs,series,captures])
    stock, index, industry = series
    for label, data, need in (("标的",stock,91),("基准",index,61),("行业",industry,61)):
        if len(data) < need:
            notes.append(f"{label}可用 {len(data)}/{need} 根，相关判断待核")
    return dict(symbol=sym, market=market, currency=currency, zone=zone, asset=asset,
                day=str(day), at=at.isoformat(), source=SOURCES[mode], basis=basis, mode=mode,
                benchmark=bench, sector=sec, comparison=comparison, series=series, notes=notes,
                evidence=evidence, fund=fund, captures=captures, revision=rev, imported=imported,
                strict=strict, demo=demo)
