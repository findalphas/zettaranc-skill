"""复核日报、周报和月报的证据。离线查验，重算只覆盖实际输入的信号层。"""
import argparse
from datetime import datetime
import gzip
import json
from pathlib import Path
import re
import sys
import zlib

sys.dont_write_bytecode = True
from casebook import VERSION, check, encoded, iso, sha
from daily_data import explanation, INPUT_ERRORS
from portfolio import read, unique
from quotes import UTC
from scan import inspect_series
from trading_calendar import identity as calendar_identity
from evidence_layers import registry
from lookup import norm
from source_layout import archive_scripts

BASE = Path(__file__).resolve().parents[1]
PRIOR = ("2.0.0", "2.0.1", "2.0.2", "2.1.0", "2.2.0")
INPUTS = "inputs.json.gz"


def _hashes(folder, names):
    return {key: sha((BASE/folder/key).read_bytes()) for key in names.split()}


def versions():
    """固定文件名单。外部知识、本地流水、缓存等均不作目录扫描。"""
    signal = _hashes("scripts", "engine.py metrics.py scan.py quotes.py trading_calendar.py price_math.py")
    context = _hashes("scripts", "casebook.py history.py study.py study_stats.py execution.py "
                      "daily_evidence.py daily_data.py market.py quote_identity.py tracking.py workflow.py "
                      "ledger.py portfolio.py portfolio_risk.py daily_report.py report_evidence.py evidence_layers.py")
    reference = _hashes("data", "manifest.csv sources.json aliases.json concept-cards.json "
                        "graph.json sessions.json views.json")
    spec = registry()
    return dict(signal=signal, context=context, calendar=calendar_identity(),
                registry=dict(version=spec["version"], sha256=spec["sha256"]),
                reference=reference)


def rule_trace(report, query):
    """只用封存的解释目录，跨版本查询不替换当时的参照或实验条件。"""
    lock = report["evidence_lock"]
    spec = lock["rule_catalogue"]
    key = norm(query)
    matches = [r for r in spec if key in map(norm,(r["id"],r["topic"],r["scope"],*r["refs"]))]
    check(matches and key, "在封存规则中未找到对应的主题、编号或参照")
    topics = {r["topic"] for r in matches}
    related = [r for r in spec if r["topic"] in topics]
    rows = []
    for row in report["rows"]:
        signal = row["signal"] or {}
        active = signal.get("type","").split(" ")[0]
        events = [e for e in row["events"] if e["event"].split(" ")[0] in topics]
        if active not in topics and not events and not topics.intersection(("环境","阶段")):
            continue
        study = row.get("study") if active in topics else None
        rows.append(dict(id=row["id"], symbol=row["symbol"], stage=row["stage"],
                         environment=row["environment"], signal=signal if active in topics else None,
                         events=events, counter=row["counter"], study=study))
    return dict(matched=[r["id"] for r in matches], profile=lock["profile"],
                rules=related, rows=rows, study_mode=lock["study"]["mode"],
                note="仅基线参与日报。其他口径供参照，索引关系不能证明当时读过该文或验证过实验效果。")


def capture(meta, bars, cutoff, pool):
    """在指标计算前复制有效行。不同角色或标的可复用同一组日线。"""
    roles = {}
    for key, series in bars.items():
        token = sha(encoded(series))
        if token not in pool:
            pool[token] = [r.copy() for r in series]
        roles[key] = token
    name = meta.get("snapshot", "")
    return dict(roles=roles, hashes=meta["hashes"], observed_at=meta["observed_at"], cutoff=cutoff,
                vendor_snapshot=name[:64] if re.fullmatch(r"[0-9a-f]{64}\.json", name) else None)


def freeze(report, entries, pool, previous):
    # 只留进入最终报告的标的，不包含失败项的部分输入或未来日线。
    needed = {t for x in entries.values() for t in x["roles"].values()}
    blob = gzip.compress(encoded({t:pool[t] for t in sorted(needed)}), compresslevel=5, mtime=0)
    research = report.get("research") or {}
    holding = report.get("portfolio") or {}
    spec = registry()
    revision = versions()
    check(revision["registry"]["sha256"] == spec["sha256"], "生成报告期间规则目录发生变化")
    report["evidence_lock"] = dict(
        schema=1, frozen_at=datetime.now(UTC).isoformat(), profile="base",
        configuration=report["configuration"], versions=revision, inputs_sha256=sha(blob),
        rule_catalogue=spec["rules"],
        datasets=entries, blocked=len(report["failures"]), previous=previous,
        knowledge=dict(role="reference_only", used_batches=[], local_read=False),
        study=dict(mode=research.get("mode"), lock=research.get("lock"),
                   plan_sha256=sha(encoded(research["plan"])) if research else None),
        casebook_sha256=report.get("casebook_sha256"),
        portfolio_events_sha256=holding.get("events_sha256"),
        review_notes_sha256=sha(encoded(report["review_notes"])) if report["review_notes"] else None)
    return blob


def _check_snapshot(folder, lock):
    blob = (folder/INPUTS).read_bytes()
    check(sha(blob) == lock["inputs_sha256"], "归档行情快照校验失败")
    return blob


def archived(folder, *, period=False):
    """读取一次后核验同一份字节。新报告同时核对正文和行情快照。"""
    raw = (folder/"report.json").read_bytes()
    check(sha(raw) == (folder/"digest").read_text("ascii"), "归档校验失败")
    obj = json.loads(raw, object_pairs_hook=unique)
    day = obj["as_of"]
    freq = obj.get("frequency")
    check(not freq or period and freq in ("week","month"), "归档类型不符")
    check(folder.name == (freq+"-"+day if freq else day) and obj["version"] in (*PRIOR, "2.2.1", "2.3.0", "2.3.1", "2.3.2", "2.3.3", "2.3.4", "2.4.0", "2.5.0", "2.6.0", "2.7.0", "2.8.0", "2.9.0", "2.10.0", "2.11.0", "2.12.0", "2.12.1", "2.12.2", "2.13.0", "2.14.0", "2.15.0", "2.15.1", "2.16.0", "2.16.1", "2.16.2", "2.16.3", "2.16.4", VERSION),
          "归档日期或版本不符")
    if obj["version"] not in PRIOR:
        lock = obj["evidence_lock"]
        check(lock["schema"] == 1, "证据清单版本不符")
        check(sha((folder/"report.md").read_bytes()) == lock["markdown_sha256"], "归档正文校验失败")
        if not freq:
            _check_snapshot(folder, lock)
    return obj


def link(item):
    from portfolio import serialize
    return dict(day=item["as_of"], version=item["version"], sha256=sha(serialize(item)),
                frozen=bool(item.get("evidence_lock")))


def period_lock(reports):
    return dict(schema=1, frozen_at=datetime.now(UTC).isoformat(), daily=[link(r) for r in reports])


def _inputs(folder, report, replay, inspect=inspect_series):
    lock = report["evidence_lock"]
    check(lock["configuration"] == report["configuration"], "配置指纹与日报不符")
    check(lock["blocked"] == len(report["failures"]), "异常项数量不符")
    tables = json.loads(gzip.decompress(_check_snapshot(folder, lock)), object_pairs_hook=unique)
    data = lock["datasets"]
    check(len(data) == len(report["rows"]) and set(data) == {r["id"] for r in report["rows"]},
          "归档有效标的与行情不符")
    check(set(tables) == {k for d in data.values() for k in d["roles"].values()}, "快照角色不符")
    for token, records in tables.items():
        check(sha(encoded(records)) == token, "有效日线指纹不符")
        days = [r["date"] for r in records]
        check(days == sorted(set(days)) and days[-1] == report["as_of"], "快照日期越界或不完整")
    if replay:
        check(data, "本日缺少可复算行情")
    for row in report["rows"]:
        item = data[row["id"]]
        check(all(item[k] == row[k] for k in ("hashes","cutoff","observed_at")), "行情时间或来源指纹不符")
        if replay:
            bars = {k:[record.copy() for record in tables[v]] for k,v in item["roles"].items()}
            computed = inspect(row, bars, report["as_of"])
            check(encoded(computed) == encoded({k:row[k] for k in computed}), "信号复算与归档不一致")
    return len(data)


def verify(folder, *, replay=False, config=None, trace=None):
    folder = Path(folder)
    report = archived(folder,period=True)
    out = dict(day=report["as_of"], version=report["version"], verified=True, legacy=False,
               replayed=False, changes=[])
    if report["version"] in PRIOR:
        check(not replay and config is None and trace is None, "旧报告只支持原始归档校验，缺少封存输入")
        out.update(legacy=True, scope="旧版仅核对归档 JSON、日期与版本，未补造证据")
        return out
    lock = report["evidence_lock"]
    out["frozen_at"] = lock["frozen_at"]
    if report.get("frequency"):
        check(not replay and config is None and trace is None, "请对指定日报单独复算、追查规则或比对配置")
        check([r["day"] for r in lock["daily"]] == report["dates"], "汇总日期不符")
        for ref in lock["daily"]:
            check(iso(ref["day"]) == ref["day"], "日期格式不符")
            check(link(archived(folder.parent/ref["day"])) == ref, "汇总引用的日报发生变化")
        out.update(scope="汇总正文与关联日报", days=len(lock["daily"]))
        return out
    current = versions()
    prior = lock["previous"]
    if prior:
        day = iso(prior["day"])
        check(day == prior["day"] and day < report["as_of"], "前期日报日期不符")
        path = folder.parent/day
        if path.exists():
            check(link(archived(path)) == prior, "前期日报与引用不符")
            out["previous"] = "已核对前期日报 "+day
        else:
            out["previous"] = "缺少前期日报 "+day+"，只核对本期"
    # 仅识别经过逐字节核实的文件迁移。新日报的版本清单仍记录真实源码摘要。
    if current["context"] != lock["versions"]["context"]:
        prior_context = archive_scripts(current["context"])
        if prior_context is not None and prior_context == lock["versions"]["context"]:
            out["layout_migrated"] = True
            current["context"] = prior_context
    changed = [k for k in current if current[k] != lock["versions"][k]]
    if config is not None:
        if sha(encoded(read(Path(config)))) != lock["configuration"]:
            changed.append("configuration")
    inspect = inspect_series
    if replay and "signal" in changed:
        from archive_rules import daily_compatible
        check(daily_compatible(lock["versions"]["signal"],current["signal"],report["version"]),
              "计算规则或交易日历已变，请用归档时的项目与日历复算")
        from frozen.scan import inspect_series as inspect
        out["original_signal"] = True
    if replay:
        check("calendar" not in changed, "计算规则或交易日历已变，请用归档时的项目与日历复算")
    count = _inputs(folder,report,replay,inspect)
    if trace is not None:
        out["trace"] = rule_trace(report,trace)
    out.update(scope="日线与信号复算，不重算组合和研究统计" if replay else "日报正文、有效行情和封存清单",
               changes=changed, symbols=count, replayed=replay, blocked=lock["blocked"])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    parser.add_argument("folder",type=Path,help="日报、周报或月报目录")
    parser.add_argument("--replay",action="store_true",help="用封存的有效日线重算日报信号")
    parser.add_argument("--config",type=Path,help="比对原配置的内容指纹")
    parser.add_argument("--trace",help="按 B2、W362 等参照或规则编号核对日报信号、反证和研究结果")
    parser.add_argument("--json",action="store_true")
    a = parser.parse_args(argv)
    try:
        result = verify(a.folder,replay=a.replay,config=a.config,trace=a.trace)
    except INPUT_ERRORS + (EOFError,zlib.error) as exc:
        print("复核未完成　"+explanation(exc),file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        print(result["day"],"V"+result["version"],"校验通过　"+result["scope"])
        if result.get("layout_migrated"):
            print("文件布局已变，原版校验清单与现有程序的对应关系已核实。")
        if "previous" in result:
            print(result["previous"])
        if "trace" in result:
            index = result["trace"]
            print("命中","、".join(index["matched"]),index["note"])
            for r in index["rules"]:
                print("基线" if r["profile"]==index["profile"] else "实验",r["id"],r["scope"],
                      "参照","、".join(r["refs"]),r["condition"],r["failure"])
            print("关联标的",len(index["rows"]),"研究口径",index["study_mode"])
            for row in index["rows"]:
                print(row["id"],row["symbol"],row["environment"],row["stage"],
                      (row["signal"] or {}).get("type",""),"、".join(e["event"] for e in row["events"]),
                      "研究结论",(row["study"] or {}).get("label","无对应检验"))
                print("反证","、".join(row["counter"]))
        if "symbols" in result:
            print("有效标的",result["symbols"],"阻断项",result["blocked"])
        if result["changes"]:
            labels = dict(signal="信号程序",context="复盘程序",calendar="交易日历",registry="规则目录",
                          reference="参考知识库",configuration="输入配置")
            print("当前环境与归档不同　"+"、".join(labels[k] for k in result["changes"]))
    return int(bool(result["changes"]))


if __name__=="__main__":
    sys.exit(main())
