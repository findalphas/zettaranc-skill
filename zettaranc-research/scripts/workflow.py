"""一条命令完成当日收盘复盘、离线重放或周月汇总。"""
import argparse
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from casebook import VERSION, check, encoded, iso, sha
from daily_data import INPUT_ERRORS, explanation, history_rows, path, series, universe
from daily_evidence import attach
from daily_report import render
from ledger import fields
from portfolio import DEMO, SKILL, evaluate, guarded, read, serialize
from portfolio_risk import series_context
from quotes import AUTOMATIC_LIVE, ScopeError, UTC, instant
from scan import inspect_series
from tracking import compare, period
import report_evidence as evidence


class Duplicate(ValueError):
    pass


def destination(root, key):
    guarded(root)
    dest = root / key
    guarded(dest)
    if dest.exists():
        raise Duplicate("归档已存在，保留原判断，请使用新的输出根目录")
    return dest


def save(dest, report, markdown, snapshot=None):
    report["evidence_lock"]["markdown_sha256"] = sha(markdown.encode("utf8"))
    raw = serialize(report)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".review-") as tmp:
        stage = Path(tmp) / "daily"
        stage.mkdir()
        if snapshot is not None:
            (stage / evidence.INPUTS).write_bytes(snapshot)
        (stage / "report.json").write_bytes(raw)
        (stage / "report.md").write_bytes(markdown.encode("utf8"))
        (stage / "digest").write_text(sha(raw), encoding="ascii")
        # Windows 文件索引程序可能短暂占用刚写入的目录。
        for attempt in range(5):
            try:
                stage.rename(dest)
                break
            except OSError as exc:
                if dest.exists():
                    raise Duplicate("归档已存在") from exc
                if not isinstance(exc, PermissionError) or attempt == 4:
                    raise
                time.sleep(.05 * (attempt + 1))


def archives(root, start, end):
    return sorted(f for f in root.glob("????-??-??") if f.is_dir() and start <= f.name <= end)


def archived(folder):
    return evidence.archived(folder)


def overview(report, previous):
    markets, sectors, pools = {}, {}, defaultdict(list)
    for r in report["rows"]:
        for p in r["pools"]:
            pools[p].append(r["id"])
        key = (r["region"], r["benchmark"], r["basis"])
        m = markets.setdefault(key, dict(region=key[0], benchmark=key[1], basis=key[2],
                                         **{k: v for k, v in r["market"].items()
                                            if k not in ("counter", "environment")},
                                         advancing=0, members=0, environments=[]))
        m["members"] += 1
        m["advancing"] += r["change_pct"] > 0
        if r["environment"] not in m["environments"]:
            m["environments"].append(r["environment"])
        if r["sector"]:
            label = r["sector_label"]
            group = (*key, label, r["sector_symbol"] or r["hashes"]["sector"])
            s = sectors.setdefault(group, dict(region=key[0], benchmark=key[1], basis=key[2], label=label,
                                               symbol=r["sector_symbol"], **r["sector"], members=[]))
            s["members"].append(r["id"])
    for m in markets.values():
        if "防守" in m["environments"]:
            m["review"] = "先复核持仓防线、行业共振风险和预算"
        elif "扩散进攻候选" in m["environments"]:
            m["review"] = "核对宽度和行业扩散能否持续，再逐项检查确认条件"
        else:
            m["review"] = "分开核查指数与个股强弱，等待资金和行业确认"
    def sector_key(s):
        return s["region"], s["benchmark"], s["basis"], s["symbol"] or s["label"]
    prior = {sector_key(s): s for s in (previous or {}).get("sectors", [])}
    for s in sectors.values():
        before = prior.get(sector_key(s))
        s["rotation"] = s["excess"] - before["excess"] if before else None
    report["markets"] = list(markets.values())
    report["sectors"] = sorted(sectors.values(), key=lambda x: (x["region"], x["benchmark"], -x["excess"]))
    report["pools"] = dict(pools)


def holdings(report, cfg, root, datasets, previous):
    if "portfolio" not in cfg:
        return
    opts, end = cfg["portfolio"], report["as_of"]
    try:
        fields(opts, "ledger", "statement prior")
        inputs = {}
        for k, v in opts.items():
            p = path(root, v, end)
            if p not in (DEMO/"ledger.json", DEMO/"statement.json"):
                guarded(p)
            inputs[k] = read(p)
        sample = path(root, opts["ledger"], end) == DEMO/"ledger.json"
        check(report["synthetic"] is None or report["synthetic"] == sample, "模拟持仓和真实行情须隔离")
        if sample:
            report["synthetic"] = True
        positions = {e["symbol"] for e in inputs["ledger"]["events"] if e["date"] <= end and e["type"] == "buy"}
        quotes = {m["symbol"]: series_context(m, b, end) for m, b in datasets.values() if m["symbol"] in positions}
        prior = inputs.get("prior")
        if prior is None and previous and previous.get("portfolio"):
            from portfolio import fingerprint
            last = previous["portfolio"]
            check(last["events_sha256"] == fingerprint(inputs["ledger"]["events"], last["as_of"]),
                  "前期流水、预案或仓别已被改写，暂停持仓判断")
        result = evaluate(inputs["ledger"], end, statement=inputs.get("statement"), prior=prior,
                          demo=sample, contexts=quotes)
        report["portfolio"] = result
        if result["reconciliation"]["status"] == "mismatch":
            report["failures"].append(dict(id="portfolio", reason="对账出现差异，暂停持仓判断"))
        missing = {x["symbol"] for x in result["lots"] if x["shares"] and x["close"] is None}
        if missing:
            report["failures"].append(dict(id="portfolio", reason=f"{len(missing)} 个持仓标的缺同日可用行情"))
    except INPUT_ERRORS as exc:
        report["failures"].append(dict(id="portfolio", reason=explanation(exc)))


def daily(config, end, out, *, live=False, strict=False, at=None):
    check(iso(end) == end, "复盘日期格式错误")
    check(not live or not strict, "严格复盘只使用本地快照")
    if at:
        check(instant(at) <= datetime.now(UTC), "观察截点不能晚于当前时刻")
    dest = destination(out, end)
    root = config.resolve().parent
    cfg = read(config)
    targets = universe(cfg, root, end)
    report = dict(version=VERSION, as_of=end, strict=strict, at=at, live=live,
                  configuration=sha(encoded(cfg)), rows=[], failures=[], review_notes={},
                  requested=len(targets), portfolio=None, synthetic=None)
    files = archives(out, "0001-01-01", end)
    previous = archived(files[-1]) if files else None
    datasets, histories, symbols = {}, {}, set()
    entries, pool = {}, {}
    cache = path(root, cfg["cache"], end) if "cache" in cfg else out / ".cache"
    with tempfile.TemporaryDirectory() as tmp:
        for key, pools, source in targets:
            try:
                meta, bars, warnings, cutoff = series(source, Path(tmp), cache, end, at, live, strict)
                check(meta["symbol"] not in symbols, "股票池不同 ID 指向同一证券，请合并 ID")
                synthetic = meta["source"].lower() in ("synthetic", "demo", "模拟", "人工模拟")
                if report["synthetic"] is not None:
                    check(synthetic == report["synthetic"], "真实行情与模拟行情必须分开归档")
                snapshot = evidence.capture(meta, bars, cutoff, pool)
                row = inspect_series(meta, bars, end)
                row.update({k: meta[k] for k in ("id", "symbol", "region", "kind", "basis", "currency",
                           "benchmark", "observed_at", "source", "hashes", "sector_symbol")})
                row.update(pools=pools, cutoff=cutoff, warnings=warnings,
                           sector_label=cfg.get("sectors", {}).get(key, meta["sector_symbol"] or key))
                report["synthetic"] = synthetic
                report["rows"].append(row)
                histories[key] = history_rows(bars)
                datasets[key] = (meta, bars)
                entries[key] = snapshot
                symbols.add(meta["symbol"])
            except INPUT_ERRORS as exc:
                # 自动联网任务先让外层区分可重试和权限错误，避免把故障封存为同日日报。
                if live and AUTOMATIC_LIVE.get() and isinstance(exc, (OSError, ScopeError)):
                    raise
                report["failures"].append(dict(id=key, pools=pools, reason=explanation(exc)))
    if previous:
        if report["synthetic"] is None:
            report["synthetic"] = previous["synthetic"]
        check(previous["synthetic"] in (None, report["synthetic"]), "不可混用真实与模拟复盘档案")
        check(not strict or previous["strict"], "严格复盘须使用独立历史目录")
    if "notes" in cfg:
        try:
            note_path = path(root, cfg["notes"], end)
            guarded(note_path)
            notes = read(note_path)
            check(notes["date"] == end and isinstance(notes["notes"], dict) and
                  all(isinstance(x, str) for x in notes["notes"].values()), "人工备注的日期或格式不符")
            report["review_notes"] = notes["notes"]
        except INPUT_ERRORS as exc:
            report["failures"].append(dict(id="notes", reason=explanation(exc)))
    overview(report, previous)
    attach(report, datasets, cfg, root)
    holdings(report, cfg, root, datasets, previous)
    report["partial"] = bool(report["failures"])
    report["tracking"] = compare(previous, report, histories)
    snapshot = evidence.freeze(report, entries, pool, evidence.link(previous) if previous else None)
    save(dest, report, render(report), snapshot)
    return report


def summary(out, end, frequency):
    day = date.fromisoformat(end)
    dest = destination(out, frequency + "-" + end)
    start = day - timedelta(days=day.weekday()) if frequency == "week" else day.replace(day=1)
    reports = [archived(d) for d in archives(out, str(start), end)]
    check(reports, "本期没有日报，不能生成汇总")
    result, text = period(reports, end, frequency)
    result.update(version=VERSION, as_of=end, partial=bool(result["partial_days"]),
                  synthetic=any(r["synthetic"] for r in reports))
    result["evidence_lock"] = evidence.period_lock(reports)
    frozen = sum(ref["frozen"] for ref in result["evidence_lock"]["daily"])
    text += (f"\n## 日报来源\n\n归档引用 {len(reports)} 份日报，其中 {frozen} 份附有证据清单。"
             "日期、版本与指纹见 report.json 的 evidence_lock.daily。\n")
    if result["synthetic"]:
        text = "**模拟记录，仅供流程验证**\n\n" + text
    save(dest, result, text)
    return result


def demo_manifest(root):
    """在两个非持仓标的上构造破位后的不同路径，并独立构造板块基准。"""
    data = SKILL/"data"
    entries = read(data / "workflow-manifest.json")
    with (data / "synthetic.csv").open(encoding="utf8") as f:
        header, *bars = csv.reader(f)
    with (root / "sector.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header[:6])
        for i, bar in enumerate(bars):
            price = 30+i/10
            writer.writerow([bar[0], price, price+1, price-1, price, 100+i])
    for i, e in enumerate(entries):
        e["market"] = str(data / "synthetic.csv")
        if "sector" in e:
            e["sector"] = "sector.csv"
        if i < 3:
            e["stock"] = e["market"]
            continue
        e["stock"] = e["id"] + ".csv"
        with (root / e["stock"]).open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for n, bar in enumerate(bars):
                if n == 111:
                    bar = [bar[0],10.66,10.67,10.28,10.3,145] + bar[6:]
                if n == 112:
                    c, v = (10.9, 165) if i == 3 else (10.31, 60)
                    bar = [bar[0],10.3,c+.01,10.29,c,v] + bar[6:]
                writer.writerow(bar)
    (root / "demo.json").write_bytes(encoded(entries))


def demo(out):
    # 使用同一公开样例逐日重放，直至触发、推进和失效均有前后记录。
    daily_reports = []
    for n in range(8, 13):
        end = f"2026-06-{n:02d}"
        destination(out, end)
    for freq in ("week", "month"):
        destination(out, freq+"-2026-06-12")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        from casebook import demo as build_cases
        build_cases(root/"demo.cases.json", "base")
        cfg = read(SKILL/"data"/"workflow.json")
        demo_manifest(root)
        cfg["manifest"] = "demo.json"
        cfg["casebook"] = "demo.cases.json"
        cfg["portfolio"] = dict(ledger=str(DEMO/"ledger.json"))
        for n in range(8, 13):
            if n == 12:
                cfg["portfolio"]["statement"] = str(DEMO/"statement.json")
            (root/"daily.json").write_bytes(encoded(cfg))
            daily_reports.append(daily(root/"daily.json", f"2026-06-{n:02d}", out))
    for freq in ("week", "month"):
        summary(out, "2026-06-12", freq)
    return daily_reports[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    cmds = parser.add_subparsers(dest="task", required=True)
    for name in ("run", "summary", "demo"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("--out", type=Path, required=True, help="本地归档根目录")
        if name != "demo":
            cmd.add_argument("--as-of", required=True, help="交易所日期 YYYY-MM-DD")
        if name == "summary":
            cmd.add_argument("--period", choices=("week", "month"), required=True)
        if name == "run":
            cmd.add_argument("--config", type=Path, required=True)
            group = cmd.add_mutually_exclusive_group()
            group.add_argument("--live", action="store_true", help="允许为配置的 targets 采集收盘行情")
            group.add_argument("--offline", action="store_true", help="仅处理本地资料，默认")
            cmd.add_argument("--strict", action="store_true", help="拒绝截点后采集的数据")
            cmd.add_argument("--at", help="带时区的观察截点")
    a = parser.parse_args()
    try:
        if a.task == "run":
            report = daily(a.config, a.as_of, a.out, live=a.live, strict=a.strict, at=a.at)
        elif a.task == "demo":
            report = demo(a.out)
        else:
            check(iso(a.as_of) == a.as_of, "复盘日期格式错误")
            report = summary(a.out, a.as_of, a.period)
    except Duplicate as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except INPUT_ERRORS as exc:
        parser.error(explanation(exc))
    print("复盘归档已生成，部分数据需复核" if report["partial"] else "复盘归档已生成")
    return int(report["partial"])


if __name__ == "__main__":
    sys.exit(main())
