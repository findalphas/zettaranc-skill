"""按交易所截点取收盘行情。--offline、--snapshot 与 --strict 均不联网。"""
import argparse
import csv
from datetime import date, datetime, time
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from hashlib import sha256
from http.client import HTTPException
from urllib.error import HTTPError

sys.dont_write_bytecode = True
import trading_calendar
from quote_identity import check_columns, check_symbol
from quotes import (AUTOMATIC_LIVE, DAY, UTC, MARKETS, MarketUnavailable, available,
                    compare, cutoff, download, identity, instant, prices, read, save,
                    tencent, weekly, zone)
from analyze import VERSION, add_review_options, analyze, make_parser, render

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT.parent/"local"/"market"
HEADER = "date open high low close volume".split()


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    add_review_options(p)
    p.add_argument("symbol", help="例如 601138.SH、0700.HK、DRAM.US")
    p.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    p.add_argument("--as-of", type=date.fromisoformat, required=True, help="交易所当地日期")
    p.add_argument("--at", help="带时区的最迟可见时刻")
    p.add_argument("--benchmark")
    p.add_argument("--sector")
    p.add_argument("--basis", choices=["total","split","qfq"], default="total")
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--snapshot", type=Path, help="固定 SHA-256 文件名的本地快照")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--strict", action="store_true", help="只允许截点前实际采到的快照")
    p.add_argument("--suspended", type=date.fromisoformat, action="append", default=[])
    p.add_argument("--turnover","--features", type=Path, help="换手、双线及筹码 CSV，必须含 date 和 observed_at")
    p.add_argument("--out", type=Path, help="全新的导出目录")
    p.add_argument("--format", choices=["md","json"], default="md")
    p.add_argument("--fetch-only", action="store_true")
    for field in "entry shares days cost stop budget fee book".split():
        p.add_argument("--"+field)
    p.add_argument("--matched-basis", action="store_true", help="已核成本和止损的复权与币种")
    return p


def universe(args):
    target, region, _ = identity(args.symbol)
    default = MARKETS[region][2]
    if region == "KR" and not args.benchmark:
        raise ValueError("韩国股票池须明确提供同市场基准及本地 CSV")
    if default == target:
        default = {"CN":"510500.SH","HK":"2828.HK","US":"VTI.US"}[region]
    roles = dict(stock=target, market=identity(args.benchmark or default)[0])
    if args.sector:
        roles["sector"] = identity(args.sector)[0]
    if len(set(roles.values())) != len(roles) or any(identity(s)[1]!=region for s in roles.values()):
        raise ValueError("标的、宽基和板块须同市场且互不重复")
    return region, roles


def get_bundle(args, roles, end, at):
    if identity(roles["stock"])[1] == "KR":
        raise ValueError("韩国行情仅支持本地 CSV，请在工作台股票池导入或使用 manifest 复盘")
    use_qfq = args.basis == "qfq"
    provider = "腾讯行情" if use_qfq else "Yahoo Finance"
    folder = args.cache/(("qfq_" if use_qfq else "")+"_".join(roles.values()))
    offline = args.offline or args.strict or args.snapshot
    candidates = [args.snapshot] if args.snapshot else list(folder.glob("*.json"))
    previous = path = None
    for f in candidates:
        item = read(f)
        if any(r.get("provider","Yahoo Finance") != provider for r in item["series"].values()):
            raise ValueError("复权口径与快照来源不符")
        if item["roles"] != roles or {k:v["symbol"] for k,v in item["series"].items()} != roles:
            raise ValueError("快照与指定标的或基准不符")
        if args.strict and any(instant(r["fetched_at"])>at for r in item["series"].values()):
            continue
        if offline and item["start"] > str(end):
            continue
        rank = (min(str(end),item["end"]), item["observed_at"])
        if previous is None or rank > (min(str(end),previous["end"]), previous["observed_at"]):
            previous, path = item, f
    if offline:
        if previous is None:
            raise ValueError("没有合格的本地快照，严格模式要求各序列在截点之前已采集")
        return previous, path
    start = end - (840 if use_qfq else 2192)*DAY
    with ThreadPoolExecutor(len(roles)) as pool:
        # 每个下载线程继承本次任务已获准的域名。只把下载阶段的连接错误交给重试机制。
        tasks = {k:pool.submit(copy_context().run,tencent if use_qfq else download,s,start,end)
                 for k,s in roles.items()}
        try:
            series = {k:v.result() for k,v in tasks.items()}
        except (HTTPError, PermissionError, FileNotFoundError):
            raise
        except (OSError, HTTPException) as exc:
            if AUTOMATIC_LIVE.get():
                raise MarketUnavailable from exc
            raise
    payload = dict(schema=1, roles=roles, start=str(start), end=str(end), series=series,
                   observed_at=max(v["fetched_at"] for v in series.values()),
                   prior=path.stem if previous else None,
                   revisions=compare(previous["series"],series) if previous else {})
    return payload, save(folder, payload)


def add_features(path, rows, at, region, symbol=None):
    raw = path.read_bytes()
    data = {}
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    check_columns(reader.fieldnames)
    columns = [k for k in ("turnover","white","yellow","needle","chip_low","chip_high","holders")
               if k in (reader.fieldnames or [])]
    if not columns or not {"date","observed_at"} <= set(reader.fieldnames):
        raise ValueError("辅助数据缺 date、observed_at 或有效指标列")
    excluded = 0
    for r in reader:
        day = date.fromisoformat(r["date"])
        seen = instant(r["observed_at"])
        day_end = datetime.combine(day,time.max,tzinfo=zone(region,day))
        if seen > min(at,day_end) or str(day) > rows[-1][0]:
            excluded += 1
            continue
        check_symbol(r, symbol, reader.line_num)
        if str(day) in data:
            raise ValueError("辅助数据日期重复")
        data[str(day)] = [float(r[k]) if r[k] else None for k in columns]
    for row in rows:
        row.extend(data.get(row[0],[None]*len(columns)))
    return sha256(raw).hexdigest(),columns,excluded


def inspect(args, now):
    region, roles = universe(args)
    if args.as_of.year < 2014 or args.as_of.year > 2100:
        raise ValueError("支持 2014 至 2100 年的请求日期，休市表覆盖年份请查询 trading_calendar.py")
    at = min(instant(args.at) if args.at else now, now,
             datetime.combine(args.as_of, time.max, tzinfo=zone(region,args.as_of)))
    end = cutoff(region, args.as_of, at)
    horizon = min(args.as_of, at.astimezone(zone(region, at.date())).date())
    if args.strict and trading_calendar.warning(region, end, horizon):
        raise ValueError("严格模式拒绝未经核定的截止日，" + trading_calendar.warning(region, end, horizon))
    payload, path = get_bundle(args, roles, end, at)
    if not (args.at or args.snapshot or args.offline or args.strict):
        at = min(max(at, instant(payload["observed_at"])),
                 datetime.combine(args.as_of, time.max, tzinfo=zone(region,args.as_of)))
    series = payload["series"]
    tables = {k:prices(v,end,args.basis) for k,v in series.items()}
    stock = tables["stock"]
    meta = series["stock"]
    audit = dict(version=VERSION, snapshot=path.name, as_of=str(args.as_of), at=at.isoformat(),
                 expected=str(end), basis=args.basis, observed_at=payload["observed_at"],
                 strict=args.strict, prior=payload["prior"], series={}, warnings=[], blocked=[],
                 calendar=trading_calendar.identity())
    warn, blocked = audit["warnings"], audit["blocked"]
    if instant(payload["observed_at"]) > at:
        warn.append("截点后采集，仅供回算，包含后续复权或修订的可能")
    first = date.fromisoformat(min(rows[0][0] for rows in tables.values()))
    calendar_warning = trading_calendar.warning(region, first, horizon)
    if calendar_warning:
        warn.append(calendar_warning)
    if str(end) != str(args.as_of):
        warn.append("已按休市或收盘可见时间回退")
    if meta["kind"] == "ETF":
        warn.append("ETF 仅分析基金价格，需另查持仓权重、折溢价与跟踪偏差")
    mark = {row[0] for row in tables["market"]}
    days = {row[0] for row in stock}
    suspended = {str(d) for d in args.suspended}
    if not suspended <= mark-days or any(d < stock[0][0] for d in suspended):
        raise ValueError("停牌标注应是宽基交易且标的缺行的日期")
    audit["suspended_by_user"] = sorted(suspended)
    expected = set(mark)
    day = first
    while day <= end:
        if trading_calendar.covered(region, day.year) and available(region,day):
            expected.add(str(day))
        day += DAY
    for k, rows in tables.items():
        info = series[k]
        info.setdefault("provider","Yahoo Finance")
        info.setdefault("volume_unit","股或份")
        found = {r[0] for r in rows}
        if any(not available(region, date.fromisoformat(d)) for d in found):
            raise ValueError(info["symbol"]+" 行情与当前休市表冲突，请核对快照和日历版本")
        missing = sorted(d for d in expected-found if d >= rows[0][0])
        recent = sorted(expected)[-21:]
        rejected = [d for d,v in info["skipped"].items() if d <= str(end) and "异常" in v]
        if rejected:
            warn.append(f"{info['symbol']} 隔离 {len(rejected)} 条异常价量，最近一次 {max(rejected)}")
            if max(rejected) >= recent[0]:
                blocked.append(info["symbol"]+" 近期价格异常，等待独立数据复核")
        if rows[-1][0] != str(end):
            blocked.append(info["symbol"]+" 最后日 "+rows[-1][0]+"，疑似停牌、休市或数据滞后")
        if any(d in recent for d in missing) or (found-mark).intersection(sorted(found)[-21:]):
            blocked.append(info["symbol"]+" 近期日历不齐，暂停信号与持仓判断")
        if len(rows) < (91 if k=="stock" else 61):
            blocked.append(info["symbol"]+" 历史不足")
        if missing:
            warn.append(f"{info['symbol']} 缺 {len(missing)} 个交易日，未补值，历史比较需复核")
        revisions = payload["revisions"].get(k,{})
        changes = {field:sorted(d for d in dates if d <= str(end)) for field,dates in revisions.items()}
        if any(changes.values()):
            warn.append(info["symbol"]+" 与前一快照的重叠期有变动，请核对修订或复权")
        audit["series"][k] = dict({key:info[key] for key in
            ("symbol","name","currency","timezone","kind","url","response_sha256","fetched_at","provider","volume_unit")},
            first=rows[0][0], last=rows[-1][0], count=len(rows), missing=missing,
            skipped={k:v for k,v in info["skipped"].items() if k <= str(end)},
            changes=changes, visible_after=available(region,date.fromisoformat(rows[-1][0])).isoformat())
    audit["features"] = []
    if args.turnover:
        fingerprint,columns,excluded = add_features(args.turnover,stock,at,region,meta["symbol"])
        audit.update(turnover_sha256=fingerprint,features=columns,excluded=excluded)
        if excluded:
            warn.append(f"按交易所当地日末及请求截点排除 {excluded} 条迟到或未来辅助数据")
    if "turnover" not in audit["features"] or stock[-1][len(HEADER)] is None:
        warn.append("末日缺换手率，未用成交量代填")
    gaps = set(audit["series"]["stock"]["missing"]) | set(audit["series"]["stock"]["skipped"])
    tables["weekly"] = weekly(stock,end,region,gaps)
    audit["weeks"] = len(tables["weekly"])
    return audit, tables, region


def execute(args, now):
    if args.out and args.out.exists():
        raise ValueError("--out 目录已存在，请使用新目录")
    if args.replay<0:
        raise ValueError("回放根数不可为负")
    if (args.cost or args.stop) and not args.matched_basis:
        raise ValueError("先确认成本、防线与行情同币种同复权，再加 --matched-basis")
    audit, tables, region = inspect(args,now)
    stock = audit["series"]["stock"]
    report = None
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        for key, rows in tables.items():
            with (temp/(key+".csv")).open("w",encoding="utf-8",newline="") as fp:
                writer = csv.writer(fp)
                writer.writerow(HEADER+(audit["features"] if key=="stock" else []))
                writer.writerows(rows)
        audit["csv_sha256"] = {p.stem:sha256(p.read_bytes()).hexdigest() for p in temp.glob("*.csv")}
        if args.turnover:
            from engine import load_bars
            load_bars(temp/"stock.csv",date.fromisoformat(audit["expected"]))
        if not audit["blocked"] and not args.fetch_only:
            cli = [str(temp/"stock.csv"),"--market",str(temp/"market.csv"),
                   "--as-of",audit["expected"],"--name",stock["symbol"]+" "+stock["name"],
                   "--mode","cn" if region=="CN" else "other",
                   "--source",f"{stock['provider']} · {stock['currency']} · {args.basis} · {audit['snapshot']}"]
            if "sector" in tables:
                cli.extend(["--sector",str(temp/"sector.csv")])
            for k in "entry shares days cost stop budget fee book".split():
                if getattr(args,k) is not None:
                    cli.extend(["--"+k,getattr(args,k)])
            opts = make_parser().parse_args(cli)
            opts.profile,opts.compare,opts.replay = args.profile,args.compare,args.replay
            opts.term = args.term
            opts.strict_notes = args.strict or args.strict_notes
            opts.symbol,opts.kind,opts.basis = stock["symbol"],stock["kind"],args.basis
            opts.casebook,opts.case_limit = args.casebook,args.case_limit
            opts.exclude_id,opts.independent_dates = args.exclude_id,args.independent_dates
            opts.case_at = audit["at"] if args.strict and args.casebook else None
            opts.data_warnings = audit["warnings"]
            report = analyze(opts)
        lines = [f"## {stock['symbol']}　{stock['name']} · {stock['kind']}",
                 f"请求 {args.as_of}　应到 {audit['expected']}　{stock['timezone']}　{stock['currency']}　{args.basis}　{stock['provider']}　量单位 {stock['volume_unit']}",
                 f"截点 {audit['at']}　采集 {audit['observed_at']}　周线 {audit['weeks']} 根",
                 "快照 `"+audit["snapshot"]+"`"]
        for k,s in audit["series"].items():
            lines.append(f"{k}　[{s['symbol']}]({s['url']})　{s['first']} 至 {s['last']}　{s['count']} 根")
        if audit["blocked"]:
            lines.append("**只展示数据，暂停判断**")
        lines.extend("- "+v for v in audit["blocked"]+audit["warnings"])
        output = dict(audit=audit, research=report)
        def markdown(root):
            prefix = Path(os.path.relpath(ROOT,root)).as_posix()+"/" if root.drive==ROOT.drive else ROOT.as_uri()+"/"
            return "\n\n".join(lines)+"\n\n"+(render(report,prefix) if report else "")
        if args.out:
            args.out.mkdir(parents=True)
            if args.replay and report:
                (args.out/"replay.json").write_text(json.dumps(report["review"],ensure_ascii=False,
                                                              indent=2,allow_nan=False),encoding="utf8")
            for p in temp.glob("*.csv"):
                (args.out/p.name).write_bytes(p.read_bytes())
            if report and "cross_cases" in report:
                (args.out/"cross-cases.json").write_text(json.dumps(report["cross_cases"],ensure_ascii=False,
                                                                   indent=2,allow_nan=False),encoding="utf8")
            (args.out/"report.md").write_text(markdown(args.out.resolve()),encoding="utf8")
            (args.out/"audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
        return json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False) if args.format=="json" else markdown(Path.cwd())


if __name__=="__main__":
    p = parser()
    try:
        print(execute(p.parse_args(), datetime.now(UTC)))
    except (ValueError,OSError,KeyError,TypeError,IndexError,OverflowError,AttributeError) as exc:
        p.error(f"{exc}。联网失败可用 --offline 查看已有快照，或用 analyze.py 读取 CSV")
