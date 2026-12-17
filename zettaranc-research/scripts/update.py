"""离线增量纪要。默认预览，只有 --apply 写入全新的、可独立撤回的批次。"""
import argparse
import difflib
import hashlib
import json
import re
import sys
import tempfile
import time
from pathlib import Path
if __name__ == "__main__" and sys.version_info[:2] < (3, 14):
    raise SystemExit("资料更新需要 Python 3.14 或更高版本。")

from note_ledger import (ROOT,PROFILE,base,digest,enrich,markdown,records,url,text,check_root,
                         adoption,commit_time,read_batches)
from note_versions import history
from lookup import load,entries,data,date
from views import dataset


def decode(path):
    raw=path.read_bytes()
    if raw.startswith((b"\xff\xfe",b"\xfe\xff")):
        return raw.decode("utf16")
    return raw.decode("utf-8-sig")


def parse(path,author=None,source=None,published=None):
    value=decode(path)
    if not value.strip():return None
    if path.suffix.lower()==".json":
        rec=json.loads(value)
        if not isinstance(rec,dict) or not isinstance(rec.get("text"),str):
            raise ValueError("每份 JSON 需有一个对象和 text 正文")
        if "lines" in rec:raise ValueError("禁止在 text 之外另传 lines")
        value=rec.pop("text")
        if not value.strip():raise ValueError("JSON 正文为空")
        rec.setdefault("changes",[])
        rec.setdefault("published",None)
    else:
        if not author or not source:raise ValueError("普通来稿需要 --author 和 --source")
        day=path.stem[:8]
        rec=dict(date=day,author=author,source=source,kind="local",published=published,
                 title=path.stem[8:].strip(" _-") or "直播纪要",changes=[])
        if path.suffix.lower()==".md" and '<a id="' in value:
            if "## 纪要正文" not in value:raise ValueError("未知 Markdown 结构")
            rec["lines"]=[[int(a[1:]),s] for a,s in entries(path)]
    rec["source"]=url(text(rec["source"]))
    if "lines" not in rec:
        rec["lines"]=[[n,t.strip()] for n,t in enumerate(value.splitlines(),1) if t.strip()]
    return rec


def inputs(path):
    if path.is_file():
        if path.suffix.lower() not in (".json",".md",".txt"):raise ValueError("不支持的来稿格式")
        return [path]
    if not path.is_dir():raise ValueError("找不到收件目录")
    return sorted(f for f in path.iterdir() if f.is_file() and not f.is_symlink()
                  and (re.fullmatch(r"20\d{6}.*\.(md|txt|json)",f.name,re.I) or f.name.endswith(".note.json")))


def plan(path,author=None,source=None,published=None,root=ROOT):
    rows_by_key=records(root,include_disabled=True)
    old=[r for r in rows_by_key if not r.get("disabled")]
    inactive={r["key"]:r["path"].parent.name for r in rows_by_key if r.get("disabled")}
    sessions=load("sessions.json")
    same={k:list(v) for k,v in base().items()}
    byday={}
    known={}
    for item in old:
        same.setdefault(item["body"],[]).append(item["key"])
        byday.setdefault(item["date"],[]).append(item)
        known[item["key"]]=item
    pending=[]
    rows=[]
    for file in inputs(path):
        try:
            rec=parse(file,author,source,published)
            if rec is None:
                rows.append(dict(file=file.name,status="空稿跳过"))
                continue
            r=enrich(rec)
        except (ValueError,TypeError,KeyError,AttributeError) as e:
            raise ValueError(f"{file.name} 无效，整批未写入。{e}") from e
        day=r["date"]
        matches=same.get(r["body"],[])
        previous=byday.get(day,[])
        versions=[x for x in previous if x["source"]==r["source"]]
        base_version=day in sessions and sessions[day]["local"] and r["source"]==PROFILE
        item=dict(file=file.name,date=day,source=r["source"],published=r["published"],
                  version=r["key"],body=r["body"],matched=list(matches))
        if r["key"] in inactive:
            item["disabled_batch"]=inactive[r["key"]]
            status="已停用，恢复请使用 note_versions.py restore "+item["disabled_batch"]
        elif r["key"] in known:
            status="版本已存在"
        elif matches and not rec["changes"] and not any(
            x["body"]==r["body"] and x["published"] is None and r["published"] for x in versions
        ) and not (base_version and day in matches and r["published"]):
            status="同文跳过" if day in matches or any(x["body"]==r["body"] for x in previous) else "跨日同文待核"
        else:
            status=("同文补证" if matches else "同源新版本" if versions or base_version else
                    "同日并存" if day in sessions or previous else "新增")
            item["related"]=[day]*int(day in sessions)+[x["key"] for x in previous]
            item["limited"]=bool(r["published"])
            same.setdefault(r["body"],[]).append(r["key"])
            byday.setdefault(day,[]).append(r)
            known[r["key"]]=r
            pending.append(rec)
        rows.append(dict(item,status=status))
    block=sorted(pending,key=digest)
    batch=digest(block)[:24] if block else None
    dataset(old+[dict(enrich(r),path=root/batch/(enrich(r)["key"]+".md")) for r in block])
    return dict(batch=batch,scanned=len(rows),new=len(block),written=False,items=rows),block


def apply(plan_result,root=ROOT):
    check_root(root)
    summary,block=plan_result
    if not block:return summary
    batch=summary["batch"]
    if batch!=digest(block)[:24]:raise ValueError("预览后内容变化")
    root.parent.mkdir(parents=True,exist_ok=True)
    lock=root.parent/".import-lock"
    try:
        lock.mkdir()
    except FileExistsError as e:
        raise ValueError("另一个批次正在写入。若上次中断，先核查 .import-lock") from e
    try:
        root.mkdir(exist_ok=True)
        rows=read_batches(root)
        events,inactive=history(root,rows)
        old=[r for r in rows if r["path"].parent.name not in inactive]
        if {x["key"] for x in rows}&{enrich(x)["key"] for x in block}:
            raise ValueError("批次已变，请重新预览")
        with tempfile.TemporaryDirectory(dir=root.parent,prefix=".stage-") as temp:
            stage=Path(temp)/batch
            stage.mkdir()
            (stage/"index.json").write_bytes((json.dumps(block,sort_keys=True,ensure_ascii=False,indent=1)+"\n").encode())
            for rec in block:
                r=enrich(rec)
                (stage/(r["key"]+".md")).write_bytes(markdown(r).encode())
            dataset(old+records(Path(temp)))
            index=hashlib.sha256((stage/"index.json").read_bytes()).hexdigest()
            imported_at=commit_time(rows,events)
            (stage/"adoption.json").write_bytes(adoption(batch,index,imported_at))
            # Windows 文件索引可能短暂占用刚写好的文件夹。只重试权限冲突，禁止覆盖并发批次。
            for attempt in range(5):
                try:
                    stage.rename(root/batch)
                    break
                except PermissionError:
                    if (root/batch).exists() or attempt == 4:
                        raise
                    time.sleep(.05 * (attempt + 1))
        summary.update(written=True,imported_at=imported_at,index_sha256=index)
        return summary
    finally:
        lock.rmdir()


def versions(day,end=None):
    result=[]
    old=load("sessions.json").get(day)
    if old and (not end or "待核" not in old["status"] and old["cut"]<=end):
        result.append((day,old["status"],old["cut"] if not old["local"] else "原文件日期",
                       [t for _,t in entries(data/"notes"/(day+".md"))]))
    for r in records():
        if r["date"]==day and (not end or r["published"] and r["published"]<=end):
            result.append((r["key"],r["source"],r["published"] or "待核",list(r["paragraphs"].values())))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inbox",type=Path,nargs="?")
    p.add_argument("--author")
    p.add_argument("--source")
    p.add_argument("--published",type=date,help="同批普通来稿已核实的资料日。未知请留空")
    p.add_argument("--apply",action="store_true")
    p.add_argument("--expect",help="只写入与预览一致的批次")
    p.add_argument("--list",action="store_true")
    p.add_argument("--versions",type=date,help="列出某讨论日的全部版本及与基础版本的差异")
    p.add_argument("--end",type=date,help="限 --versions 使用，按可见日期过滤")
    p.add_argument("--json",action="store_true")
    a=p.parse_args()
    try:
        if a.end and not a.versions:p.error("--end 须配合 --versions")
        if a.versions:
            if a.apply or a.inbox or a.list:p.error("--versions 仅查询，不接受输入文件")
            items=versions(a.versions,a.end)
            if not items: print("该截点未找到版本")
            for key,source,cut,lines in items:
                print(key,cut,source)
                if key!=items[0][0]:
                    print("\n".join(difflib.unified_diff(items[0][-1],lines,items[0][0],key,lineterm="")) or "正文相同")
            return
        if a.list:
            if a.apply or a.inbox:p.error("--list 不带输入路径")
            for r in records():
                print(r["date"],r["key"],r["published"] or "资料日未知",r["author"],r["title"],r["path"].parent.name)
            return
        if not a.inbox:p.error("需要文件或目录")
        result=plan(a.inbox,a.author,a.source,a.published)
        info=result[0]
        if a.expect and info["batch"]!=a.expect and info["new"]:p.error("当前批次与预览不符")
        if a.apply:apply(result)
        if a.json:print(json.dumps(info,ensure_ascii=False,indent=1))
        else:
            for item in info["items"]:
                print(item["file"],item["status"],item.get("version","")," ".join(item.get("matched",[])))
            print("检查",info["scanned"],"新增版本",info["new"],"批次",info["batch"] or "无",
                  "已写入" if info["written"] else "未写入")
    except (ValueError,OSError,TypeError,KeyError) as e:p.error(str(e))


if __name__=="__main__":
    main()
