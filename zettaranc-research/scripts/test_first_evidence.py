"""同一份判断的登记、复判、损坏复查。所有损坏场景在临时目录内构造。"""
from datetime import datetime, timedelta
import json
import unittest
from unittest.mock import patch

import company_store as store
import decision_policy as policy
import prospect_ledger as ledger
import prospective_study as prospect
import research_records as records
import test_decision_policy as lesson
import test_prospect_calendar as calendar
import upgrade_review


class FirstEvidence(unittest.TestCase):
    setUp = lesson.Calibration.setUp
    company = lesson.Calibration.company
    manual = lesson.Calibration.manual
    save = lesson.Calibration.save
    plan = lesson.Calibration.plan
    history = lesson.Calibration.history

    def two(self, **kwargs):
        plan = self.plan()
        first = self.save(self.company(leader="no", **kwargs))
        self.now += timedelta(minutes=1)
        later = self.save(self.company(leader="yes", **kwargs))
        return plan, first, later

    def check_block(self, plan, first, later):
        before = {f:f.read_bytes() for f in self.root.rglob("*.json")}
        audit = upgrade_review.review(self.root)
        self.assertEqual(before, {f:f.read_bytes() for f in self.root.rglob("*.json")})
        self.assertGreater(audit["errors"], 0)
        self.assertIn(first[:12], str(audit))
        self.assertNotIn(str(self.root), str(audit))
        self.assertNotIn("personal-content", str(audit))
        prospect.tick(self.root)
        self.assertFalse(ledger.unpack(ledger.load(self.root,plan))["dates"])
        by_day = self.history(later)
        self.assertFalse(by_day["rows"])
        self.assertIn("首份", str(by_day["excluded"]))
        prospect.capture(self.root, plan, lesson.DAY)
        item = ledger.unpack(ledger.load(self.root,plan))["dates"][lesson.DAY]["rows"][0]
        self.assertEqual(item["decision"], "缺项")
        self.assertIn("回执", item["reason"])
        self.assertNotIn("snapshot", item["evidence"])

    def test_truncated_receipt(self):
        plan, first, later = self.two()
        policy.receipt_path(self.root,first).write_bytes(b"")
        self.check_block(plan, first, later)

    def test_missing_receipt_and_cannot_reissue_from_saved_report(self):
        plan, first, later = self.two()
        target = policy.receipt_path(self.root,first)
        target.unlink()
        with self.assertRaisesRegex(ValueError, "回执"):
            self.save(records.read(self.root,first))
        self.assertFalse(target.exists())
        self.check_block(plan, first, later)

    def test_orphan_receipt(self):
        plan, first, later = self.two()
        records.path(self.root,first).unlink()
        self.check_block(plan, first, later)

    def test_damaged_report_with_intact_receipt(self):
        plan, first, later = self.two()
        records.path(self.root,first).write_bytes(b"personal-content")
        self.check_block(plan, first, later)

    def test_unidentifiable_pair_must_not_promote_later_entry(self):
        plan, first, later = self.two()
        records.path(self.root,first).write_bytes(b"personal-content")
        policy.receipt_path(self.root,first).write_bytes(b"")
        self.check_block(plan, first, later)

    def test_ticket_metadata_mismatch(self):
        plan, first, later = self.two()
        path = policy.receipt_path(self.root,first)
        entry = json.loads(path.read_bytes())
        entry["symbol"]="OTHER.US"
        store.atomic(path,entry)
        self.check_block(plan, first, later)

    def test_unrelated_damage_does_not_change_company_selection(self):
        plan = self.plan()
        unrelated = self.save(self.manual())
        policy.receipt_path(self.root,unrelated).write_bytes(b"[]")
        first = self.save(self.company(leader="no"))
        prospect.tick(self.root)
        entry=ledger.unpack(ledger.load(self.root,plan))["dates"][lesson.DAY]["rows"][0]
        self.assertEqual(entry["evidence"]["snapshot"], first)
        self.assertEqual(self.history(first)["rows"][0]["snapshot"], first)

    def test_manual_group_lost_ticket(self):
        first = self.save(self.manual(leader="no"))
        self.now+=timedelta(minutes=1)
        later = self.save(self.manual())
        policy.receipt_path(self.root,first).unlink()
        self.assertFalse(self.history(later)["rows"])

    def test_sealed_judgment_never_replaced(self):
        plan = self.plan()
        first = self.save(self.company(leader="no", prospect_id=plan))
        self.now+=timedelta(minutes=1)
        later = self.save(self.company(leader="yes", prospect_id=plan))
        prospect.tick(self.root)
        policy.receipt_path(self.root,later).unlink()
        self.assertEqual(self.history(first)["rows"][0]["snapshot"], first)
        policy.receipt_path(self.root,first).unlink()
        self.assertFalse(self.history(later)["rows"])

    def test_same_instant_conflict_has_no_trustworthy_first(self):
        plan=self.plan()
        self.save(self.company(leader="no"))
        later=self.save(self.company())
        prospect.tick(self.root)
        self.assertFalse(ledger.unpack(ledger.load(self.root,plan))["dates"])
        self.assertFalse(self.history(later)["rows"])
        self.assertIn("同一时刻", str(upgrade_review.review(self.root)["items"]))

    def test_single_microsecond_keeps_first(self):
        plan=self.plan()
        first=self.save(self.company(leader="no"))
        self.now+=timedelta(microseconds=1)
        later=self.save(self.company())
        prospect.tick(self.root)
        self.assertEqual(ledger.unpack(ledger.load(self.root,plan))["dates"][lesson.DAY]["rows"][0]["decision"], "拒绝")
        self.assertEqual(self.history(later)["rows"][0]["snapshot"], first)

    def test_other_plan_lost_receipt_is_separate(self):
        first_plan=self.plan()
        self.now=datetime.fromisoformat(lesson.DAY+"T12:01+00:00")
        plan=prospect.dispatch(self.root,"prospect216.create",dict(
            symbols=lesson.CODE,rule="POLICY",days=31,demo=False,confirmed=True))["id"]
        self.now=datetime.fromisoformat(lesson.DAY+"T22:10+00:00")
        key=self.save(self.company(leader="no",prospect_id=plan))
        policy.receipt_path(self.root,key).unlink()
        chosen=self.save(self.company(leader="yes",prospect_id=first_plan))
        prospect.tick(self.root)
        row=ledger.unpack(ledger.load(self.root,first_plan))["dates"][lesson.DAY]["rows"][0]
        self.assertEqual(row["evidence"]["snapshot"],chosen)

    def test_old_inputs_for_individual_review(self):
        report=self.company(asp=-50, risk_pct=.16)
        report["version"]="2.16.3"
        report["valuation"]["eps"]=None
        report["position"]["cap"]=99
        report["fingerprint"]=store.digest({k:v for k,v in report.items()
                                            if k not in ("receipt","recorded","markdown","fingerprint")})
        key=self.save(report)
        # 上一版回执仅含原有字段，不附加新分组。
        path=policy.receipt_path(self.root,key)
        ticket=json.loads(path.read_bytes())
        for name in ("group","plan","sha256"):
            ticket.pop(name)
        store.atomic(path,dict(ticket,sha256=store.digest(ticket)))
        before=path.read_bytes()
        audit=upgrade_review.review(self.root)
        self.assertEqual(audit["errors"],0)
        self.assertEqual({r["area"] for r in audit["items"]},{"行情身份","量价与盈利","个人额度"})
        self.assertEqual(path.read_bytes(),before)

    def test_archived_method_requires_exact_policy(self):
        with (patch.object(ledger, "VERSION", "2.16.3"),
              patch.object(ledger, "method", return_value=ledger.METHOD_163),
              patch.object(policy, "identity", return_value=ledger.POLICY_163)):
            plan = self.plan()
            self.save(self.company())
            prospect.tick(self.root)
        book = ledger.unpack(ledger.load(self.root, plan))
        self.assertTrue(ledger.legacy(book["plan"]))
        self.assertFalse(ledger.legacy(dict(book["plan"],policy="unknown")))
        self.assertFalse(ledger.legacy(dict(book["plan"],version="2.16.2")))
        self.assertFalse(ledger.current(book["plan"]))
        self.now = datetime.fromisoformat("2026-12-11T22:30+00:00")
        store.save(self.root,lesson.batch(day="2026-11-20"))
        self.assertEqual(prospect.follow(self.root, plan), 1)
        self.assertEqual(prospect.follow(self.root, plan), 0)


class AppendPolicy(unittest.TestCase):
    setUp = calendar.ProspectFixes.setUp
    plan = calendar.ProspectFixes.plan
    edit = calendar.ProspectFixes.edit
    log = calendar.ProspectFixes.log
    call = calendar.ProspectFixes.call

    def test_cannot_insert_prior_year_alongside_future_extension(self):
        plan, _, day, original, save = calendar.ProspectFixes._linked_example(self)
        first = save("no")
        prior = self.log(plan)
        extra = calendar.following_year()
        mixed = extra + "\n" + extra.split("\n",1)[1].replace("2028-","2024-")
        self.at+=timedelta(minutes=1)
        with self.assertRaisesRegex(ValueError, "向后|未来"):
            self.edit(plan, "extend", calendar=mixed)
        self.assertEqual(self.log(plan), prior)
        self.edit(plan, "extend", calendar=extra)
        self.at+=timedelta(minutes=1)
        save("yes")
        self.edit(plan,"capture",day=day)
        row = ledger.unpack(self.log(plan))["dates"][day]["rows"][0]
        self.assertEqual(row["evidence"]["snapshot"], first)


if __name__ == "__main__":
    unittest.main()
