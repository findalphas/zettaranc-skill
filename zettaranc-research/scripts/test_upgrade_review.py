"""升级排查只使用临时目录。原件丢失、损坏或仅含不完整披露均不可静默跳过。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import company_store as store
import research_records as records
import test_decision_policy as teaching


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def review(self):
        def snapshot():
            return {p.relative_to(self.root):p.read_bytes() if p.is_file() else None
                    for p in self.root.rglob("*")}
        before = snapshot()
        result = records.dispatch(self.root, "records216.review", dict(demo=False))
        self.assertEqual(before, snapshot())
        return result

    def test_empty_and_demo(self):
        self.assertFalse(self.review()["items"])
        with self.assertRaises(ValueError):
            records.dispatch(self.root, "records216.review", dict(demo=True))

    def test_old_inputs_private_and_read_only(self):
        t = teaching.Calibration()
        t.setUp()
        self.addCleanup(t.doCleanups)
        report = t.manual()
        report["version"] = "2.16.2"
        report["assumptions"].pop("benchmark")
        report["cycle"] = dict(stage="降价去库", history=[dict(changes=[0.,1.,0.])])
        report["assumptions"]["advantage"] = "不可输出的个人内容"
        report["fingerprint"] = store.digest({k:v for k,v in report.items()
                                              if k not in ("markdown","receipt","recorded","fingerprint")})
        target = records.path(self.root, store.digest(report))
        store.atomic(target, report)
        teaching.policy.seal(self.root,target.stem,report)
        result = self.review()
        self.assertEqual({i["area"] for i in result["items"]},{"基准身份","供需分类"})
        self.assertNotIn("不可输出",str(result))
        self.assertNotIn(str(self.root),str(result))
        self.assertEqual(result["errors"],0)
        target.write_text("{}", encoding="utf8")
        self.assertEqual(self.review()["errors"],1)

    def test_missing_sales_in_source_batch(self):
        b = teaching.batch()
        b["data"]["quarterly"]=[dict(period="2026-03-31",common=0,currency="USD")]
        b["collected"]="2026-01-01T00:00:00+00:00"
        from unittest.mock import patch
        from datetime import UTC, datetime
        with patch.object(store,"now",return_value=datetime(2026,12,12,tzinfo=UTC)):
            store.save(self.root,b)
            self.assertIn("季度披露", {i["area"] for i in self.review()["items"]})

    def test_unreadable_paper_counted_once(self):
        bad = self.root/"local/paper/paper.json"
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"{}")
        result = self.review()
        self.assertEqual(result["errors"],1)
        self.assertEqual(len(result["items"]),1)

    def test_unreadable_plan_is_reported_without_leaking_path(self):
        bad = self.root/"local/prospect216/secret-private.json"
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"{}")
        result = self.review()
        self.assertEqual(result["errors"],1)
        self.assertNotIn("secret-private",str(result))


if __name__ == "__main__":
    unittest.main()
