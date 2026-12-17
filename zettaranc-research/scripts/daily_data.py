"""复盘清单和行情。除显式指定的行情目标外，不允许联网。"""
import csv
from datetime import date, datetime, time
import re

import market
import trading_calendar
from casebook import check, load_series
from portfolio import guarded, read
from quotes import available, identity, instant, UTC, zone

INPUT_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError, OSError, csv.Error)


def path(root, value, end):
    check(isinstance(value, str) and value.strip(), "路径为空")
    return (root / value.replace("{date}", end)).resolve()


def explanation(exc):
    # 不把绝对路径、URL、可能含账户信息的原始记录复制到复盘日志。
    if isinstance(exc, FileNotFoundError):
        return "缺少本地输入文件"
    if isinstance(exc, OSError):
        return "文件或网络读取失败，请核对权限、缓存与数据服务"
    if isinstance(exc, KeyError):
        return "输入缺少必需字段"
    message = str(exc)
    if isinstance(exc, ValueError) and not re.search(r"[\\/\r\n]", message):
        return message[:150]
    return "输入格式、行情或计算条件异常，请复核源文件"


def universe(cfg, root, end):
    allowed = {"manifest", "targets", "pools", "sectors", "casebook", "study", "study_available_at",
               "portfolio", "cache", "notes", "case_limit"}
    check(isinstance(cfg, dict) and set(cfg) <= allowed, "未知复盘配置字段")
    sources = {}
    for source in ("manifest", "targets"):
        if source not in cfg:
            continue
        if source == "manifest":
            file = path(root, cfg[source], end)
            base, entries = file.parent, read(file)
        else:
            base, entries = root, cfg[source]
        check(isinstance(entries, list) and entries, "需要非空的行情清单")
        for entry in entries:
            key = entry["id"]
            check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", key) and key not in sources,
                  "证券 ID 重复或无效")
            sources[key] = (source, base, entry)
    check(sources, "缺少 manifest 或 targets")
    pools = cfg.get("pools", {"全部": list(sources)})
    check(isinstance(pools, dict) and pools, "股票池不能为空")
    for name, ids in pools.items():
        check(name.strip() and isinstance(ids, list) and ids and len(set(ids)) == len(ids)
              and set(ids) <= sources.keys(), "股票池引用未知或重复的 ID")
    labels = cfg.get("sectors", {})
    check(isinstance(labels, dict) and labels.keys() <= sources.keys() and
          all(isinstance(v, str) and v.strip() for v in labels.values()), "行业标签无效")
    count = cfg.get("case_limit", 3)
    check(type(count) is int and 1 <= count <= 30, "案例数量须在 1 到 30 之间")
    selected = {i: [p for p in pools if i in pools[p]] for i in sources}
    return [(key, selected[key], sources[key]) for key in sources if selected[key]]


def get_export(entry, dest, cache, end, at, live, strict):
    check(set(entry) <= {"id", "symbol", "benchmark", "basis", "sector", "snapshot"},
          "行情目标仅接受证券、基准、板块、复权和快照参数")
    symbol = identity(entry["symbol"])[0]
    argv = [symbol, "--as-of", end, "--basis", entry.get("basis", "split"),
            "--cache", str(cache), "--out", str(dest), "--fetch-only", "--format", "json"]
    for k in ("benchmark", "sector"):
        if k in entry:
            argv += ["--"+k, identity(entry[k])[0]]
    if at:
        argv += ["--at", at]
    if "snapshot" in entry:
        argv += ["--snapshot", str(entry["snapshot"])]
    if not live:
        argv.append("--offline")
    if strict:
        argv.append("--strict")
    try:
        args = market.parser().parse_args(argv)
    except SystemExit as exc:
        raise ValueError("行情目标参数无效") from exc
    market.execute(args, datetime.now(UTC))


def series(source, tmp, cache, end, at, live, strict):
    kind, root, entry = source
    if kind == "targets":
        if "snapshot" in entry:
            entry = dict(entry, snapshot=path(root, entry["snapshot"], end))
        dest = tmp / entry["id"]
        guarded(cache)
        get_export(entry, dest, cache, end, at, live, strict)
        entry = dict(id=entry["id"], export=str(dest))
    audit = read(root / entry["export"] / "audit.json") if "export" in entry else {}
    if audit.get("blocked"):
        raise ValueError("行情质量阻断，" + "，".join(audit["blocked"]))
    day = date.fromisoformat(end)
    # 严格模式须核对整份快照的采集时间，不能先裁掉与采集时间矛盾的未来行。
    meta, tables = load_series(entry, root, end=date.max if strict else day)
    check("market" in tables, "缺市场基准")
    area = meta["region"]
    visible = available(area, day)
    clock = datetime.now(UTC)
    limit = min(clock, instant(at) if at else clock,
                datetime.combine(day, time.max, tzinfo=zone(area, day)))
    check(visible and visible <= limit, "目标日未开市或收盘尚不可见")
    warnings = list(audit.get("warnings", []))
    if instant(meta["observed_at"]) > limit:
        check(not strict, "严格模式拒绝截点后采集的行情")
        if not any("截点后采集" in msg for msg in warnings):
            warnings.append("截点后采集，仅可历史复算，留意修订")
    if strict:
        check(instant(meta["observed_at"]) >= visible, "快照采集早于目标日收盘可见时间")
    if strict and not trading_calendar.covered(area, day.year):
        raise ValueError("严格模式拒绝未经核定的截止日，" + trading_calendar.warning(area, day, day))
    if audit.get("calendar") and audit["calendar"] != trading_calendar.identity():
        check(not strict, "导出行情与当前交易日历版本不一致")
        warnings.append("导出行情与当前交易日历版本不一致，请复核后重新导出")
    if meta.get("delisted") and meta["delisted"] < end:
        raise ValueError("标的已退市")
    meta["sector_symbol"] = audit.get("series", {}).get("sector", {}).get("symbol") or entry.get("sector_symbol")
    if meta["sector_symbol"]:
        code, region, _ = identity(meta["sector_symbol"])
        check(region == area and code not in (meta["symbol"], meta["benchmark"]) and "sector" in tables,
              "板块身份与行情不符")
        meta["sector_symbol"] = code
    meta["group"] = "/".join((area, meta["kind"], meta["basis"]))
    bars = {k: [r for r in v if r["date"] <= end] for k, v in tables.items()}
    check(all(seq and seq[-1]["date"] == end for seq in bars.values()), "截止日行情缺失或停牌，不使用旧收盘")
    first = date.fromisoformat(min(seq[0]["date"] for seq in bars.values()))
    calendar_warning = trading_calendar.warning(area, first, day)
    if calendar_warning:
        warnings.append(calendar_warning)
    # 教学用合成序列共用工作日轴。真实 CSV 与旧版导出需按当前日历重新核对。
    if meta.get("source") != "synthetic":
        for raw in sorted({r["date"] for seq in bars.values() for r in seq}):
            status = trading_calendar.session(area, date.fromisoformat(raw))
            check(status not in ("weekend", "closed", "exceptional"), f"行情包含非交易日 {raw}，请核对日历与数据")
    if any(r["late"] for seq in bars.values() for r in seq):
        warnings.append("已隔离迟到的辅助字段")
    return meta, bars, list(dict.fromkeys(warnings)), limit.isoformat()


def history_rows(bars):
    benchmark = {r["date"]: r["c"] for r in bars["market"]}
    index = {d: i for i, d in enumerate(benchmark)}
    last = None
    for r in bars["stock"]:
        day = r["date"]
        pos = index.get(day)
        r["_benchmark_close"] = benchmark.get(day)
        r["_calendar_gap"] = pos is None or (last is not None and pos != last+1)
        last = pos
    return bars["stock"]
