"""六地固定样本复核。联网仅在显式指定 --fetch 时执行，原件和导出留在本机。"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean, median
import sys
import time
from urllib.request import Request, urlopen

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zettaranc-research/scripts"))
from cohort_data import features

# 首项均为当地市场参照。名单在计算前指定，非当年登记的真实候选池。
SAMPLES = {
    "CN": ("510300.SS", "603986.SS", "002371.SZ", "600584.SS", "002049.SZ", "300782.SZ"),
    "US": ("SPY", "MU", "NVDA", "INTC", "AMD", "AMAT"),
    "HK": ("2800.HK", "0981.HK", "1347.HK", "0700.HK", "1810.HK", "2382.HK"),
    "TW": ("0050.TW", "2330.TW", "2408.TW", "2344.TW", "2454.TW", "2303.TW"),
    "JP": ("1306.T", "8035.T", "6857.T", "6723.T", "4063.T", "6920.T"),
    "KR": ("069500.KS", "000660.KS", "005930.KS", "042700.KS", "009150.KS", "000990.KS"),
}
ZONES = {
    "CN": ("CNY", "Asia/Shanghai", 8), "US": ("USD", "America/New_York", -5),
    "HK": ("HKD", "Asia/Hong_Kong", 8), "TW": ("TWD", "Asia/Taipei", 8),
    "JP": ("JPY", "Asia/Tokyo", 9), "KR": ("KRW", "Asia/Seoul", 9),
}
FIRST, START, SPLIT, END = "2022-01-01", "2023-01-01", "2025-01-01", "2026-09-30"
FIELDS = ("open", "high", "low", "close", "volume")
MAX_BYTES = 2_000_000
HORIZON = 20


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def endpoint(symbol, rolling=False):
    require(any(symbol in codes for codes in SAMPLES.values()), "代码不在批准的固定样本中")
    # 旧批次为采集日滚动五年，重取时固定日期，避免窗口随年滚动丢失预热期。
    params = "interval=1d&range=5y" if rolling else "period1=1640908800&period2=1790812800&interval=1d"
    return "https://query1.finance.yahoo.com/v8/finance/chart/" + symbol + "?" + params


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def session(ts, region, first=FIRST, end=END):
    # 仅用于日线的当地交易日期。美股常规开盘 13:30 或 14:30 UTC，两者在当地同日。
    require(type(ts) is int and 0 < ts < 4102444800, "日线时间异常")
    day = datetime.fromtimestamp(ts, timezone(timedelta(hours=ZONES[region][2]))).date().isoformat()
    if region == "US" and first <= day <= end:
        utc = datetime.fromtimestamp(ts, timezone.utc)
        require(utc.hour in (13, 14) and utc.minute == 30, "美股日线锚点不明")
    return day


def parse(raw, region, symbol, *, first=FIRST, end=END):
    require(symbol in SAMPLES[region] and len(raw) <= MAX_BYTES, "代码或文件长度不符")
    data = json.loads(raw)["chart"]
    require(not data.get("error") and len(data["result"]) == 1, "行情错误或结果非唯一")
    item = data["result"][0]
    meta = item["meta"]
    require(meta["symbol"] == symbol and meta["dataGranularity"] == "1d"
            and (meta["currency"], meta["exchangeTimezoneName"]) == ZONES[region][:2],
            "证券、周期、币种或交易所时区不符")
    timestamps = item["timestamp"]
    q = item["indicators"]["quote"][0]
    require(all(len(q[k]) == len(timestamps) for k in FIELDS), "行情数组长度不一致")
    prices, dropped, dates = {}, Counter(), []
    for i, ts in enumerate(timestamps):
        # 跳过本次研究区间外的实时末行，不能影响历史区间。
        d = session(ts, region, first, end)
        if not first <= d <= end:
            continue
        require(not dates or dates[-1] < d, "日期重复或逆序")
        dates.append(d)
        values = tuple(q[k][i] for k in FIELDS)
        if any(x is None for x in values):
            dropped["null"] += 1
            continue
        require(all(type(x) in (int, float) and math.isfinite(x) for x in values), "非有限数字")
        o, h, low, close, v = values
        if not 0 < low <= min(o, close) <= max(o, close) <= h or v <= 0:
            dropped["invalid"] += 1
            continue
        prices[d] = dict(date=d, o=o, h=h, l=low, c=close, v=v, amv=None, breadth=None,
                         turnover=None, status="", late=False)
    return dict(prices=prices, dates=dates, dropped=dict(dropped))


def fetch(folder, regions):
    folder.mkdir(parents=True, exist_ok=True)
    for region in regions:
        for key in SAMPLES[region]:
            target, note = folder / (key + ".json"), folder / (key + ".info")
            if target.exists() or note.exists():
                read(folder, region, key)
                continue
            url = endpoint(key)
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=25) as reply:
                require(reply.geturl() == url, "行情源发生跳转")
                raw = reply.read(MAX_BYTES + 1)
                http_date = reply.headers.get("Date")
            received = datetime.now(timezone.utc).isoformat(timespec="seconds")
            parse(raw, region, key)
            with target.open("xb") as f:
                f.write(raw)
            with note.open("x", encoding="utf-8") as f:
                json.dump([received, http_date, url, sha256(raw).hexdigest()], f)
            time.sleep(1)


def read(folder, region, symbol):
    target, note = folder / (symbol + ".json"), folder / (symbol + ".info")
    require(target.stat().st_size <= MAX_BYTES and note.stat().st_size <= 4096, "资料文件过大")
    received, stamp, url, checksum = json.loads(note.read_text("utf-8"))
    require(datetime.fromisoformat(received).utcoffset() == timedelta(0), "采集时刻应使用 UTC")
    raw = target.read_bytes()
    require(url in (endpoint(symbol), endpoint(symbol, True)) and checksum == sha256(raw).hexdigest(), "地址或来源指纹不符")
    batch = parse(raw, region, symbol)
    dates = batch["dates"]
    require(dates and dates[0] < "2022-01-15" and dates[-1] >= "2026-09-23" and len(dates) > 1000,
            "五年窗口已经滚动或输入不足，请用原始封存版本")
    batch["source"] = dict(symbol=symbol, url=url, received_utc=received, http_date=stamp,
                           raw_sha256=checksum, normalized_sha256=digest(batch),
                           first=dates[0], last=dates[-1], rows=len(batch["prices"]),
                           dropped=batch["dropped"], publication_time=None, trade_flags=None)
    return batch


def net(prices, bps):
    """同一完整窗口，双边费用和滑点各占单边摩擦的一半。"""
    half = bps / 20_000
    return 100 * (prices[-1]["o"] / prices[0]["o"] * ((1-half)/(1+half))**2 - 1)


def evaluate_window(stock, benchmark, sessions, horizon=HORIZON):
    if len(sessions) < horizon + 1:
        return {"state": "immature"}
    require(len(sessions) == horizon + 1, "窗口长度不符")
    if any(d not in stock or d not in benchmark for d in sessions):
        return {"state": "incomplete"}
    individual = [stock[d] for d in sessions]
    control = [benchmark[d] for d in sessions]
    return dict(state="assumed", net_pct=net(individual, 10), matched_pct=net(control, 10),
                stress_pct=net(individual, 30), start=sessions[0], end=sessions[-1])


def summarize(rows):
    """仅做逐信号等权对照。路径不全的事件单独记数，均值只代表已观察子集。"""
    observed = [row for row in rows if row["state"] == "assumed"]
    stats = dict(signals=len(rows), observed=len(observed), confirmed=0,
                 immature=sum(r["state"] == "immature" for r in rows),
                 incomplete=sum(r["state"] == "incomplete" for r in rows),
                 losses=sum(r["net_pct"] < 0 for r in observed))
    require(sum(stats[k] for k in ("observed", "immature", "incomplete")) == len(rows), "未知状态")
    over = [r["net_pct"]-r["matched_pct"] for r in observed]
    # 次序预先按信号日锁定。即使后来缺价也不挪用已保留的窗口。
    kept = [r for r in observed if r["first_in_window"]]
    stats.update(mean_pct=mean(r["net_pct"] for r in observed) if observed else None,
                 stress_pct=mean(r["stress_pct"] for r in observed) if observed else None,
                 paired_pp=mean(over) if over else None, median_paired_pp=median(over) if over else None,
                 spaced=len(kept), spaced_pp=mean(r["net_pct"]-r["matched_pct"] for r in kept) if kept else None)
    return stats


def calculate(region, batches, *, start=START, split=SPLIT, end=END):
    keys = SAMPLES[region]
    # 按所有证券的日期并集对齐，不能因为对照基金缺一日就自动跳过该日。
    calendar = sorted(set(d for key in keys for d in batches[key]["dates"]))
    prices = {key: batches[key]["prices"] for key in keys}
    control = prices[keys[0]]
    ref = features(control, calendar, region)
    features_by_key = {key: features(prices[key], calendar, region, ref) for key in keys[1:]}
    output = {}
    archive = []
    for part in ("train", "test"):
        days = [d for d in calendar if start <= d <= end and (d < split) == (part == "train")]
        counts = Counter()
        records = {"C": [], "D": []}
        for key in keys[1:]:
            next_signal = {"C": 0, "D": 0}
            for i, d in enumerate(days):
                feat = features_by_key[key].get(d)
                if not feat or feat["j"] is None:
                    counts["unavailable"] += 1
                    continue
                if feat["j"] >= 13:
                    counts["not_low"] += 1
                    continue
                window = evaluate_window(prices[key], control, days[i+1:i+HORIZON+2])
                for g in ("C", "D"):
                    if g == "D" and not feat["b1"]:
                        continue
                    keep = i >= next_signal[g]
                    if keep:
                        next_signal[g] = i + HORIZON + 1
                    event = dict(region=region, symbol=key, group=g, split=part, signal_day=d,
                                 first_in_window=keep, **window)
                    records[g].append(event)
                    archive.append(event)
        total = len(days) * (len(keys)-1)
        require(counts["unavailable"] + counts["not_low"] + len(records["C"]) == total, "日数不符")
        output[part] = dict(sessions=len(days), candidates=total, missing=counts["unavailable"],
                            not_low=counts["not_low"], C=summarize(records["C"]), D=summarize(records["D"]))
    output["raw_dates"] = len(calendar)
    output["rows"] = sum(len(p) for p in prices.values())
    output["no_valid_bar"] = len(calendar)*len(keys) - output["rows"]
    output["batch"] = digest({k: batches[k]["source"]["normalized_sha256"] for k in keys})
    return output, archive


def export_to(dest, batches, report, events):
    # 独立导出目录，防止覆盖曾用于复核的资料。
    dest.mkdir(parents=True, exist_ok=False)
    sources = []
    for symbol, batch in batches.items():
        sources.append(batch["source"])
        with (dest/(symbol + ".csv")).open("x", encoding="utf8", newline="") as f:
            out = csv.writer(f, lineterminator="\n")
            out.writerow(("date", *FIELDS))
            for d, p in sorted(batch["prices"].items()):
                out.writerow([d] + [p[k] for k in ("o", "h", "l", "c", "v")])
    for name, data in (("sources", sources), ("summary", report), ("events", events)):
        with (dest/(name+".json")).open("x", encoding="utf8") as out:
            json.dump(data, out, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def alternate_sse(folder, batches):
    """保留基线，将三只证券在指定区间的日线整段换为上交所，独立重算。"""
    from public_exchanges import SSE, parse_sse
    revised = dict(batches)
    for code in SSE:
        key = code+".SS"
        regular = batches[key]
        exchange = parse_sse((folder/(code+".sse")).read_bytes(), code)
        require(exchange and min(exchange) <= "2025-01-10" and max(exchange) >= "2026-09-23",
                "上交所窗口已滚动，不足以替代整个留出段")
        rows = {day: v for day, v in regular["prices"].items() if day < SPLIT}
        for day, value in exchange.items():
            rows[day] = dict(**value, date=day, amv=None, breadth=None, turnover=None, status="", late=False)
        revised[key] = dict(prices=rows, dates=sorted(set(d for d in regular["dates"] if d < SPLIT) | set(exchange)),
                            source=dict(normalized_sha256=digest(rows)))
    return calculate("CN", revised)


def run(folder, regions, exchanges=False, download=False, export=None):
    import public_exchanges as px
    require(regions and set(regions) <= set(SAMPLES), "未知市场")
    if exchanges:
        require({"CN", "JP"} & set(regions), "直接对照仅支持沪市和东京")
    if download:
        fetch(folder, regions)
        if exchanges:
            for name, url, limit in px.exchange_requests(regions):
                path = folder/name
                if path.exists():
                    continue
                with urlopen(Request(url, headers={"User-Agent":"Mozilla/5.0"}), timeout=90) as reply:
                    require(reply.geturl() == url, "交易所源发生跳转")
                    raw = reply.read(limit+1)
                require(len(raw) <= limit, "交易所原件异常大")
                with path.open("xb") as f:
                    f.write(raw)
                time.sleep(1)
    batches = {key:read(folder, region, key) for region in regions for key in SAMPLES[region]}
    report, ledger = {}, []
    for region in regions:
        report[region], signals = calculate(region, batches)
        ledger.extend(signals)
    evidence = {k:sha256(path.read_bytes()).hexdigest() for k, path in (
        ("public_markets", Path(__file__)), ("public_exchanges", Path(px.__file__)),
        ("cohort_data", ROOT/"zettaranc-research/scripts/cohort_data.py"),
        ("engine", ROOT/"zettaranc-research/scripts/engine.py"))}
    audit = {}
    if exchanges:
        audit = px.verify_sources(folder, batches, regions, SAMPLES)
        if "CN" in regions:
            report["CN_SSE"], additional = alternate_sse(folder, batches)
            ledger.extend(dict(row, region="CN_SSE") for row in additional)
    result = dict(summary=report, exchanges=audit, scripts=evidence,
                  event_hash=digest(ledger), summary_hash=digest(report),
                  mode="固定样本的事后逐信号观察，缺交易状态，无已确认成交，不能用作组合收益")
    if export:
        export_to(export, batches, result, ledger)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="独立原件目录，建议放在 local 下")
    cli.add_argument("--fetch", action="store_true", help="确认有权联网取得并在本地保存这些资料")
    cli.add_argument("--region", choices=tuple(SAMPLES), help="仅处理指定市场，否则默认六地")
    cli.add_argument("--exchanges", action="store_true", help="附加上交所与东京抽查，东京自动抽查需要 PyMuPDF")
    cli.add_argument("--export", type=Path, help="新目录，保存 CSV、来源、汇总与逐事件记录")
    cli.add_argument("--expect", help="与既有 summary_hash 对照，不符时返回非零")
    args = cli.parse_args()
    try:
        regions = [args.region] if args.region else list(SAMPLES)
        result = run(args.folder, regions, args.exchanges, args.fetch, args.export)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
        require(not args.expect or args.expect == result["summary_hash"], "复算摘要不一致，请核对来源和日期")
    except (KeyError, ValueError, TypeError, OSError, IndexError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
