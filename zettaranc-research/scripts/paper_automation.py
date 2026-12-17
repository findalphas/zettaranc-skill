"""独立的本机授权。只在已获授权的收盘任务核验日报后登记，不启动任何新联网任务。"""
import gzip
import json
import os
from pathlib import Path
import tempfile

import paper
import paper_store as store
from paper_store import check, _inspect
from portfolio import unique
from quotes import instant
import report_evidence as proof


def _path(root):
    return store.ledger(Path(root)/"private"/"paper").with_name("approval.json")


def _approval(on):
    return json.dumps(dict(schema="paper-close-1", enabled=on), sort_keys=True).encode()


def coverage(root, at=None):
    """按收盘任务及归属日保留已核日志的末次状态。未产生日志不推断为缺跑。"""
    import automation_engine as engine
    now = store.now()
    stamp = instant(at) if at else now
    check(stamp <= now, "不能提前查看未来的任务日志")
    by_job = {}
    # recent 按登记时刻倒序，同一时刻以最终状态在前。全量使用同一套签名核验。
    for event in engine.recent(root, limit=2**63-1):
        if event["kind"] == "close" and instant(event["at"]) <= stamp:
            by_job.setdefault(event["id"], {}).setdefault(event["date"], event)
    result = []
    for job, days in sorted(by_job.items()):
        group = dict(job=job, first=min(days), last=max(days), logged_days=len(days),
                     success=0, missed=0, failed=0, blocked=0, pending=0, rest=0,
                     missed_dates=[], failed_dates=[], blocked_dates=[], pending_dates=[])
        for day in sorted(days):
            state = days[day]["status"]
            key = state if state in ("success","missed","failed","blocked","rest") else "pending"
            group[key] += 1
            if key+"_dates" in group:
                group[key+"_dates"].append(day)
        result.append(group)
    return result


def status(root):
    path = _path(root)
    info = _inspect(path)
    active = False
    if info:
        check(info.st_size <= 128, "自动登记设置异常")
        raw = path.read_bytes()
        check(raw in (_approval(True), _approval(False)), "自动登记设置无效，请重新确认")
        active = raw == _approval(True)
    return dict(enabled=active, note="仅处理已授权收盘任务的本机日报，沿用模拟账本参数，不新增行情请求。"
                "执行中的任务自然结束。停用不删除账本。")


def enable(root, enabled, confirmed):
    check(type(enabled) is bool and confirmed is True, "请确认是否切换收盘后的模拟登记")
    path = _path(root)
    with store.writing(path):
        _inspect(path)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stage:
            tmp = Path(stage.name)
            stage.write(_approval(enabled))
            stage.flush()
            os.fsync(stage.fileno())
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return status(root)


def _batch(folder, report):
    check(not report.get("frequency") and report["synthetic"] is False and report.get("rows"),
          "仅接受含有效标的的个人日报")
    check(proof.archived(folder) == report, "核验后归档已变更")
    proof.verify(folder, replay=True)
    lock = report["evidence_lock"]
    check(instant(lock["frozen_at"]) <= store.now(), "封存时间异常")
    tables = json.loads(gzip.decompress(proof._check_snapshot(folder, lock)), object_pairs_hook=unique)
    decisions, bars = [], {}
    source = proof.link(report)["sha256"]
    for row in report["rows"]:
        roles = lock["datasets"][row["id"]]["roles"]
        for symbol, role in ((row["symbol"], "stock"), (row["benchmark"], "market")):
            series = tables[roles[role]]
            if symbol in bars:
                # 复用基准时允许历史起点不同，重叠的同日价格仍由账本逐条核对。
                if series is not bars[symbol]:
                    bars[symbol] = bars[symbol] + series
            else:
                bars[symbol] = series
        active = row["signal"] or {}
        events = [entry["event"] + " " + str(entry["line"]) for entry in row["events"]]
        danger = bool({"danger", "failed"} & set(row["flags"]))
        reasons = []
        if not active or not row["is_new"]:
            reasons.append("沿用旧信号" if active else "当日无新信号")
        if danger:
            reasons.append("存在出货或破位风险")
        if row["environment"] in ("防守", "未知"):
            reasons.append("环境不允许或未核实")
        if row["invalidated"]:
            reasons.append("同日有信号失效")
        decisions.append(dict(symbol=row["symbol"], date=row["date"], close=row["close"],
                              stop=active.get("line"), signal=active.get("type", ""), events=events,
                              benchmark=row["benchmark"], environment=row["environment"],
                              sector=row["sector_symbol"] or "", passed=not reasons,
                              reason="，".join(reasons) or "当日新信号通过模拟观察条件",
                              known_at=row["observed_at"], basis=row["basis"], source=source))
    symbols = {r["symbol"] for r in decisions}
    pool = {s for group in report["pools"].values() for s in group}
    failed = {f["id"]: f["reason"] for f in report["failures"]}
    for symbol in sorted(pool - symbols):
        check(symbol in failed, "关注池缺项与归档不一致")
        decisions.append(dict(symbol=symbol, date=report["as_of"], passed=False, source=source,
                              reason="日报未通过核验项 · "+failed[symbol][:360]))
    return decisions, bars


def capture(root, folder, report):
    if not status(root)["enabled"]:
        return ""
    folder = Path(folder)
    check(folder.resolve() == folder and Path(root)/"local/workbench/reports" in folder.parents,
          "只允许本机工作台的个人收盘日报")
    for key in ("report.json", "digest", "report.md", proof.INPUTS):
        check(_inspect(folder/key), "日报证据不全")
    decisions, bars = _batch(folder, report)
    path = Path(root)/"local/paper"
    chain = store.read(store.ledger(path))
    cfg = chain[0]["payload"]["config"] if chain else {}
    # 同一入口保留首次判断。主动与自动登记分账，共享原行情校验。
    existing = {(p["symbol"], p["date"]): p for e in chain
                for p in e["payload"]["decisions"] if p.get("channel") == paper.plans_api.AUTO}
    additions = []
    for r in decisions:
        prior = existing.get((r["symbol"], r["date"]))
        if not prior:
            additions.append(r)
        else:
            check(not prior["basis"] or not r.get("basis") or prior["basis"] == r["basis"],
                  "既有判断价格口径不符")
            check(prior["close"] is None or r.get("close") is None
                  or abs(prior["close"]-r["close"]) <= max(1e-9, prior["close"]*1e-8),
                  "既有判断收盘价不符")
    if not status(root)["enabled"]:
        return ""
    result = paper.update(path, additions, bars, automatic=True, **cfg)
    import simulation_account
    addition = simulation_account.capture(root, decisions, bars)
    return f"，模拟登记新增 {len(additions)} 项，保留原判断 {len(decisions)-len(additions)} 项，账本共 {result['count']} 项" + addition
