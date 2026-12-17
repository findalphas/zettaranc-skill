"""冻结研究设计，从完整日线复算样本外结果。"""
import argparse
import csv
from datetime import date, timedelta
import json
from pathlib import Path
from source_layout import archive_scripts
import sys
import tempfile

sys.dont_write_bytecode = True
from casebook import VERSION, check, encoded, iso, load_series, sha, validate_ids
import engine
import execution
from execution import read_flags
from review import key_candle
from study_stats import summarize
from study_report import render

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / "data" / "study-plan.json"
VARIANTS = {"base": {}, "J8": {"j_floor": 8}, "J18": {"j_floor": 18},
            "V10": {"volume_floor": 1.1}, "V20": {"volume_floor": 1.2},
            **{"D" + str(n): dict(profile="dual30", dual_limit=n) for n in (25, 30, 35)}}


def read_plan(path):
    p = json.loads(path.read_bytes())
    ranges = {"horizon": (2, 250), "max_delay": (0, 30), "min_trades": (30, 1000000),
              "min_ids": (3, 100000), "min_folds": (2, 100), "min_months": (12, 1200)}
    rates = {"alpha": (0, .05), "stop_pct": (0, 99),
             **{k: (-1, 1000) for k in ("fee_bps", "slippage_bps", "sell_tax_bps")}}
    check(isinstance(p, dict) and set(p) == set(ranges) | set(rates) |
          {"start", "test_start", "end", "require_flags"}, "研究计划字段不符")
    for key, (lo, hi) in ranges.items():
        check(type(p[key]) is int and lo <= p[key] <= hi, "计划整数超界 " + key)
    for key, (lo, hi) in rates.items():
        check(type(p[key]) in (int, float) and lo < p[key] <= hi and p[key] >= 0, "计划费率超界 " + key)
    check(type(p["require_flags"]) is bool, "require_flags 须为布尔值")
    a, b, c = [iso(p[k]) for k in ("start", "test_start", "end")]
    check([a, b, c] == [p["start"], p["test_start"], p["end"]] and a < b <= c, "分期日期错误")
    return p


def prepare(manifest, path=DEFAULT, *, cutoff=date.max):
    root = manifest.parent
    p = read_plan(path)
    end = min(cutoff, date.fromisoformat(p["end"]))
    raw = manifest.read_bytes()
    entries = json.loads(raw)
    check(isinstance(entries, list) and entries, "清单应是非空数组")
    items = {}
    datasets = []
    for entry in entries:
        # 交易口径按观察日核对，旧锁仍要逐字节匹配全文件摘要与首末日期。
        meta, bars = load_series(entry, root, end=end, preserve_range=True)
        ident = meta["id"]
        check(ident not in items, "ID 重复")
        check(len(bars.get("market", [])) >= 61, "需要至少 61 根市场基准日线")
        flags = {}
        if "sessions" in entry:
            f = root / entry["sessions"]
            flags = read_flags(f)
            meta["hashes"]["sessions"] = sha(f.read_bytes())
        if "export" in entry:
            meta["hashes"]["audit"] = sha((root / entry["export"] / "audit.json").read_bytes())
        if "review" in entry:
            proof = (root / entry["review"]).read_bytes()
            attestation = json.loads(proof)
            check(attestation["id"] == ident and all(attestation[k] is True for k in
                  ("point_in_time", "universe", "costs", "independent_test", "calendar")),
                  "研究复核声明缺失或不完整")
            meta["hashes"]["review"] = sha(proof)
        meta["group"] = "/".join(meta[k] for k in ("region", "kind", "basis"))
        meta["reviewed"] = ("review" in entry and p["require_flags"] and
                            meta["source"].lower() not in ("synthetic", "demo", "模拟"))
        items[ident] = dict(meta=meta, first=bars["stock"][0]["date"], last=bars["stock"][-1]["date"])
        datasets.append((meta, bars, flags))
    validate_ids(items)
    code = {f.name: sha(f.read_bytes()) for f in sorted(HERE.glob("*.py")) if not f.name.startswith("test_")}
    lock = dict(version=VERSION, plan=p, variants=VARIANTS, code=code, manifest=sha(raw), items=items)
    return lock, datasets


def waiting(sim, rows, i):
    day = rows[i]["date"]
    deadline = sim.index[day] + sim.plan["horizon"]
    by_date = {r["date"]: r for r in rows[i+1:i+6]}
    for d in sim.days[sim.index[day]+1:deadline]:
        if sim.flags.get(d) == "halt":
            continue
        if d not in by_date or (sim.plan["require_flags"] and d not in sim.flags):
            return dict(status="confirmation_missing")
        r = by_date[d]
        if r["active"] and r["active"]["step"] == 2 and r["prior"] and r["prior"]["i"] == i:
            return dict(sim.trade(day, confirm=d), confirm=d)
        if not r["active"] or r["active"]["i"] != i or (i+5 < len(rows) and r is rows[i+5]):
            break
    return dict(status="cash", net=0.)


def replay(meta, bars, flags, p, variants, *, original=False):
    if original:
        from frozen import engine as rules, execution as orders
    else:
        rules, orders = engine, execution
    bars = dict(bars, stock=[r for r in bars["stock"] if flags.get(r["date"]) != "halt"])
    sim = orders.Simulator(bars, flags, p, meta["delisted"])
    region = "cn" if meta["region"] == "CN" else "other"
    market = rules.indicators(bars["market"])
    sector = rules.indicators(bars.get("sector", []))
    rules.indicators(bars["stock"])
    events = []
    coverage = dict(id=meta["id"], group=meta["group"], days=0, missing_turn=0,
                    missing_lines=0, missing_flags=0, late=0, missing_market=0)
    for variant, settings in variants.items():
        rows = [r.copy() for r in bars["stock"]]
        rules.signals(rows, market, sector, region, **settings)
        key = None
        for i in range(90, len(rows)):
            r = rows[i]
            d = r["date"]
            if d > p["end"]:
                break
            if variant == "base":
                key, _ = key_candle(r, key)
            split = orders.fold(d, p)
            if not split:
                continue
            m = market.get(d)
            if variant == "base":
                coverage["days"] += 1
                coverage["missing_turn"] += r["turnover"] is None
                coverage["missing_lines"] += r["white"] is None or r["yellow"] is None
                coverage["missing_flags"] += d not in flags
                coverage["late"] += r["late"]
                coverage["missing_market"] += not m
            active = r["active"]
            if active and active["i"] == i:
                name = active["type"].split()[0]
            elif variant == "base" and not active and not r["today"]:
                name = "无触发"
            else:
                continue
            reason = sim.window(d, (variant, name)) if m else "no_calendar"
            if name == "无触发" and reason == "overlap":
                continue
            trend = {-1: "熊", 0: "震荡", 1: "牛"}[m["trend"]] if m else "未知"
            liquidity = ("放量" if m["ratio"] >= 1.2 else "缩量" if m["ratio"] <= .8 else "常量") if m else "未知"
            row = dict(group=meta["group"], id=meta["id"], date=d, fold=split, signal=name,
                       subtype=active["type"] if active else None, benchmark_id=meta["benchmark"],
                       variant=variant, trend=trend, liquidity=liquidity, environment=r["env"][0],
                       j=r["j"], dayvol=r["dayvol"], turnover=r["turn"], rise=r["rise"])
            if reason:
                row.update(status=reason)
            else:
                row.update(sim.trade(d))
                if variant == "base" and active:
                    levels = dict(signal=active["line"], white=r["white"], yellow=r["yellow"],
                                  key=key["low"] if key and key["direction"] > 0 else None, fixed=None)
                    row["alternatives"] = {k: sim.trade(d, k, v) for k, v in levels.items()}
                    if name == "B1":
                        row["alternatives"]["wait_B2"] = waiting(sim, rows, i)
            events.append(row)
    return events, coverage


def freeze(manifest, path, target):
    lock, _ = prepare(manifest, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as f:
        f.write(encoded(lock) + b"\n")


def before_patch(code):
    """先核验完整源码和封存实现。旧算法只用于重新打开匹配的旧锁。"""
    from archive_rules import frozen_intact
    change = json.loads((HERE / "fixtures" / "boundary-replay.json").read_bytes())
    if sha(encoded(code)) != change["current"] or not frozen_intact():
        return None
    prior = {k:v for k,v in code.items() if k not in change["added"]} | change["previous"]
    if sha(encoded(prior)) == "b0783b171eafdfd8745e70ae67b124e3c84e285ac435aed4c38fba6a44b3a732":
        return prior
    return None


def before_final(code):
    """只允许完整 V2.16.4 到 2.16.3 映射。输入已先通过当前身份校验。"""
    code = before_patch(code)
    if not code:
        return None
    change = json.loads((HERE / "fixtures" / "final-replay.json").read_bytes())
    if sha(encoded(code)) != change["current"]:
        return None
    prior = {k:v for k,v in code.items() if k not in change["added"]} | change["previous"]
    if sha(encoded(prior)) == "ce365bb2e342926c288ca94c6fc1674ed99ac20286d0ea8a331eaf4e693ffa28":
        return prior
    return None


def before_corrections(code):
    """只还原已审核的 2.16.2 全量清单。战法实验的行情、信号、计价、统计均未改变。"""
    code = before_final(code)
    if not code:
        return None
    change = json.loads((HERE / "fixtures" / "maintenance-replay.json").read_bytes())
    if sha(encoded(code)) != change["current"]:
        return None
    prior = {k:v for k,v in code.items() if k not in change["added"]} | change["previous"]
    if sha(encoded(prior)) == "9da0574a2a1def19639f8c635ce999917eafc6499ed65e326b2a6d69a9d2bd94":
        return prior
    return None


def before_release(code):
    """只认证本次发布前的完整脚本集合。映射不适用于其他研究或签发新锁。"""
    reviewed = json.loads((HERE / "fixtures" / "release-replay.json").read_bytes())
    if sha(encoded(code)) != reviewed["current"]:
        return None
    prior = code | reviewed["previous"]
    if sha(encoded(prior)) != "2ef954352ceb5b303fe32b00e382713f7f96c66c5b2e473c891cfd2928c70d83":
        return None
    return prior


def before_runtime_upgrade(code):
    """仅用来核验迁移前的战法研究锁。未审核的源码集合不作转换。"""
    reviewed = json.loads((HERE / "fixtures" / "runtime-replay.json").read_bytes())
    if sha(encoded(code)) != reviewed["current"]:
        return None
    prior = code | reviewed["previous"]
    if sha(encoded(prior)) != "7de4b43040e19847fbd3c6d6976cc56d73674fb9561c3dc3bb3fea2f61e7caab":
        return None
    return prior


def previous_study_code(code):
    """仅用于本项战法实验。全量代码集合和 143 份原件均须精确匹配。"""
    reviewed = json.loads((HERE / "fixtures" / "study-replay.json").read_bytes())
    if sha(encoded(code)) != reviewed["current"]:
        return None
    previous = dict(code, **reviewed["previous"])
    if sha(encoded(previous)) != "70f2fd2acad1cc00f1667f403abad21558c05f830fb16198ff7d2005337ac82e":
        return None
    return previous


def run(manifest, path, target, out):
    lock, datasets = prepare(manifest, path)
    # 新实验始终保存实际源码名和摘要。旧实验只接受完整旧锁，输出中继续保留原件。
    sealed = target.read_bytes()
    if sealed != encoded(lock) + b"\n":
        # 旧锁的版本、计划、输入和全量代码必须同时吻合。逐层核验，不能跳过中间步骤。
        release = before_corrections(lock["code"])
        maintenance = before_release(release) if release else None
        runtime = before_runtime_upgrade(maintenance) if maintenance else None
        renamed = previous_study_code(runtime) if runtime else None
        original = archive_scripts(renamed) if renamed else None
        previous = before_final(lock["code"])
        candidates = [dict(lock, version="2.16.3", code=previous)] if previous else []
        last = before_patch(lock["code"])
        if last:
            candidates.append(dict(lock, version="2.16.4", code=last))
        if release:
            candidates.append(dict(lock, version="2.16.2", code=release))
        candidates.extend(dict(lock, version="2.16.1", code=code)
                          for code in (maintenance, runtime, renamed, original) if code is not None)
        match = next((item for item in candidates if sealed == encoded(item) + b"\n"), None)
        check(match is not None, "冻结记录不匹配，检查计划、输入或代码变更")
        lock = match
    groups, events, coverage = {}, [], []
    for meta, bars, flags in datasets:
        group = meta["group"]
        groups[group] = groups.get(group, True) and meta["reviewed"]
        rows, counts = replay(meta, bars, flags, lock["plan"], lock["variants"],
                              original=lock["version"] != VERSION)
        events.extend(rows)
        coverage.append(counts)
    stats = summarize(events, groups, lock["variants"], lock["plan"])
    stats.update(coverage=coverage, lock=sha(target.read_bytes()), reviewed=groups)
    report = render(lock, stats)
    out.mkdir(parents=True, exist_ok=False)
    (out / "lock.json").write_bytes(encoded(lock) + b"\n")
    (out / "statistics.json").write_bytes(encoded(stats) + b"\n")
    (out / "events.jsonl").write_bytes(b"".join(encoded(e) + b"\n" for e in events))
    (out / "report.md").write_bytes(report.encode("utf8"))
    return stats


def demo_inputs(root):
    with (HERE.parent / "data" / "synthetic.csv").open(encoding="utf-8-sig") as f:
        template = list(csv.reader(f))
    names, cycle = template[0], template[1:]
    entries = []
    days = [date(2023, 1, 2) + timedelta(days=k) for k in range(1440)]
    days = [str(d) for d in days if d.weekday() < 5 and str(d) <= "2026-12-11"]
    for j in range(3):
        symbol = "SIM" + str(j)
        with (root / (symbol + ".csv")).open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(names)
            for k, day in enumerate(days):
                n, i = divmod(k + j * 13, 143)
                if i < len(cycle):
                    bar = cycle[i][1:]
                    if i == 111 and n % 2:
                        bar = bar[:4] + ["65"] + bar[5:]
                    # 同一 B1 还原破位后放量反包、缩量企稳两条路径。
                    if (j + n) % 5 in (1, 2):
                        if i == 111:
                            bar = [10.66, 10.67, 10.28, 10.3, 145] + bar[5:]
                        if i == 112:
                            c, v = (10.9, 165) if (j + n) % 5 == 1 else (10.31, 60)
                            bar = [10.3, c+.01, 10.29, c, v] + bar[5:]
                    if i == 110 and j == 1 and n % 2:
                        bar = bar[:6] + ["", ""]
                else:
                    x = round(10.8 + (.08 if (j + n) % 3 else -.09) * (i - len(cycle)), 3)
                    bar = [x, x+.05, x-.05, x, 90, 4, 10, 9]
                w.writerow([day] + bar)
        entries.append(dict(id=symbol, symbol=symbol+".US", stock=symbol+".csv", market="index.csv",
                            benchmark="INDEX.US", kind="EQUITY", currency="USD", basis="raw",
                            observed_at="2026-12-12T12:00:00Z", source="synthetic"))
    with (root / "index.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(names[:6])
        for k, d in enumerate(days):
            x = 100 + abs(k % 240 - 120) / 20
            w.writerow([d, x, x+1, x-1, x, (100, 70, 150)[k % 3]])
    manifest = root / "manifest.json"
    manifest.write_bytes(encoded(entries))
    return manifest


def demo(out):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        manifest = demo_inputs(root)
        freeze(manifest, DEFAULT, root / "lock.json")
        return run(manifest, DEFAULT, root / "lock.json", out)


def main():
    if sys.version_info[:2] < (3, 14):
        raise SystemExit("战法研究需要 Python 3.14 或更高版本。")
    parser = argparse.ArgumentParser(description=__doc__, color=False, suggest_on_error=True)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    commands = parser.add_subparsers(dest="task", required=True)
    for name in ("demo", "freeze", "run"):
        cmd = commands.add_parser(name)
        if name != "demo":
            cmd.add_argument("manifest", type=Path)
            cmd.add_argument("--plan", type=Path, default=DEFAULT)
        if name == "run":
            cmd.add_argument("--lock", required=True, type=Path)
        cmd.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.task == "demo":
            demo(args.out)
        elif args.task == "freeze":
            freeze(args.manifest, args.plan, args.out)
        else:
            run(args.manifest, args.plan, args.lock, args.out)
    except (OSError, ValueError, TypeError, KeyError, IndexError, csv.Error) as exc:
        parser.error(str(exc))
    print(args.out)


if __name__ == "__main__":
    main()
