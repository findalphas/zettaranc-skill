"""北京时间定时复盘。默认只预览，显式授权后每次检查一个时间窗口。"""
import argparse
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
import trading_calendar
from casebook import VERSION, check
from ledger import fields
from portfolio import guarded, read
from quotes import DAY, MARKETS, UTC, available, cutoff, instant

BEIJING = timezone(timedelta(hours=8))
PERIODS = ("week", "month")
WINDOW = timedelta(minutes=30)
WORKFLOW = Path(__file__).resolve().with_name("workflow.py")


def load_plan(path):
    plan = read(path)
    fields(plan, "jobs")
    jobs = plan["jobs"]
    check(isinstance(jobs, list) and jobs, "jobs 需要非空任务数组")
    names, destinations, markets = set(), set(), {}
    for job in jobs:
        daily = job["task"] in ("pre", "close")
        required = "name task market time out"
        fields(job, required + " config" if daily else required, "live strict" if daily else "")
        name, region, task = job["name"], job["market"], job["task"]
        check(re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name) and name not in names, "任务名称无效或重复")
        names.add(name)
        check(region in MARKETS and (daily or task in PERIODS), "市场或任务类型不支持")
        check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", job["time"]), "时刻应为 HH:MM")
        if task == "pre":
            check(region in ("CN","HK") and job["time"] < "09:30", "盘前任务仅支持沪深及香港开盘前")
        for key in ("live", "strict"):
            check(type(job.get(key, False)) is bool, "开关需要布尔值")
        check(not (job.get("live") and job.get("strict")), "严格复盘不允许联网")
        check(region != "KR" or not job.get("live"), "韩国行情仅支持自备 CSV")
        for key in ("out", "config") if daily else ("out",):
            check(isinstance(job[key], str) and job[key].strip(), "路径不能为空")
            job[key] = (path.parent / job[key]).resolve()
        dest = job["out"]
        check(markets.setdefault(dest, region) == region, "不同市场请使用独立归档目录")
        key = (dest, "daily" if daily else task)
        check(key not in destinations, "日复盘任务或同类汇总不能共用一个归档")
        destinations.add(key)
    return jobs


def slot(job, now):
    """按北京时间确定触发窗口，报告日期按交易所当地日。"""
    try:
        return _slot(job, now)
    except trading_calendar.MissingCalendar as exc:
        return dict(name=job["name"], market=job["market"], task=job["task"], status="calendar_unknown",
                    live=job.get("live", False), strict=job.get("strict", False), warning=str(exc))


def _slot(job, now):
    now = now.astimezone(BEIJING)
    day = now.date()
    task, region = job["task"], job["market"]
    start = datetime.combine(day, time.fromisoformat(job["time"]), BEIJING)
    result = dict(name=job["name"], market=region, task=task, status="rest",
                  live=job.get("live", False), strict=job.get("strict", False))
    if task in PERIODS:
        if (task == "week" and day.weekday() != 5) or (task == "month" and day.day != 1):
            return result
        target = latest = day - DAY
        while not available(region, latest):
            latest -= DAY
    elif task == "pre":
        if not available(region, day):
            return result
        target = latest = cutoff(region, day - DAY, start)
    else:
        target = latest = day - DAY if region == "US" else day
        if not available(region, target):
            return result
    start = max(start, available(region, latest).astimezone(BEIJING))
    end = start + WINDOW
    if task == "pre":
        end = min(end, datetime.combine(day, time(9, 30), BEIJING))
    status = "early" if now < start else "missed" if now >= end else "due"
    result.update(as_of=str(target), latest=str(latest), start=start.isoformat(),
                  end=end.isoformat(), status=status)
    warning = trading_calendar.warning(region, latest, day if task == "pre" else target)
    if warning:
        result["warning"] = warning
        result["status"] = "calendar_unknown"
    return result


def command(job, item, now):
    args = [sys.executable, "-B", "-X", "utf8", str(WORKFLOW)]
    if item["task"] in PERIODS:
        args.extend(["summary", "--period", item["task"]])
    else:
        args.extend(["run", "--config", str(job["config"])])
        if item["live"]:
            args.append("--live")
        else:
            args.extend(["--offline", "--at", now.isoformat()])
        if item["strict"]:
            args.append("--strict")
    return args + ["--as-of", item["as_of"], "--out", str(job["out"])]


def report_state(path):
    if not path.exists():
        return None
    try:
        partial = read(path)["partial"]
        if type(partial) is bool:
            return "partial" if partial else "complete"
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "invalid_report"


def run_job(job, item, now):
    task, target, root = job["task"], item["as_of"], job["out"]
    period = task in PERIODS
    key = f"{task}-{target}" if period else target
    report = root / key / "report.json"
    previous = report_state(report)
    if previous:
        return "duplicate" if previous == "complete" else previous
    if period and report_state(root / item["latest"] / "report.json") not in ("complete", "partial"):
        return "missing_daily"
    if not period and not job["config"].is_file():
        return "missing_config"
    try:
        process = subprocess.run(command(job, item, now), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 timeout=1800, shell=False)
    except subprocess.TimeoutExpired:
        return "timeout"
    item["code"] = process.returncode
    if process.returncode not in (0, 1, 3):
        return "failed"
    state = report_state(report)
    if state != "complete":
        return state or "missing_report"
    if process.returncode == 1:
        return "partial"
    return "duplicate" if process.returncode == 3 else "complete"


def execute(job, item, now):
    """同一归档同一窗口最多一个进程，报告不可覆盖。日志不含持仓与路径。"""
    guarded(job["out"])
    folder = job["out"] / ".schedule"
    guarded(folder)
    folder.mkdir(parents=True, exist_ok=True)
    task = item["task"] if item["task"] in PERIODS else "daily"
    key = f"{task}-{item['as_of']}"
    lock = folder / (key + ".lock")
    try:
        with lock.open("x", encoding="utf8") as f:
            f.write(now.isoformat())
    except FileExistsError:
        item.update(status="busy")
        return
    try:
        try:
            item.update(status=run_job(job, item, now))
        except OSError:
            item.update(status="io_error")
        if item["status"] != "duplicate":
            with (folder / (key + ".jsonl")).open("a", encoding="utf8") as f:
                f.write(json.dumps(dict(item, checked=now.isoformat()), ensure_ascii=False) + "\n")
    finally:
        lock.unlink()


def tick(jobs, now, execute_jobs=False, live=False):
    check(now.tzinfo is not None, "必须指定时区")
    results = []
    for job in sorted(jobs, key=lambda j: j["task"] in PERIODS):
        item = slot(job, now)
        if execute_jobs and item["status"] == "due":
            if item["live"] and not live:
                item.update(status="live_not_authorized")
            else:
                try:
                    execute(job, item, now)
                except (OSError, ValueError):
                    item.update(status="storage_error")
        results.append(item)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    parser.add_argument("schedule", type=Path, help="本地 JSON 定时计划")
    parser.add_argument("--execute", action="store_true", help="执行一次到期检查")
    parser.add_argument("--live", action="store_true", help="允许标为 live 的日复盘获取行情")
    parser.add_argument("--at", help="仅预览，提供带时区偏移的模拟时刻")
    args = parser.parse_args()
    try:
        check(not (args.execute and args.at), "--at 只能用于预览")
        check(not args.live or args.execute, "--live 须与 --execute 同用")
        jobs = load_plan(args.schedule)
        calendar = trading_calendar.identity()
        if args.execute:
            guarded(args.schedule)
        now = instant(args.at) if args.at else datetime.now(UTC)
        results = tick(jobs, now, args.execute, args.live)
    except (TypeError, ValueError, KeyError, OSError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(version=VERSION, preview=not args.execute, jobs=results, calendar=calendar),
                     ensure_ascii=False, indent=2))
    normal = {"early", "rest", "missed", "due", "complete", "duplicate"}
    return int(any(r["status"] not in normal for r in results))


if __name__ == "__main__":
    sys.exit(main())
