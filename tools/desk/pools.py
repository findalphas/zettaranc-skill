"""本机自选与日线导入。只保存已规范化的证券、内容寻址的行情和逐版配置。"""
import csv
from datetime import date, datetime
import io
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import uuid

from casebook import BASES, KINDS, check, encoded, sha
from daily_data import INPUT_ERRORS, explanation
from engine import load_bars
from quote_identity import check_columns, check_symbol
from market import HEADER, universe
from portfolio import read
from quotes import MARKETS, UTC, available, identity, instant
from scan import _cut
import trading_calendar
import workflow


FIELDS = ("symbol", "benchmark", "sector", "kind", "label")
ETF = {"DRAM.US", "SPY.US", "QQQ.US", "VTI.US", "SOXX.US", "SMH.US", "2800.HK",
       "2828.HK", "3033.HK", "510300.SH", "510500.SH"}
MAX_ROWS = 100
AUX = set("turnover breadth amv needle yellow white chip_low chip_high holders observed_on".split())


def _local(root, *segments):
    base = Path(root).resolve()
    target = base/"local"
    for part in (*segments, None):
        check(not target.is_symlink() and target.resolve() == target and base in target.parents,
              "本地目录含链接或超出项目范围，请核对后重试")
        if part:
            target = target/part
    return target


def _path(root, *parts):
    return _local(root, "workbench", "pools", *parts)


def _put(path, raw, mutable=False):
    if not mutable and path.exists():
        check(path.read_bytes() == raw, "历史档案校验失败，原件已保留")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as t:
        saved = Path(t)/"data"
        saved.write_bytes(raw)
        saved.replace(path)


def _text(value, limit=40):
    check(isinstance(value,str) and len(value.strip()) <= limit and value.strip().isprintable(),
          f"内容含控制字符或超过 {limit} 字")
    return value.strip()


def _parse(raw):
    check(isinstance(raw,str) and len(raw) <= 50000, "清单过长，请分批导入")
    if not raw.strip():
        return []
    raw = raw.lstrip("\ufeff").replace("，", ",").replace("\t", ",")
    try:
        lines = [[v.strip() for v in r] for r in csv.reader(io.StringIO(raw),strict=True) if any(v.strip() for v in r)]
    except csv.Error as exc:
        raise ValueError("清单 CSV 引号或分隔符有误") from exc
    cols = list(FIELDS)
    names = dict(zip(("代码","基准","行业代码","类型","行业名称"),FIELDS))
    if lines and names.get(lines[0][0], lines[0][0].lower()) == "symbol":
        cols = [names.get(c,c.lower()) for c in lines.pop(0)]
        check(len(set(cols)) == len(cols) and set(cols) <= set(FIELDS), "清单表头存在未知或重复的列")
    check(all(len(line) <= len(cols) for line in lines), "清单每行一只证券，最多五列，请检查分隔符")
    return [dict(zip(cols,line)) for line in lines]


def _preview(data):
    name = _text(data.get("name",""),32)
    basis = data.get("basis","split")
    rows = data.get("rows",[])
    check(name and basis in BASES, "请填写股票池名称并选择价格口径")
    check(isinstance(rows,list) and all(isinstance(row,dict) for row in rows), "清单格式无效")
    normalized, duplicates, regions = {}, [], set()
    for index, r in enumerate(rows + _parse(data.get("text","")),1):
        try:
            symbol, region, _ = identity(_text(r.get("symbol","")))
            regions.add(region)
            benchmark = _text(r.get("benchmark",""))
            sector = _text(r.get("sector",""))
            _, roles = universe(SimpleNamespace(symbol=symbol,benchmark=benchmark,sector=sector))
            kind = _text(r.get("kind","")).upper() or ("ETF" if symbol in ETF else "EQUITY")
            kind = {"股票":"EQUITY","基金":"ETF"}.get(kind,kind)
            check(kind in KINDS, "类型请填 EQUITY 或 ETF")
            row = dict(symbol=symbol,kind=kind,benchmark=roles["market"],
                       sector=roles.get("sector",""),label=_text(r.get("label",""),24))
            if symbol in normalized:
                check(normalized[symbol] == row, symbol+" 出现冲突，请统一基准、行业与类型")
                duplicates.append(symbol)
            normalized[symbol] = row
        except ValueError as exc:
            raise ValueError(f"第 {index} 行 · {exc}") from exc
    check(0 < len(normalized) <= MAX_ROWS, f"请填写 1 至 {MAX_ROWS} 只证券")
    check(len(regions)==1, "一个池只使用一种市场日历，请将沪深、香港、美国、韩国拆开保存")
    region = regions.pop()
    check(basis != "qfq" or region == "CN", "前复权行情仅支持沪深")
    return dict(name=name,basis=basis,market=region,rows=list(normalized.values()),
                count=len(normalized),duplicates=duplicates)


def _file(root, key):
    check(isinstance(key,str) and re.fullmatch(r"[0-9a-f]{16}",key), "股票池编号有误")
    return _path(root,key+".json")


def _get(root, key):
    path = _file(root,key)
    check(path.is_file(), "股票池不存在，请刷新后重新选择")
    state = read(path)
    check(state.get("id")==key and state["revision"]==sha(encoded(
        {k:v for k,v in state.items() if k!="revision"})), "股票池记录已变化，请检查备份")
    expect = _preview(state)
    check(all(state[k]==expect[k] for k in ("rows","market","basis","name")), "股票池身份与记录不符")
    return state


def _needs(row):
    return [code for code in (row["symbol"],row["benchmark"],row["sector"]) if code]


def _series(rows):
    return list(dict.fromkeys(symbol for row in rows for symbol in _needs(row)))


def _blob(root, fingerprint):
    check(isinstance(fingerprint,str) and re.fullmatch("[a-f0-9]{64}",fingerprint), "日线指纹无效")
    return _path(root, "data", fingerprint+".csv")


def _info(state):
    rows = []
    for row in state["rows"]:
        missing = [code for code in _needs(row) if code not in state["bars"]]
        rows.append(dict(row,ready=not missing,missing=missing))
    latest = min((state["bars"][s]["last"] for row in rows if row["ready"] for s in _needs(row)),
                 default="")
    return dict(state,rows=rows,count=len(rows),ready=sum(r["ready"] for r in rows),latest=latest)


def _ids(root):
    return sorted(p.stem for p in _path(root).glob("*.json") if re.fullmatch("[0-9a-f]{16}",p.stem))


def _publish(root, state):
    state.pop("revision",None)
    state["revision"] = sha(encoded(state))
    raw = encoded(state)
    _put(_path(root,"versions",state["revision"]+".json"),raw)
    _put(_file(root,state["id"]),raw,mutable=True)
    return {"pool":_info(state)}


def _validate_csv(symbol, raw, path, required, now):
    fields = next(csv.reader(io.StringIO(raw.decode("utf8"))), [])
    identity_fields = check_columns(fields)
    check(set(HEADER)<=set(fields)<=set(HEADER)|AUX|identity_fields,
          symbol+" 需要小写表头 date,open,high,low,close,volume，仅支持约定辅助列")
    reader = csv.reader(io.StringIO(raw.decode("utf8")))
    next(reader)
    for n, row in enumerate(reader,2):
        check(not row or len(row)==len(fields), f"{symbol} 第 {n} 行列数与表头不符")
        if row and identity_fields:
            check_symbol(dict(zip(fields,row)),symbol,n)
    path.write_bytes(raw)
    try:
        bars = load_bars(path,date.max)
    except INPUT_ERRORS as exc:
        raise ValueError(symbol+" 日线格式异常，请核对日期及价量 · "+str(exc).replace(str(path),"")[:80]) from exc
    check(len(bars) >= required, f"{symbol} 至少需要 {required} 根日线")
    region = identity(symbol)[1]
    for bar in bars:
        d = date.fromisoformat(bar["date"])
        check(available(region,d), f"{symbol} 含非交易日 {d}，请核实市场日历")
    end = date.fromisoformat(bars[-1]["date"])
    first = date.fromisoformat(bars[0]["date"])
    check(available(region,end)<=now, symbol+" 最后一根日线尚未到收盘可见时间")
    return dict(sha256=sha(raw),count=len(bars),first=str(first),last=str(end),observed_at=now.isoformat(),
                warning=trading_calendar.warning(region,first,end))


def _upload(root,state,data,apply):
    series = data.get("series")
    check(isinstance(series,list) and 0 < len(series) <= MAX_ROWS*3, "请先选择需要核对的日线文件")
    now = datetime.now(UTC)
    expected = _series(state["rows"])
    targets = {r["symbol"] for r in state["rows"]}
    updates, raws = {}, {}
    with TemporaryDirectory() as tmp:
        for entry in series:
            code = identity(_text(entry["symbol"]))[0]
            check(code in expected and code not in updates,"日线代码不在当前池或存在重复")
            text = entry.get("text")
            check(isinstance(text,str) and 0<len(text)<=4_000_000, code+" 单份行情为空或大于 400 万字符")
            raw = text.lstrip("\ufeff").encode("utf8")
            info = _validate_csv(code,raw,Path(tmp)/"upload.csv",91 if code in targets else 61,now)
            if state["bars"].get(code,{}).get("sha256")==info["sha256"]:
                info = state["bars"][code]
            raws[code], updates[code] = raw, info
    if not apply:
        return {"checked":updates}
    for code, info in updates.items():
        _put(_blob(root,info["sha256"]),raws[code])
    state["bars"].update(updates)
    return _publish(root,state)


def handle(action, data, root):
    if action=="pool.preview":
        return _preview(data)
    if action=="pool.list":
        if data.get("demo") is True:
            return {"pools":[]}
        return {"pools":[_info(_get(root,key)) for key in _ids(root)]}
    check(data.get("demo") is False, "请切换到个人模式，再修改本地股票池")
    key = data.get("id")
    old = _get(root,key) if key else None
    if old:
        check(old["revision"]==data.get("revision"), "股票池已被更新，请刷新页面再操作")
    if action=="pool.save":
        preview = _preview(data)
        for other in _ids(root):
            if other != key:
                check(_get(root,other)["name"]!=preview["name"], "已有同名股票池，请换一个名称")
        retained = {}
        if old and old["basis"] == preview["basis"]:
            stocks = {r["symbol"] for r in preview["rows"]}
            for code in _series(preview["rows"]):
                info = old["bars"].get(code)
                if info and info["count"] >= (91 if code in stocks else 61):
                    retained[code] = info
        return _publish(root, dict(id=key or uuid.uuid4().hex[:16],bars=retained,
                                  **{k:preview[k] for k in ("name","market","basis","rows")}))
    check(old is not None,"请先保存股票池")
    if action=="pool.delete":
        _file(root,key).unlink()  # 历史版本和既有日报保留
        return {"removed":key}
    if action in ("pool.checkbars","pool.bars"):
        return _upload(root,old,data,action=="pool.bars")
    raise ValueError("股票池操作不存在")


def _entry(root,state,row,partial=False):
    sources = []
    paths = {}
    for field, code in zip(("stock","market","sector"),_needs(row)):
        info = state["bars"].get(code)
        if not info:
            if not partial:
                return None
            # 缺失项仍列入原始股票池，由 workflow.daily 记录阻断和覆盖率。
            path = _path(root,"missing",sha(encoded(code))+".csv")
            check(not path.exists(), "缺项目录异常，请核对本地资料")
        else:
            path = _blob(root,info["sha256"])
            check(path.is_file() and sha(path.read_bytes())==info["sha256"], code+" 日线校验失败，请核对备份")
            sources.append(instant(info["observed_at"]))
        paths[field] = str(path)
    entry = dict(id=row["symbol"],symbol=row["symbol"],kind=row["kind"],
                 benchmark=row["benchmark"],source="工作台导入 CSV",basis=state["basis"],
                 currency=MARKETS[state["market"]][1],**paths)
    if row["sector"]:
        entry["sector_symbol"]=row["sector"]
    if sources:
        entry["observed_at"]=max(sources).isoformat()
    else:
        # 这里没有任何可参与计算的输入。缺少 observed_at 让既有工作流直接标记为不完整。
        check(partial,"未导入日线")
    return entry


def manifest(root,symbol,pool_id=None):
    code = identity(symbol)[0]
    found = []
    for key in ([pool_id] if pool_id else _ids(root)):
        if not _file(root,key).is_file():
            return None
        state = _get(root,key)
        for row in state["rows"]:
            if row["symbol"]==code:
                entry = _entry(root,state,row)
                if entry:
                    found.append(entry)
    check(len(found)<=1, "同一证券在多个池中有行情，请明确选择股票池")
    return found[0] if found else None


def _store_config(root, obj, prefix):
    raw = encoded(obj)
    path = _path(root, "configs",prefix+"-"+sha(raw)+".json")
    _put(path,raw)
    return path


def generate(root,pool_id,day,out,mode,portfolio_id=""):
    """只有已确认的 live 会下载行情，CSV 只使用该股票池明确选择的序列。"""
    check(mode in ("csv","cache","live"),"行情来源无效")
    check(str(date.fromisoformat(day))==day,"请输入 YYYY-MM-DD 交易日")
    state = _get(root,pool_id)
    check(state["market"]!="KR" or mode=="csv", "韩国行情仅支持已导入的 CSV")
    rows = state["rows"]
    workflow.destination(out,day)
    when = available(state["market"],date.fromisoformat(day))
    check(when and when <= datetime.now(UTC), "目标日休市或尚未到收盘可见时间")
    cfg = dict(pools={state["name"]:[r["symbol"] for r in rows]},
               sectors={r["symbol"]:r["label"] for r in rows if r["label"]})
    if portfolio_id:
        from tools.desk.research import account_config
        cfg["portfolio"] = account_config(root,portfolio_id,day)
    if mode=="csv":
        check(any(r["ready"] for r in _info(state)["rows"]),"日线尚未配齐，请先上传标的、基准与指定行业的 CSV")
        entries = [_entry(root,state,row,partial=True) for row in rows]
        errors = []
        for row, entry in zip(rows,entries):
            if not all(s in state["bars"] for s in _needs(row)):
                continue
            try:
                bars = {k:load_bars(entry[k],date.max) for k in ("stock","market","sector") if k in entry}
                _cut(bars,day,state["market"])
                break
            except INPUT_ERRORS as exc:
                errors.append(entry["symbol"]+" · "+explanation(exc))
        else:
            raise ValueError("未找到可复盘的完整日线。"+ "，".join(errors[:3]))
        cfg["manifest"] = _store_config(root,entries,"manifest").name
    else:
        check(state["basis"]!="raw", "原始价仅支持自备 CSV，缓存与联网请另选价格口径")
        cache = _local(root,"market")
        cfg["cache"] = str(cache)
        targets = []
        cached = False
        for row in rows:
            target = dict(id=row["symbol"],symbol=row["symbol"],basis=state["basis"],benchmark=row["benchmark"])
            if row["sector"]:
                target["sector"]=row["sector"]
            folder = _local(root,"market",("qfq_" if state["basis"]=="qfq" else "")+"_".join(_needs(row)))
            for snapshot in folder.glob("*.json"):
                _local(root,"market",folder.name,snapshot.name)
                cached = True
            targets.append(target)
        check(mode=="live" or cached,"本机行情缓存没有匹配的快照，请改用自备 CSV，或确认后获取收盘行情")
        cfg["targets"]=targets
    return workflow.daily(_store_config(root,cfg,"daily"),day,out,live=mode=="live")
