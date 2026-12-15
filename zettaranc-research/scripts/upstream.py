"""检查两个公开上游。索引、正文和本地知识分别管理，绝不执行网页指令。"""
import argparse
import hashlib
import json
import re
import time
import os
import subprocess
import tempfile
import unicodedata
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, quote, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as xml

DATA = Path(__file__).resolve().parents[1]/"data"
ORIGIN = "https://zknowledge.site"
REPO = "lululu811/zettaranc-knowledge"
API = "https://api.github.com/repos/"+REPO+"/git/trees/HEAD?recursive=1"


def read_url(url):
    parts=urlsplit(url)
    if parts.scheme!="https" or parts.netloc not in ("api.github.com","zknowledge.site"):
        raise ValueError("仅支持配置中的两个上游")
    req=Request(url,headers={"User-Agent":"zettaranc-skill public index checker"})
    with urlopen(req,timeout=15) as response:
        raw=response.read(8_000_001)
    if len(raw)>8_000_000:
        raise ValueError("响应过大")
    return raw


class Content(HTMLParser):
    def __init__(self):
        super().__init__()
        self.level=0
        self.done=False
        self.text=[]

    def handle_starttag(self,tag,attrs):
        if self.done: return
        if self.level and tag==self.tag:
            self.level+=1
        elif not self.level and dict(attrs).get("id") in ("material-content","wiki-content"):
            self.tag=tag
            self.level=1

    def handle_endtag(self,tag):
        if self.level and tag==self.tag:
            self.level-=1
            self.done=self.level==0

    def handle_data(self,text):
        if self.level: self.text.append(text)


def page_text(raw):
    parser=Content()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    body=" ".join(unicodedata.normalize("NFC","".join(parser.text)).split())
    if not parser.done or not body:
        raise ValueError("正文区为空或结构改变")
    return body


def fingerprint(raw):
    return hashlib.sha256(page_text(raw).encode()).hexdigest()


def sitemap(fetch):
    def links(url):
        return [x.text for x in xml.fromstring(fetch(url)).iter() if x.tag.split("}")[-1]=="loc" and x.text]
    result=set()
    for child in links(ORIGIN+"/sitemap-index.xml"):
        if not re.fullmatch(re.escape(ORIGIN)+r"/sitemap-\d+\.xml",child):
            raise ValueError("子目录地址待核")
        for url in links(child):
            if url.startswith(ORIGIN+"/"):
                path=unquote(urlsplit(url).path)
                if re.fullmatch(r"/(?:materials/[^/]+/[^/]+|concept/[^/]+)/",path):
                    result.add(path)
    if not all(any(k.startswith("/"+prefix+"/") for k in result) for prefix in ("concept","materials")):
        raise ValueError("站点目录不完整")
    return sorted(result)


def github(raw):
    data=json.loads(raw)
    if data.get("truncated",True) or not data.get("tree"):
        raise ValueError("GitHub 目录被截断")
    files={x["path"]:x["sha"] for x in data["tree"] if x["type"]=="blob" and x["path"].endswith(".md")}
    if not files: raise ValueError("上游无 Markdown")
    return {"commit":data["sha"],"files":files}


def public_tree(previous):
    """用 Git 只读检查公开仓库，不检出或运行任何上游文件。"""
    def run(*args):
        return subprocess.check_output(["git",*args],env=dict(os.environ,GIT_TERMINAL_PROMPT="0"),
                                       stderr=subprocess.PIPE,timeout=60).decode("utf8")
    remote="https://github.com/"+REPO+".git"
    head=run("ls-remote",remote,"HEAD").split()[0]
    if not re.fullmatch("[0-9a-f]{40}",head):
        raise ValueError("上游 HEAD 待核")
    if previous["commit"]==head:
        return previous
    with tempfile.TemporaryDirectory() as tmp:
        run("init","--bare","-q",tmp)
        run("-C",tmp,"fetch","--depth=1","--no-tags",remote,head)
        rows=run("-C",tmp,"ls-tree","-rz",head).split("\0")
    files={}
    for row in rows:
        if row.endswith(".md"):
            info,path=row.split("\t",1)
            files[path]=info.split()[2]
    if not files:raise ValueError("上游无 Markdown")
    return dict(commit=head,files=files)


def diff(old,new):
    result=[]
    for key in sorted(old.keys()|new.keys()):
        before,after=old.get(key),new.get(key)
        if key not in new:kind="目录不再列出"
        elif key not in old:kind="新增"
        elif before==after:continue
        elif not before or not after:kind="首次建立指纹"
        else:kind="修订"
        result.append(dict(key=key,status=kind,before=before,after=after))
    return result


def annotate(changes):
    """把文件变化定位到知识节点和需要人工复核的判断，不自动修改参数。"""
    from note_history import graph, articles, BOOK, MATERIALS
    pages={unquote(urlsplit(x["url"]).path):k for k,x in articles().items() if k.startswith("W")}
    for origin,changeset in changes.items():
        for change in changeset:
            path=change["key"]
            material=pages.get(path) if origin=="site" else None
            keys=[]
            for key,item in graph().items():
                if origin=="site" and (unquote(urlsplit(item["site"]).path)==path or material in item["cited"]):
                    keys.append(key)
                elif origin=="github" and item["git"] and item["git"].endswith("/"+path):
                    keys.append(key)
            change.update(material=material,concepts=keys,
                          review=[k for k,v in BOOK.items() if set(v[0].split())&set(keys)
                                  or material in MATERIALS[k].split()])


def scan(old,deep=False,fetch=read_url,*, capture=None, revisit=(), git_fallback=False):
    changes={}
    errors=[]
    pages={}
    git=None
    count=0
    try:
        try:
            git=github(fetch(API))
        except (OSError,ValueError,KeyError):
            if fetch is not read_url and not git_fallback: raise
            git=public_tree(old["github"])
        changes["github"]=diff(old["github"]["files"],git["files"])
    except Exception as e:
        errors.append("GitHub "+str(e))
    try:
        paths=sitemap(fetch)
        todo=[k for k in paths if deep or not old["site"].get(k) or k in revisit]
        pages={k:old["site"].get(k) for k in paths}
        def visit(path):
            for attempt in range(2):
                try:
                    time.sleep(.20 if not attempt else 2)
                    body=page_text(fetch(ORIGIN+quote(path)))
                    value=hashlib.sha256(body.encode()).hexdigest()
                    if capture is not None and old["site"].get(path)!=value:
                        capture[path]=body[:8000]
                    return path,value,None
                except Exception as e:
                    if attempt or not isinstance(e,OSError) or getattr(e,"code",None) in (403,404,429):
                        return path,None,str(e)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for index,(path,value,err) in enumerate(pool.map(visit,todo),1):
                if index%50==0: print("正文检查",index,"/",len(todo),file=sys.stderr,flush=True)
                if err:
                    errors.append(path+" "+err)
                else:
                    pages[path]=value
                    count+=1
        changes["site"]=diff(old["site"],pages)
    except Exception as e:
        errors.append("站点 "+str(e))
    annotate(changes)
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    report=dict(observed_utc=now,mode="full" if deep else "index",github_before=old["github"]["commit"],
                github_after=git["commit"] if git else None,site_pages=len(pages),checked_bodies=count,
                changes=changes,errors=errors)
    snapshot=None if errors else dict(schema=1,observed_utc=now,github=git,site=pages)
    return report,snapshot


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,default=DATA/"upstream.json")
    p.add_argument("--full",action="store_true",help="逐页比较正文。默认只读目录和新增页")
    p.add_argument("--report",type=Path)
    p.add_argument("--snapshot",type=Path,help="另存完整检查快照，不替换原基线")
    a=p.parse_args()
    for f in (a.snapshot,a.report):
        if f and (f.exists() or DATA in f.resolve().parents):
            p.error("请使用数据目录之外未占用的输出文件")
    if a.snapshot and a.report and a.snapshot.resolve()==a.report.resolve():p.error("输出不能同名")
    result,new=scan(json.loads(a.baseline.read_text("utf8")),a.full)
    for path,obj in [(a.report,result),(a.snapshot,new)]:
        if path and obj:
            path.parent.mkdir(exist_ok=True,parents=True)
            with path.open("x",encoding="utf8",newline="\n") as f:
                json.dump(obj,f,ensure_ascii=False,indent=1,sort_keys=True)
    print(json.dumps(result,ensure_ascii=False,indent=1))
    return 2 if result["errors"] else 0


if __name__=="__main__":
    sys.exit(main())
