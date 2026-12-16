"""事件与预期差中文报告。保留首发、版本和同一价格窗口的可核记录。"""
from valuation_report import _table, _text, _number as num, _pct

ROLE = dict(release="首发", revision="修订", withdrawn="撤回", repost="转载")
KIND = dict(identity="证券", bar="日线", calendar="日历", event="事件", expectation="预期")
DIRECTION = dict(higher="较高较好", lower="较低较好", neutral="不预设利弊")


def _value(row):
    return num(row["value"], 4) if row else "—"


def _item(lines, item):
    w = item["window"]
    lines += ["", f"## {_text(item['event'])} · {_text(item['headline'])} · {item['status_label']}",
              "", f"{item['label']}　交易所当地首次公开 {w['local_time']}（{w['session_label']}）",
              "", _text(item["detail"]), "",
              f"首发口径　{_text(item['metric'])}（{_text(item['unit'])}，{DIRECTION[item['direction']]}）",
              "", f"事前预期 {_value(item['baseline'])}　前次预期变化 {num(item['expectation_change'], 4)}　"
              f"首发 {num(item['actual'], 4)}　差额 {num(item['gap'], 4)}　相对差 {_pct(item['surprise'])}　"
              f"**{item['verdict']}**"]
    lines.extend([""] + ["- " + _text(s) for s in item["signals"] + item["warnings"]])
    lines += ["", "### 披露与预期修订"]
    _table(lines, ["角色", "可用时刻", "标题", "指标与单位", "数值", "内容", "出处"],
           [(ROLE[r["role"]], r["known"], r["headline"], r["metric"] + " · " + r["unit"], num(r["actual"], 4),
             r["detail"], r["source"]) for r in item["disclosures"]])
    if item["expectations"]:
        def usage(r):
            if r == item["baseline"]:
                return "事前基准"
            return "事前旧版" if r["eligible"] else r["reason"]
        _table(lines, ["预期可用时刻", "采集时刻", "指标与单位", "预期", "用途或排除原因", "出处"],
               [(r["known"], r.get("collected", "—"), r["metric"] + " · " + r["unit"], _value(r),
                 usage(r), r["source"]) for r in item["expectations"]])
    else:
        lines += ["", "没有可见的预期记录。"]
    lines += ["", "### 价格窗口"]
    _table(lines, ["端点", "交易日", "原始收盘", "复权收盘", "区间变化", "基准复权", "基准变化", "差值", "缺项原因"],
           [(f"{p['offset']:+d}" if p["offset"] else "基线", p["date"] or "—", num(p["close"], 4),
             num(p["adjusted"], 4), _pct(p["change"]), num(p["benchmark"], 4), _pct(p["benchmark_change"]),
             _pct(p["excess"]), p["reason"] or "—") for p in w["points"]])
    if w["warnings"]:
        lines.extend([""] + ["- " + _text(note) for note in w["warnings"]])
    lines += ["", "### 关联与反证", "",
              "资料明确关联　" + _text("、".join(item["related"]) or "未见可核关联"),
              "", "窗口日期内其他首发、修订或撤回　" + _text("、".join(item["overlaps"]) or "未见其他可核事件"), ""]
    lines.extend("- " + _text(note) for note in item["counter"])


def render(result):
    target, bench = result["identity"], result["benchmark"]
    mode = "模拟研究" if result["demo"] else "个人研究"
    lines = [f"# {_text(target['name'])} · {_text(target['symbol'])} · 事件与预期差",
             "", f"**{mode}**　资料日 {result['day']}　可用截止 {result['at']}　" +
             ("严格采集" if result["strict"] else "按首次公开"),
             "", "同市场基准　" + (_text(bench["symbol"]) if bench else "未指定"), "", "## 核验结果", ""]
    lines.extend("- " + _text(line) for line in result["summary"] + result["warnings"])
    if result["pending"]:
        lines += ["", "缺首发待核　" + _text("、".join(result["pending"]))]
    lines += ["", "负端点比较该日收盘至基线，正端点比较基线至对应收盘。基线为首发前最后一个已完成交易日的收盘。"
              "均以复权价格计算，差值为标的涨跌幅减去基准涨跌幅。横线表示资料缺失或不适用。"]
    if result["events"]:
        _table(lines, ["编号", "类别", "首发标题", "时段", "状态", "首发预期差", "前五日", "首日", "第三日", "第五日"],
               [(e["event"], e["label"], e["headline"], e["window"]["session_label"], e["status_label"],
                 e["verdict"], *[_pct(p["change"]) for p in e["window"]["points"] if p["offset"] in (-5, 1, 3, 5)])
                for e in result["events"]])
    for event in result["events"]:
        _item(lines, event)
    lines += ["", "## 数据批次与证据", "", f"版本 {result['version']}　入库时间 {result['imported'] or '—'}　"
              f"入库截止 {result['vintage'] or '未限定'}",
              "", "资料版本 SHA-256　" + result["revision"], "", "证据 SHA-256　" + result["evidence_hash"],
              "", "计算结果 SHA-256　" + result["fingerprint"]]
    _table(lines, ["标识", "类别", "日期", "版本", "公开时刻", "采集时刻", "来源", "使用范围", "指纹前 12 位"],
           [(r["id"] + (" · " + r["event"] if "event" in r else ""), KIND[r["kind"]], r["date"],
             r["version"], r["known"], r.get("collected", "—"), r["source"], r.get("license", "—"),
             r["sha256"][:12]) for r in result["evidence"]])
    return "\n".join(line.rstrip() for line in lines) + "\n"
