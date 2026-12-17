"""定期检查研究资料、记录候选、回查分歧。默认离线，不注册任何后台任务。"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
import webbrowser

sys.dont_write_bytecode = True
from casebook import VERSION
from lookup import load, date
if __name__ == "__main__" and sys.version_info[:2] < (3, 14):
    raise SystemExit("资料更新需要 Python 3.14 或更高版本。")

from note_ledger import ROOT as UPDATES, records, digest, utc, replay
from knowledge_lineage import instant_day, explain
from knowledge_evidence import classify, edges
from knowledge_report import render, trace, render_trace, label
from knowledge_store import HOME, exclusive, history, read, review, save, decisions
import knowledge_sources
import discovery
import rule_review


ZONE = timezone(timedelta(hours=8))


def schedule(config, runs, now):
    interval = config.get("interval_days", 7)
    if type(interval) is not int or not 1 <= interval <= 365:
        raise ValueError("检查间隔须为 1 至 365 天")
    last = read(runs[-1]/"result.json") if runs else None
    # 部分失败保留已发现的资料，提前重试，不把断网视为无更新。
    wait = timedelta(hours=1) if last and last["errors"] else timedelta(days=interval)
    changed = last and last["config"] != digest(config)
    next_at = datetime.fromisoformat(last["observed"]) + wait if last and not changed else now
    return dict(due=now >= next_at, next=next_at.isoformat(timespec="seconds"),
                interval_days=interval, previous=runs[-1].name if runs else None,
                retry=bool(last and last["errors"]), preview=True)


def _tests(rows, day):
    # 仅验证可精确表达的 B2 正整数增量。观察其余差异，绝不把不同类型的规则合并回测。
    levels = {int(r["value"]) for item in rows for r in item["rules"]
              if r["field"] == "B2 量增" and r["op"] == ">=" and r["value"] > 0
              and int(r["value"]) == r["value"]}
    if not levels:
        return None
    return rule_review.evaluate(day, sorted(levels)[:20])


def collect(root, mode, config, now, *, full=False, due=False, fetch=None, updates=UPDATES,
            before_save=None):
    if mode not in ("demo","live","inbox"):
        raise ValueError("未知来源模式")
    if not isinstance(config,dict) or set(config) - {"interval_days","upstream","limit","feeds","searches","items"}:
        raise ValueError("知识检查配置含未知字段")
    if type(config.get("upstream",False)) is not bool:
        raise ValueError("upstream 需为布尔值")
    if mode != "live" and any(config.get(f) for f in ("upstream","feeds","searches")):
        raise ValueError("离线模式不接受网络配置")
    if not any(config.get(f) for f in ("upstream","feeds","searches","items")):
        raise ValueError("没有可用输入或来源")
    now = now.astimezone(ZONE)
    day = now.strftime("%Y%m%d")
    with exclusive(root):
        runs = history(root)
        plan = schedule(config, runs, now)
        if due and not plan["due"]:
            return plan, None
        if runs:
            snapshot = read(runs[-1]/"snapshot.json")
            if mode == "demo" and read(runs[-1]/"result.json")["config"] == digest(config):
                return read(runs[-1]/"result.json"), runs[-1]
            if now < datetime.fromisoformat(snapshot["observed"]):
                raise ValueError("扫描时刻早于最后一次归档")
        else:
            snapshot = dict(upstream=load("upstream.json") if mode=="live" else None, offset=0, seen={})
        if (root/".reviewing").exists():
            raise ValueError("上次审核中断，请先用原审核单完成写入")
        extra = [] if mode == "demo" else records(updates)
        coverage = []
        items, errors = discovery.discover(config,fetch=fetch,stats=coverage)
        changes = None
        if config.get("upstream"):
            found, changes, snapshot["upstream"], snapshot["offset"] = knowledge_sources.sync(
                snapshot["upstream"],snapshot["offset"],full,fetch)
            errors += changes["errors"]
            # 同一地址的页面正文与订阅摘要通常不同。保留两者的对应关系，避免下一
            # 轮只收到相同订阅时，把从正文切回摘要误识别成一次修订。
            pages = {item["url"]:item for item in found}
            overlap = snapshot.setdefault("overlap",{})
            separate = []
            for item in items:
                url = item["url"]
                if url in pages:
                    overlap[url] = digest(item)
                    pages[url]["subscription"] = item
                elif overlap.get(url) != digest(item):
                    overlap.pop(url,None)
                    separate.append(item)
            items = found + separate
        rows, snapshot["seen"], counts = classify(items,snapshot["seen"],day,extra)
        snapshot["observed"] = now.isoformat(timespec="microseconds")
        claims = defaultdict(set)
        for row in rows:
            for rule in row["rules"]:
                claims[rule["field"]].add(label(rule))
        conflicts = {k:sorted(v) for k,v in claims.items() if len(v)>1}
        counts.update(received=len(items), revised=sum(bool(i["before"]) for i in rows),
                      differences=sum(not r["baseline"] for i in rows for r in i["rules"]))
        validation = None
        try:
            validation = _tests(rows, day)
        except (ValueError, OSError, KeyError) as exc:
            errors.append("历史配对复核未完成　" + str(exc))
        result = dict(version=VERSION, mode=mode, observed=snapshot["observed"], day=day, config=digest(config),
                      previous=plan["previous"], errors=errors, upstream=changes, items=rows, counts=counts,
                      coverage=coverage, conflicts=conflicts, validation=validation)
        if before_save is not None:
            before_save(result)
        return result, save(root,runs,result,snapshot,edges(rows),render(result))


def pending(root, end, at=None):
    limit=utc(at) if at else None
    runs = history(root)
    result, seen = {}, {}
    for run in runs:
        report = read(run/"result.json")
        beyond = utc(report["observed"])>limit if limit else report["day"]>end
        if beyond:
            break
        seen = read(run/"snapshot.json")["seen"]
        for row in report["items"]:
            result[row["url"]] = row
    done = {key for key, row in decisions(root).items()
            if (utc(row["utc"])<=limit if limit else instant_day(row["utc"])<=end)}
    return [r for url, r in result.items() if r["id"] not in done and seen[url]["candidate"] == r["id"]]


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo",help="使用虚构资料完成离线演练")
    plan = sub.add_parser("plan",help="只读检查周期，不联网")
    scan = sub.add_parser("scan",help="发现、去重、比较及生成报告")
    for parser in (plan,scan):
        parser.add_argument("--config",type=Path,help="手动指定知识来源配置")
    for parser in (demo,scan):
        parser.add_argument("--open", action="store_true", help="用默认浏览器打开本机报告")
    entry = scan.add_mutually_exclusive_group(required=True)
    entry.add_argument("--live",action="store_true",help="允许访问公开订阅、检索服务和上游")
    entry.add_argument("--input",type=Path,help="离线候选资料 JSON 数组")
    scan.add_argument("--full",action="store_true",help="核验整个站点的材料与概念正文")
    scan.add_argument("--due",action="store_true",help="仅在计划到期时检查")
    queue = sub.add_parser("queue",help="查看待核候选")
    audit = sub.add_parser("review",help="人工核实单个候选或记录驳回理由")
    for parser in (queue,audit):
        parser.add_argument("--inbox",action="store_true",help="使用离线导入的候选库")
    audit.add_argument("file",type=Path)
    audit.add_argument("--apply",action="store_true")
    audit.add_argument("--expect")
    query = sub.add_parser("trace",help="比较一段时间内和此前的可见观点")
    query.add_argument("term")
    query.add_argument("--end",type=date)
    query.add_argument("--as-known-at",help="只纳入当时已采纳的增量及当时可见的待核候选，使用带时区 ISO 时间")
    query.add_argument("--days",type=int,default=90)
    query.add_argument("--with-local-dates",action="store_true",help="允许来稿日期作为近似值")
    query.add_argument("--validate-b2",action="store_true",help="附上 B2 量能配对研究")
    query.add_argument("--json",action="store_true")
    return p


def main(argv=None, *, home=HOME, updates=UPDATES, now=None):
    p = cli()
    a = p.parse_args(argv)
    now = (now or datetime.now(ZONE)).astimezone(ZONE)
    today = now.strftime("%Y%m%d")
    mode = "demo" if a.command=="demo" else "inbox" if getattr(a,"input",None) or getattr(a,"inbox",False) else "live"
    root = home/mode
    try:
        if a.command in ("scan","plan","demo"):
            if mode == "demo":
                config = dict(items=load("knowledge-demo.json"))
            elif mode == "inbox":
                if a.config or a.full or a.due:
                    raise ValueError("离线输入请勿指定在线计划选项")
                config = dict(items=read(a.input))
            else:
                personal = home.parent/"starter"/"knowledge.json"
                path = a.config or (personal if personal.is_file() else None)
                config = read(path) if path else load("knowledge.json")
            if a.command == "plan":
                outcome = schedule(config, history(root), now)
            else:
                outcome, path = collect(root,mode,config,now,full=getattr(a,"full",False),
                                        due=getattr(a,"due",False),updates=updates)
                if path:
                    print("本次归档",path/"report.md")
                    print("候选",len(outcome["items"]),"　规则差异",outcome["counts"]["differences"])
                    for error in outcome["errors"]:
                        print("未完成",error)
                    if a.open:
                        webbrowser.open((path/"report.html").as_uri())
                    return int(bool(outcome["errors"]))
        elif a.command == "queue":
            outcome = [dict(id=r["id"],title=r["title"],grade=r["grade"],source=r["url"])
                       for r in pending(root,today)]
        elif a.command == "review":
            outcome = review(root,read(a.file),apply=a.apply,expect=a.expect,updates=updates)
        elif a.command == "trace":
            at = a.as_known_at
            day = instant_day(at) if at else today
            end = a.end or day
            if at and end>day:
                raise ValueError("资料日不得晚于采纳截点所在的北京时间日期")
            if at and a.validate_b2:
                raise ValueError("按采纳时刻重放不套用事后教学行情。请另用 rule_review.py 校验有时间标记的自备行情。")
            rows = [i for part in ("live","inbox") for i in pending(home/part,end,at)]
            extra,meta = replay(at,root=updates) if at else (records(updates),None)
            outcome = trace(a.term,end,a.days,rows,extra,not a.with_local_dates)
            if meta:
                outcome.update(adoption=meta,adoption_note=explain(meta))
            if a.validate_b2:
                outcome["validation"] = rule_review.evaluate(end,[20])
            if not a.json:
                print(render_trace(outcome))
                return 0
        print(json.dumps(outcome,ensure_ascii=False,indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
