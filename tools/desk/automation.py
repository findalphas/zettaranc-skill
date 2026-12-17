"""工作台与命令行共用的计划、时区换算和本机授权。预览路径不创建文件。"""
from contextlib import contextmanager
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import automation_engine as engine
from casebook import check
from portfolio import unique
from quotes import MARKETS, available, digest, zone
import trading_calendar

from . import archive, pools, job_actions

BEIJING = archive.BEIJING
KINDS = job_actions.LABELS
DAY = timedelta(days=1)
DEMO_POOL = "0123456789abcdef"


def _path(root, name):
    sub = "local" if name == "plans.json" else "private"
    return archive.safe(root, root/sub/"automation"/name)


def _read(root, name):
    file = _path(root, name)
    if not file.exists():
        return {}
    obj = json.loads(file.read_bytes(), object_pairs_hook=unique)
    check(isinstance(obj, dict) and all(re.fullmatch("[0-9a-f]{16}", k) for k in obj), "本机计划格式异常")
    return obj


def _write(root, name, content):
    file = _path(root, name)
    file.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=file.parent) as folder:
        draft = Path(folder)/"next"
        draft.write_bytes(json.dumps(content, ensure_ascii=False, sort_keys=True, indent=2).encode())
        draft.replace(file)


@contextmanager
def _edit(root):
    # 短锁只保护配置，耗时任务运行期间也能立即撤销下一次执行许可。
    lock = _path(root, ".plan-lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = lock.open("xb")
    except FileExistsError:
        raise ValueError("计划正在保存，请稍后重试") from None
    try:
        fd.close()
        yield
    finally:
        lock.unlink()


def normalize(value):
    check(isinstance(value, dict), "请填写任务设置")
    kind = value.get("kind")
    hhmm = value.get("time")
    retries = value.get("retries", 0)
    pool, mode = value.get("pool", ""), value.get("mode", "csv")
    check(isinstance(kind, str) and kind in KINDS, "没有此类任务")
    check(isinstance(hhmm, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hhmm),
          "执行时刻须为北京时间 HH:MM")
    check(type(retries) is int and 0 <= retries <= 3, "重试上限应为 0 至 3")
    if kind == "close":
        check(isinstance(pool, str) and re.fullmatch("[a-f0-9]{16}",pool), "请先选择股票池")
        check(mode in ("csv","cache","live"), "行情模式无效")
    else:
        pool, mode = "", "csv"
    return dict(id=digest([kind,pool])[:16], kind=kind, time=hhmm, pool=pool, mode=mode, retries=retries)


def plans(root):
    values = _read(root, "plans.json")
    receipts = _read(root, "approvals.json") if values else {}
    for key, job in values.items():
        check(isinstance(job, dict) and normalize(job)["id"] == key and job.get("id") == key,
              "任务编号损坏，请核对本机备份")
        job["active"] = receipts.get(key) == digest(job)
    return values


def _period(job, market, anchor):
    close = job["kind"] == "close"
    target = anchor-DAY if close and market=="US" else anchor
    start = datetime.combine(anchor, time.fromisoformat(job["time"]), BEIJING)
    if close:
        if not market or market not in MARKETS:
            return target, None, "blocked"
        if not trading_calendar.covered(market, target.year):
            return target, None, "calendar_unknown"
        ready = available(market, target)
        if not ready:
            return target, None, "rest"
        start = max(start, ready.astimezone(BEIJING))
    return target, start, ""


def schedule(job, market, now, blocked="", lookup=None):
    """用交易所当地日标识复盘。北京时间午夜前开启的窗口可以延续至次日。"""
    check(now.tzinfo is not None, "执行时刻缺少时区")
    now = now.astimezone(BEIJING)
    anchor = now.date()
    previous = _period(job, market, anchor-DAY)[1]
    window = timedelta(minutes=30)
    if previous and now < previous+window:
        anchor -= DAY
    target, start, status = _period(job, market, anchor)
    end = start+window if start else None
    if blocked:
        status = "blocked"
    if not status:
        status = "early" if now < start else "missed" if now >= end else "due"
    reasons = dict(early="等待执行窗口", due="当前在 30 分钟执行窗口内", missed="窗口已过，不补跑",
                   rest="休市，跳过本次复盘", calendar_unknown=f"{market} 缺少 {target.year} 年已核定日历",
                   blocked=blocked or "股票池或市场不可用")
    last = lookup(job["id"], str(target)) if lookup else None
    final = last and (last["status"] in ("success","failed","missed","running","rest")
                      or last["status"]=="blocked" and last["attempt"]>0)
    next_run = None
    if not blocked and status in ("early","due") and not final:
        next_run = start
        if last and last["status"] == "retry" and last["retry_at"]:
            next_run = datetime.fromisoformat(last["retry_at"]).astimezone(BEIJING)
            if next_run < start or next_run >= end:
                next_run = None
    if not blocked and next_run is None and status != "calendar_unknown":
        for offset in range(1, 367):
            _, when, gap = _period(job, market, anchor+DAY*offset)
            if gap == "calendar_unknown":
                break
            if when:
                next_run = when
                break
    local = ""
    market = market if market in MARKETS else ""
    if next_run:
        offset = zone(market, next_run.date()) if market else BEIJING
        local = next_run.astimezone(offset).isoformat(timespec="minutes")
    stamp = lambda t: t.isoformat() if t else ""
    return dict(date=str(target), status=status, reason=reasons[status], start=stamp(start), end=stamp(end),
                next=stamp(next_run), zone=MARKETS[market][0] if market else "Asia/Shanghai",
                local=local), last


def _demo(job):
    kind = job["kind"]
    targets = dict(close="local/workbench/", knowledge="local/knowledge/",
                   update="local/automation/inbox/", backup="private/backups/",
                   vault="模拟原始资料库 → 模拟原始资料备份目录")
    warnings = ["演示预览，不联网、不启动任务。"]
    if kind == "vault":
        warnings.append(job_actions.VAULT_NOTICE)
    return dict(label=KINDS[kind]+(" · 模拟美股" if kind=="close" else ""),
                target=targets[kind], network=(["公开资料站、订阅与搜索服务"] if kind=="knowledge" else
                ["演示行情源"] if job["mode"]=="live" else []), revision="", scope="demo",
                blocked="", warnings=warnings, market="US" if kind=="close" else "")


def plan(root, raw, now, *, demo=False, saved=None, existing=False):
    job = normalize(raw)
    job["active"] = bool(existing and raw.get("active"))
    info = _demo(job) if demo else job_actions.inspect_job(root, job)
    if existing and not demo and (raw.get("scope") != info["scope"] or raw.get("revision") != info["revision"]):
        changed = "原始资料库或备份目录已变动" if job["kind"] == "vault" else "股票池、来源或配置已变动"
        info["blocked"] = info.get("blocked") or changed+"，请重新预览确认"
    slot, last = schedule(job, info["market"], now, info["blocked"],
                          None if demo else lambda key, day: engine.last(root, key, day))
    basis = [job, info, slot["date"], slot["start"], slot["next"], saved]
    return dict(**info, job=job, slot=slot, last=last, token=digest(basis))


def _demo_list():
    return [dict(kind=k,time=t,pool=DEMO_POOL,mode="csv",retries=n)
            for k,t,n in (("close","06:00",1),("knowledge","18:30",2),("update","19:00",0),
                          ("backup","21:00",1),("vault","22:00",0))]


def board(root, now, demo):
    warning = ""
    if demo:
        jobs = _demo_list()
        options = [dict(id=DEMO_POOL,name="模拟美股",market="US",basis="raw")]
    else:
        jobs = list(plans(root).values())
        options = []
        try:
            for pool in pools.handle("pool.list", {"demo": False},root)["pools"]:
                options.append({k:pool[k] for k in ("id","name","market","basis")})
        except (ValueError, OSError, KeyError):
            warning = "部分股票池无法读取，请检查文件和历史版本。"
    result = [plan(root, job, now, demo=demo, existing=True) for job in jobs]
    return dict(now=now.astimezone(BEIJING).isoformat(), jobs=result, pools=options,
                logs=[] if demo else engine.recent(root), warning=warning)


def handle(action, obj, root, now=None):
    now = now or datetime.now(BEIJING)
    demo = obj.get("demo")
    check(type(demo) is bool, "请选择演示或个人模式")
    if action == "automation.list":
        return board(root, now, demo)
    if action == "automation.preview":
        raw = normalize(obj["job"])
        prior = None if demo else plans(root).get(raw["id"])
        return plan(root, raw, now, demo=demo, saved=prior)
    check(not demo, "模拟模式仅供预览")
    check(action in ("automation.pause","automation.stop","automation.enable"), "不支持的任务操作")
    with _edit(root):
        if action == "automation.stop":
            _write(root, "approvals.json", {})
            return {"message":"本中心计划已全部停用。正在执行的操作将自然结束。其他页面的授权保持不变。"}
        grants = _read(root, "approvals.json")
        if action == "automation.pause":
            check(obj.get("id") in plans(root), "没有这个任务")
            grants.pop(obj["id"], None)
            _write(root, "approvals.json", grants)
            return {"message":"已暂停。正在执行的一次操作将自然结束。"}
        check(obj.get("confirmed") is True, "请先确认保存并启用")
        info = handle("automation.preview", obj, root, now)
        check(info["token"] == obj.get("token"), "配置、日期或版本发生变化，请重新预览")
        check(not info["blocked"], info["blocked"])
        job = normalize(info["job"])
        job.update(scope=info["scope"], revision=info["revision"], enabled_at=now.isoformat())
        jobs = _read(root, "plans.json")
        jobs[job["id"]] = job
        grants[job["id"]] = digest(job)
        _write(root, "plans.json", jobs)
        _write(root, "approvals.json", grants)
    return {"message":"已启用。工作台服务启动时会继续检查，可在自动化中心随时停用。"}


def tick(root, now=None, *, stopped=None):
    """自动轮询和单次执行共用检查。无任务时不落盘。"""
    events = []
    for job in plans(root).values():
        if stopped and stopped.is_set():
            break
        if not job["active"]:
            continue
        instant = now or datetime.now(BEIJING)
        info = plan(root, job, instant, existing=True)
        def active(candidate, slot):
            return plans(root).get(candidate["id"]) == candidate
        def perform(candidate, slot):
            # 等待跨进程锁后重新核对股票池/数据源，拒绝未经确认的新范围。
            current = job_actions.inspect_job(root, candidate)
            if (current["scope"],current["revision"]) != (candidate["scope"],candidate["revision"]):
                raise engine.Blocked("配置已变化，请重新预览")
            if current["blocked"]:
                raise engine.Blocked(current["blocked"])
            return job_actions.perform(root, candidate, slot, instant)
        event = engine.run(root,job,info["slot"],instant,perform,still_active=active)
        events.append(event)
    return events
