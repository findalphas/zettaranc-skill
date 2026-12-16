"""将三份指定的外部研究文件转换为实验输入。只读本地文件，不下载或发布原始数据。"""
import csv
from collections import defaultdict, Counter
from datetime import date, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile


def build(folder):
    start, end = "2014-01-02", "2017-11-10"
    pool = {}
    with (folder / "universe.csv").open(encoding="utf-8-sig") as src:
        for d, members in list(csv.reader(src))[1:]:
            if d <= end:
                pool[d] = set(members.split(","))
    anchor = max(k for k in pool if k <= start)
    pool = {k: v for k, v in sorted(pool.items()) if k >= anchor}
    names = sorted(set.union(*pool.values()))
    # 带终止后缀的旧代码保留独立稳定 ID，无法直接核实的同名关系不拼接。
    tickers = {k: k.replace(".", "-") if re.fullmatch(r"[A-Z]+(\.[A-Z])?", k)
               else f"UNK{n:04d}" for n, k in enumerate(names)}
    assert len(set(tickers.values())) == len(names)
    etfs = dict(zip(["Technology", "Financials", "Utilities", "Energy", "Materials", "Real Estate",
                     "Industrials", "Consumer Staples", "Consumer Discretionary", "Health Care"],
                    "XLK XLF XLU XLE XLB XLRE XLI XLP XLY XLV".split()))
    etfs["Information Technology"] = "XLK"
    financial = defaultdict(list)
    with ZipFile(folder / "nyse.zip") as data:
        def records(name):
            return csv.DictReader(io.TextIOWrapper(data.open(name), encoding="latin1"))
        sector = {r["Ticker symbol"]: etfs.get(r["GICS Sector"], "") for r in records("securities.csv")}
        for r in records("fundamentals.csv"):
            if not r["Earnings Per Share"] or not r["Period Ending"]:
                continue
            ready = str(date.fromisoformat(r["Period Ending"]) + timedelta(days=180))
            profit, cfo = float(r["Net Income"]), float(r["Net Cash Flow-Operating"])
            financial[r["Ticker Symbol"]].append((ready, int(cfo >= profit > 0), float(r["Earnings Per Share"])))
        # 只在具有同期价格桥接数据时把历史 EPS 映射到同基准的价格空间。
        ref = {}
        for row in records("prices-split-adjusted.csv"):
            if row["date"] >= "2013-12-01":
                ref[row["symbol"], row["date"]] = float(row["close"])
    bars, bad = {}, 0
    with ZipFile(folder / "prices.zip") as z, (folder / "bars.csv").open("w", newline="", encoding="utf8") as dest:
        writer = csv.writer(dest, lineterminator="\n")
        writer.writerow(["date","symbol","open","high","low","close","volume"])
        codes = [(c,"Stocks") for c in tickers.values()] + [(c,"ETFs") for c in sorted(set(etfs.values())|{"SPY"})]
        for sym, category in codes:
            key = "Data/" + category + "/" + sym.lower() + ".us.txt"
            if key not in z.namelist() or not z.getinfo(key).file_size:
                continue
            rows = bars[sym] = {}
            with z.open(key) as src:
                for x in csv.DictReader(io.TextIOWrapper(src, encoding="ascii")):
                    d = x["Date"]
                    if not "2013-06-01" <= d <= end:
                        continue
                    o,h,l,c,v = [float(x[k]) for k in ("Open","High","Low","Close","Volume")]
                    if not 0 < l <= min(o,c) <= max(o,c) <= h or not v > 0 or d in rows:
                        bad += 1
                        continue
                    rows[d] = (c, v)
                    writer.writerow([d, sym+".US", o,h,l,c,v])
    previous, versions, current = {}, [], set()
    dates = sorted(bars["SPY"])
    changes = iter(pool.items())
    cut = next(changes, None)
    groups = Counter()
    for n,d in enumerate(dates):
        if d < start:
            continue
        changed = False
        while cut and cut[0] <= d:
            current = cut[1]
            changed = True
            cut = next(changes, None)
        if not changed and dates[n-1][:7] == d[:7]:
            continue
        # 分行业以此前 20 日平均成交额排序，仅代表交易活跃度。
        scores = defaultdict(list)
        for name in sorted(current):
            sym = tickers[name]
            values = [bars.get(sym, {}).get(t) for t in dates[n-20:n]]
            if all(values) and sector.get(name):
                scores[sector[name]].append((sum(c*v for c,v in values), name))
        leaders = {name for v in scores.values() for _,name in sorted(v, reverse=True)[:max(1,len(v)//5)]}
        ranked = {name for v in scores.values() for _,name in v}
        for name in names:
            if name not in current and name not in previous:
                continue
            sym = tickers[name]
            state = "reject" if name not in current else "unconfirmed" if sym.startswith("UNK") else "watch"
            label = sector.get(name, "")
            leader = int(name in leaders) if name in ranked else ""
            quality = fair = ""
            if state == "watch":
                lagged = max((r for r in financial[name] if r[0] <= d), default=None)
                if lagged and (date.fromisoformat(d)-date.fromisoformat(lagged[0])).days <= 370:
                    quality = lagged[1]
                    # 财报无真实首发时间，只允许进入显式的滞后敏感性实验。
                    price = ref.get((name,d))
                    if price and d in bars.get(sym,{}) and lagged[2] > 0:
                        fair = round(18*lagged[2]*bars[sym][d][0]/price, 6)
            key = (state,label,leader,quality,fair)
            if key == previous.get(name):
                continue
            versions.append(["H-"+sym, sym+".US","SPY.US", label+".US" if label else "",d,d,
                             state,leader,quality,fair,"历史重建，财报滞后假设"])
            groups[state] += 1
            previous[name] = key
    with (folder / "pool.csv").open("w",newline="",encoding="utf8") as dest:
        w = csv.writer(dest,lineterminator="\n")
        w.writerow("id symbol benchmark sector since known_on decision leader quality fair_value source".split())
        w.writerows(versions)
    def fingerprint(file):
        h = sha256()
        with (folder/file).open("rb") as src:
            for chunk in iter(lambda:src.read(1048576), b""):
                h.update(chunk)
        return h.hexdigest()
    return dict(snapshots=len(pool), names=len(names), unknown=sum(v.startswith("UNK") for v in tickers.values()),
                mapped=sum(bool(bars.get(v)) for v in tickers.values()), changes=dict(groups),
                rows=sum(map(len,bars.values())), invalid=bad,
                sha256={k:fingerprint(k) for k in ("universe.csv","prices.zip","nyse.zip","pool.csv","bars.csv")})


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    args = p.parse_args()
    out = args.directory.resolve()
    if any((out/f).exists() for f in ("bars.csv","pool.csv")):
        p.error("输出已存在，请换用新目录，保留原批次")
    print(json.dumps(build(out), ensure_ascii=False, indent=2))
