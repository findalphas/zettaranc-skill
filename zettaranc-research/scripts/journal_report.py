"""把指定登记截点的可见事件导出为自足的中文复盘记录。"""
from journal_model import CAUSE, DECISION, PROPOSAL, REVIEW, STATUS, WHEN
from valuation_report import _text


KIND = {"decision": "原判断", "review": "追加复盘", "proposal": "实验提案"}
MODE = {"demo": "模拟研究", "live": "个人研究 · 当地同日登记", "replay": "个人研究 · 跨日补录"}
SOURCE = {"manual": "手工材料", "note": "纪要原段", "report": "研究报告摘要"}


def _paragraphs(lines, fields, p):
    for k, label in fields.items():
        lines.extend(["", "**" + label + "**", ""])
        lines.extend("> " + _text(t) for t in p[k].split("\n"))


def _evidence(lines, items):
    for i, x in enumerate(items, 1):
        lines.extend(["", f"### 证据 {i} · {SOURCE[x['kind']]} · {_text(x['title'])}", "",
                      f"{_text(x['source'])}　可用时刻 {x['known']}", ""])
        lines.extend("> " + _text(t) for t in x["text"].split("\n"))
        if x["kind"] == "report":
            lines.extend(["", f"- 数据版本 `{x['revision']}`", f"- 原报告指纹 `{x['fingerprint']}`",
                          f"- 证据集合指纹 `{x['evidence_hash']}`"])
        lines.extend(["", f"证据指纹 `{x['sha256']}`"])


def _review(lines, p):
    lines.extend(["", f"**{STATUS[p['status']]}**　填写者判断的主要影响为{CAUSE[p['primary']]}。"])
    _paragraphs(lines, REVIEW, p)
    if p["returns"] is None:
        lines.extend(["", "未提供同口径的三项收益，保留定性复盘。"])
        return
    r, a = p["returns"], p["attribution"]
    lines.extend(["", "### 收益差额核对", "",
                  f"按计划 {r['planned']:+g}%，实际 {r['actual']:+g}%，基准 {r['benchmark']:+g}%。",
                  "", "| 来源 | 核对口径 | 贡献（百分点） |", "|---|---|---:|",
                  f"| 判断 | 按计划减同期基准 | {a['judgment']:+g} |",
                  f"| 执行 | 实际减按计划 | {a['execution']:+g} |",
                  f"| 环境 | 同期基准 | {a['environment']:+g} |",
                  f"| 合计 | 实际表现 | {a['actual']:+g} |"])


def render(r):
    info = r["item"]
    lines = [f"# {r['id']} · {_text(info['title'])}", "",
             f"**{MODE[info['mode']]}**　{info['symbol']}　{STATUS[info['status']]}",
             "", f"回看截止 {r['at']}。复盘 {info['review_count']} 次，实验提案 {info['proposal_count']} 项。",
             "", "按实际登记顺序还原。各段保留原有证据，结论以此截点可见的最后一份复盘为准。"]
    for row in r["events"]:
        p, kind = row["payload"], row["kind"]
        lines.extend(["", f"## {row['seq']} · {KIND[kind]}", "",
                      f"填写时刻 {p[WHEN[kind]]}　登记时刻 {row['recorded']}　程序 {p['project_version']}"])
        if kind == "decision":
            _paragraphs(lines, {k: v for k, v in DECISION.items() if k != "title"}, p)
        elif kind == "review":
            _review(lines, p)
        else:
            lines.extend(["", f"仅进入实验。对应复盘第 {p['review_seq']} 条，指纹 `{p['review_hash']}`。"])
            _paragraphs(lines, PROPOSAL, p)
        _evidence(lines, p.get("evidence", []))
        lines.extend(["", f"记录指纹 `{row['sha256']}`"])
    lines.extend(["", "## 复核说明", "", *("- " + _text(w) for w in r["warnings"]), "",
                  f"- 生成版本 {r['version']}", f"- 日志末条指纹 `{r['head']}`",
                  f"- 计算结果 SHA-256 `{r['fingerprint']}`", ""])
    return "\n".join(lines)
