"""每日复盘的证据层。近邻、结果对照和全样本检验分别计算。"""
from datetime import date
import json

import casebook
import history
import study
from casebook import check, encoded, sha
from daily_data import path, INPUT_ERRORS, explanation
from portfolio import read
from quotes import DAY, instant
from scan import score
from study_stats import summarize


def current_book(datasets):
    items = {}
    for ident, (meta, bars) in datasets.items():
        market = {r["date"]: r for r in bars["market"][60:]}
        items[ident] = casebook.series_item(meta, bars["stock"], market, True)
    return dict(schema=1, version=casebook.BOOK_VERSION, items=items, profile="base")


def pool_study(datasets, end):
    """在本次覆盖范围内做描述性复算，任何结果均不能代替独立留出验证。"""
    plan = study.read_plan(study.DEFAULT)
    plan["end"] = str(date.fromisoformat(end) - DAY)
    if plan["end"] < plan["test_start"]:
        return dict(mode="pool", plan=plan, primary=[], reason="早于默认留出期")
    groups, events = {}, []
    for meta, bars in datasets.values():
        groups[meta["group"]] = False
        rows, _ = study.replay(meta, bars, {}, plan, {"base": {}})
        events.extend(rows)
    stats = summarize(events, groups, ["base"], plan)
    for item in stats["primary"]:
        item["exploratory_label"] = item["label"]
        item["label"] = "证据不足"
        item["reason"] = "当前股票池回算，未独立冻结，不能据此验证或计入历史分"
    return dict(mode="pool", plan=plan, primary=stats["primary"], family=stats["family"])


def frozen_study(folder, end, strict, limit, cfg, synthetic):
    """用冻结记录与逐项事件复核主统计，防止错配日期、版本或结果。"""
    raw = (folder / "lock.json").read_bytes()
    lock = json.loads(raw)
    saved = read(folder / "statistics.json")
    check(saved["lock"] == sha(raw), "研究指纹与冻结记录不符")
    check(lock.get("version")==casebook.VERSION, "旧研究只可原版复算，新日报须提供当前量价规则的研究")
    for filename in ("engine.py","price_math.py","execution.py","study.py","study_stats.py"):
        check(lock.get("code",{}).get(filename)==sha((study.HERE/filename).read_bytes()),
              "研究方法与当前信号不一致，请另行复算")
    check(lock["plan"]["end"] < end, "检验窗口须早于复盘日，禁止引用未来结果")
    groups = {}
    collected = []
    for entry in lock["items"].values():
        meta = entry["meta"]
        collected.append(instant(meta["observed_at"]))
        if meta["source"].lower() in ("synthetic", "demo", "模拟", "人工模拟"):
            check(synthetic, "禁止将模拟研究用于实际复盘")
        groups[meta["group"]] = groups.get(meta["group"], True) and meta["reviewed"]
    check(groups and groups == saved["reviewed"], "研究分组缺失或不符")
    if strict:
        check("study_available_at" in cfg, "严格模式需要历史研究实际可见时间")
        check(max(collected) <= instant(cfg["study_available_at"]) <= limit, "研究在截点尚不可见")
    events = []
    with (folder / "events.jsonl").open(encoding="utf8") as f:
        for line in f:
            row = json.loads(line)
            check(row["date"] < end and row.get("exit", row["date"]) < end, "研究事件越过复盘窗口")
            if row["variant"] == "base":
                events.append(row)
    rebuilt = summarize(events, groups, ["base"], lock["plan"])
    check(encoded(rebuilt["primary"]) == encoded(saved["primary"]), "样本外主检验与事件重算不一致")
    return dict(mode="frozen", version=lock["version"], lock=saved["lock"], plan=lock["plan"],
                primary=saved["primary"], family=rebuilt["family"],
                available_at=cfg.get("study_available_at"), retrospective=not strict)


def attach(report, datasets, cfg, root):
    end, strict = report["as_of"], report["strict"]
    if not datasets:
        return
    synthetic = report["synthetic"]
    limit = min(instant(r["cutoff"]) for r in report["rows"])
    book = None
    try:
        if "casebook" in cfg:
            book = casebook.read_book(path(root, cfg["casebook"], end))
            check(book["profile"] == "base", "案例库须为基线口径")
            if not synthetic:
                check(all(x["meta"]["source"].lower() not in ("synthetic", "demo", "模拟", "人工模拟")
                          for x in book["items"].values()), "禁止将模拟案例用于实际复盘")
        else:
            book = current_book(datasets)
        report["casebook_sha256"] = sha(encoded(book))
    except INPUT_ERRORS as exc:
        book = None
        report["failures"].append(dict(id="casebook", reason=explanation(exc)))
    stats = {}
    try:
        if "study" in cfg:
            stats = frozen_study(path(root, cfg["study"], end), end, strict, limit, cfg, synthetic)
        else:
            stats = pool_study(datasets, end)
    except INPUT_ERRORS as exc:
        report["failures"].append(dict(id="study", reason=explanation(exc)))
    report["research"] = stats
    for row in report["rows"]:
        meta, bars = datasets[row["id"]]
        name = (row["signal"] or {}).get("type", "").split(" ")[0]
        row["study"] = next((item for item in stats.get("primary", ())
                             if item["group"] == meta["group"] and item["signal"] == name), None)
        row["cases"] = None
        row["own"] = history.analogues(bars["stock"], {r["date"]: r for r in bars["market"]},
                                       cfg.get("case_limit", 3))
        if book:
            try:
                row["cases"] = casebook.search(book, row, row["symbol"], row["kind"], row["basis"],
                                               limit=cfg.get("case_limit", 3), exclude_id=row["id"],
                                               strict_at=row["cutoff"] if strict else None)
            except INPUT_ERRORS as exc:
                report["failures"].append(dict(id=row["id"], reason="案例检索失败，" + explanation(exc)))
        row["score"] = score(row)
