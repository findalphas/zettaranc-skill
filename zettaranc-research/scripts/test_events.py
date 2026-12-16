"""用模拟资料检验首发、预期、价格归因边界、历史批次和报告复核。"""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import events as e
import quality


def item(study, key="E1"):
    return next(x for x in study["events"] if x["event"] == key)


class EventTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.demo = quality.parse(e.DEMO.read_bytes())
        self.rows = self.demo["records"]
        guard = patch("urllib.request.urlopen", side_effect=AssertionError("事件研究不得联网"))
        guard.start()
        self.addCleanup(guard.stop)

    def save(self):
        token = quality.preview(self.root, self.demo)["token"]
        return quality.save(self.root, self.demo, token)["revision"]

    def read(self, **options):
        args = dict(demo=True, q="NOVA.US", benchmark="BASE.US", day=e.DAY, at=e.AT)
        args.update(options)
        return e.run(self.root, args)

    def local(self, **options):
        return self.read(demo=False, revision=self.save(), **options)

    def forecast(self, number=1.2):
        return next(r for r in self.rows if r["kind"] == "expectation" and r["value"] == number)

    def release(self, key="E1"):
        return next(r for r in self.rows if r.get("event") == key and r.get("role") == "release")

    def test_alias_and_demo_are_read_only(self):
        r = e.run(self.root, dict(demo=True))
        self.assertEqual(r, self.read(q="科技甲", benchmark="市场基准"))
        self.assertTrue(e.verify_report(self.root, r)["verified"])
        self.assertFalse(list(self.root.iterdir()))

    def test_unique_events(self):
        r = self.read()
        self.assertEqual(r["counts"]["events"], 6)
        self.assertEqual(r["counts"]["comparable"], 1)
        self.assertEqual(len({i["event"] for i in r["events"]}), 6)
        x = item(r)
        self.assertEqual((x["reposts"], x["revisions"]), (2, 1))
        self.assertEqual([a["role"] for a in x["disclosures"]], ["release", "repost", "repost", "revision"])
        self.assertEqual(x["latest"]["actual"], 1.44)
        self.assertEqual(x["actual"], 1.5)
        self.assertIn("计算结果 SHA-256", r["markdown"])

    def test_expectation_freezes_at_release(self):
        x = item(self.read())
        self.assertEqual(x["baseline"]["value"], 1.2)
        self.assertEqual(x["expectation_change"], .2)
        self.assertEqual(x["gap"], .3)
        self.assertEqual(x["surprise"], .25)
        self.assertFalse(x["expectations"][-1]["eligible"])
        self.assertEqual(x["verdict"], "好于预期")

    def test_reversal_and_benchmark(self):
        x = item(self.read())
        p = {row["offset"]: row for row in x["window"]["points"]}
        self.assertEqual([p[k]["change"] for k in (-5, 1, 3, 5)], [.20, .05, -.05, -.10])
        self.assertAlmostEqual(p[-5]["excess"], .18)
        self.assertAlmostEqual(p[1]["excess"], .05 - (206 / 204 - 1))
        self.assertEqual(x["reversals"], [3, 5])
        self.assertIn("E5", x["overlaps"])
        self.assertEqual(x["related"], ["E0"])
        self.assertTrue(any("归因" in s for s in x["counter"]))

    def test_after_close_is_outside_right_edge(self):
        r = self.read()
        earlier, later = item(r, "E4"), item(r, "E6")
        self.assertEqual(earlier["window"]["points"][-1]["date"], "2026-06-03")
        self.assertNotIn("E1", earlier["overlaps"])
        self.assertIn("E1", later["overlaps"])

    def test_day_default_matches_demo_ui(self):
        r = e.run(self.root, dict(demo=True, day="2026-06-03"))
        self.assertEqual(r["at"], "2026-06-04T06:00:00+08:00")
        self.assertEqual(item(r)["window"]["session"], "post")

    def test_benchmark_disagrees_on_first_day(self):
        for row in self.rows:
            if (row["kind"], row["id"], row["date"]) == ("bar", "BENCH", "2026-06-04"):
                row["adjusted"] = 224.4
        x = item(self.local())
        self.assertTrue(any("第 1 个反应日相对基准" in s for s in x["counter"]))

    def test_withdrawal_protects_against_unconfirmed_reactivation(self):
        self.rows.append(dict(self.release(), role="withdrawn", date="2026-06-05", actual=None,
                              known="2026-06-05T15:00:00-04:00", collected="2026-06-05T15:05:00-04:00"))
        r = self.local()
        x = item(r)
        self.assertEqual(x["status"], "withdrawn")
        self.assertEqual(x["verdict"], "已撤回")
        self.assertEqual(r["counts"]["comparable"], 0)
        self.assertNotIn("提前反映的假设相容", str(x["signals"]))

    def test_revision_overturns_first_gap(self):
        next(w for w in self.rows if w.get("role") == "revision")["actual"] = .5
        x = item(self.local())
        self.assertEqual(x["gap"], .30)
        self.assertTrue(any("方向被推翻" in s for s in x["warnings"]))

    def test_no_benchmark(self):
        r = self.read(benchmark="")
        self.assertIsNone(r["benchmark"])
        self.assertTrue(all(p["excess"] is None for p in item(r)["window"]["points"]))
        self.assertNotIn("BENCH", str(r["evidence"]))
        self.assertTrue(e.verify_report(self.root, r)["verified"])

    def test_financing_and_withdrawal(self):
        r = self.read(q="ORBIT")
        x, y = item(r, "E2"), item(r, "E7")
        self.assertEqual(x["window"]["session"], "pre")
        self.assertEqual(x["window"]["base_day"], "2026-06-03")
        self.assertIsNone(x["baseline"])
        self.assertIsNone(x["gap"])
        self.assertIsNone(x["surprise"])
        self.assertEqual(y["status"], "withdrawn")
        self.assertEqual(y["verdict"], "已撤回")
        self.assertIn("E7", x["related"])
        self.assertEqual(r["counts"]["withdrawn"], 1)

    def test_no_future_revision_or_next_day_return(self):
        r = self.read(day="2026-06-03", at="2026-06-04T04:20:00+08:00")
        x = item(r)
        self.assertEqual(x["latest"]["actual"], 1.50)
        self.assertEqual(x["status"], "released")
        self.assertEqual(x["reposts"], 2)
        self.assertEqual(len(x["expectations"]), 3)
        self.assertNotIn("一季度每股利润更正", str(r))
        self.assertFalse(x["reversals"])
        self.assertTrue(all(p["change"] is None for p in x["window"]["points"] if p["offset"] > 0))

    def test_repost_is_not_an_early_release(self):
        r = self.read(strict=True, at="2026-06-04T04:20:00+08:00")
        self.assertIn("E1", r["pending"])
        self.assertNotIn("E1", [x["event"] for x in r["events"]])
        self.assertEqual(sum(o.get("role") == "repost" for o in r["evidence"]), 2)
        self.assertEqual(item(self.read(strict=True, at="2026-06-04T04:40:00+08:00"))["reposts"], 2)

    def test_before_release_expectation_only(self):
        r = self.read(at="2026-06-04T04:09:59+08:00")
        self.assertIn("E1", r["pending"])
        self.assertNotIn("一季度业绩公布", r["markdown"])
        self.assertNotIn("E1", [x["event"] for x in r["events"]])

    def test_unavailable_first_never_replaced_by_revision(self):
        self.rows.remove(self.release())
        r = self.local()
        self.assertIn("E1", r["pending"])
        self.assertEqual(r["counts"]["events"], 5)
        self.assertNotIn("E1", item(r, "E5")["related"])

    def test_late_pre_release_collection(self):
        self.forecast()["collected"] = "2026-06-03T16:10:00-04:00"
        x = item(self.local(strict=True))
        self.assertEqual(x["baseline"]["value"], 1)
        self.assertAlmostEqual(x["expectation_change"], .1)
        self.assertIn("首发前尚未采集", x["expectations"][-2]["reason"])
        y = item(self.local())
        self.assertEqual(y["baseline"]["value"], 1.2)
        self.assertTrue(any("严格模式" in text for text in y["warnings"]))

    def test_simultaneous_forecast(self):
        forecast = self.forecast()
        forecast["known"] = forecast["collected"] = self.release()["known"]
        x = item(self.local())
        self.assertEqual(x["baseline"]["value"], 1)
        self.assertFalse(x["expectations"][-2]["eligible"])

    def test_unknown_latest_does_not_fall_back(self):
        self.forecast().update(value=None, reason="最新一轮缺失")
        x = item(self.local())
        self.assertIsNone(x["baseline"])
        self.assertIsNone(x["gap"])
        self.assertIn("最新一轮缺失", x["expectations"][-2]["reason"])
        self.assertNotIn("提前反映的假设相容", str(x["signals"]))

    def test_mismatched_units_or_metric(self):
        self.forecast()["unit"] = "美分/股"
        self.assertIsNone(item(self.local())["baseline"])
        self.forecast().update(unit="美元/股", metric="二季度调整后每股利润")
        self.assertIsNone(item(self.local())["gap"])

    def test_missing_actual(self):
        self.release()["actual"] = None
        x = item(self.local())
        self.assertIsNotNone(x["baseline"])
        self.assertIsNone(x["gap"])
        self.assertEqual(x["verdict"], "首发值未披露")

    def test_zero_and_negative_baselines(self):
        row = self.forecast()
        for n in (0, -1):
            row["value"] = n
            x = item(self.local())
            self.assertEqual(x["gap"], 1.5-n)
            self.assertIsNone(x["surprise"])

    def test_lower_better_and_neutral(self):
        row = self.release()
        row["direction"] = "lower"
        self.assertEqual(item(self.local())["verdict"], "弱于预期")
        row["direction"] = "neutral"
        self.assertEqual(item(self.local())["verdict"], "高于预期")
        row["actual"] = 1.2
        self.assertEqual(item(self.local())["verdict"], "符合预期")

    def test_repost_value_mismatch(self):
        next(r for r in self.rows if r.get("role") == "repost")["actual"] = 55
        x = item(self.local())
        self.assertEqual(x["actual"], 1.5)
        self.assertTrue(any("转载" in note for note in x["warnings"]))

    def test_no_reversal_on_same_side(self):
        for row in self.rows:
            if row["id"] == "NOVA" and row["kind"] == "bar" and row["date"] > "2026-06-04":
                row["adjusted"] = 122
        self.assertEqual(item(self.local())["reversals"], [])

    def test_no_reaction_when_missing_first_bar(self):
        self.rows[:] = [r for r in self.rows if (r["id"], r["kind"], r["date"]) != ("NOVA", "bar", "2026-06-04")]
        x = item(self.local())
        self.assertEqual(x["reversals"], [])
        self.assertTrue(any("首个反应日价格不可用" in s for s in x["counter"]))

    def test_market_as_alternative(self):
        for r in self.rows:
            if (r["id"], r["kind"], r["date"]) == ("BENCH", "bar", "2026-05-27"):
                r["adjusted"] = 150
        self.assertTrue(any("未跑赢" in s for s in item(self.local())["counter"]))

    def test_no_unrelated_personal_rows(self):
        self.release("E2")["detail"] = "不相关的个人条款"
        self.assertNotIn("不相关的个人条款", str(self.local(benchmark="ORBIT")))
        self.assertNotIn("ORBIT", str(self.local()))

    def test_only_pending_or_empty(self):
        r = self.read(q="BENCH", benchmark="")
        self.assertFalse(r["events"])
        self.assertFalse(r["pending"])
        self.assertTrue(all(o["kind"] == "identity" for o in r["evidence"]))

    def test_personal_versions(self):
        old = self.local()
        self.forecast()["value"] = 1.1
        new = self.local()
        self.assertNotEqual(old["revision"], new["revision"])
        self.assertEqual(item(old)["gap"], .3)
        self.assertEqual(item(new)["gap"], .4)
        self.assertEqual(e.verify_report(self.root, old)["revision"], old["revision"])
        self.assertEqual(e.handle("events.list", dict(demo=False), self.root)["revision"], new["revision"])
        with self.assertRaises(ValueError):
            self.read(demo=False, vintage="2000-01-01T00:00:00Z")

    def test_bad_inputs(self):
        for options in (dict(demo=False), dict(demo=0), dict(q=""), dict(benchmark="NOVA"),
                        dict(benchmark="MISSING"), dict(strict=1), dict(at="2026-06-04T00:00:00"),
                        dict(day="2026-02-30"), dict(revision="bad"), dict(extra=1), dict(benchmark=None)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.read(**options)

    def test_report_rebuilt_not_trusted(self):
        r = self.read()
        for key in ("version", "revision", "evidence_hash", "fingerprint", "markdown", "events"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.verify_report(self.root, dict(r, **{key: "tampered"}))
        changed = deepcopy(r)
        item(changed)["gap"] = 99
        with self.assertRaises(ValueError):
            e.verify_report(self.root, changed)

    def test_invalid_report_json_and_mode(self):
        result = e.handle("events.run", dict(demo=True), self.root)
        with self.assertRaises(ValueError):
            e.handle("events.verify", dict(demo=False, report_text=result["json_text"]), self.root)
        for s in ('{"demo":true,"demo":true}', "{", "[1]", "x" * (6*1024*1024+1)):
            with self.assertRaises(ValueError):
                e.handle("events.verify", dict(demo=True, report_text=s), self.root)

    def test_report_text_escaped(self):
        self.release()["headline"] = "<script>x</script> | [例](a)"
        report = self.local()["markdown"]
        self.assertNotIn("<script>", report)
        self.assertNotIn("[例](a)", report)
        self.assertIn("&#124;", report)

    def test_cli_round_trip(self):
        out = self.root / "study.json"
        args = ["--demo", "--q", "NOVA.US", "--out", str(out)]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            e.main(args)
            raw = out.read_bytes()
            self.assertEqual(json.loads(raw), self.read())
            e.main(["--verify", str(out)])
            with self.assertRaises(SystemExit):
                e.main(args)
            with self.assertRaises(SystemExit):
                e.main(["--verify", str(out), "--demo"])
            self.assertEqual(out.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
