"""增量纪要的只读接口。每批包含索引与独立 Markdown，原始日期页永远保留。"""
import hashlib
import html
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
from functools import lru_cache
from lookup import data, entries, date, load, norm

# 用户增量归档只进入被 Git 忽略的目录。公开数据由维护者另行校对和发布。
ROOT=data.parent.parent/"local"/"updates"
RELATIONS=("提出","补充","修正","分歧","反例","失效","延续")
PROFILE="https://weibo.com/u/5756704167"


def digest(value):
    raw=json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def contents(lines):
    return digest([norm(line) for line in lines if line.strip()])


def url(value):
    v=urlsplit(value.strip())
    if v.scheme not in ("https","http") or not v.hostname or v.username or v.password:
        raise ValueError("来源必须为公开网页 URL")
    if re.search(r'[\s<>()\\\[\]]',value):raise ValueError("来源 URL 需要编码")
    return urlunsplit((v.scheme,v.netloc.lower(),v.path.rstrip("/"),v.query,""))


def text(value):
    if not isinstance(value,str) or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError("文字字段须为非空单行")
    return unicodedata.normalize("NFC",value.strip())


def escape(s):
    return re.sub(r"([\\*_~#`\[\]])",r"\\\1",html.escape(s,quote=False))


def validate(record):
    needed={"date","source","author","published","kind","title","lines","changes"}
    if set(record)!=needed:raise ValueError("缺少或不支持的字段 "+str(needed^set(record)))
    date(text(record["date"]))
    if record["published"] is not None:
        date(text(record["published"]))
        if record["published"]<record["date"]:raise ValueError("资料日早于讨论日，请核对")
    if record["kind"] not in ("local","web"):raise ValueError("kind 必须为 local 或 web")
    if url(text(record["source"]))!=record["source"]:raise ValueError("需规范化来源 URL")
    for key in ("author","title"):text(record[key])
    if not isinstance(record["lines"],list) or not record["lines"]:raise ValueError("没有正文")
    seen=0
    for n,t in record["lines"]:
        if type(n)!=int or n<=seen:raise ValueError("段号须严格递增")
        seen=n
        text(t)
    if not isinstance(record["changes"],list):raise ValueError("changes 需为列表")
    for c in record["changes"]:
        if not isinstance(c,dict) or set(c)!={"topic","line","relation","claim","condition","counter","prior"}:
            raise ValueError("观点字段不完整")
        if type(c["line"])!=int or c["line"] not in {i for i,_ in record["lines"]}:raise ValueError("观点引用不存在的段落")
        for k in ("topic","claim","condition","counter"):text(c[k])
        if c["relation"] not in RELATIONS:raise ValueError("未知的观点关系")
        if c["relation"]!="提出" and not c["prior"]:raise ValueError("请注明原观点 ID")
        if c["prior"] is not None:text(c["prior"])


def enrich(rec):
    validate(rec)
    key="N"+digest(rec)[:16]
    label="L" if rec["kind"]=="local" else "W"
    return dict(rec,key=key,body=contents(t for i,t in rec["lines"]),
                paragraphs={label+str(i):t for i,t in rec["lines"]})


def markdown(r):
    kind="来稿" if r["kind"]=="local" else "公开摘要"
    out=[f"# {r['date']}　{escape(r['title'])}",f"**{kind}**　{r['key']}　·　资料日 {r['published'] or '待核，限时查询排除'}",
         f"**来源**　[{escape(r['author'])}]({r['source']})","## 纪要正文"]
    out.extend(f'<a id="{anchor}"></a> {escape(t)}' for anchor,t in r["paragraphs"].items())
    if r["changes"]:
        out.append("## 编辑判断")
        for i,c in enumerate(r["changes"],1):
            out.append(escape(f"{r['key']}.{i}　{c['topic']} · {c['relation']}　{c['claim']}"))
            out.append(escape(f"条件　{c['condition']}　反证　{c['counter']}　关联原观点　{c['prior'] or '无'}"))
    return "\n\n".join(out)+"\n"


def check_root(root):
    if root.resolve()!=root.absolute():
        raise ValueError("增量目录或上级路径指向其他位置")


def utc(value):
    """带时区的 ISO 时间统一成可直接排序的 UTC 微秒串，兼容旧日志的整秒。"""
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:[0-5]\d)",value):
        raise ValueError("时间须为含时区的 ISO 格式，精度至多六位小数")
    try:
        moment = datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(timezone.utc)
    except (OverflowError,ValueError) as exc:
        raise ValueError("无效时间或时区") from exc
    return moment.isoformat(timespec="microseconds").replace("+00:00","Z")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00","Z")


def commit_time(rows, events):
    """调用方持有导入锁。时钟回拨时停止，避免事后写入被排到历史截点之前。"""
    latest=max((r["imported_at"] or "" for r in rows),default="")
    if events:
        latest=max(latest,utc(events[-1]["utc"]))
    for _ in range(10):
        now=_now()
        if now>latest:
            return now
        if now<latest:
            break
        time.sleep(.001)
    raise ValueError("本机时钟未超过上一笔记录，请核对时间后重试")


def adoption(batch, index, imported_at):
    """只绑定已验证的内容、物理索引指纹及真实采纳时刻，不使用文件修改日。"""
    obj=dict(schema=1,batch=batch,index_sha256=index,imported_at=utc(imported_at))
    obj["digest"]=digest(obj)
    return (json.dumps(obj,sort_keys=True,indent=2)+"\n").encode("ascii")


def read_batches(root):
    check_root(root)
    if not root.exists():return []
    out=[]
    seen=set()
    for folder in sorted(root.iterdir()):
        if folder.name=="_versions":
            continue
        if not re.fullmatch("[a-f0-9]{24}",folder.name) or folder.resolve()!=folder.absolute() or not folder.is_dir():
            raise ValueError("增量目录异常 "+folder.name)
        if any(p.is_symlink() or not p.is_file() for p in folder.iterdir()):
            raise ValueError("增量批次只允许普通文件")
        raw=(folder/"index.json").read_bytes()
        block=json.loads(raw)
        if not isinstance(block,list) or not block or digest(block)[:24]!=folder.name:
            raise ValueError("批次指纹不符 "+folder.name)
        expected={"index.json"}
        index=hashlib.sha256(raw).hexdigest()
        imported=None
        receipt=folder/"adoption.json"
        if receipt.exists():
            expected.add(receipt.name)
            saved=receipt.read_bytes()
            obj=json.loads(saved)
            if not isinstance(obj,dict) or "imported_at" not in obj:
                raise ValueError("批次采纳记录格式不符")
            imported=utc(obj["imported_at"])
            if saved!=adoption(folder.name,index,imported):
                raise ValueError("批次采纳记录或原索引指纹不符 "+folder.name)
        for rec in block:
            r=enrich(rec)
            key=r["key"]
            if key in seen:raise ValueError("重复增量版本 "+key)
            seen.add(key)
            name=key+".md"
            expected.add(name)
            path=folder/name
            if path.read_bytes()!=markdown(r).encode("utf8"):raise ValueError("正文指纹有变 "+key)
            r.update(path=path,imported_at=imported,index_sha256=index)
            out.append(r)
        if expected!={p.name for p in folder.iterdir()} or any(p.is_symlink() for p in folder.iterdir()):
            raise ValueError("批次文件不完整")
    return sorted(out,key=lambda r:(r["date"],r["published"] or "99999999",r["key"]))


def records(root=ROOT, *, include_disabled=False):
    """所有入口默认只检索有效增量。导入时也要为停用的原件预留编号。"""
    rows=read_batches(root)
    from note_versions import history
    _, inactive=history(root,rows)
    if include_disabled:
        return [dict(r,disabled=True) if r["path"].parent.name in inactive else r for r in rows]
    return [r for r in rows if r["path"].parent.name not in inactive]


def replay(at, root=ROOT):
    """还原指定时刻已采纳的本地批次。资料日由上层在结果上另行截断。"""
    from note_versions import history
    from views import dataset
    at=utc(at)
    root=Path(root)
    rows=read_batches(root)
    events,inactive=history(root,rows,at=at)
    unknown=set()
    batches={}
    for row in rows:
        batch=row["path"].parent.name
        if not row["imported_at"]:
            unknown.add(batch)
        elif row["imported_at"]<=at:
            info=batches.setdefault(batch,dict(imported_at=row["imported_at"],
                                               index_sha256=row["index_sha256"],versions=[]))
            info["versions"].append(row["key"])
    disabled=set(batches).intersection(inactive)
    active=set(batches)-disabled
    # 某次新增可能依赖无法证明采纳时间的旧稿。连同引用者整批隔离，不留下断裂的观点。
    while True:
        selected=[r for r in rows if r["path"].parent.name in active]
        keys={r["key"] for r in selected}
        missing={r["path"].parent.name for r in selected for c in r["changes"]
                 if c["prior"] and c["prior"].startswith("N") and c["prior"].split(".")[0] not in keys}
        if not missing:
            break
        active-=missing
    dataset(selected)
    meta=dict(at=at,included=sorted(active),disabled=sorted(disabled),batches=batches,
              excluded_undated=sorted(unknown),excluded_dependency=sorted(set(batches)-disabled-active),
              last_event=events[-1]["id"] if events else None)
    meta["digest"]=digest(meta)
    return selected,meta


def visible(r,end):
    return end is None or bool(r["published"] and max(r["date"],r["published"])<=end)


def refs(end=None):
    return {r["key"]:r for r in records() if visible(r,end)}


@lru_cache(None)
def base():
    seen={}
    for d in load("sessions.json"):
        seq=entries(data/"notes"/(d+".md"))
        seen.setdefault(contents(t for _,t in seq),[]).append(d)
    return seen
