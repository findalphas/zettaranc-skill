"""生成无外部依赖的离线阅读页。不从网页加载数据或脚本。"""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import tempfile

from lookup import data
from note_ledger import check_root

ASSETS = data.parent/"assets"/"atlas"


def _hash(content):
    return "'sha256-" + b64encode(sha256(content.encode("utf8")).digest()).decode("ascii") + "'"


def render(graph, urls=None):
    # 普通入口与单独导出分别从 local/starter 和 local/atlas 定位项目。
    rows = {}
    for uid,node in graph["nodes"].items():
        link = node["link"]
        if link and not link.startswith(("https://","http://")):
            name, sep, anchor = link.partition("#")
            link = (urls or {}).get(name,"../../zettaranc-research/"+name) + sep + anchor
        rows[uid] = dict(node,link=link)
    payload = json.dumps(dict(graph,nodes=rows),ensure_ascii=False,separators=(",",":"))
    # 文字数据不拼入可执行脚本。防止正文中的结束标签截断 JSON 块。
    payload = payload.replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e")
    js = (ASSETS/"atlas.js").read_text("utf8")
    css = (ASSETS/"atlas.css").read_text("utf8")
    template = (ASSETS/"atlas.html").read_text("utf8")
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
              f"script-src {_hash(js)}; style-src {_hash(css)}")
    return (template.replace("@POLICY@",policy).replace("@CSS@",css).replace("@JS@",js)
            .replace("@BACK@",'<a href="index.html">使用中心</a>' if urls else "")
            .replace("@VERSION@",escape(graph["version"])).replace("@DATA@",payload))


def write_file(file, content):
    check_root(file.parent)
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.is_symlink() or file.resolve()!=file.absolute():
        raise ValueError("导出文件不能指向链接")
    with tempfile.TemporaryDirectory(dir=file.parent) as tmp:
        stage = Path(tmp)/"atlas"
        stage.write_bytes(content.encode("utf8"))
        os.replace(stage,file)
    return file


def export(graph, folder, *, private=False, as_json=False):
    suffix = "-" + (graph["end"] or "full")
    if graph["strict"]:
        suffix += "-strict"
    if graph.get("adoption"):
        suffix += "-at-"+graph["adoption"]["at"].replace(":","").replace("-","").replace(".","")
    if private or graph["local"]:
        suffix += "-personal"
    target = folder/("atlas"+suffix+(".json" if as_json else ".html"))
    content = json.dumps(graph, ensure_ascii=False, indent=2)+"\n" if as_json else render(graph)
    return write_file(target,content)
