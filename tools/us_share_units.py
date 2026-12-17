"""派生美国 EPS 与价格同单位面板。只读固定原件，新目录输出。"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
from hashlib import sha256
import io
import json
from math import isclose, isfinite
from pathlib import Path
from zipfile import ZipFile

ORIGINAL = {
    "nyse.zip": "5ce7d8865ae4f3f143c97eefc8543ea195f66306074e5a4c2645860057527fe5",
    "bars.csv": "0fd45d1e5ede1731ade456a945f312a91f383679c05db787283a3365270742af",
    "pool.csv": "4b2ad603172bc78870790836db3dfea7dc69e0a1bccca7c3e73359d6ae82e3e1",
}
# 仅列出已逐条复核原始 EPS 和拆股生效日的组合。出处见 docs/us-share-units.md。
VERIFIED = {
    ("AAPL","2013-09-28"): (40.03, "2014-06-09", 7),
    ("NFLX","2013-12-31"): (1.93, "2015-07-15", 7),
    ("NFLX","2014-12-31"): (4.44, "2015-07-15", 7),
}


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def lookup(books, symbol, day):
    """财报期末最多回溯七个自然日，禁止向后找价格。"""
    d = date.fromisoformat(day)
    for i in range(8):
        key = (symbol, str(d-timedelta(days=i)))
        if key in books:
            return books[key]
    return None


def fair(symbol, period, eps, day, close, old, books):
    # 每对均为同日原收盘、拆股调整收盘。两日比值相除消去之后的共同调整。
    initial = lookup(books,symbol,period)
    snapshot = books.get((symbol,day))
    if not initial or not snapshot or not close:
        return "", "missing"
    raw, adjusted = snapshot
    if abs(old-round(18*eps*close/adjusted,6)) > 1e-6:
        raise ValueError("原面板估值无法还原")
    movement = (initial[0]/initial[1]) / (raw/adjusted)
    if isclose(movement,1,rel_tol=1e-5):
        multiple = 1
    else:
        proof = VERIFIED.get((symbol,period))
        if not proof or eps!=proof[0] or not (period<proof[1]<=day) or not isclose(
                movement,proof[2],rel_tol=1e-5):
            return "", "unconfirmed"
        multiple = proof[2]
    value = round(18*(eps/multiple)*close/raw,6)
    if not isfinite(value) or value<=0:
        raise ValueError("估值字段无效")
    return str(value), ("corrected" if abs(value-old)>1e-5 else "same")


def data(folder):
    filings = defaultdict(list)
    pairs = {}
    with ZipFile(folder/"nyse.zip") as z:
        def records(name):
            return csv.DictReader(io.TextIOWrapper(z.open(name),encoding="latin1"))
        needed = set()
        for r in records("fundamentals.csv"):
            if not r["Earnings Per Share"] or not r["Period Ending"]:
                continue
            period = date.fromisoformat(r["Period Ending"])
            symbol = r["Ticker Symbol"]
            filings[symbol].append((str(period+timedelta(days=180)),str(period),float(r["Earnings Per Share"])))
            for i in range(8):
                needed.add((symbol,str(period-timedelta(days=i))))
        with (folder/"pool.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["fair_value"]:
                    needed.add((r["symbol"][:-3],r["since"]))
        original = {}
        for r in records("prices.csv"):
            k = (r["symbol"],r["date"])
            if k in needed:
                original[k] = float(r["close"])
        for r in records("prices-split-adjusted.csv"):
            k = (r["symbol"],r["date"])
            if k in original and min(original[k],float(r["close"]))>0:
                pairs[k] = original[k],float(r["close"])
    with (folder/"bars.csv").open(encoding="utf8") as f:
        bars = {(r["symbol"][:-3],r["date"]):float(r["close"]) for r in csv.DictReader(f)
                if (r["symbol"][:-3],r["date"]) in needed}
    return filings, pairs, bars


def build(folder, output):
    if output.exists():
        raise ValueError("请选择全新的输出目录")
    for name,digest in ORIGINAL.items():
        if fingerprint(folder/name)!=digest:
            raise ValueError("不是指定的历史重建版本，请核对 "+name)
    filings, pairs, bars = data(folder)
    counts = Counter()
    symbols = defaultdict(set)
    examples = {}
    buf = io.StringIO()
    with (folder/"pool.csv").open(encoding="utf8") as f:
        reader = csv.DictReader(f)
        writer = csv.DictWriter(buf,reader.fieldnames,lineterminator="\n")
        writer.writeheader()
        for row in reader:
            if row["fair_value"]:
                sym, day = row["symbol"][:-3], row["since"]
                ready,period,eps = max(x for x in filings[sym] if x[0]<=day)
                if eps<=0 or (date.fromisoformat(day)-date.fromisoformat(ready)).days>370:
                    raise ValueError("估值期次不符")
                old = float(row["fair_value"])
                close = bars.get((sym,day))
                value,reason = fair(sym,period,eps,day,close,old,pairs)
                counts[reason]+=1
                symbols[reason].add(sym)
                row["fair_value"] = value
                row["source"] += "，股价单位复核"+("未通过" if not value else "通过")
                if sym in ("AAPL","NFLX") and reason=="corrected" and sym not in examples:
                    examples[sym] = dict(period=period,day=day,old=old,fair=float(value),close=close)
            writer.writerow(row)
    output.mkdir(parents=True)
    for name,content in [("pool.csv",buf.getvalue().encode()),("bars.csv",(folder/"bars.csv").read_bytes())]:
        with (output/name).open("xb") as f:
            f.write(content)
    report = dict(original=ORIGINAL,derived={k:fingerprint(output/k) for k in ("pool.csv","bars.csv")},
                  counts=dict(counts),symbols={k:len(v) for k,v in symbols.items()},examples=examples)
    with (output/"units.json").open("x",encoding="utf8",newline="\n") as f:
        json.dump(report,f,indent=2,sort_keys=True)
        f.write("\n")
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.folder,args.output),sort_keys=True))
