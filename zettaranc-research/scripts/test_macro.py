"""宏观研究的历史截面、版本隔离及导出契约。仅在临时目录写入虚构资料。"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import macro
import quality


class MacroTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = quality.parse(macro.DEMO.read_bytes())
        self.rows = self.data["records"]

    def save(self):
        token = quality.preview(self.root, self.data)["token"]
        return quality.save(self.root, self.data, token)["revision"]

    def demo(self, **options):
        return macro.run(self.root, dict(demo=True, **options))

    def personal(self, **options):
        return macro.run(self.root, dict({"demo": False, "q": "GLOBAL", "day": macro.DAY}, **options))

    def test_default_and_read_only(self):
        r = self.demo()
        self.assertEqual((r["first"]["status"], r["latest"]["status"]), ("偏支持", "方向冲突"))
        self.assertEqual(r["latest"]["pressure"], 1)
        self.assertEqual(r["revisions"], ["信用"])
        self.assertEqual(r["panel"], "GLOBAL")
        self.assertEqual(r["at"], macro.AT)
        self.assertTrue(macro.verify_report(self.root, r)["verified"])
        self.assertFalse(list(self.root.iterdir()))

    def test_history_uses_then_visible_releases(self):
        r = self.demo()
        self.assertEqual([x["latest"] for x in r["history"]],
                         ["资料不足", "偏支持", "方向冲突", "偏承压", "方向冲突"])
        for x in r["history"][:-1]:
            early = self.demo(day=x["date"])
            self.assertEqual(early["history"][-1], x)
            self.assertNotIn("138 bp", early["markdown"])
        self.assertIn("偏承压转为方向冲突", r["transition"])

    def test_evening_and_intraday_have_different_windows(self):
        r = self.demo(at="2026-06-12T16:00:00+08:00")
        self.assertEqual(r["latest"]["status"], "资料不足")
        self.assertEqual([f["metric"] for f in r["latest"]["factors"] if f["signal"] is None], ["credit", "risk"])
        self.assertNotIn("138 bp", r["markdown"])
        self.assertEqual(r["history"][:-1], self.demo()["history"][:-1])

    def test_same_moment_and_exact_boundaries(self):
        for strict, time in ((False, "14:00"), (True, "14:30")):
            instant = "2026-06-12T" + time + ":00Z"
            before = "2026-06-12T" + ("13:59" if not strict else "14:29") + ":59.999999Z"
            a, b = (self.demo(strict=strict, at=t) for t in (before, instant))
            self.assertEqual((a["latest"]["status"], b["latest"]["status"]), ("偏支持", "方向冲突"))
            self.assertEqual(len(a["evidence"]), len(b["evidence"]) - 1)
            self.assertEqual(b["evidence_hash"], self.demo(strict=strict)["evidence_hash"])

    def test_collection_and_publication(self):
        a, b = [self.demo(at="2026-06-12T22:15:00+08:00", strict=x) for x in (False, True)]
        self.assertEqual((a["latest"]["factors"][2]["value"], b["latest"]["factors"][2]["value"]), (138, 120))
        self.assertIn("尚未采集", a["markdown"])
        self.assertNotIn("138 bp", b["markdown"])
        self.assertEqual(b["reading"], [])
        self.assertEqual(a["first"], b["first"])

    def test_asof_cannot_borrow_late_prior_revision(self):
        old = self.demo(day="2026-06-11")
        credit = next(x for x in self.rows if x.get("metric") == "credit" and x["date"] == old["day"])
        self.rows.append(dict(credit, value=150, release="revision", reason="迟报更正",
                              known="2026-06-12T21:33Z", collected="2026-06-12T21:34Z"))
        self.save()
        r = self.personal(at="2026-06-13T06:00:00+08:00")
        self.assertEqual(r["history"][-2], old["history"][-1])
        self.assertEqual(r["first"]["factors"][2]["previous"], 120)
        self.assertEqual(r["latest"]["factors"][2]["previous"], 150)
        self.assertEqual(r["latest"]["status"], "偏支持")
        self.assertNotIn("迟报更正", self.personal()["markdown"])

    def test_late_first_is_not_reconstructed_from_revision(self):
        first = next(r for r in self.rows if r.get("metric") == "credit"
                     and r["date"] == macro.DAY and r["release"] == "first")
        first.pop("collected")
        self.save()
        r = self.personal(strict=True)
        self.assertEqual(r["first"]["status"], "资料不足")
        self.assertIsNone(r["first"]["factors"][2]["value"])
        self.assertEqual(r["latest"]["status"], "方向冲突")

    def test_panel_separation_and_hidden_future(self):
        other = dict(self.rows[-1], id="PRIVATE", source="隔离来源")
        self.rows.append(other)
        self.save()
        base = self.personal()
        self.assertNotIn("隔离来源", str(base))
        self.assertEqual(base["evidence_hash"], self.demo()["evidence_hash"])
        with self.assertRaises(ValueError):
            self.personal(q="PRIVATE", at="2026-06-12T10:00:00+08:00")
        with self.assertRaises(ValueError):
            self.personal(q="global")

    def test_exposures_only_use_registered_factors(self):
        r = self.demo()
        by_market = {x["market"]: x for x in r["exposures"]}
        self.assertEqual(by_market["US"]["first"]["status"], "支持")
        self.assertEqual(by_market["US"]["latest"]["pressures"], ["信用"])
        self.assertEqual(by_market["HK"]["latest"]["status"], "支持")
        self.assertEqual(by_market["KR"]["latest"]["pressures"], ["汇率"])
        self.assertIn("固定现表", str(r["impact"]))

    def test_table_change_keeps_previous_hypothesis(self):
        old = self.demo(day="2026-06-10")
        self.assertNotIn("互联网", str(old))
        new = self.demo(day="2026-06-11")
        self.assertTrue(any("KR" in x and "映射已变" in x for x in new["impact"]))
        self.assertTrue(any("HK" in x and "无可比前项" in x for x in new["impact"]))
        self.assertEqual(new["history"][-2]["exposure_date"], old["exposure_date"])

    def test_case_and_fullwidth_cannot_create_fake_additions(self):
        tables = [r for r in self.rows if r["kind"] == "exposure"]
        for table, spelling in zip(tables, ["Growth", "ＧＲＯＷＴＨ"]):
            next(m for m in table["members"] if m["market"] == "US")["style"] = spelling
        self.save()
        us = [x for x in self.personal(day="2026-06-11")["impact"] if x.startswith("US")]
        self.assertEqual(len(us), 1)
        self.assertIn("Growth", us[0])
        self.assertNotIn("移除", us[0])

    def test_table_removal_is_explicit(self):
        self.rows.append(dict(self.rows[0], date=macro.DAY, known=macro.AT, collected=macro.AT,
                              members=[], reason="取消全部假设"))
        self.save()
        r = self.personal()
        self.assertEqual(r["exposures"], [])
        self.assertEqual(sum("移除" in x for x in r["impact"]), 4)

    def test_expiration_and_missing_mapping(self):
        self.rows[:] = [r for r in self.rows if r["kind"] == "macro"]
        self.save()
        r = self.personal(day="2026-06-17")
        self.assertEqual(len(r["history"]), 6)
        self.assertEqual(r["latest"]["missing"], 5)
        self.assertIn("过期", r["markdown"])
        self.assertIn("无法核对原结论", r["markdown"])

    def test_reading_is_anchored_and_date_bounded(self):
        for n in self.demo()["reading"]:
            path = macro.DEMO.parent / "notes" / (n["note"] + ".md")
            self.assertIn(f'id="{n["anchor"]}"', path.read_text("utf8"))
        self.assertEqual(len(macro._reading("2025-01-24", False)), 1)
        self.assertFalse(macro._reading("2026-06-12", True))

    def test_archive_and_import_cutoff(self):
        key = self.save()
        old = self.personal(revision=key)
        self.rows.pop()
        latest = self.save()
        self.assertNotEqual(latest, key)
        self.assertEqual(old, self.personal(revision=key))
        self.assertTrue(macro.verify_report(self.root, old)["verified"])
        with self.assertRaises(ValueError):
            self.personal(revision=key, vintage="2000-01-01T00:00:00Z")
        self.assertEqual(self.personal(revision=key, vintage=old["imported"])["revision"], key)

    def test_bad_options_and_invalid_clock(self):
        for opts in (dict(at="2026-06-12T12:00"), dict(at="2026-06-11T12:00Z"), dict(day="2026-13-01"),
                     dict(q=" "), dict(q=[]), dict(strict=1), dict(benchmark="X"), dict(revision="abc"),
                     dict(vintage=macro.AT), dict(day="1999-01-01")):
            with self.subTest(options=opts), self.assertRaises(ValueError):
                self.demo(**opts)
        with self.assertRaises(ValueError):
            self.personal()

    def test_fingerprint_and_replay_detect_edits(self):
        r = self.demo()
        self.assertEqual(quality.digest(r["evidence"]), r["evidence_hash"])
        self.assertEqual(quality.digest({k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}),
                         r["fingerprint"])
        for key in ("panel", "revision", "version", "markdown", "evidence_hash", "fingerprint", "schema"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                macro.verify_report(self.root, dict(r, **{key: ""}))
        changed = deepcopy(r)
        changed["evidence"][-1]["value"] = 140
        changed["evidence_hash"] = quality.digest(changed["evidence"])
        with self.assertRaises(ValueError):
            macro.verify_report(self.root, changed)

    def test_markdown_preserves_units_and_escapes_input(self):
        self.rows[0]["source"] = "教学 <tag> | [来源](url)"
        self.save()
        md = self.personal()["markdown"]
        self.assertNotIn("<tag>", md)
        self.assertIn("&#124;", md)
        self.assertIn("-0.19 个百分点", md)
        self.assertIn("18.0 bp", md)

    def test_cli_and_web_equivalence(self):
        buf = StringIO()
        with redirect_stdout(buf):
            macro.main(["--demo"])
        web = macro.handle("macro.run", {"demo": True}, self.root)
        self.assertEqual(buf.getvalue().strip(), web["json_text"])
        self.assertEqual(json.loads(web["json_text"]), self.demo())

    def test_cli_verify_and_no_overwrite(self):
        dest = self.root / "report.json"
        with redirect_stdout(StringIO()):
            macro.main(["--demo", "--out", str(dest)])
        raw = dest.read_bytes()
        result = StringIO()
        with redirect_stdout(result):
            macro.main(["--verify", str(dest)])
        self.assertTrue(json.loads(result.getvalue())["verified"])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            macro.main(["--demo", "--out", str(dest)])
        self.assertEqual(dest.read_bytes(), raw)

    def test_published_examples(self):
        base = macro.DEMO.parents[2] / "examples/reports/macro"
        for name, hour in (("partial", "16:00"), ("collected", "22:15"), ("revision", "23:00")):
            r = self.demo(at=f"{macro.DAY}T{hour}:00+08:00", strict=name == "collected")
            # 公开样例保留发行时的程序版本。用本次同一组计算字段单独重建旧版指纹。
            original = {k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}
            original["version"] = "2.8.0"
            original["fingerprint"] = quality.digest(original)
            self.assertEqual((base / (name + ".md")).read_bytes(), macro.render(original).encode())


if __name__ == "__main__":
    unittest.main()
