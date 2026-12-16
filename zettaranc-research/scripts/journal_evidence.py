"""从显式输入、公开纪要段落或可复算报告冻结决策依据，回放时不重读源材料。"""
from datetime import datetime, timedelta
from importlib import import_module
import json
import re

from casebook import check
import lookup
from portfolio import unique
import quality
import quality_engine as qe


# 只接受这些项目内的报告格式。文件路径、模块名和查询参数不能由附件指定。
REPORTS = {
    "compare-1": ("compare", "多策略比较"),
    "monitor-1": ("monitor", "策略持续监测"),
    "allocation-1": ("allocation", "组合风险与归因"),
    "macro-1": ("macro", "宏观与市场状态"),
    "structure-1": ("structure", "市场结构与资金行为"),
    "events-1": ("events", "事件与预期差"),
    "supply-1": ("supply", "产业链与供需"),
    1: ("valuation", "财务与估值"),
}
COMMON = {"kind", "title", "source", "known", "text"}
NOTE = {"note", "anchor", "cut"}
REPORT = {"schema", "version", "demo", "day", "report_at", "imported", "vintage", "collected", "strict",
          "revision", "fingerprint", "evidence_hash"}
DIGEST = re.compile("[a-f0-9]{64}")


def _items(items):
    check(isinstance(items, list) and 1 <= len(items) <= 8, "请附上 1 至 8 项判断依据")
    check(all(isinstance(i, dict) and i.get("kind") in ("manual", "note", "report") for i in items),
          "证据类型须为手工材料、纪要或原始报告")


def _coordinates(row):
    key, anchor = row["note"], row["anchor"]
    check(isinstance(key, str) and re.fullmatch("[0-9]{8}", key), "纪要日期键须为八位数字")
    check(isinstance(anchor, str) and re.fullmatch("[LW][1-9][0-9]{0,5}", anchor), "段号请填 L 或 W 加正整数")
    return lookup.date(key), anchor


def _note_known(key, cut):
    check(isinstance(cut, str) and re.fullmatch("[0-9]{8}", cut), "资料日期格式有误")
    # 所列最晚资料日和讨论日都已过完才纳入。缺精确发布时间，不推断盘中可见。
    try:
        tomorrow = datetime.strptime(max(key, lookup.date(cut)), "%Y%m%d") + timedelta(days=1)
    except (ValueError, OverflowError) as exc:
        raise ValueError("纪要可见日期无效") from exc
    return tomorrow.replace(tzinfo=qe.BEIJING).isoformat()


def _note(item, limit):
    check(set(item) == {"kind", "note", "anchor"}, "纪要仅接受日期键和正文段号")
    key, anchor = _coordinates(item)
    index = lookup.data / "sessions.json"
    check(index.resolve() == index and index.is_file(), "请核对项目内置纪要索引")
    entry = lookup.load("sessions.json").get(key)
    check(entry and "待核" not in entry["status"], "没有这场公开纪要或日期待核")
    known = _note_known(key, entry["cut"])
    check(qe._instant(known) <= limit, "纪要尚未过最晚资料日，请改选截点前的原段")
    path = lookup.data / "notes" / (key + ".md")
    check(path.resolve() == path and path.is_file(), "请核对项目内置纪要，不能通过链接读取")
    paragraphs = [text for mark, text in lookup.entries(path) if mark == anchor]
    check(len(paragraphs) == 1, "纪要中没有唯一匹配的正文段号")
    note_type = ("微博纪要，单篇发布时间未核实" if entry["local"] else "公开摘要，依据最晚资料日")
    return dict(item, known=known, cut=entry["cut"], text=paragraphs[0],
                title=key + " · " + entry["name"], source=f"{key}#{anchor} · {note_type}，按次日北京零时纳入")


def _schema(value):
    check(type(value) in (str, int) and value in REPORTS, "仅支持工作台导出的八类研究报告原始 JSON")
    return REPORTS[value]


def _verify(root, module, report):
    # V2.10 的监测查询、算法与模板仍按原版口径运行。只复原程序版本及其派生字段，
    # 逐字比对原 JSON 的所有内容，禁止把旧报告直接改名为新版。
    if report.get("schema") == "monitor-1" and report.get("version") == "2.10.0":
        args = module._report.query(report)
        rebuilt = module.run(root, args)
        for k in ("fingerprint", "markdown"):
            del rebuilt[k]
        rebuilt["version"] = "2.10.0"
        rebuilt["fingerprint"] = quality.digest(rebuilt)
        rebuilt["markdown"] = module.render(rebuilt)
        check(quality.encoded(rebuilt) == quality.encoded(report), "原版监测报告复算不一致")
        return args["q"]
    return module.verify_report(root, report)["id"]


def _monitor_lines(r):
    s = r["summary"]
    lines = [f"观察 {s['observed']}/{s['expected']}，有效窗口 {s['counts']['ok']} 个，"
             f"触发后净超额不为正 {s['failures']} 个，衰减预警 {s['alerts']} 组。"]
    alerts = [g for g in r["groups"] if g["state"] == "alert"]
    for g in alerts[:4]:
        lines.append(f"{g['rule']} · {g['market']} · {g['environment']} · {g['horizon']} 日，"
                     f"前段与近期分别 {g['reference']['n']} 和 {g['recent']['n']} 笔，"
                     f"变化 {100*g['change']:.2f} 个百分点，近似 95% 区间 "
                     f"{100*g['low']:.2f} 至 {100*g['high']:.2f}。")
    if len(alerts) > 4:
        lines.append("仅列前四组预警，其余请查原报告。")
    return lines


def _summary(r):
    if r["schema"] == "monitor-1":
        lines = _monitor_lines(r)
    elif r["schema"] == 1:
        lines = [f"{r['identity']['symbol']} 收盘 {r['price'] if r['price'] is not None else '待核'}，"
                 f"单位 {r['identity']['currency']}。"]
        for s in r["scenarios"]:
            values = ["待核" if x is None else f"{x:.3f}" for x in (s["pe_value"], s["dcf_value"])]
            lines.append(f"{s['name']}情景每股估值，市盈率法 {values[0]}，现金流折现法 {values[1]}。")
    else:
        lines = r["summary"]
    basis = "严格采集" if r["strict"] else "按可用时刻，未限定采集"
    text = [f"资料日 {r['day']}，截止 {r['at']}，{basis}。", *lines, *r["warnings"]]
    frozen = "\n".join(text)
    return frozen if len(frozen) <= 4000 else frozen[:3960] + "\n摘要已截短，完整依据请查原报告。"


def _report_known(row):
    stamps = [row["report_at"]]
    for field in ("imported", "vintage", "collected"):
        value = row[field]
        if value != "":
            stamps.append(value)
    # 报告查询截止可能早于本机入库或原始证据的采集，取最晚时刻。
    latest = max(stamps, key=qe._instant)
    try:
        stamp = qe._instant(row["report_at"])
        local_day = (qe.event_local(row["market"], stamp) if row["schema"] == "compare-1"
                     else stamp.astimezone(qe.BEIJING)).date()
    except OverflowError as exc:
        raise ValueError("报告截止时刻无法换算为北京时间") from exc
    check(qe._day(row["day"]) <= local_day, "报告资料日晚于所填截止时刻")
    return latest


def _report(root, item, demo):
    raw = item.get("report_text")
    check(set(item) == {"kind", "report_text"} and isinstance(raw, str)
          and 0 < len(raw.encode()) <= 6 * 1024 * 1024, "请提供 6 MiB 内的原始报告 JSON")
    try:
        r = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("报告 JSON 格式无效或存在重复字段") from exc
    check(isinstance(r, dict) and r.get("demo") is demo, "模拟与个人报告不能混用")
    name, label = _schema(r.get("schema"))
    try:
        uid = _verify(root, import_module(name), r)
    except (ValueError, KeyError, AttributeError, TypeError, ArithmeticError, OSError, RecursionError) as exc:
        raise ValueError("报告复算失败，请核对原文件、程序版本和本机数据批次") from exc
    collected = max((e["collected"] for e in r["evidence"] if e.get("collected")), key=qe._instant, default="")
    row = {k: r[k] for k in REPORT - {"report_at", "collected"}}
    mode = "模拟研究" if demo else "个人研究"
    row.update(kind="report", title=f"{label} · {uid}", source=f"{mode} · V{r['version']} · 原模块已复算",
               text=_summary(r), report_at=r["at"], collected=collected)
    if name == "compare":
        row["market"] = r["identity"]["market"]
    row["known"] = _report_known(row)
    return row


def _check_row(row, limit):
    kind = row["kind"]
    extra = NOTE if kind == "note" else REPORT if kind == "report" else set()
    if kind == "report" and row.get("schema") == "compare-1":
        extra = REPORT | {"market"}
    check(set(row) == COMMON | extra | {"sha256"}, "冻结证据的字段缺失或不受支持")
    qe._string(row["title"], "证据标题", 120)
    qe._string(row["source"], "证据来源", 512)
    text = row["text"]
    check(isinstance(text, str) and 0 < len(text) <= 4000 and text.strip()
          and not re.search(r"[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]", text), "证据正文须为 1 至 4000 字，可换行")
    check(qe._instant(row["known"]) <= limit, "证据晚于判断截点，请核对可用、入库及采集时刻")
    if kind == "note":
        key, _ = _coordinates(row)
        check(_note_known(key, row["cut"]) == row["known"], "纪要可见日期不符")
    if kind == "report":
        _schema(row["schema"])
        qe._string(row["version"], "报告版本", 32)
        check(type(row["demo"]) is bool and type(row["strict"]) is bool, "报告模式错误")
        check(all(isinstance(row[k], str) and DIGEST.fullmatch(row[k])
                  for k in ("fingerprint", "revision", "evidence_hash")), "报告指纹格式错误")
        check(row["known"] == _report_known(row), "报告可见时刻不符")
    check(row["sha256"] == quality.digest({k: v for k, v in row.items() if k != "sha256"}), "证据指纹不匹配")


def validate(frozen, at):
    """仅校验已冻结内容。报告批次、软件版本及纪要变更不改变历史证据。"""
    _items(frozen)
    limit = qe._instant(at)
    for row in frozen:
        _check_row(row, limit)
    check(len({r["sha256"] for r in frozen}) == len(frozen), "请勿重复添加同一证据")
    check(len(quality.encoded(frozen)) <= 96 * 1024, "本次冻结证据总量超过 96 KiB")
    return frozen


def freeze(root, items, at, demo):
    """只在显式登记和确认时解析材料；不接受外部路径或网址作为读取指令。"""
    check(type(demo) is bool, "请选择模拟或个人研究模式")
    _items(items)
    limit = qe._instant(at)
    frozen = []
    for item in items:
        if item["kind"] == "manual":
            check(set(item) == COMMON and all(isinstance(x, str) for x in item.values()),
                  "手工证据需要标题、来源、可用时刻和正文")
            row = dict(item)
            if isinstance(row["text"], str):
                row["text"] = row["text"].replace("\r\n", "\n")
        elif item["kind"] == "note":
            row = _note(item, limit)
        else:
            row = _report(root, item, demo)
        row["sha256"] = quality.digest(row)
        frozen.append(row)
    return validate(frozen, at)
