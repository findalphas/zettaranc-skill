"""产业链与供需。工作台、CLI 与报告重算使用同一质量快照。"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from math import fsum
from pathlib import Path

from casebook import VERSION, check
from portfolio import unique
import quality
import quality_engine as qe
import supply_company as firms
import supply_engine as engine
from supply_report import render
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/supply-demo.json"
DAY, AT = "2026-06-12", "2026-06-13T06:00:00+08:00"
PRODUCTS = ("DRAM", "NAND", "HBM")
FIELDS = {"demo", "q", "product", "day", "at", "strict", "revision", "vintage", "assumptions"}


def _scope(view, target, day):
    """仅保留实际涉及的持仓链、当期成员和可见依据。旧持仓中的股票不带出私人明细。"""
    companies = qe._latest(view, "identity")
    positions = qe._latest(view, "holding")
    exposure = qe.lookthrough(view, target["id"])
    visited, pending, funds = set(), [target["id"]], []
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        identity = companies.get(key)
        if not identity or identity["asset"] != "etf" or identity["state"] != "listed":
            continue
        holding = positions.get(key)
        if holding:
            funds.append(holding)
            pending.extend(m["id"] for m in holding["members"] if m["weight"] > 0)
    stocks = set(exposure["weights"])
    symbols = set()
    for uid in sorted(visited):
        active = companies.get(uid)
        if active and active["state"] == "listed":
            symbol = qe._symbol(active["symbol"])[0]
            check(symbol not in symbols, "穿透范围内同一证券代码对应多个在市 ID，请先核对身份")
            symbols.add(symbol)
    quoted = stocks | {target["id"]}
    markets = {companies[key]["market"] for key in quoted}
    # 比较相同的两个端点，避免成员各自补价或换窗口。优先用所查证券的首条交易记录。
    dt = date.fromisoformat(day)
    begin = (dt - timedelta(days=min(31, dt.toordinal() - 1))).isoformat()
    starts = [r for r in view["records"] if r["kind"] == "bar" and r["id"] in quoted
              and begin <= r["date"] < day and r["status"] == "trading"]
    start = min((r["date"] for r in starts if r["id"] == target["id"]),
                default=min((r["date"] for r in starts), default=None))

    fund_ids = {r["id"] for r in funds}

    def keep(row):
        k, uid = row["kind"], row["id"]
        if k == "identity":
            return uid in visited
        if k == "holding":
            return uid in fund_ids
        if k == "calendar":
            return row["market"] in markets and row["date"] in (start, day)
        if k == "bar":
            return uid in quoted and row["date"] in (start, day)
        return uid in stocks and (k in ("supply", "commitment", "action")
                                  or (k == "statement" and row["period"] == "FY"))

    grouped, calendar = defaultdict(list), {}
    for r in view["records"]:
        if keep(r):
            if r["kind"] == "calendar":
                calendar[r["market"], r["date"]] = r
            else:
                grouped[r["id"]].append(r)
    evidence = [r for r in view["history"] if keep(r)]
    return companies, exposure, funds, grouped, calendar, evidence, start


def _distribution(members, product):
    """只用同一受观测月份的可比产品。按证券持仓原始权重展示方向，不拼接多币种金额。"""
    series = [(m["weight"], m["products"][product]) for m in members]
    month = max((p["latest"]["date"] for _, p in series if p["latest"]), default=None)
    rows = [(w, p) for w, p in series if p["latest"] and p["latest"]["date"] == month]
    coverage = fsum(w for w, p in rows if p["revenue"] is not None)
    comparable = fsum(w for w, p in rows if p["changes"]["revenue"] is not None)
    pairs = [(w, p["changes"]["asp"], p["changes"]["shipments"]) for w, p in rows
             if p["changes"]["asp"] is not None and p["changes"]["shipments"] is not None]
    up = fsum(w for w, price, volume in pairs if price < 0 and volume > 0)
    down = fsum(w for w, price, volume in pairs if price < 0 and volume < 0)
    return dict(month=month, coverage=coverage, comparable_coverage=comparable, price_down_volume_up=up,
                both_down=down, lagging=fsum(w for w, p in series if p["latest"] and p["latest"]["date"] != month))


def _relationships(members):
    """只按资料给出的客户名分组，不猜测别名，不合并可能相互抵扣的合同金额。"""
    groups = {}
    for member in members:
        for d in member["deals"]:
            if not d["active"]:
                continue
            key = d["customer"]
            item = groups.setdefault(key, dict(customer=key, suppliers=set(), products=set(),
                                               agreements=0, paid=0, proposed=0))
            item["suppliers"].add(member["identity"]["symbol"])
            item["products"].add(d["product"])
            item["agreements"] += 1
            item["paid"] += d["status"] == "paid"
            item["proposed"] += d["status"] == "proposed"
    return [dict(row, suppliers=sorted(row["suppliers"]), products=sorted(row["products"]))
            for _, row in sorted(groups.items())]


def run(root, args):
    check(set(args) <= FIELDS, "供需查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "缺个人资料版本，请先在数据质量页预览并确认导入完整快照")
    demo = args["demo"]
    query = args.get("q", "DRAM.US" if demo else "")
    check(isinstance(query, str) and 0 < len(query.strip()) <= 100, "请填写证券代码、名称或稳定 ID")
    product = args.get("product", "DRAM")
    check(product in PRODUCTS, "请选择 DRAM、NAND 或 HBM")
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    qe._day(day)
    at = args.get("at") or (AT if demo and day == DAY else day + "T23:59:59+08:00")
    qe._instant(at)
    strict = args.get("strict", False)
    view = qe.snapshot(quality.checked(dataset), day, at, strict)
    identity = qe.resolve(view, query.strip())
    companies, exposure, funds, grouped, calendar, evidence, start = _scope(view, identity, day)
    assumptions = engine.analyze([], args.get("assumptions"))["assumptions"]
    members = []
    for uid, weight in exposure["weights"].items():
        rows = grouped[uid]
        products = {key: engine.analyze([r for r in rows if r["kind"] == "supply" and r["product"] == key],
                                        assumptions) for key in PRODUCTS}
        company, deals = firms.company(rows, companies[uid], calendar, start, day)
        members.append(dict(identity=companies[uid], weight=weight, products=products, company=company, deals=deals))
    members.sort(key=lambda m: (-m["weight"], m["identity"]["id"]))
    total_return = firms.window_return(grouped[identity["id"]], calendar, identity, start, day)
    rollup = _distribution(members, product)
    month = rollup["month"]
    warnings = list(exposure["issues"])
    summary = []
    if demo or any("模拟" in x["source"] or "虚构" in x["source"] for x in evidence):
        warnings.append("含虚构教学数据，持仓、价格和合作条款不代表实际机构或公司。")
    if identity["asset"] == "etf":
        summary.append(f"穿透后有 {len(members)} 只可识别个股，未覆盖 {exposure['uncovered']:.2%}。"
                       "按当期基金持仓权重统计，不代表厂商市占率或产品收入占比。")
        warnings.append("不合并不同币种、规格或厂商的金额，权重不作归一化，不能将成分股表现视为基金回报。")
    else:
        summary.append("当前为单一公司。仅展示该公司可见的产品、客户和财务资料，不能据此外推整个行业。")
    if month:
        if identity["asset"] == "etf":
            summary.append(f"{month} · {product} 收入可算权重 {rollup['coverage']:.2%}，"
                           f"可比权重 {rollup['comparable_coverage']:.2%}。"
                           f"价跌量增占 {rollup['price_down_volume_up']:.2%}，量价齐跌占 {rollup['both_down']:.2%}。")
        elif members:
            summary.extend(members[0]["products"][product]["signals"])
        if rollup["lagging"]:
            warnings.append(f"有 {rollup['lagging']:.2%} 的持仓最新月早于 {month}，未拼接到同月统计。")
        if (date.fromisoformat(day) - date.fromisoformat(month)).days > 62:
            warnings.append("最新月报距查询日已超过 62 天，请核实是否缺报。")
    else:
        warnings.append(f"当前范围无 {product} 月度整表，未用其他产品或现货价格补齐。")
    if total_return is None:
        warnings.append("所查证券缺共同窗口的可核复权价，不推算回报。")
    if any(not x.get("license") for x in evidence):
        warnings.append("有记录未注明使用范围，请另行核实授权。")
    if not strict and any(not x.get("collected") or qe._instant(x["collected"]) > qe._instant(at) for x in evidence):
        warnings.append("含当时尚未采集或采集时间不明的资料。可切换严格模式进行对照。")
    warnings.append("现货与合约价需要独立追踪。预付款、扩产和采购承诺可能重叠，不相加，也不直接推导股价。")
    result = dict(schema="supply-1", version=VERSION, demo=demo, identity=identity, day=day, at=at, strict=strict,
                  product=product, assumptions=assumptions, revision=revision, vintage=args.get("vintage", ""),
                  imported=imported, evidence=evidence, evidence_hash=quality.digest(evidence), holdings=funds,
                  exposure=exposure, uncovered=exposure["uncovered"], members=members,
                  relationships=_relationships(members), **rollup,
                  return_start=start, return_end=day, adjusted_return=total_return, summary=summary,
                  warnings=list(dict.fromkeys(warnings)))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


def verify_report(root, report):
    """按原版本、整批指纹与可见时点重算。拒绝只对自带摘要做自校验。"""
    check(isinstance(report, dict) and report.get("version") == VERSION and report.get("schema") == "supply-1",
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
    if action == "supply.verify":
        raw = obj.get("report_text")
        check(isinstance(raw, str) and 0 < len(raw.encode()) <= 6 * 1024 * 1024, "请选择 6 MiB 内的供需 JSON")
        try:
            report = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique)
        except (ValueError, RecursionError) as exc:
            raise ValueError("报告 JSON 格式异常，请重新选择原文件") from exc
        check(type(obj.get("demo")) is bool and isinstance(report, dict) and report.get("demo") is obj["demo"],
              "报告与当前模式不符，请核对模拟或个人研究")
        return verify_report(root, report)
    if action == "supply.list":
        check(set(obj) <= {"demo", "vintage", "revision"}, "版本查询字段不正确")
        revision, _, versions, _ = select_version(root, obj, DEMO)
        return dict(revision=revision, revisions=versions)
    check(action == "supply.run", "不支持的供需操作")
    result = run(root, obj)
    # 浏览器转为 Number 可能丢失整数精度或 1.0 的表示。直接下载可复核的原始 JSON。
    return dict(result, json_text=quality.encoded(result).decode("utf8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    parser.add_argument("--demo", action="store_true", help="使用离线模拟持仓、供需、协议和财报")
    parser.add_argument("--q", help="证券 ID、代码或名称")
    parser.add_argument("--day", help="交易日 YYYY-MM-DD")
    parser.add_argument("--at", help="首次可见截止，含时区")
    parser.add_argument("--strict", action="store_true", help="同时要求在此时已经采集")
    parser.add_argument("--revision", default="", help="完整质量版本指纹")
    parser.add_argument("--vintage", default="", help="本机入库截止，含时区")
    parser.add_argument("--product", choices=PRODUCTS, help="DRAM、NAND 或 HBM")
    parser.add_argument("--assumptions", type=Path, help="两组价量成本变化率的 JSON 数组")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--verify", type=Path, help="按原数据版本复算完整 JSON 报告")
    parser.add_argument("--out", type=Path, help="另存到新文件，不覆盖已有报告")
    a = parser.parse_args(argv)
    try:
        if a.verify:
            check(not (a.demo or a.q or a.day or a.at or a.strict or a.product or a.assumptions or a.revision
                       or a.vintage or a.out or a.format != "json"), "复算时只传 --verify 和报告文件")
            report = json.loads(a.verify.read_text("utf-8-sig"), object_pairs_hook=unique)
            print(quality.encoded(verify_report(quality.ROOT, report)).decode())
            return
        args = {k: v for k, v in vars(a).items() if k in FIELDS and v is not None}
        if a.assumptions:
            args["assumptions"] = quality.parse(a.assumptions.read_bytes())
            check(isinstance(args["assumptions"], list), "假设文件须为两组参数数组")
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
