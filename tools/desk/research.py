"""工作台的分账和历史研究。只读本地输入，版本目录一次发布，演示和个人物理分开。"""
import csv
from datetime import datetime, timedelta, timezone
import gzip
from io import StringIO
import json
from pathlib import Path
import re
import secrets
import tempfile
import time

import portfolio
import portfolio_risk
import report_evidence
import study
from casebook import check, encoded, iso, sha

STAMP = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}")
ZONE = timezone(timedelta(hours=8))
PERSONAL = "personal"
TEACHING = "teaching"
CSV_FIELDS = dict(zip(
    "日期 类型 编号 币种 金额 代码 仓别 价格口径 股数 价格 费用 买入编号 防线 观察日 每股退出费 风险预算 产业链".split(),
    "date type id currency amount symbol book basis shares price fee lot stop days exit_fee budget chain".split()))
CSV_NAMES = dict(zip("入金 出金 买入 卖出 分红 底仓 动态仓 原价 拆股调整".split(),
                     "deposit withdraw buy sell dividend core trade raw split".split()))
BAR_KEYS = "date o h l c v turnover breadth amv needle yellow white chip_low chip_high holders".split()


def _under(root, path):
    check(path.is_absolute() and root in path.parents and path.resolve() == path and not path.is_symlink(),
          "本机档案路径不合法，不能使用链接或目录外文件")
    return path


def _base(root, kind, demo=False):
    base = root/"local"/"workbench"/"research"/(TEACHING if demo else PERSONAL)/kind
    return _under(root, base)


def _open(root, kind, uid, demo=False):
    check(isinstance(uid, str) and STAMP.fullmatch(uid), "请选择本地已保存的版本")
    base = _under(root, _base(root, kind, demo)/uid)
    check(base.is_dir(), "当前模式中不存在这个版本")
    return base


def _versions(root, kind, demo=False):
    base = _base(root, kind, demo)
    if not base.is_dir():
        return []
    result = []
    for path in sorted(base.iterdir(), reverse=True):
        if STAMP.fullmatch(path.name):
            row = portfolio.read(_under(root, _under(root, path)/"index.json"))
            check(row["day"] == iso(row["day"]), "版本日期错误")
            result.append({"id":path.name, "day":row["day"]})
    return result


def _publish(base, stage, day, files):
    hashes = {name:sha((stage/name).read_bytes()) for name in files}
    (stage/"index.json").write_bytes(encoded(dict(day=day, hashes=hashes)))
    uid = datetime.now(ZONE).strftime("%Y%m%d-%H%M%S-")+secrets.token_hex(4)
    check(not (base/uid).exists(), "保存编号冲突，请重新保存")
    for retry in range(6):
        try:
            stage.rename(base/uid)
            break
        except PermissionError:
            if retry == 5 or (base/uid).exists():
                raise
            time.sleep(.05*(retry+1))
    return uid


def _read(root, path, name):
    index = portfolio.read(_under(root, path/"index.json"))
    raw = _under(root, path/name).read_bytes()
    check(index["hashes"].get(name) == sha(raw), "本机档案校验失败，请保留原件并核对备份")
    return raw


def accounts(root):
    """供个人日报选择已保存、已复核的流水版本。"""
    return _versions(root, "accounts")


def account_config(root, uid, day):
    path = _open(root, "accounts", uid)
    report = json.loads(_read(root, path, "portfolio.json"))
    check(report["scope"] == "private", "模拟分账不可用于个人日报")
    check(report["as_of"] == day, "持仓版本与日报日期不一致，请先按日报日期重算并保存分账")
    ledger = json.loads(_read(root, path, "ledger.json"))
    check(portfolio.fingerprint(ledger["events"], day) == report["events_sha256"], "分账流水已变化")
    config = {"ledger":str(path/"ledger.json")}
    if report["reconciliation"]["status"] != "unchecked":
        _read(root, path, "statement.json")
        config["statement"] = str(path/"statement.json")
    return config


def _json(text):
    try:
        return json.loads(text, object_pairs_hook=portfolio.unique)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 格式错误，请检查第 {exc.lineno} 行第 {exc.colno} 列") from exc


def _ledger(text):
    check(isinstance(text,str) and text.strip(), "请导入流水或粘贴 CSV、JSON 内容")
    text = text.lstrip("\ufeff").strip(" \r\n")
    check(text.strip(), "请导入有效流水")
    if text.startswith("{"):
        return _json(text)
    records = csv.reader(StringIO(text), delimiter="\t" if "\t" in text.splitlines()[0] else ",", strict=True)
    keys = [CSV_FIELDS.get(k.strip(), k.strip()) for k in next(records)]
    check(set(keys) <= set(CSV_FIELDS.values()) and len(set(keys))==len(keys)
          and {"date","type","id","currency"} <= set(keys), "流水表头不符，请下载模板并移除额外列")
    entries = []
    for line, values in enumerate(records, 2):
        if not any(s.strip() for s in values):
            continue
        check(len(values) == len(keys), f"流水第 {line} 行列数与表头不符")
        row = {k:v.strip() for k,v in zip(keys,values) if v.strip()}
        for k in ("type","book","basis"):
            if k in row:
                row[k] = CSV_NAMES.get(row[k], row[k])
        for k in ("shares","days"):
            if k in row:
                check(re.fullmatch(r"[0-9]{1,11}",row[k]), f"流水第 {line} 行股数或观察日错误")
                row[k] = int(row[k])
        entries.append(row)
    return dict(events=entries)


def _account_data(data):
    ledger = _ledger(data.get("ledger"))
    check(isinstance(ledger,dict) and isinstance(ledger.get("events"),list)
          and 0 < len(ledger["events"]) <= 50000, "请提交 1 至 50000 行账户流水")
    if data.get("limits","").strip():
        ledger["limits"] = _json(data["limits"])
    statement = data.get("statement","").lstrip("\ufeff").strip()
    if statement:
        statement = _json(statement)
        check(isinstance(statement, dict) and set(statement)=={"date","cash","shares"},
              "对账单应为包含 date、cash、shares 的 JSON 对象")
    # 即使核对的是较早日期也要验证未来行，防止把未检查的内容保存为账户。
    portfolio.evaluate(ledger,"9999-12-31")
    return ledger,statement or None


def _snapshot(root, data):
    from tools.desk.archive import folder
    day, archive = data["day"], data.get("archive")
    check(not data["demo"] and isinstance(archive,str) and archive.startswith("p-"), "请选择个人日报")
    path = _under(root/"local",folder(root,archive,day))
    for name in ("report.md","report.json","digest",report_evidence.INPUTS):
        _under(path,path/name)
    report = report_evidence.archived(path)
    check(report["as_of"] == day and report["synthetic"] is False and "evidence_lock" in report,
          "需要包含有效个人日线的新版日报")
    lock = report["evidence_lock"]
    tables = json.loads(gzip.decompress(report_evidence._check_snapshot(path,lock)))
    result = []
    for row in report["rows"]:
        info = lock["datasets"][row["id"]]
        check(set(info["roles"]) <= {"stock","market","sector"}, "日报行情角色不符")
        bars = {}
        for role,token in info["roles"].items():
            rows = tables[token]
            dates = [r["date"] for r in rows]
            check(sha(encoded(rows)) == token and dates == sorted(set(dates)) and dates[-1] == day,
                  "日报行情被修改或日期不符")
            bars[role]=rows
        result.append((row,bars))
    return result


def _pool_rows(root, pool_id):
    from tools.desk import pools
    check(isinstance(pool_id,str) and pool_id, "请先选择股票池")
    available = pools.handle("pool.list",{"demo":False},root)["pools"]
    pool = next((p for p in available if p["id"]==pool_id),None)
    check(pool, "找不到个人股票池，请刷新后重试")
    return pool["rows"]


def _pool_entry(root, pool_id, symbol):
    from tools.desk import pools
    row = pools.manifest(root,symbol,pool_id)
    check(row is not None, symbol+" 缺少有效的本地行情与基准")
    result = {k:row[k] for k in ("id","symbol","kind","currency","basis","source","observed_at","benchmark")}
    for kind in ("stock","market","sector"):
        if kind in row:
            path = _under(root/"local",Path(row[kind]))
            check(path.is_file() and path.suffix.lower()==".csv", "请重新导入本地 CSV")
            result[kind] = str(path)
    check(result["symbol"]==symbol and {"stock","market"}<=set(result)
          and result["source"].lower() not in ("synthetic","demo","模拟"), "池内行情身份错误")
    return result


def _contexts(root, data, ledger):
    day = data["day"]
    symbols = {e["symbol"] for e in ledger["events"] if e["type"]=="buy" and e["date"]<=day}
    source = data.get("source","none")
    quotes = {}
    if source == "pool":
        pool = data["pool"]
        for row in _pool_rows(root,pool):
            if row["symbol"] in symbols and row["ready"]:
                entry = _pool_entry(root,pool,row["symbol"])
                quotes[row["symbol"]] = portfolio_risk.context(entry,root,day)
    elif source == "archive":
        for row,bars in _snapshot(root,data):
            if row["symbol"] in symbols:
                check(row["symbol"] not in quotes, "同一代码存在多个上市周期，请单独核对")
                quotes[row["symbol"]] = portfolio_risk.series_context(row,bars,day)
    else:
        check(source=="none", "请选择本地行情来源")
    return quotes


def _account(root,data):
    day = data["day"]
    check(iso(day)==day, "请输入正确截止日")
    if data["demo"]:
        check("2026-05-21" <= day <= "2026-06-12", "模拟账覆盖 2026-05-21 至 2026-06-12")
        demo = portfolio.DEMO
        statement = portfolio.read(demo/"statement.json") if day=="2026-06-12" else None
        result = portfolio.evaluate(portfolio.read(demo/"ledger.json"),day,
                                    demo/"manifest.json",statement,demo=True)
        return {"report":json.loads(portfolio.serialize(result))}
    ledger,statement = _account_data(data)
    contexts = _contexts(root,data,ledger)
    result = portfolio.evaluate(ledger,day,statement=statement,contexts=contexts)
    raw = portfolio.serialize(result)
    receipt = sha(encoded([sha(raw),ledger,statement]))
    payload = dict(report=json.loads(raw), receipt=receipt)
    if "save" in data:
        check(data["save"]==receipt, "输入或行情有变化，请重新预览分账")
        base = _base(root,"accounts")
        base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            stage = Path(tmp)/"record"
            stage.mkdir()
            files = {"ledger.json":portfolio.serialize(ledger),"portfolio.json":raw,
                     "portfolio.md":portfolio.render(result).encode("utf8")}
            if statement:
                files["statement.json"] = portfolio.serialize(statement)
            for name,body in files.items():
                (stage/name).write_bytes(body)
            payload["id"] = _publish(base,stage,day,files)
    return payload


def _load_account(root,uid):
    base = _open(root,"accounts",uid)
    report = json.loads(_read(root,base,"portfolio.json"))
    config = account_config(root,uid,report["as_of"])
    return dict(report=report,ledger=_read(root,base,"ledger.json").decode("utf8"),
                statement=_read(root,base,"statement.json").decode("utf8") if "statement" in config else "")


def _plan(data):
    supplied = data.get("plan",{})
    check(isinstance(supplied,dict) and set(supplied) <= {
        "start","test_start","end","horizon","max_delay","fee_bps","slippage_bps","sell_tax_bps",
        "stop_pct","require_flags"}, "研究计划含未知字段")
    plan = dict(study.read_plan(study.DEFAULT),**supplied)
    start,end = iso(plan["start"]),iso(plan["end"])
    check(1900 <= int(start[:4]) <= int(end[:4]) <= 2200 and int(end[:4])-int(start[:4]) <= 80,
          "研究日期超出支持范围")
    return plan


def _study_inputs(root,data,stage):
    if data["demo"]:
        return study.demo_inputs(stage)
    entries = []
    if data.get("source")=="pool":
        pool = data["pool"]
        rows = _pool_rows(root,pool)
        missing = [row["symbol"] for row in rows if not row["ready"]]
        check(not missing, "请先为股票池补齐 CSV 或另建完整股票池。缺少 "+"、".join(missing[:8]))
        for i,row in enumerate(rows):
            item = _pool_entry(root,pool,row["symbol"])
            for role in ("stock","market","sector"):
                if role in item:
                    name = f"{i}-{role}.csv"
                    (stage/name).write_bytes(Path(item[role]).read_bytes())
                    item[role] = name
            entries.append(item)
    else:
        check(data.get("source")=="archive", "请选择个人股票池或已封存的日报")
        check(data["plan"]["end"]<=data["day"], "截止日不得晚于所选日报")
        for i,(row,bars) in enumerate(_snapshot(root,data)):
            item = {k:row[k] for k in ("id","symbol","kind","currency","basis","source","observed_at","benchmark")}
            for role,series in bars.items():
                name = f"{i}-{role}.csv"
                item[role] = name
                with (stage/name).open("w",encoding="utf8",newline="") as f:
                    writer = csv.writer(f,lineterminator="\n")
                    writer.writerow(["date","open","high","low","close","volume",*BAR_KEYS[6:],"observed_on"])
                    for r in series:
                        # 日报已将迟到指标隔离。保留同一隔离状态，不能推断原始可见日。
                        writer.writerow([r.get(k) for k in BAR_KEYS]+[
                            str(datetime.fromisoformat(r["date"]).date()+timedelta(days=1)) if r.get("late") else ""])
            entries.append(item)
    check(0<len(entries)<=60, "单次研究需 1 至 60 只证券，请按市场分组")
    manifest = stage/"manifest.json"
    manifest.write_bytes(encoded(entries))
    return manifest


def _study_result(root,demo,uid):
    folder = _open(root,"studies",uid,demo)
    stats = json.loads(_read(root,folder,"result/statistics.json"))
    raw = _read(root,folder,"result/lock.json")
    check(stats["lock"]==sha(raw), "历史研究锁与结果不符")
    lock = json.loads(raw)
    check(all((x["meta"]["source"]=="synthetic")==demo for x in lock["items"].values()),
          "研究范围与所选模式不一致")
    examples = {}
    for line in _read(root,folder,"result/events.jsonl").splitlines():
        row = json.loads(line)
        if row["fold"]=="train" or row["variant"]!="base" or row["signal"]=="无触发":
            continue
        key = row["group"],row["signal"],row["status"]
        rows = examples.setdefault(key,[])
        rows.append({k:row.get(k) for k in ("group","signal","id","date","entry","exit","status","net",
                                             "excess","drawdown","subtype","benchmark_id","environment","assumed")})
    # 每个分组先看最弱路径，另保留不成交、跨界与重叠，不能用这些样例反推频率。
    samples = []
    for rows in examples.values():
        rows.sort(key=lambda r:(r["net"] or 0,r["date"]))
        samples.extend(rows[:5])
    return dict(id=uid,plan=lock["plan"],stats=stats,examples=samples,items=list(lock["items"].values()),
                report=_read(root,folder,"result/report.md").decode("utf8"))


def _study(root,data):
    demo=data["demo"]
    plan = _plan(data)
    base = _base(root,"studies",demo)
    base.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage=Path(tmp)/"record"
        stage.mkdir()
        manifest=_study_inputs(root,data,stage)
        spec=stage/"plan.json"
        spec.write_bytes(encoded(plan))
        lock=stage/"design.json"
        study.freeze(manifest,spec,lock)
        frozen=portfolio.read(lock)
        check(all((x["meta"]["source"]=="synthetic")==demo for x in frozen["items"].values()),
              "演示行情与个人行情不能混用")
        check(any(x["last"]>=plan["test_start"] and x["first"]<=plan["end"] for x in frozen["items"].values()),
              "所选资料与样本外区间没有交集，请调整日期或更换来源")
        result=stage/"result"
        study.run(manifest,spec,lock,result)
        names=[f.relative_to(stage).as_posix() for f in stage.rglob("*") if f.is_file()]
        uid=_publish(base,stage,plan["end"],names)
    return _study_result(root,demo,uid)


def handle(action,data,root):
    """所有请求仅接收内容、受控编号和日期。路径均由项目端构造。"""
    check(isinstance(data,dict) and type(data.get("demo")) is bool, "请选择演示或个人模式")
    demo=data["demo"]
    root=Path(root).resolve()
    try:
        if action=="research.options":
            pools=[]
            if not demo:
                from tools.desk.pools import handle as pool_handle
                pools=pool_handle("pool.list",{"demo":False},root)["pools"]
            return dict(pools=pools,plan=study.read_plan(study.DEFAULT),
                        studies=_versions(root,"studies",demo),
                        accounts=[] if demo else accounts(root),columns=list(CSV_FIELDS))
        if action=="research.accounts":
            return dict(accounts=[] if demo else accounts(root))
        if action=="research.account":
            check(not demo or "save" not in data,"模拟账不能写入个人分账")
            return _account(root,data)
        if action=="research.load" and not demo:
            return _load_account(root,data["id"])
        if action=="research.study":
            check(data.get("confirmed") is True, "请确认研究范围、成本和本机写入位置")
            return _study(root,data)
        if action=="research.result":
            return _study_result(root,demo,data["id"])
        raise ValueError("没有这项研究操作，请核对当前模式")
    except (KeyError,TypeError,IndexError,AttributeError,csv.Error,ArithmeticError,RecursionError) as exc:
        raise ValueError("输入结构错误，请对照模板检查日期、字段和数值") from exc
    except OSError as exc:
        raise ValueError("无法读写本地资料，请核对版本、权限和可用空间") from exc
