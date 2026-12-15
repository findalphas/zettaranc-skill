"""规则目录只解释现有逻辑，不通过数据文件修改信号或交易参数。"""
import argparse
import json
from hashlib import sha256

from casebook import VERSION
from engine import PROFILES
from lookup import data, load, norm


def registry():
    raw=(data/"rule-registry.json").read_bytes()
    obj=json.loads(raw)
    if (obj["schema"]!=1 or set(obj["layers"])!={"source","note","synthesis","proxy","experiment"}):
        raise ValueError("规则分层未对齐")
    known=set()
    for rule in obj["rules"]:
        exp=rule["profile"]!="base"
        if (rule["id"] in known or rule["profile"] not in PROFILES or not rule["refs"]
                or rule["layer"]!=("experiment" if exp else "proxy")
                or exp and rule.get("parent") not in known
                or not all(rule[k] for k in ("condition","reason","failure","scope","topic"))):
            raise ValueError("规则定义、父项或适用口径错误 "+rule["id"])
        known.add(rule["id"])
    if set(PROFILES)!={r["profile"] for r in obj["rules"]}:
        raise ValueError("规则目录未覆盖程序口径")
    return dict(obj,sha256=sha256(raw).hexdigest())


def annotate(nodes, bounded):
    """外链只证明有索引。未核实讲者原文时不把卡片、纪要或网页升格为本人原话。"""
    spec=registry()
    for node in nodes.values():
        kind=node["kind"]
        tag = "source" if kind=="source" else "note" if kind in ("session","paragraph") else "synthesis"
        node["layer"]=spec["layers"][tag]
    if bounded:
        return
    for rule in spec["rules"]:
        if rule["scope"] not in nodes or any(i not in nodes for i in rule["refs"]):
            raise ValueError("规则出处缺失 "+rule["id"])
        nodes[rule["scope"]].setdefault("rules",[]).append(dict(
            rule,layer=spec["layers"][rule["layer"]],version=spec["version"]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    p.add_argument("term",nargs="?",default="")
    p.add_argument("--json",action="store_true")
    a=p.parse_args()
    obj=registry()
    q=norm(a.term)
    matches=[r for r in obj["rules"] if q in map(norm,(r["topic"],r["profile"],r["id"],r["scope"],*r["refs"]))]
    if q:
        obj["rules"]=matches
        if not matches:
            p.error("没有这项规则，请查 B1、SB1、超级B1、B2、B3、环境、阶段或规则编号")
    if a.json:
        print(json.dumps(obj,ensure_ascii=False,indent=2))
        return
    print("规则目录",obj["version"],obj["sha256"])
    for row in obj["rules"]:
        print("\n",row["id"],obj["layers"][row["layer"]],row["profile"],"参照","、".join(row["refs"]))
        print(row["condition"],"\n边界　"+row["failure"],"\n保留原因　"+row["reason"])


if __name__=="__main__":
    main()
