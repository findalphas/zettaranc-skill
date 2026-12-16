"""复核 V2.14 随标签固定的六地后续样本。默认只核对规则，不访问网络或个人目录。"""
import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import time

import public_markets as markets
import quotes

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT/"docs"/"forward-2027.json"
FIRST, SPLIT, END = "2026-01-01", "2027-01-01", "2027-12-31"


def definition():
    files = ["tools/public_markets.py", "tools/forward_study.py"] + [
        "zettaranc-research/scripts/"+x+".py" for x in ("cohort_data","engine","quotes","metrics")]
    return dict(version="2.14.0", registered="2026-12-16", warmup=FIRST, start=SPLIT, end=END,
                markets={k:list(v) for k,v in markets.SAMPLES.items()}, horizon=markets.HORIZON,
                buy_fee_bps=5, sell_fee_bps=5, slippage_bps_each_side=5,
                primary="D.spaced_pp", control="C.spaced_pp", diagnostic="D.paired_pp",
                incomplete="report separately", assumptions="prices assume fills, no taxes or dividends",
                rules={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in files})


def verify():
    saved = json.loads(PLAN.read_text("utf8"))
    markets.require(saved==definition(),"样本、规则或参数发生变化，请用 v2.14.0 标签独立复算")
    return markets.digest(saved)


def url(code, until):
    def ts(day):
        return int(datetime.combine(day, datetime.min.time(),tzinfo=timezone.utc).timestamp())
    begin = ts(date.fromisoformat(FIRST)-timedelta(days=1))
    end = ts(date.fromisoformat(until)+timedelta(days=1))
    return (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}"
            f"?period1={begin}&period2={end}&interval=1d")


def validate_time(until):
    # 至少留足一个完整 UTC 日，避免把当日尚在交易中的快照算成收盘。
    cutoff = datetime.now(timezone.utc).date()-timedelta(days=2)
    markets.require(date.fromisoformat(until).isoformat()==until and SPLIT<=until<=min(END,str(cutoff)),
                    "未到可复核日期。仅允许完整结束至少一个 UTC 日的 2027 年区间")


def receive(folder, until):
    validate_time(until)
    folder.mkdir(exist_ok=False,parents=True)
    token=quotes.AUTOMATIC_LIVE.set("query1.finance.yahoo.com")
    try:
        for region, tickers in markets.SAMPLES.items():
            for code in tickers:
                link=url(code,until)
                raw=quotes.fetch(link)
                record=dict(url=link,sha256=sha256(raw).hexdigest(),until=until,
                            received=datetime.now(timezone.utc).isoformat())
                markets.parse(raw,region,code,first=FIRST,end=until)
                (folder/(code+".json")).write_bytes(raw)
                (folder/(code+".info")).write_text(json.dumps(record),encoding="utf8")
                time.sleep(1)
    finally:
        quotes.AUTOMATIC_LIVE.reset(token)


def replay(folder, until, lock):
    validate_time(until)
    markets.require(lock==verify(),"试验指纹不符")
    summaries, origins, events = {}, {}, []
    for region, tickers in markets.SAMPLES.items():
        batch = {}
        for symbol in tickers:
            meta=json.loads((folder/(symbol+".info")).read_text("utf8"))
            raw=(folder/(symbol+".json")).read_bytes()
            markets.require(meta["sha256"]==sha256(raw).hexdigest() and meta["until"]==until
                            and meta["url"]==url(symbol,until), "输入日期、来源或指纹不符")
            collected=quotes.instant(meta["received"])
            markets.require(date.fromisoformat(until)+timedelta(days=2)<=collected.astimezone(timezone.utc).date()
                            and collected<=datetime.now(timezone.utc), "采集时点不合理")
            values=markets.parse(raw,region,symbol,first=FIRST,end=until)
            markets.require(values["dates"] and values["dates"][0]<SPLIT,"缺预热期")
            origins[symbol]=meta
            values["source"]=dict(normalized_sha256=markets.digest(values))
            batch[symbol]=values
        stats, paths=markets.calculate(region,batch,start=SPLIT,split=SPLIT,end=until)
        stats.pop("train")
        stats["end_dates"]={k:max(v["prices"],default=None) for k,v in batch.items()}
        summaries[region]=stats
        events.extend(paths)
    return dict(plan=lock,until=until,whole_period_requested=until==END,markets=summaries,
                sources=origins,events=events,comment="固定名单后续价格复核。缺价、退市或无交易状态时，不保证成交。")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path)
    cli.add_argument("--through")
    cli.add_argument("--fetch",action="store_true")
    cli.add_argument("--out",type=Path)
    args=cli.parse_args()
    try:
        lock=verify()
        if not any(vars(args).values()):
            print("六地规则与样本已核对",lock,"留出区间",SPLIT,END)
            return
        markets.require(args.folder and args.through and args.out,"请提供目录、截至日期、输出文件")
        markets.require(not args.out.exists(),"输出文件已存在")
        if args.fetch:
            receive(args.folder,args.through)
        result=replay(args.folder,args.through,lock)
        with args.out.open("x",encoding="utf8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
        print(args.through,"复核完毕，已列出各地可用、缺失及未到期样本。")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        cli.error(str(exc))


if __name__=="__main__":
    main()
