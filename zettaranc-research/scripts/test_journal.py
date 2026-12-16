"""用隔离目录核对决策日志的事前冻结、复盘、实验与旧报告还原。"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import journal as j
import journal_model as model
import journal_store as store
import quality


T0 = datetime(2026, 6, 12, 9, 10, 1, 123456, timezone.utc)


def moment(seconds):
    return (T0 + timedelta(seconds=seconds)).isoformat()


def proof(seconds):
    return [dict(kind="manual", title="模拟材料", text="观察记录\n第二行", source="模拟演练", known=moment(seconds))]


def decision(**changes):
    p = dict(decided=moment(0), symbol="TEST.US", title="观察假设", rule="实验 1.0", judgment="突破有待确认",
             assumption="行业维持强度", observe="看收盘量能", counter="广度下降", environment="分化",
             invalidation="跌回平台", plan="等待确认", evidence=proof(0))
    return dict(demo=False, id="CASE-01", kind="decision", payload=dict(p, **changes), expected="")


def review(head, seconds=4, **changes):
    p = dict(reviewed=moment(seconds), status="failed", primary="judgment", execution="次日退出",
             deviation="晚了一天", outcome="未能确认", judgment_effect="误读成交",
             execution_effect="延误", environment_effect="基准走弱", evidence=proof(seconds),
             returns=dict(planned=-5, actual=-7.5, benchmark=-1.2))
    return dict(demo=False, id="CASE-01", kind="review", payload=dict(p, **changes), expected=head)


def proposal(head):
    return dict(demo=False, id="CASE-01", kind="proposal", expected=head,
                payload=dict(proposed=moment(7), change="补充广度", rationale="个别样本误导",
                             test="留出独立验证段", reject="无改善则放弃"))


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.query = dict(demo=False, id="CASE-01")
        clock = patch.object(j, "_now", return_value=moment(300))
        clock.start()
        self.addCleanup(clock.stop)

    def add(self, args, seconds):
        with patch.object(j, "_now", return_value=moment(seconds)), patch.object(store, "datetime", wraps=datetime) as clock:
            clock.now.return_value = T0 + timedelta(seconds=seconds)
            preview = j.preview(self.root, args)
            return j.save(self.root, dict(args, token=preview["token"], confirmed=True))["head"]

    def view(self, **args):
        return j.run(self.root, dict(self.query, **args))

    def test_demo_isolated_and_read_only(self):
        items = j.listing(self.root, dict(demo=True))
        self.assertEqual(items["summary"], dict(total=4, open=1, hit=1, failed=1, mixed=0, untriggered=1,
                         proposals=1, causes=dict(judgment=1, execution=0, environment=1, mixed=0, uncertain=1)))
        self.assertEqual(j.listing(self.root, dict(demo=False))["items"], [])
        with self.assertRaises(ValueError):
            j.preview(self.root, dict(decision(), demo=True))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_before_failure_and_after(self):
        before = j.run(None, dict(demo=True, at="2026-06-12T10:04:59Z"))
        self.assertEqual(before["item"]["status"], "open")
        self.assertNotIn("晚一个交易日退出", quality.encoded(before).decode())
        self.assertNotIn("拟议修改", before["markdown"])
        after = j.run(None, dict(demo=True, at="2026-06-12T10:05:00Z"))
        self.assertEqual(after["events"][0], before["events"][0])
        self.assertEqual(after["item"]["status"], "failed")
        self.assertEqual(after["item"]["proposal_count"], 0)
        self.assertEqual([x["kind"] for x in before["events"][0]["payload"]["evidence"]], ["manual", "note", "report"])

    def test_preview_no_files_and_exact_confirmation(self):
        obj = decision()
        result = j.preview(self.root, obj)
        self.assertEqual(result, j.preview(self.root, obj))
        for kw in (dict(), dict(confirmed=1), dict(confirmed=True, token="bad"), dict(confirmed=True, force=True)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                j.save(self.root, dict({**obj, "token": result["token"]}, **kw))
        obj["payload"]["counter"] = "更改过的反证"
        with self.assertRaises(ValueError):
            j.save(self.root, dict(obj, token=result["token"], confirmed=True))
        self.assertFalse(list(self.root.iterdir()))

    def test_missing_invalid_or_injected_fields(self):
        for value in (dict(counter=""), dict(assumption=" "), dict(rule="两\n行"), dict(title="x"*81),
                      dict(invalidation="\u0000"), dict(symbol="test"), dict(recorded=moment(0)),
                      dict(project_version="99.0.0"), dict(evidence=[]), dict(plan="x"*1001)):
            with self.subTest(value=list(value)), self.assertRaises(ValueError):
                j.preview(self.root, decision(**value))
        for args in (dict(demo=0), dict(demo=True, guess=True), dict(demo=True, at=None), dict(demo=False)):
            with self.assertRaises(ValueError):
                j.run(self.root, args)

    def test_timestamp_guards(self):
        for obj in (decision(decided=moment(301)), decision(evidence=proof(1)), decision(decided="2026-06-12")):
            with self.assertRaises(ValueError):
                j.preview(self.root, obj)
        head = self.add(decision(), 2)
        for r in (review(head, 1), review(head, 302), review(head, 4, evidence=proof(5))):
            with self.assertRaises(ValueError):
                j.preview(self.root, r)

    def test_replay_by_exchange_day(self):
        # 纽约当地 23:59:59 与次日 00:00:00，北京仍在同一日期。
        self.add(decision(decided="2026-06-12T03:59:59Z", evidence=[dict(proof(0)[0], known="2026-06-12T03:59:58Z")]), 2)
        self.assertEqual(self.view()["item"]["mode"], "replay")

    def test_time_boundary_and_clock_rollback(self):
        self.add(decision(), 2)
        self.assertEqual(self.view(at=moment(2))["item"]["mode"], "live")
        previous = (T0 + timedelta(seconds=2, microseconds=-1)).isoformat()
        self.assertFalse(j.listing(self.root, dict(demo=False, at=previous))["items"])
        with patch.object(j, "_now", return_value=previous):
            self.assertFalse(j.listing(self.root, dict(demo=False))["items"])
            for at in ("", moment(5)):
                with self.assertRaises(ValueError):
                    self.view(at=at)

    def test_old_decision_verifies_after_append(self):
        head = self.add(decision(), 2)
        original = self.view()
        self.assertEqual(original["head"], head)
        self.add(review(head), 5)
        self.assertEqual(self.view(at=moment(2)), original)
        self.assertTrue(j.verify_report(self.root, original)["verified"])
        self.assertEqual(self.view()["events"][1]["previous"], head)

    def test_version_conflict_and_readonly_original(self):
        head = self.add(decision(), 2)
        stale = review(head)
        token = j.preview(self.root, stale)["token"]
        self.add(review(head, status="mixed"), 5)
        with self.assertRaises(ValueError):
            j.save(self.root, dict(stale, confirmed=True, token=token))
        with self.assertRaises(ValueError):
            j.preview(self.root, dict(decision(), expected=self.view()["head"]))
        self.assertEqual(self.view()["item"]["review_count"], 1)

    def test_proposal_links_only_prior_review(self):
        first = self.add(decision(), 2)
        with self.assertRaises(ValueError):
            j.preview(self.root, proposal(first))
        second = self.add(review(first), 5)
        for k in ("scope", "review_seq", "review_hash", "activate"):
            obj = proposal(second)
            obj["payload"][k] = "official"
            with self.assertRaises(ValueError):
                j.preview(self.root, obj)
        third = self.add(proposal(second), 8)
        self.add(review(third, 10, primary="execution", status="mixed"), 11)
        result = self.view()
        prop = result["events"][2]["payload"]
        self.assertEqual((prop["scope"], prop["review_hash"], prop["review_seq"]), ("experiment", second, 2))
        self.assertEqual(result["item"]["status"], "mixed")
        self.assertEqual(result["events"][1]["payload"]["status"], "failed")
        summary = j.listing(self.root, dict(demo=False))["summary"]
        self.assertEqual((summary["total"], summary["mixed"], summary["failed"], summary["causes"]["execution"]), (1, 1, 0, 1))
        self.assertFalse((self.root / "zettaranc-research").exists())

    def test_optional_return_and_decimal_reconciliation(self):
        values = dict(planned=-5, actual=-7.5, benchmark=-1.2)
        self.assertEqual(model.attribution(values), dict(judgment=-3.8, execution=-2.5, environment=-1.2, actual=-7.5))
        for x in (dict(planned=2), dict(values, actual=True), dict(values, benchmark=None),
                  dict(values, actual=float("nan")), dict(values, actual=-101)):
            with self.assertRaises(ValueError):
                model.attribution(x)
        first = self.add(decision(), 2)
        untriggered = review(first, status="untriggered", primary="uncertain")
        del untriggered["payload"]["returns"]
        self.add(untriggered, 5)
        self.assertIsNone(self.view()["events"][1]["payload"]["attribution"])

    def test_invalid_outcomes_are_rejected(self):
        first = self.add(decision(), 2)
        for kw in (dict(status="open"), dict(primary=""), dict(primary="made-up"), dict(attribution={}),
                   dict(status="closed"), dict(environment_effect="")):
            with self.assertRaises(ValueError):
                j.preview(self.root, review(first, **kw))

    def test_no_source_read_during_replay(self):
        self.add(decision(evidence=[dict(kind="note", note="20250105", anchor="L153")]), 2)
        with patch.object(model.evidence, "freeze", side_effect=AssertionError), \
                patch.object(model.evidence.lookup, "load", side_effect=AssertionError):
            report = self.view()
            self.assertIn("突破失败", report["markdown"])
            self.assertTrue(j.verify_report(self.root, report)["verified"])

    def test_corrupt_entry_is_not_counted(self):
        self.add(decision(), 2)
        self.add(dict(decision(), id="CASE-02"), 3)
        file = self.root / "local/journal/CASE-02.json"
        file.write_bytes(file.read_bytes()[:-5])
        data = j.listing(self.root, dict(demo=False))
        self.assertEqual(data["summary"]["total"], 1)
        self.assertEqual(data["errors"][0]["id"], "CASE-02")
        with self.assertRaises(ValueError):
            self.view(id="CASE-02")

    def test_derived_fields_rechecked_even_if_rehashed(self):
        head = self.add(decision(), 2)
        self.add(review(head), 5)
        rows = self.view()["events"]
        p = rows[1]["payload"]
        p["attribution"]["judgment"] = 1
        rows[1] = store.event("CASE-01", 2, "review", moment(5), p, head)
        store.validate("CASE-01", rows)
        with self.assertRaises(ValueError):
            model.validate_events(rows, False)

    def test_escaped_markdown(self):
        self.add(decision(judgment="首行\n<img src=x>\n![图](abc)\n# 假标题", title="核对 | 记录"), 2)
        md = self.view()["markdown"]
        self.assertNotIn("<img", md)
        self.assertNotIn("![图]", md)
        self.assertIn("&lt;img", md)
        self.assertIn("&#124;", md)

    def test_tamper_and_mode_rejection(self):
        r = j.run(None, dict(demo=True))
        bad = deepcopy(r)
        bad["events"][0]["payload"]["assumption"] = "事后改写"
        for x in (bad, dict(r, version="1"), dict(r, markdown="改动"), dict(r, at=moment(0))):
            with self.assertRaises(ValueError):
                j.verify_report(self.root, x)
        with self.assertRaises(ValueError):
            j.handle("journal.verify", dict(demo=False, report_text=quality.encoded(r).decode()), self.root)
        with self.assertRaises(ValueError):
            j.handle("journal.delete", dict(demo=False), self.root)

    def test_frozen_public_examples(self):
        report = j.run(None, dict(demo=True))
        for name, event in zip(("decision", "review", "experiment"), report["events"]):
            r = j.run(None, dict(demo=True, at=event["recorded"]))
            original = {k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}
            original["version"] = "2.11.0"
            original["fingerprint"] = quality.digest(original)
            path = j.DEMO.parents[2] / "examples/reports/journal" / (name + ".md")
            self.assertEqual(path.read_bytes(), j.render(original).encode())

    def cli(self, *args):
        out = StringIO()
        with redirect_stderr(StringIO()), redirect_stdout(out), patch.object(quality, "ROOT", self.root):
            j.main(list(args))
        return out.getvalue()

    def test_cli_workflow_and_write_once(self):
        path = self.root / "request.json"
        request = decision()
        del request["demo"]
        path.write_bytes(quality.encoded(request))
        with patch.object(store, "datetime", wraps=datetime) as clock:
            clock.now.return_value = T0 + timedelta(seconds=300)
            token = json.loads(self.cli("preview", str(path)))["token"]
            with self.assertRaises(SystemExit):
                self.cli("save", str(path), "--token", token)
            stored = json.loads(self.cli("save", str(path), "--token", token, "--confirm"))
        self.assertEqual(stored["seq"], 1)
        self.assertEqual(json.loads(self.cli("list"))["summary"]["total"], 1)
        out = self.root / "report.json"
        self.cli("show", "--id", request["id"], "--out", str(out))
        self.assertTrue(json.loads(self.cli("verify", str(out)))["verified"])
        self.assertIn("原判断", self.cli("show", "--id", request["id"], "--format", "md"))
        for dest in (out, self.root / "local/journal/BAD.json", self.root / "private/journal/file"):
            with self.assertRaises(SystemExit):
                self.cli("show", "--id", request["id"], "--out", str(dest))
        self.assertEqual(json.loads(out.read_bytes())["head"], stored["head"])

    def test_duplicate_json_keys_and_unknown_verb(self):
        for raw in ('{"k":1,"k":2}', '{"x":Infinity}', '{}'*8):
            with self.assertRaises(ValueError):
                j._parse(raw, 30)
        with self.assertRaises(SystemExit):
            self.cli("update", "--id", "CASE-01")


if __name__ == "__main__":
    unittest.main()
