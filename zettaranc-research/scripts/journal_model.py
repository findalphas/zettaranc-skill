"""决策、复盘、实验三类记录的业务约束。回看只读当时封存的正文。"""
from collections import Counter
from decimal import Decimal
import re

from casebook import VERSION, check
import journal_evidence as evidence
import quality
import quality_engine as qe
import quotes


WHEN = {"decision": "decided", "review": "reviewed", "proposal": "proposed"}
DECISION = dict(title="标题", judgment="原判断", assumption="关键假设", observe="观察条件",
                counter="反证", environment="市场环境", invalidation="失效条件", plan="执行计划", rule="规则与版本")
REVIEW = dict(execution="实际执行", deviation="执行差异", outcome="观察结果",
              judgment_effect="判断影响", execution_effect="执行影响", environment_effect="环境影响")
PROPOSAL = dict(change="修订建议", rationale="对应反证", test="实验设计", reject="否决条件")
TEXT = {"decision": DECISION, "review": REVIEW, "proposal": PROPOSAL}
EXTRA = {"decision": {"symbol", "evidence"}, "review": {"status", "primary", "evidence", "returns"}, "proposal": set()}
DERIVED = {"decision": set(), "review": {"attribution"}, "proposal": {"review_seq", "review_hash", "scope"}}
STATUS = {"open": "待复盘", "hit": "符合预期", "failed": "判断失败", "mixed": "部分符合", "untriggered": "未触发"}
CAUSE = {"judgment": "判断", "execution": "执行", "environment": "环境", "mixed": "多项共同影响", "uncertain": "证据不足"}


def attribution(values):
    """同期、同币种、同成本口径百分数。差额仅用于核对，不推断根因。"""
    if values is None:
        return None
    check(isinstance(values, dict) and set(values) == {"planned", "actual", "benchmark"},
          "收益须同时填写按计划、实际和基准三项，或全部留空")
    for value in values.values():
        qe._number(value, "收益百分数")
        check(-100 <= value <= 1000000, "请核对收益百分数范围")
    plan, actual, benchmark = (Decimal(str(values[k])) for k in ("planned", "actual", "benchmark"))
    return dict(judgment=float(plan - benchmark), execution=float(actual - plan),
                environment=float(benchmark), actual=float(actual))


def _labels(kind, data):
    for key, label in TEXT[kind].items():
        s = data[key]
        if key in ("title", "rule"):
            qe._string(s, label, 80 if key == "title" else 120)
        else:
            check(isinstance(s, str) and 1 <= len(s) <= 1000 and s == s.strip()
                  and not re.search(r"[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]", s),
                  label + "须为 1 到 1000 字，可换行，请去除首尾空白和控制字符")


def prepare(root, kind, data, prior, recorded, *, demo=False, frozen=False):
    """新记录提取证据，历史读取只验证已冻结对象。两条路径使用相同的字段和时间约束。"""
    check(isinstance(kind, str) and kind in WHEN and isinstance(data, dict), "请提供判断、复盘或实验提案")
    check(bool(prior) == (kind != "decision"), "原判断只读。新编号必须先登记判断，已有编号只可追加复盘和实验")
    fields = set(TEXT[kind]) | EXTRA[kind] | {WHEN[kind]}
    if kind == "review" and not frozen:
        data = {"returns": None, **data}
    allowed = fields | DERIVED[kind] | {"project_version"} if frozen else fields
    check(set(data) == allowed, "日志字段不完整或含有未识别字段，请核对模板")
    p = {key: data[key] for key in fields}
    version = data["project_version"] if frozen else VERSION
    check(isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "保存版本格式错误")
    p["project_version"] = version
    _labels(kind, p)
    at = p[WHEN[kind]]
    instant = qe._instant(at)
    check(instant <= qe._instant(recorded), "填写时刻不能晚于本机登记时间，请检查时区")
    if prior:
        check(instant >= qe._instant(prior[-1]["recorded"]), "追加时刻不能早于上一次实际登记")
    if kind == "decision":
        symbol = qe._string(p["symbol"], "证券代码", 16)
        canonical, market, _ = quotes.identity(symbol)
        check(canonical == symbol, "请填写规范代码，如 000001.SZ、0700.HK、ABC.US 或 000660.KS")
        qe.event_local(market, instant)
    elif kind == "review":
        check(isinstance(p["status"], str) and p["status"] in STATUS and p["status"] != "open", "复盘结论无效")
        check(isinstance(p["primary"], str) and p["primary"] in CAUSE, "请明确主要影响或填证据不足")
        p["attribution"] = attribution(p["returns"])
    else:
        review = next((row for row in reversed(prior) if row["kind"] == "review"), None)
        check(review, "请先复盘，再针对最近一次复盘提出实验")
        p.update(scope="experiment", review_seq=review["seq"], review_hash=review["sha256"])
    if kind != "proposal":
        if frozen:
            evidence.validate(p["evidence"], at)
        else:
            p["evidence"] = evidence.freeze(root, p["evidence"], at, demo)
        check(all(x["kind"] != "report" or x["demo"] is demo for x in p["evidence"]),
              "模拟报告与个人报告必须分开")
    if frozen:
        check(quality.encoded(p) == quality.encoded(data), "日志派生字段与原记录不符，请核对备份")
    return p


def validate_events(events, demo):
    for i, event in enumerate(events):
        prepare(None, event["kind"], event["payload"], events[:i], event["recorded"], demo=demo, frozen=True)


def item(events, demo):
    first, last = events[0], events[-1]
    p = first["payload"]
    market = quotes.identity(p["symbol"])[1]
    same_day = qe.event_local(market, p["decided"]).date() == qe.event_local(market, first["recorded"]).date()
    reviews = [x for x in events if x["kind"] == "review"]
    latest = reviews[-1]["payload"] if reviews else {}
    return dict(id=first["id"], symbol=p["symbol"], title=p["title"], judgment=p["judgment"],
                environment=p["environment"], status=latest.get("status", "open"), decided=p["decided"],
                recorded=first["recorded"], updated=last["recorded"], review_count=len(reviews),
                proposal_count=len(events)-1-len(reviews), head=last["sha256"],
                mode="demo" if demo else "live" if same_day else "replay", primary=latest.get("primary", ""))


def summary(items):
    counts = Counter(r["status"] for r in items)
    causes = Counter(r["primary"] for r in items if r["primary"])
    return dict(total=len(items), proposals=sum(r["proposal_count"] for r in items),
                causes={k: causes[k] for k in CAUSE}, **{k: counts[k] for k in STATUS})


def limitations(info):
    messages = []
    if info["mode"] == "demo":
        messages.append("虚构演练，仅用来了解记录顺序与复盘方法。")
    elif info["mode"] == "replay":
        messages.append("原判断跨交易所当地日补录，只作历史回放。")
    else:
        messages.append("原判断于交易所当地同日登记。系统无法证明当时尚未知晓结果。")
    messages.append("以本机登记时刻控制回看。手工证据由填写者提供，指纹仅能核对内容一致性。")
    if info["review_count"]:
        messages.append("归因与结论由复盘者填写，收益拆分只核对同口径差额，不证明因果关系。")
    if info["proposal_count"]:
        messages.append("提案仅供实验。未改变正式信号、规则参数或任何历史判断。")
    return messages
