"""按可见时刻复核宏观状态、首次公布值和修订，以及原有风格与行业假设。"""
from datetime import datetime, timedelta
from pathlib import Path

from benchmark_report import FIELDS, ResearchReport
from casebook import VERSION, check
import macro_engine
from macro_report import render
import quality
import quality_engine as qe
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/macro-demo.json"
DAY = "2026-06-12"
CLOSE = "T23:00:00+08:00"
AT = DAY + CLOSE
INPUTS = FIELDS - {"benchmark"}
READING = (
    ("20250105", "L13", "货币政策和地方债流动性假设"),
    ("20250124", "L57", "美元指数与离岸汇率的对照"),
    ("20250124", "L271", "反例 · 大幅降息也可能反映需求疲弱"),
    ("20250127", "L35", "利率预期与产业资本的融资条件"),
    ("20250427", "L94", "融资环境与信用解释的适用范围"),
    ("20251221", "L19", "风险偏好变化与消费板块配置假设"),
)


def _reading(day, strict):
    # 纪要缺精确上线时刻，严格视图不展示。状态计算从不读取讲者观点。
    return [] if strict else [dict(note=n, anchor=a, topic=t) for n, a, t in READING if n < day.replace("-", "")]


def _asof(rows, day, point, strict):
    return [r for r in rows if r["date"] <= day and qe._instant(r["known"]) <= point and
            (not strict or (r.get("collected") and qe._instant(r["collected"]) <= point))]


def _transition(old, new):
    if not old:
        return "回看起点，暂无前一截面。"
    status = new["status"]
    prefix = f"由{old['status']}转为{status}" if old["status"] != status else f"仍为{status}"
    changed = [f["label"] for f, prior in zip(new["factors"], old["factors"]) if f["signal"] != prior["signal"]]
    return prefix + ("，方向或可用性有变化的指标为" + "、".join(changed) + "。" if changed else "，五项方向未变。")


def _key(row):
    return row["market"], qe._norm(row["style"]), qe._norm(row["sector"])


def _name(row):
    return " · ".join((row["market"], row["style"], row["sector"]))


def _impact(prior, current):
    """固定前一截面的行业条件，用当前可见宏观值复算，隔离换表带来的变化。"""
    out = []
    previous = {_key(x): x for x in prior["exposures"]} if prior else {}
    latest = {_key(x): x for x in current["exposures"]}
    for key, item in previous.items():
        before = item["latest"]["status"]
        after = macro_engine.impact(current["latest"], item["weights"])["status"]
        row = latest.get(key)
        change = f"原假设由{before}转为{after}" if before != after else f"原假设仍为{after}"
        if not row:
            change += "。现表已移除此项，仅回看原条件"
        elif row["weights"] != item["weights"] or row["thesis"] != item["thesis"]:
            change += f"。映射已变，按新条件为{row['latest']['status']}，两种口径分开记录"
        out.append(_name(item) + "　" + change + "。")
    for key, row in latest.items():
        first, now = row["first"]["status"], row["latest"]["status"]
        if key not in previous:
            out.append(_name(row) + f"　无可比前项，当前为{now}，不能追认前期状态。")
        if first != now:
            out.append(_name(row) + f"　固定现表，首发口径为{first}，最新可见口径为{now}。")
    return out or ["缺少可见的风格与行业假设，无法核对原结论。"]


def _replay(rows, local_day, at, strict):
    history, prior = [], None
    limit = qe._instant(at)
    for lag in range(min(5, local_day.toordinal() - 1), -1, -1):
        day = (local_day - timedelta(days=lag)).isoformat()
        stamp = day + CLOSE if lag else at
        point = qe._instant(stamp)
        check(point <= limit, "历史截面不能晚于查询时刻")
        visible = _asof(rows, day, point, strict) if lag else rows
        if not visible and not history and lag:
            continue
        result = macro_engine.analyze(visible, day)
        state = result["latest"]
        history.append(dict(date=day, at=stamp, first=result["first"]["status"], latest=state["status"],
                            support=state["support"], pressure=state["pressure"], neutral=state["neutral"],
                            missing=state["missing"], transition=_transition(prior and prior["latest"], state),
                            exposure_date=result["exposure_date"],
                            sources=[[f["sha256"], f["previous_sha256"]] for f in state["factors"]]))
        if not lag:
            result["impact"] = _impact(prior, result)
            result["transition"] = history[-1]["transition"]
            result["history"] = history
            return result
        prior = result


def run(root, args):
    check(isinstance(args, dict) and set(args) <= INPUTS, "宏观查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存个人资料的完整版本")
    demo, strict = args["demo"], args.get("strict", False)
    panel = args.get("q", "GLOBAL" if demo else "")
    check(isinstance(panel, str) and panel.strip(), "请填写宏观面板编号")
    panel = panel.strip()
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    local_day = qe._day(day)
    at = args.get("at") or day + CLOSE
    limit = qe._instant(at)
    check(limit.astimezone(quality.BEIJING).date() >= local_day, "截止时刻早于北京时间资料日，请核对日期和时区")
    view = qe.snapshot(quality.checked(dataset), day, at, strict)
    rows = [r for r in view["history"] if r["kind"] in qe.PANEL_KINDS and r["id"] == panel]
    check(rows, "此截点没有该宏观面板的可见资料，请核对面板编号、批次、时间和采集条件")
    result = _replay(rows, local_day, at, strict)
    state, first = result["latest"], result["first"]
    notes = result["warnings"]
    if demo or any("模拟" in r["source"] or "虚构" in r["source"] for r in rows):
        notes.append("含虚构教学数据，市场、行业与研究假设仅供练习。")
    if any(not r.get("license") for r in rows):
        notes.append("部分资料未注明使用范围，请核对授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > limit for r in rows):
        notes.append("含当时尚未采集或采集时间不明的记录。勾选严格采集条件后重算。")
    if imported and qe._instant(imported) > limit:
        notes.append("本批资料入库晚于本次可用截止，属于事后重建。核对当时本机版本请另设入库截止。")
    if not any(r["kind"] == "macro" and r["date"] == day for r in rows):
        notes.append("未见资料日的新观测，先核对指标日期与有效期，不能据此确认当天变化。")
    if first["status"] != state["status"]:
        notes.append("首发与最新口径给出不同状态。前者仅作同口径对照，请以各截点实际可见资料复原原判断。")
    notes.append("方向和行业敏感度均为研究假设。需另查盈利、估值与量价反证，不据此改写买点或仓位。")
    summary = [f"五项中支持 {state['support']}、承压 {state['pressure']}、持平 {state['neutral']}、"
               f"待核 {state['missing']}。最新状态为{state['status']}。",
               f"首发口径为{first['status']}。" + ("请对照两期的首次公布与最新记录。" if result["revisions"] else "最近两期未见修订或撤回。"),
               result["transition"]]
    result.update(schema="macro-1", version=VERSION, demo=demo, panel=panel, day=day, at=at, strict=strict,
                  revision=revision, vintage=args.get("vintage", ""), imported=imported, summary=summary,
                  reading=_reading(day, strict), evidence=rows, evidence_hash=quality.digest(rows),
                  warnings=list(dict.fromkeys(notes)))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


class MacroReport(ResearchReport):
    def add_query(self, parser):
        parser.add_argument("--q", help="宏观面板编号，模拟使用 GLOBAL")
        parser.add_argument("--day", help="观测资料日 YYYY-MM-DD，按北京时间回看")

    def query(self, report):
        check(INPUTS - {"q"} <= report.keys() and report.get("revision") and report.get("panel"),
              "报告缺少查询条件、面板或版本")
        return dict({k: report[k] for k in INPUTS - {"q"}}, q=report["panel"])


_report = MacroReport("macro", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
