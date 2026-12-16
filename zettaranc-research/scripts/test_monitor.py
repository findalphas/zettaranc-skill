"""演练样本外监测、跨批次事前登记、版本回放与导出核验。"""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import monitor as m
import quality


class MonitoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = quality.parse(m.DEMO.read_bytes())
        cls.result = m.run(None, dict(demo=True))

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def save(self, data, stamp):
        with patch.object(quality, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime.fromisoformat(stamp)
            token = quality.preview(self.root, data)["token"]
            return quality.save(self.root, data, token)["revision"]

    def personal(self, **kw):
        return m.run(self.root, dict({"demo": False, "day": m.DAY, "q": "WATCH"}, **kw))

    def test_template(self):
        r = self.result
        self.assertEqual((r["monitor"], r["at"], len(r["groups"])), ("WATCH", m.AT, 16))
        self.assertEqual(r["summary"], dict(expected=90, observed=89, coverage=89/90, failures=56,
                         alerts=2, counts=dict(ok=192, pending=26, missing=8, absent=4, purged=47, overlap=83, calendar=0)))
        self.assertEqual(sum(r["summary"]["counts"].values()), len(r["windows"]))
        self.assertEqual(r["plan_hash"], quality.digest(self.example["records"][0]))
        self.assertEqual(r["evidence_hash"], quality.digest(r["evidence"]))
        self.assertEqual(r["fingerprint"], quality.digest({k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}))

    def test_alerts_and_counterexamples(self):
        alerts = [g for g in self.result["groups"] if g["state"] == "alert"]
        self.assertEqual([g["horizon"] for g in alerts], [5, 10])
        g = alerts[0]
        self.assertAlmostEqual(g["change"], -.080423, places=5)
        self.assertLess(g["high"], -.02)
        self.assertEqual(g["recent"]["losses"], 6)
        self.assertGreater(g["recent"]["paired_days"], 0)
        self.assertGreater(g["control_recent"]["n"], 0)
        self.assertTrue(any(r["status"] == "ok" and not r["triggered"] for r in self.result["windows"]))
        self.assertIn("失败", self.result["markdown"])

    def test_visible_readings(self):
        self.assertEqual(len(self.result["reading"]), 6)
        for n in self.result["reading"]:
            note = m.DEMO.parent / "notes" / (n["note"] + ".md")
            self.assertIn('id="' + n["anchor"] + '"', note.read_text("utf8"))
        earlier = m.run(None, dict(demo=True, day=m.DAY, at="2025-10-08T15:00:00+00:00"))
        self.assertTrue(all(r["note"] < "20251008" for r in earlier["reading"]))
        self.assertTrue(all(r["date"] <= "2025-10-08" for r in earlier["evidence"]))

    def test_before_start(self):
        r = m.run(None, dict(demo=True, day="2025-08-30"))
        self.assertIsNone(r["summary"]["coverage"])
        self.assertEqual((r["groups"], r["windows"]), ([], []))
        self.assertIn("尚未到", r["markdown"])
        with self.assertRaises(ValueError):
            m.run(None, dict(demo=True, day="2025-08-28"))

    def test_strict_and_revision(self):
        args = dict(demo=True, day="2026-05-29")
        a, b = m.run(None, args), m.run(None, dict(args, strict=True))
        self.assertEqual((a["summary"]["counts"]["missing"], b["summary"]["counts"]["missing"]), (8, 16))
        self.assertFalse(b["reading"])
        self.assertFalse(any(x["version"] > 1 for x in a["evidence"]))
        self.assertTrue(any(x["version"] == 2 for x in self.result["evidence"]))
        self.assertEqual(a["plan_hash"], self.result["plan_hash"])
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])

    def test_replay_and_vintage(self):
        first = self.save(dict(schema=1, records=self.example["records"][:1]), "2026-07-01T01:00:00+00:00")
        last = self.save(self.example, "2026-07-02T01:00:00+00:00")
        r = self.personal()
        self.assertEqual(r["revision"], last)
        self.assertEqual(r["registration"]["mode"], "replay")
        self.assertTrue(all(g["state"] == "insufficient" for g in r["groups"]))
        self.assertEqual(r["summary"]["alerts"], 0)
        early = self.personal(vintage="2026-07-01T18:00:00+08:00")
        self.assertEqual(early["revision"], first)
        self.assertEqual(early["summary"]["observed"], 0)
        self.assertTrue(m.verify_report(self.root, early)["verified"])
        with self.assertRaises(ValueError):
            self.personal(vintage="2026-07-01T18:00:00+08:00", revision=last)

    def test_prospective_and_late(self):
        rows = self.example["records"]
        signals = [r for r in rows if r["kind"] == "observation"]
        data = dict(schema=1, records=[rows[0]])
        self.save(data, rows[0]["known"])
        late = next(r for r in signals if r["rule"] == "R2")
        for day in rows[0]["schedule"]["CN"]:
            data["records"].extend(r for r in signals if r["date"] == day and r is not late)
            self.save(data, day + "T20:00:00+08:00")
        self.save(self.example, "2026-06-13T10:00:00+08:00")
        r = self.personal()
        self.assertEqual(r["registration"]["mode"], "prospective")
        self.assertEqual(len(r["registration"]["late"]), 1)
        self.assertEqual(r["summary"]["alerts"], 2)
        self.assertTrue(all("补录" in g["reason"] for g in r["groups"] if g["rule"] == "R2"))
        self.assertTrue(m.verify_report(self.root, r)["verified"])

    def test_premature_plan(self):
        self.save(dict(schema=1, records=self.example["records"][:1]), "2025-08-29T17:59:59+08:00")
        self.assertEqual(self.personal()["registration"]["mode"], "replay")

    def test_report_isolation(self):
        extra = [dict(x, id="OTHER", source="不相关的另一份记录") for x in self.example["records"][:3]]
        self.save(dict(schema=1, records=extra + self.example["records"]), "2026-07-01T01:00:00+00:00")
        r = self.personal()
        self.assertTrue(all(x["id"] == "WATCH" for x in r["evidence"]))
        self.assertNotIn("另一份记录", r["markdown"])
        self.assertEqual(r["evidence_hash"], self.result["evidence_hash"])

    def test_invalid_query(self):
        for bad in (dict(), dict(demo=1), dict(demo=True, benchmark="510300.SH"), dict(demo=True, q=""),
                    dict(demo=True, strict=1), dict(demo=True, at="2026-06-12"), dict(demo=True, revision="other"),
                    dict(demo=True, min_count=4), dict(demo=False), dict(demo=True, q="NO")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.run(self.root, bad)

    def test_tamper(self):
        wrong = deepcopy(self.result)
        wrong["windows"][0]["excess"] = 9
        with self.assertRaises(ValueError):
            m.verify_report(self.root, wrong)
        for k in ("markdown", "revision", "version", "monitor", "schema"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                m.verify_report(self.root, dict(self.result, **{k: ""}))

    def test_cli_and_write_once(self):
        target = self.root / "sample.json"
        output = StringIO()
        with redirect_stdout(StringIO()):
            m.main(["--demo", "--out", str(target)])
        before = target.read_bytes()
        with redirect_stdout(output):
            m.main(["--verify", str(target)])
        self.assertTrue(json.loads(output.getvalue())["verified"])
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            m.main(["--demo", "--out", str(target)])
        self.assertEqual(before, target.read_bytes())
        self.assertEqual(json.loads(before), self.result)

    def test_frozen_public_examples(self):
        for name, day in (("before", "2026-01-30"), ("recent", "2026-05-29"), ("complete", m.DAY)):
            r = m.run(None, dict(demo=True, day=day))
            original = {k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}
            original["version"] = "2.10.0"
            original["fingerprint"] = quality.digest(original)
            path = m.DEMO.parents[2] / "examples/reports/monitor" / (name + ".md")
            self.assertEqual(path.read_bytes(), m.render(original).encode())


if __name__ == "__main__":
    unittest.main()
