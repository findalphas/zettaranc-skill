"""自动化任务的只读检查和受控执行。每类任务复用原有的归档、候选库或备份校验。"""
from http.client import HTTPException
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit

from automation_engine import Blocked, Retryable
from casebook import sha
import discovery
import knowledge
import paper_automation
from lookup import load
from portfolio import unique
from quotes import MarketUnavailable, ScopeError, digest
from tools import local_backup, source_archive
import upstream
import workflow
from . import archive, pools

LABELS = {"close":"收盘复盘", "knowledge":"知识检查", "update":"资料更新",
          "backup":"运行数据备份", "vault":"原始资料备份"}
VAULT_NOTICE = ("原始资料与 local 运行数据分开备份，副本未加密。预览只检查配置与状态，"
                "执行时核验完整性，相同版本不重复复制。更换资料库或备份目录须重新预览确认。")
TARGETS = {"close":"local/workbench/reports", "knowledge":"local/knowledge/live/runs",
           "update":"local/knowledge/inbox/runs", "backup":"private/backups"}
TOKEN = "ZETTARANC_GITHUB_TOKEN"
INVALID = (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError)


def _need(ok, message):
    if not ok:
        raise Blocked(message)


def _json(root, path, limit):
    path = archive.safe(root, path)
    _need(path.is_file() and path.stat().st_nlink == 1 and path.stat().st_size <= limit,
          "来源或来稿须为未链接、大小合规的普通文件")
    with path.open("rb") as f:
        data = f.read(limit+1)
    _need(len(data) <= limit, "输入超过限制，请分批操作")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def _sources(root):
    path = archive.safe(root, root/"local/knowledge/sources.json")
    custom = path.exists()
    cfg = _json(root, path, 128_000) if custom else load("knowledge.json")
    _need(isinstance(cfg, dict) and not cfg.keys()-{
        "upstream","limit","interval_days","feeds","searches","require_github_token"},
        "知识来源含未知字段，禁止在来源文件中填写凭据")
    config = dict(cfg)
    auth = config.pop("require_github_token", False)
    enabled = config.get("upstream", False)
    _need(type(enabled) is bool and type(auth) is bool and (not auth or enabled),
          "请核对上游与凭据开关")
    hosts = {"api.github.com","raw.githubusercontent.com","zknowledge.site"} if enabled else set()
    limit, interval = config.get("limit",20), config.get("interval_days",7)
    _need(type(limit) is int and 1 <= limit <= 100 and type(interval) is int and 1 <= interval <= 365,
          "来源数量上限或检查间隔无效")
    feeds, searches = config.get("feeds", []), config.get("searches", [])
    _need(isinstance(feeds,list) and isinstance(searches,list) and len(feeds)+len(searches)<=40,
          "订阅及搜索源须为列表，合计不超过 40 项")
    for row in feeds + searches:
        _need(isinstance(row,dict) and isinstance(row.get("name"),str)
              and 0 < len(row["name"].strip()) <= 100 and row["name"].isprintable(), "请核对来源名称")
        cap = row.get("limit",limit)
        _need(type(cap) is int and 1 <= cap <= 500, "单个来源的上限须为 1 至 500")
    for row in feeds:
        _need(not row.keys()-{"name","url","limit"} and isinstance(row.get("url"),str)
              and "?" not in row["url"] and "#" not in row["url"],
              "自动订阅只接受无凭据、无查询串的公开 HTTPS 地址")
        url = discovery._url(row["url"], download=True)
        hosts.add(urlsplit(url).hostname)
    for row in searches:
        _need(not row.keys()-{"name","query","provider","limit"}
              and row.get("provider","bing") in ("bing","google_news"), "未知搜索服务或配置字段")
        hosts.add(urlsplit(discovery._search(row, limit)).hostname)
    _need(hosts, "未设置可用的公开来源")
    return config, auth, sorted(hosts), custom


def _credential():
    token = os.environ.get(TOKEN, "")
    _need(re.fullmatch("[a-zA-Z0-9._-]{8,256}",token), "缺少或无法使用所需 GitHub 凭据，请核对 "+TOKEN)
    return token


def _close_info(root, job, info):
    mode = job["mode"]
    _need(mode in ("csv","cache","live"), "未知行情来源")
    state = pools._get(root,job["pool"])
    market = state["market"]
    info.update(label="收盘复盘 · "+state["name"], market=market, revision=state["revision"],
                target=TARGETS["close"]+"/"+state["id"]+"-"+mode)
    archive.safe(root,root/info["target"])
    _need(mode=="csv" or market!="KR" and state["basis"]!="raw", "韩国市场和原始价仅支持导入的 CSV")
    codes = pools._series(state["rows"])
    if mode=="live":
        info["network"] = ["web.ifzq.gtimg.cn" if state["basis"]=="qfq" else "query1.finance.yahoo.com"]
        info["warnings"].append("会发送标的、基准及行业代码 "+"、".join(codes))
    if mode=="csv":
        ready = pools._info(state)["ready"]
        _need(ready, "日线尚未配齐，请导入标的和对应基准 CSV")
        if ready<len(state["rows"]):
            info["warnings"].append("日线不全，缺项会写入复盘报告")
    if mode=="cache":
        prefix = "qfq_" if state["basis"]=="qfq" else ""
        folders = [pools._local(root,"market",prefix+"_".join(pools._needs(row))) for row in state["rows"]]
        _need(any(any(folder.glob("*.json")) for folder in folders), "没有匹配的行情缓存，不会自动联网")


def _prepare(root, job):
    kind = job.get("kind")
    info = dict(label=LABELS.get(kind,"未知任务"),market="",network=[],target=TARGETS.get(kind,""),
                scope="",revision="",blocked="",warnings=[])
    source = None
    try:
        _need(kind in LABELS, "未知任务类型")
        archive.safe(root,root/"local")
        if kind != "vault":
            archive.safe(root,root/info["target"])
        if kind=="close":
            _close_info(root,job,info)
        elif kind=="knowledge":
            source = _sources(root)
            config, auth, hosts, custom = source
            info["network"] = hosts
            info["warnings"].append("使用 "+("local/knowledge/sources.json" if custom else "项目内置公开来源")+
                                    "，可能发送已配置的搜索词。检查后只生成待核候选。")
            if auth:
                info["warnings"].append("仅对固定 GitHub 仓库目录请求使用本机凭据，认证请求不跟随跳转")
                _credential()
        elif kind=="update":
            inbox = archive.safe(root,root/"local/automation/inbox")
            _need(not inbox.exists() or inbox.is_dir(), "来稿收件箱应为目录")
            info["warnings"].append("扫描 local/automation/inbox 内的 JSON，仅生成待核差异，不自动采纳")
        elif kind=="vault":
            info["warnings"].append(VAULT_NOTICE)
            status = source_archive.status(root)
            source = (status["path"], status["backup_path"])
            info["target"] = " → ".join(source)
            # 只在预览中显示本机目录。阻断原因会写入活动日志，避免带入路径和原始报错。
            _need(status["state"]=="ready" and all(source), {
                "missing":"尚未配置原始资料库或目录缺失，请先核对本机资料位置",
                "legacy":"原始资料尚未迁出 local，请先完成迁移",
            }.get(status["state"], "原始资料库或备份目录不可用，请检查配置与权限"))
        else:
            info["warnings"].append("完整复制 local，副本未加密，含私人资料。另存于 local 外的原始资料需单独备份")
    except Blocked as exc:
        info["blocked"] = str(exc)
    except INVALID:
        info["blocked"] = {"close":"股票池不存在、版本损坏或行情目录异常，请重新选择",
                           "knowledge":"知识来源配置损坏或地址无效，未退回其他来源"}.get(kind,
                            "任务目录异常，请检查权限和链接")
    # 绑定配置而非凭据、当天文件名或内容。保留原授权范围内新增来稿的扫描能力。
    info["scope"] = digest([kind,job.get("pool",""),job.get("mode","csv"),info["revision"],
                            info["target"],info["network"],source])
    return info, source


def inspect_job(root, job):
    return _prepare(root,job)[0]


def _close(root, job, info, day):
    out = archive.safe(root,root/info["target"]/day)
    existed = out.exists()
    if not existed:
        token = workflow.AUTOMATIC_LIVE.set(info["network"][0] if job["mode"]=="live" else "")
        try:
            archive.generate(root,dict(demo=False,mode=job["mode"],day=day,pool=job["pool"],
                                       revision=info["revision"],confirmed=True))
        finally:
            workflow.AUTOMATIC_LIVE.reset(token)
    report = archive.read(out,False)
    _need(report["as_of"]==day and not report.get("frequency"), "已有日报的日期或类型异常")
    _need(report.get("rows"), "无有效日线，请核对报告中心的缺项与日历")
    state = pools._get(root,job["pool"])
    rows = {row["symbol"]:row for row in state["rows"]}
    _need(state["revision"]==info["revision"] and report["live"]==(job["mode"]=="live")
          and report["pools"]=={state["name"]:list(rows)}
          and all(row["basis"]==state["basis"] and row["benchmark"]==rows[row["symbol"]]["benchmark"]
                  and (row["sector_symbol"] or "")==rows[row["symbol"]]["sector"] for row in report["rows"]),
          "已有日报的股票池、基准或价格口径不同，请在报告中心核对")
    prefix = "同日已有日报，已核验，未重复执行" if existed else "日报已核验"
    try:
        recorded = paper_automation.capture(root, out, report)
    except INVALID:
        raise Blocked("日报已保留，模拟登记受阻，请检查授权、证据、日线口径及同日判断冲突") from None
    return f"{prefix}，有效 {len(report['rows'])} 项，缺项 {len(report['failures'])} 项"+recorded


def _incoming(root, now):
    inbox = archive.safe(root,root/"local/automation/inbox")
    files = sorted(p for p in inbox.iterdir() if p.suffix.lower()==".json") if inbox.is_dir() else []
    _need(files, "收件箱没有 JSON 来稿，本次跳过")
    _need(len(files)<=100, "单次最多扫描 100 份 JSON，请分批整理")
    by_url, size = {}, 0
    for file in files:
        payload = _json(root,file,1_000_000)
        size += file.stat().st_size
        _need(size<=8_000_000, "本批来稿超过 8 MB，请分批整理")
        for item in payload if isinstance(payload,list) else [payload]:
            _need(isinstance(item,dict), "来稿需要 JSON 对象或对象数组")
            if "text" in item:
                _need(not item.keys()-{"title","source","text","published","date","author","kind","changes"},
                      "完整来稿含未知字段，请核对格式")
                text = item["text"]
                _need(isinstance(text,str) and text.strip(), "完整来稿缺少正文")
                # 全文仍在收件箱。让长稿末尾的修改也能进入候选变更比较。
                summary = text if len(text)<=800 else text[:710]+"…〔全文 SHA-256 "+sha(text.encode())+"〕"
                item = dict(title=item["title"],url=item["source"],published=item.get("published"),summary=summary)
            _need(not item.keys()-{"title","url","summary","published"}
                  and isinstance(item.get("title"),str) and len(item["title"])<=300
                  and isinstance(item.get("summary"),str) and 0<len(item["summary"].strip())<=800,
                  "来稿需 title、url、summary，可选 published，标题最多 300 字，摘要最多 800 字")
            row = discovery.normalize_item(item)
            _need(row["summary"] and (not row["published"] or row["published"]<=now.astimezone(knowledge.ZONE).strftime("%Y%m%d")),
                  "请核对来稿摘要及资料日，不能录入未来资料")
            _need(by_url.setdefault(row["url"],row)==row, "同址来稿有不同内容，请先核对并只保留所需版本")
            _need(len(by_url)<=500, "单批最多 500 条不同地址的来稿")
    _need(by_url,"没有可审阅的来稿")
    return dict(items=list(by_url.values()))


def _collect(root, source, now):
    live = source is not None
    home = archive.safe(root,root/"local/knowledge"/("live" if live else "inbox"))
    updates = archive.safe(root,root/"local/updates")
    config, auth, hosts, _ = source if live else (_incoming(root,now),False,[],False)
    failures, fetched = [], []
    secret = _credential() if auth else None

    def fetch(url):
        try:
            raw = discovery.fetch_bytes(url,allowed_hosts=hosts,
                                        github_token=secret if url==upstream.API else None)
        except (OSError, HTTPException, ValueError) as exc:
            if str(exc) in ("HTTP 401","HTTP 403"):
                failures.append("denied")
            elif isinstance(exc,(OSError, HTTPException)) or re.fullmatch("HTTP (408|429|5[0-9]{2})",str(exc)):
                failures.append("network")
            else:
                failures.append("format")
            raise
        fetched.append(True)
        return raw

    def before_save(result):
        # 抓取层会把网络异常转换为逐源错误。自动任务在推进基线及写报告前统一决定是否重试。
        _need("denied" not in failures, "公开来源拒绝访问，请核实凭据、访问权限或服务限额")
        _need("format" not in failures, "来源响应或跳转不符合已确认的访问范围")
        if failures:
            raise Retryable("网络或公开来源临时不可用，尚未更新资料基线")
        _need(not live or fetched, "没有取得任何来源响应，尚未更新资料基线")
        _need(not result["errors"], "来源内容或候选校验异常，请通过知识中心逐源核查")

    result, path = knowledge.collect(home,home.name,config,now,updates=updates,
                                     fetch=fetch if live else None,before_save=before_save)
    _need(path in knowledge.history(home), "候选报告未通过归档核验")
    count = result["counts"]
    return f"已核验 {path.name}，待核 {len(result['items'])} 条，修订 {count['revised']} 条，未自动采纳"


def perform(root, job, slot, now):
    info, source = _prepare(root,job)
    _need(not info["blocked"],info["blocked"])
    _need(info["scope"]==job.get("scope") and info["revision"]==job.get("revision"),
          "股票池或来源范围已改变，请重新预览")
    kind = job["kind"]
    try:
        if kind=="close":
            return _close(root,job,info,archive.day(slot["date"]))
        if kind in ("knowledge","update"):
            return _collect(root,source,now)
        if kind=="vault":
            result = source_archive.backup(root, expected_paths=source)
            action = "已创建并核验副本" if result["created"] else "已核验相同版本，未重复复制"
            return f"原始资料{action}，文件 {result['files']} 个"
        bundle = local_backup.backup(root)
        _need(bundle, "没有可备份的本机资料")
        files = local_backup._checked(bundle)
        return f"副本 {bundle.name} 已核验，文件 {sum(v is not None for v in files.values())} 个"
    except ScopeError:
        raise Blocked("行情地址超出已确认范围，已停止访问") from None
    except HTTPError as exc:
        if exc.code in (408,429) or exc.code>=500:
            raise Retryable("行情来源暂时不可用，请在窗口内重试") from None
        raise Blocked("行情源拒绝请求，核对权限、额度或代码") from None
    except MarketUnavailable:
        raise Retryable("网络暂不可用，请在窗口内重试") from None
    except OSError:
        raise Blocked("本机文件读写失败，请核对权限和剩余空间") from None
    except INVALID:
        message = {"close":"日报未通过核验，请检查交易日、历史报告和行情缺项",
                   "knowledge":"知识检查异常，请核实来源、待核记录和历史快照",
                   "update":"资料更新未通过，请核对 JSON、公开来源和待核历史",
                   "backup":"备份未通过，请检查本机文件、写入锁及备份目录",
                   "vault":"原始资料备份未通过，请核对资料完整性、备份目录和写入锁"}[kind]
        raise Blocked(message) from None
