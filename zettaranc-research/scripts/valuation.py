"""财务与估值的工作台、命令行和历史核验共用入口。只读质量中心，不写正式信号。"""
import argparse
from datetime import datetime
import json
from pathlib import Path

from casebook import VERSION, check
from portfolio import unique
import quality
import quality_engine as qe
import valuation_engine as engine
from valuation_report import render


DEMO = Path(__file__).resolve().parents[1] / "data/valuation-demo.json"
DAY = "2026-06-12"
AT = "2026-06-13T06:00:00+08:00"
FIELDS = {"demo", "q", "day", "at", "strict", "revision", "vintage", "assumptions"}
RELEVANT = {"identity", "action", "bar", "statement", "estimate"}


def select_version(root, args, template_file):
    check(type(args.get("demo")) is bool, "请明确选择模拟或个人研究")
    revision = args.get("revision", "")
    vintage = args.get("vintage", "")
    check(isinstance(revision, str) and isinstance(vintage, str), "版本和入库时刻应为字符串")
    if args["demo"]:
        template = quality.parse(template_file.read_bytes())
        key = quality.digest(template)
        check(not vintage and revision in ("", key), "模拟研究仅使用内置模板版本")
        return key, template, [], ""
    selected, data, versions = quality.load(root, revision, qe._instant(vintage) if vintage else None)
    imported = next((v["imported"] for v in versions if v["revision"] == selected), "")
    return selected, data, versions, imported


def _visible(data, day, at, strict, query):
    all_rows = qe.snapshot(quality.checked(data), day, at, strict)
    identity = qe.resolve(all_rows, query)

    def keep(r):
        if r["kind"] == "calendar":
            return r["market"] == identity["market"] and r["date"] == day
        if r["kind"] == "bar" and r["date"] != day:
            return False
        return r["id"] == identity["id"] and r["kind"] in RELEVANT

    # 不带出同批其他持仓、证券、日线或历史诊断信息。
    view = {part: [r for r in all_rows[part] if keep(r)] for part in ("records", "history")}
    view["issues"] = list(qe._issues(view))
    return identity, view


def _revisions(rows):
    previous = {}
    changes = []
    for row in rows:
        if row["kind"] not in ("statement", "estimate"):
            continue
        key = row["kind"], row["date"], row.get("period", "")
        prior = previous.get(key)
        previous[key] = row
        if not prior:
            continue
        same = row["standard"] != "other" and all(row[f] == prior[f] for f in ("standard", "scope", "currency"))
        fields = qe.STATEMENT if row["kind"] == "statement" else qe.ESTIMATE
        for field in fields.split():
            before, after = engine.amount(prior, field), engine.amount(row, field)
            if same and before == after:
                continue
            delta = after - before if same and before is not None and after is not None else None
            changes.append(dict(kind=key[0], date=key[1], period=key[2], metric=field, before=before,
                                after=after, delta=delta, currency=row["currency"], previous_currency=prior["currency"],
                                comparable=same, known=row["known"], previous_known=prior["known"],
                                version=row["version"], sha256=row["sha256"], previous_sha256=prior["sha256"]))
    return changes


def run(root, args):
    check(set(args) <= FIELDS, "估值查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "指定范围没有个人快照。请先到数据质量预览并确认导入含财报的完整版本")
    demo = args["demo"]
    query = args.get("q", "GROWTH" if demo else "")
    check(isinstance(query, str) and 0 < len(query.strip()) <= 100, "请填写证券代码、稳定 ID 或名称")
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    qe._day(day)
    at = args.get("at") or (AT if demo and day == DAY else day + "T23:59:59+08:00")
    qe._instant(at)
    strict = args.get("strict", False)
    identity, view = _visible(dataset, day, at, strict, query.strip())
    settings = args.get("assumptions")
    if settings is None and demo and identity["id"] == "CYCLE":
        settings = {"style": "cycle"}
    result = engine.analyze(view, identity, day, settings)
    evidence = view["history"]
    issues = list(view["issues"])
    if not any(r["kind"] == "statement" for r in evidence):
        issues.append("需要结构化 statement。旧版 financial 的自由文本指标不会被猜测为可比财报。")
    if any(not r.get("license") for r in evidence):
        issues.append("部分记录未说明使用范围，请核对来源授权后再转发。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > qe._instant(at) for r in evidence):
        issues.append("含当时未采集或采集时刻未知的记录。若要复原实际可得资料，请启用严格采集。")
    result.update(version=VERSION, schema=1, demo=demo, identity=identity, day=day, at=at, strict=strict,
                  revision=revision, vintage=args.get("vintage", ""), imported=imported,
                  evidence=evidence, evidence_hash=quality.digest(evidence), changes=_revisions(evidence),
                  warnings=list(dict.fromkeys(result["warnings"] + issues)))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


def verify_report(root, report):
    """按原版本、整批指纹与可见时点重算。拒绝只对自带摘要做自校验。"""
    check(isinstance(report, dict) and report.get("version") == VERSION and report.get("schema") == 1,
          "报告版本不匹配，请使用出具报告时的项目版本")
    check(isinstance(report.get("identity"), dict) and report.get("revision"), "报告缺少证券或数据版本")
    check((FIELDS - {"q"}) <= report.keys() and isinstance(report["identity"].get("id"), str),
          "报告缺少查询条件或稳定证券 ID")
    args = {k: report[k] for k in FIELDS - {"q"}}
    args["q"] = report["identity"]["id"]
    rebuilt = run(root, args)
    check(quality.encoded(rebuilt) == quality.encoded(report), "复算结果与原报告不同，请检查数据、假设与文件内容")
    return dict(verified=True, fingerprint=rebuilt["fingerprint"], revision=rebuilt["revision"],
                id=rebuilt["identity"]["id"], day=rebuilt["day"])


def handle(action, obj, root):
    if action == "valuation.verify":
        raw = obj.get("report_text")
        check(isinstance(raw, str) and 0 < len(raw.encode()) <= 6 * 1024 * 1024, "请选择 6 MiB 内的估值 JSON")
        try:
            report = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique)
        except (ValueError, RecursionError) as exc:
            raise ValueError("报告 JSON 格式异常，请重新选择原文件") from exc
        check(type(obj.get("demo")) is bool and isinstance(report, dict) and report.get("demo") is obj["demo"],
              "报告与当前模式不符，请核对模拟或个人研究")
        return verify_report(root, report)
    if action == "valuation.list":
        check(set(obj) <= {"demo", "vintage", "revision"}, "版本查询字段不正确")
        revision, _, versions, _ = select_version(root, obj, DEMO)
        return dict(revision=revision, revisions=versions)
    check(action == "valuation.run", "不支持的估值操作")
    result = run(root, obj)
    # 浏览器转为 Number 可能丢失整数精度或 1.0 的表示。直接下载可复核的原始 JSON。
    return dict(result, json_text=quality.encoded(result).decode("utf8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    parser.add_argument("--demo", action="store_true", help="使用离线模拟财报")
    parser.add_argument("--q", help="证券 ID、代码或名称")
    parser.add_argument("--day", help="交易日 YYYY-MM-DD")
    parser.add_argument("--at", help="首次可见截止，含时区")
    parser.add_argument("--strict", action="store_true", help="同时要求在此时已经采集")
    parser.add_argument("--revision", default="", help="完整质量版本指纹")
    parser.add_argument("--vintage", default="", help="本机入库截止，含时区")
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--style", choices=["growth", "cycle"], help="成长预测或周期正常化")
    opts.add_argument("--assumptions", type=Path, help="包含 style、years、scenarios 的 JSON")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--verify", type=Path, help="按原数据版本复算完整 JSON 报告")
    parser.add_argument("--out", type=Path, help="另存到新文件，不覆盖已有报告")
    a = parser.parse_args(argv)
    try:
        if a.verify:
            check(not (a.demo or a.q or a.day or a.at or a.strict or a.style or a.assumptions or a.revision
                       or a.vintage or a.out or a.format != "json"), "复算时只传 --verify 和报告文件")
            report = json.loads(a.verify.read_text("utf-8-sig"), object_pairs_hook=unique)
            print(quality.encoded(verify_report(quality.ROOT, report)).decode())
            return
        args = {k: v for k, v in vars(a).items() if k in FIELDS and v is not None}
        if a.assumptions:
            args["assumptions"] = quality.parse(a.assumptions.read_bytes())
            check(isinstance(args["assumptions"], dict), "假设文件须为 JSON 对象")
        elif a.style:
            args["assumptions"] = {"style": a.style}
        result = run(quality.ROOT, args)
        output = result["markdown"] if a.format == "md" else quality.encoded(result).decode()
        if a.out:
            with a.out.open("x", encoding="utf8", newline="\n") as f:
                f.write(output)
            print("已保存", a.out)
        else:
            print(output)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
