"""研究、实验、知识与前瞻各走同一个命令行计算内核。"""
from pathlib import Path
import csv
import re

from casebook import check
import cohort
import dossier
import paper
import paper_automation
import paper_lots
import hk_reference
import research_inputs
import thesis
from . import pools


def _request(root, obj):
    a = dict(obj)
    demo = a["demo"]
    if demo:
        check(not a.get("online") and not a.get("record") and not a.get("pool"),
              "模拟模式只读内置教学资料")
    elif a.get("mode") == "pool":
        pool = a.get("pool","")
        check(isinstance(pool,str) and re.fullmatch("[0-9a-f]{16}",pool), "请选择已导入日线的个人股票池")
        sym = research_inputs.resolve(a["q"])[0]
        entry = pools.manifest(root,sym,pool)
        check(entry,"该股票池没有完整的标的、基准和行业日线")
        a.update(q=sym,mode="csv",benchmark=entry["benchmark"],sector=entry.get("sector_symbol",""),
                 asset="etf" if entry["kind"]=="ETF" else "stock",basis=entry["basis"])
        for field in ("stock","market","sector"):
            a[field+"_csv"] = Path(entry[field]).read_text("utf-8-sig") if entry.get(field) else ""
    if a.get("record"):
        check(a.get("confirmed") is True, "请确认登记模拟判断")
    import research_records
    report = dossier.run(root,a)
    research_records.remember(root,report)
    return report


def _experiment(obj):
    if obj["demo"]:
        options = cohort.demo()
    else:
        options = {k:obj[k] for k in ("prices","pool","start","test_start","end","source","basis")}
        check(all(isinstance(options[k],str) and options[k].strip() for k in options),
              "缺少 CSV、日期、价格口径或来源")
        check(options["prices"].count("\n")<=50000 and options["pool"].count("\n")<=10000,
              "大批次请使用命令行实验，避免阻塞工作台")
    for key in ("fee_bps","slippage_bps","sell_tax_bps","horizon","require_flags"):
        if key in obj:
            options[key] = obj[key]
    try:
        report = cohort.run(**options)
    except csv.Error as exc:
        raise ValueError("实验 CSV 格式异常") from exc
    report["markdown"] = cohort.render(report)
    for item in report["markets"].values():
        item.pop("pool",None)
    return report


def handle(action, obj, root):
    if action in ("lab.hkex", "lab.lots"):
        check(obj.get("demo") is False, "模拟模式不能联网或导入交易单位")
        if action == "lab.hkex":
            return hk_reference.current(obj.get("confirmed"))
        return paper_lots.save(root/"local"/"paper", obj.get("csv"), obj.get("confirmed"))
    if action == "lab.study":
        return _request(root,obj)
    if action == "lab.sources":
        items = []
        if not obj["demo"]:
            for key in pools._ids(root):
                pool = pools._info(pools._get(root,key))
                for row in pool["rows"]:
                    if row["ready"]:
                        items.append(dict(id=key,name=pool["name"],symbol=row["symbol"],
                                          day=min(pool["bars"][k]["last"] for k in pools._needs(row))))
        return dict(pools=items)
    if action == "lab.saved":
        check(not obj["demo"],"模拟研究无法读取个人账本")
        result = paper.research_at(root/"local"/"paper", obj["fingerprint"])
        result = dict(result, markdown=dossier.render(result))
        import research_records
        research_records.remember(root,result)
        return result
    if action == "lab.history":
        return _experiment(obj)
    if action == "lab.method":
        term = obj.get("term","")
        check(isinstance(term,str) and len(term)<=80,"请缩短检索词")
        result = thesis.research(term,obj.get("day") or None,obj.get("strict",False),24)
        import note_pool
        result["pool"] = note_pool.research(term, obj.get("day") or None, obj.get("strict",False))
        result["markdown"] = thesis.render(result)+"\n"+note_pool.render(result["pool"])
        return result
    if action == "lab.automatic":
        check(not obj["demo"],"模拟研究不能修改个人授权")
        return paper_automation.enable(root,obj.get("enabled"),obj.get("confirmed"))
    if action == "lab.paper":
        result = paper.demo() if obj["demo"] else paper.summary(root/"local"/"paper",obj.get("at"))
        return dict(result,markdown=paper.markdown(result),
                    operations=[] if obj["demo"] else paper_automation.coverage(root,obj.get("at")),
                    automatic=None if obj["demo"] else paper_automation.status(root))
    raise ValueError("未知研究操作")
