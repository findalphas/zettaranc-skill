"""知识采纳时刻、增量依赖与版本重放。模拟导入和操作均在独立临时目录。"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import note_ledger as ledger
import note_versions as versions
from test_updates import sample
import update


A="2026-12-03T15:59:59.100000Z"
B="2026-12-03T15:59:59.200000Z"
C="2026-12-03T15:59:59.300000Z"
D="2026-12-03T15:59:59.400000Z"
E="2026-12-04T00:00:00.000000Z"


class ReplayTests(unittest.TestCase):
    def test_iso_fraction_lengths_and_offset(self):
        for size in range(1, 7):
            digits = "123456"[:size]
            expected = "2026-12-03T15:59:59." + digits.ljust(6, "0") + "Z"
            for stamp in (f"2026-12-03T15:59:59.{digits}Z", f"2026-12-03T23:59:59.{digits}+08:00"):
                self.assertEqual(ledger.utc(stamp), expected)
        with self.assertRaises(ValueError):
            ledger.utc("2026-12-03T15:59:59.1234567Z")

    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder=Path(temp.name).resolve()
        self.root=folder/"updates"
        self.inbox=folder/"test.note.json"

    def insert(self, at=A, **overrides):
        self.inbox.write_text(json.dumps(sample(**overrides)),"utf8")
        plan=update.plan(self.inbox,root=self.root)
        with patch.object(ledger,"_now",return_value=at):
            return update.apply(plan,root=self.root)

    def action(self, action, batch, at, replacement=None):
        with patch.object(ledger,"_now",return_value=at):
            return versions.change(action,batch,"测试",root=self.root,apply=True,replacement=replacement)

    def query(self, at):
        return ledger.replay(at,root=self.root)

    def test_timestamp_and_file_proofs(self):
        saved=self.insert()
        folder=self.root/saved["batch"]
        index=sha256((folder/"index.json").read_bytes()).hexdigest()
        self.assertEqual((saved["index_sha256"],saved["imported_at"]),(index,A))
        self.assertEqual(json.loads((folder/"adoption.json").read_bytes())["index_sha256"],index)
        self.assertIsInstance(json.loads((folder/"index.json").read_bytes()),list)
        active=ledger.records(self.root)[0]
        self.assertEqual(active["imported_at"],A)
        self.assertEqual(active["index_sha256"],index)
        self.assertEqual(versions.status(self.root)["batches"][0]["imported_at"],A)

    def test_cutoff_and_no_future_metadata(self):
        early="2026-12-03T15:59:59.099999Z"
        empty=self.query(early)
        self.assertFalse(self.root.exists())
        first=self.insert()["batch"]
        self.assertEqual(empty,self.query(early))
        rows,meta=self.query("2026-12-03T23:59:59.1+08:00")
        self.assertEqual(meta["at"],A)
        self.assertEqual(meta["included"],[first])
        self.assertEqual(meta["batches"][first]["versions"],[rows[0]["key"]])
        self.assertEqual(len(rows),1)
        self.assertFalse(ledger.visible(rows[0],"20260823"))
        self.assertTrue(ledger.visible(rows[0],"20260824"))
        self.insert(B,text="第二版\n\n独立调整")
        self.assertEqual((rows,meta),self.query(A))

    def test_same_second_disable_restore(self):
        first=self.insert()["batch"]
        initial=self.query(A)
        disable=self.action("disable",first,B)
        inactive=self.query(B)
        self.assertEqual(inactive[0],[])
        self.assertEqual(inactive[1]["disabled"],[first])
        self.assertEqual(inactive[1]["last_event"],disable["id"])
        restored=self.action("restore",first,C)
        self.assertEqual(self.query(A),initial)
        self.assertEqual(self.query(B),inactive)
        self.assertEqual(self.query(C)[0],initial[0])
        self.assertEqual(self.query(C)[1]["last_event"],restored["id"])
        self.assertNotEqual(initial[1]["digest"],self.query(C)[1]["digest"])

    def test_correction_and_reversal(self):
        first=self.insert()["batch"]
        second=self.insert(B,text="替代版本\n\n测试说明")["batch"]
        self.action("correct",first,C,second)
        self.action("restore",first,D)
        self.action("disable",second,E)
        self.assertEqual(self.query(A)[1]["included"],[first])
        self.assertEqual(self.query(B)[1]["included"],sorted([first,second]))
        self.assertEqual(self.query(C)[1]["included"],[second])
        self.assertEqual(self.query(D)[1]["included"],sorted([first,second]))
        self.assertEqual(self.query(E)[1]["included"],[first])

    def test_undated_legacy_excluded_with_dependent(self):
        first=self.insert()["batch"]
        parent=ledger.records(self.root)[0]["key"]+".1"
        (self.root/first/"adoption.json").unlink()
        self.assertIsNone(ledger.records(self.root)[0]["imported_at"])
        second=self.insert(B,text="第二版本\n\n关联前版",changes=[
            dict(sample()["changes"][0],prior=parent,relation="修正")])["batch"]
        third=self.insert(C,text="第三版本\n\n无关联",changes=[])["batch"]
        self.assertEqual(len(ledger.records(self.root)),3)
        rows,meta=self.query(C)
        self.assertEqual(meta["included"],[third])
        self.assertEqual(meta["excluded_dependency"],[second])
        self.assertEqual(meta["excluded_undated"],[first])
        self.assertEqual(len(rows),1)

    def test_legacy_operation_chain(self):
        batch=self.insert()["batch"]
        (self.root/batch/"adoption.json").unlink()
        folder=self.root/"_versions"
        folder.mkdir()
        events=[]
        for action in ("disable","restore"):
            item=dict(utc="2026-12-04T00:00:00Z",batch=batch,action=action,
                      previous=events[-1]["id"] if events else None,reason="同秒测试",replacement=None)
            item["id"]=ledger.digest(item)
            events.append(item)
        (folder/"history.json").write_bytes(versions._encode(events))
        self.assertEqual(len(ledger.records(self.root)),1)
        self.assertEqual(self.query(E)[1]["last_event"],events[-1]["id"])
        self.assertEqual(self.query(E)[1]["excluded_undated"],[batch])

    def test_receipt_tamper(self):
        folder=self.root/self.insert()["batch"]
        receipt=folder/"adoption.json"
        original=receipt.read_bytes()
        receipt.write_bytes(original.replace(A.encode(),B.encode()))
        with self.assertRaisesRegex(ValueError,"指纹"):
            self.query(C)
        receipt.write_bytes(original)
        index=folder/"index.json"
        index.write_bytes(index.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"索引"):
            ledger.records(self.root)

    def test_clock_rollback_stops_before_commit(self):
        first=self.insert(C)["batch"]
        with self.assertRaisesRegex(ValueError,"时间"):
            self.action("disable",first,B)
        with self.assertRaisesRegex(ValueError,"时间"):
            self.insert(A,text="新批次\n\n测试")
        self.assertEqual(versions.status(self.root)["events"],[])
        self.assertEqual(self.query(E)[1]["included"],[first])
        self.assertFalse((self.root.parent/".import-lock").exists())

    def test_malformed_cutoff_is_rejected(self):
        for value in ("2026-01-01","2026-12-03T16:00:00","2026-12-03T15:59:59.0000001Z",
                      "2026-12-03T15:59:59+02:70","2026-02-30T00:00:00Z",None,123):
            with self.assertRaises(ValueError):
                self.query(value)

    def test_apply_is_atomic(self):
        with patch.object(update,"adoption",side_effect=OSError("测试中断")):
            with self.assertRaises(OSError):
                self.insert()
        self.assertEqual(ledger.records(self.root),[])
        self.assertEqual(self.query(E)[1]["included"],[])


if __name__ == "__main__":
    unittest.main()
