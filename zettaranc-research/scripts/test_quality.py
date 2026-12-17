"""在隔离目录验收质量中心的文件、工作台与命令行。"""
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import quality as q
import quality_engine


class QualityTests(unittest.TestCase):
    def test_fractional_seconds_never_cross_a_cutoff(self):
        for width in range(1, 7):
            digits = "123456"[:width]
            stamp = f"2026-10-09T23:59:59.{digits}+08:00"
            expected = f"2026-10-09T15:59:59.{digits}Z"
            self.assertEqual(quality_engine._instant(stamp), q._moment(expected))
            self.assertEqual(quality_engine._instant(expected).microsecond, int(digits.ljust(6, "0")))
        for bad in (".1234567Z", ".1", "+14:01"):
            with self.assertRaises(ValueError):
                quality_engine._instant("2026-10-09T23:59:59" + bad)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = q.parse(q.DEMO.read_bytes())
        self.args = {"demo": False, "dataset_text": json.dumps(self.data, ensure_ascii=False)}

    def api(self, name, data):
        return q.handle("quality."+name, data, self.root)

    def submit(self, data):
        obj = dict(demo=False, dataset=data)
        result = self.api("preview", obj)
        return self.api("save", dict(obj, confirmed=True, token=result["token"]))["revision"]

    def test_read_only_demo_and_cli(self):
        result = self.api("view", dict(demo=True, q="CHIP.US"))
        self.assertEqual(result["exposure"]["weights"], {"MEMORY": .4, "KOREA": .4, "HKSTOCK": .15})
        cmd = [sys.executable, "-B", "-X", "utf8", q.__file__, "--demo", "--q", "CHIP.US"]
        copy = json.loads(subprocess.check_output(cmd))
        self.assertEqual(copy["fingerprint"], result["fingerprint"])
        with self.assertRaises(ValueError):
            self.api("preview", dict(self.args, demo=True))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_strict_collection_time(self):
        params = dict(demo=True, q="MEMORY", at="2026-06-12T10:30:00+08:00")
        def revenue(strict):
            view = self.api("view", dict(params,strict=strict))
            return next(r["value"] for r in view["records"] if r["kind"]=="financial")
        early = self.api("view", params)
        self.assertNotIn("template", early)
        self.assertEqual(early["fingerprint"], self.api("view", dict(params, at="2026-06-12T02:30:00Z"))["fingerprint"])
        self.assertEqual(revenue(False), 68)
        self.assertEqual(revenue(True), 75)

    def test_preview_confirmation_and_race(self):
        preview = self.api("preview", self.args)
        self.assertFalse((self.root/"local").exists())
        with self.assertRaises(ValueError):
            self.api("save", dict(self.args, token=preview["token"]))
        answer = self.api("save", dict(self.args, confirmed=True, token=preview["token"]))
        with self.assertRaises(ValueError):
            self.api("save", dict(self.args, confirmed=True, token=preview["token"]))
        self.assertEqual(self.submit(self.data), answer["revision"])
        self.assertEqual(len(q.load(self.root)[2]), 1)

    def test_archive_version_and_vintage(self):
        rev = self.submit(self.data)
        imported = q.load(self.root)[2][0]["imported"]
        self.data["records"].pop()
        self.assertEqual(q.preview(self.root, self.data)["removed"], 1)
        later = self.submit(self.data)
        self.assertNotEqual(rev, later)
        self.assertEqual(q.view(self.root, {"vintage":imported})["revision"], rev)
        self.assertIsNone(q.view(self.root, {"vintage":"2001-01-01T00:00:00Z"})["identity"])
        self.assertEqual(len(q.load(self.root, rev)[1]["records"]), len(self.data["records"])+1)
        with self.assertRaises(ValueError):
            q.view(self.root, {"revision":"../archive"})

    def test_same_second_imports_keep_the_exact_selected_version(self):
        stamp = datetime(2026, 11, 13, 16, 0, 0, 123456, timezone.utc)
        with patch.object(q, "datetime", wraps=datetime) as clock:
            clock.now.return_value = stamp
            first = self.submit(self.data)
            self.data["records"].pop()
            clock.now.return_value = stamp.replace(microsecond=123457)
            second = self.submit(self.data)
        versions = self.api("view", dict(demo=False))["revisions"]
        self.assertEqual([v["revision"] for v in versions], [second, first])
        for cutoff, expected in (("2026-11-14T00:00:00+08:00", ""),
                                 ("2026-11-14T00:00:00.123456+08:00", first),
                                 (versions[1]["imported"], first), (versions[0]["imported"], second)):
            with self.subTest(at=cutoff):
                view = self.api("view", dict(demo=False, vintage=cutoff))
                self.assertEqual(view["revision"], expected)
                if expected == first:
                    self.assertEqual(view["revisions"], versions[1:])

    def test_failed_import_retains_previous_version(self):
        rev = self.submit(self.data)
        self.data["records"].pop()
        with patch.object(Path, "replace", side_effect=OSError("介质已满")):
            with self.assertRaises(OSError):
                self.submit(self.data)
        self.assertEqual(q.load(self.root)[0], rev)
        self.assertFalse((self.root/"local/quality/.import-lock").exists())

    def test_detect_modification(self):
        rev = self.submit(self.data)
        q._file(self.root, rev+".json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "指纹"):
            q.view(self.root, {})

    def test_invalid_inputs_and_duplicate_keys(self):
        for text in ('{"schema":1,"schema":2}', '{"schema":1,"records":[]}', "x" * (q.LIMIT+1)):
            with self.assertRaises(ValueError):
                self.api("preview", {"demo":False, "dataset_text":text})
        for kw in (dict(at="2026-06-10T09:00"), dict(day="2026-02-30"), dict(strict=1)):
            with self.assertRaises(ValueError):
                q.view(self.root,dict(kw, demo=True))

    def test_valuation_template_import_and_cutoffs(self):
        template = q.parse(q.DEMO.with_name("valuation-demo.json").read_bytes())
        result = self.api("preview", dict(demo=False, dataset=template))
        self.assertEqual(result["counts"]["statement"], 7)
        self.assertEqual(result["counts"]["estimate"], 4)
        self.assertFalse(result["issues"])
        revision = self.submit(template)
        args = dict(demo=False, revision=revision, q="成长股", day="2026-06-12",
                    at="2026-06-12T10:30:00+08:00")
        for strict, expected in ((False,360), (True,410)):
            view = self.api("view", dict(args, strict=strict))
            self.assertEqual(view["identity"]["id"], "GROWTH")
            self.assertEqual([r["net_income"] for r in view["records"] if r["kind"]=="estimate"], [expected])
            self.assertFalse(any(r["kind"]=="bar" and r["date"]==args["day"] for r in view["records"]))
        cycle = self.api("view", dict(args, q="CYCLE.US", at="2026-06-13T06:00:00+08:00", strict=True))
        self.assertEqual([r["net_income"] for r in cycle["records"] if r["kind"]=="statement"], [400,680,-270])
        self.assertEqual([r["close"] for r in cycle["records"] if r["kind"]=="bar"], [17.5,18])
        self.assertEqual(self.submit(template), revision)
        self.submit(self.data)
        self.assertEqual(self.api("view", args)["revision"], revision)


    def test_events_template_and_market_coverage(self):
        template = q.parse(q.DEMO.with_name("events-demo.json").read_bytes())
        preview = self.api("preview", dict(demo=False, dataset=template))
        self.assertFalse(preview["issues"])
        self.assertTrue(all("虚构" in r["source"] and "虚构" in r["license"] for r in template["records"]))
        self.assertEqual(preview["counts"], dict(identity=3, bar=57, calendar=26, event=12, expectation=5))
        self.assertEqual({r["category"] for r in template["records"] if r["kind"] == "event"},
                         {"announcement", "news", "earnings", "call", "policy", "contract", "financing"})
        key = self.submit(template)
        args = dict(demo=False, revision=key, q="NOVA.US", day="2026-06-12", at="2026-06-13T06:00:00+08:00")
        full = self.api("view", args)
        self.assertEqual(full["identity"]["id"], "NOVA")
        self.assertEqual(sum(r.get("role") == "release" for r in full["history"]), 6)
        self.assertFalse(any(r["id"] == "ORBIT" for r in full["history"]))
        self.assertEqual([r["actual"] for r in full["records"] if r.get("role") == "revision"], [1.44])
        self.assertEqual([r["value"] for r in full["history"] if r["kind"] == "expectation"], [.9, 1, 1.2, 1.48])
        other = self.api("view", dict(args, q="ORBIT.US"))
        self.assertEqual([r["value"] for r in other["records"] if r["kind"] == "expectation"], [None])
        self.assertEqual([r["event"] for r in other["records"] if r.get("role") == "withdrawn"], ["E7"])
        market = self.api("view", dict(args, q="BASE.US"))
        self.assertEqual(market["identity"]["id"], "BENCH")
        self.assertEqual(self.submit(template), key)

    def test_events_template_publication_and_collection(self):
        template = q.parse(q.DEMO.with_name("events-demo.json").read_bytes())
        args = dict(demo=False, revision=self.submit(template), q="NOVA", day="2026-06-03",
                    at="2026-06-04T04:20:00+08:00")
        def entries(**changes):
            return [r for r in self.api("view", dict(args, **changes))["history"]
                    if r.get("event") == "E1" and r["kind"] == "event"]
        self.assertFalse(entries(at="2026-06-04T04:09:59+08:00"))
        self.assertFalse(entries(day="2026-06-02"))
        self.assertEqual([r["role"] for r in entries(strict=True)], ["repost", "repost"])
        self.assertEqual([r["role"] for r in entries()], ["release", "repost", "repost"])
        self.assertEqual(entries(strict=True, at="2026-06-04T04:40:00+08:00"), entries())

    def test_structure_template_universe_and_market_coverage(self):
        template = q.parse(q.DEMO.with_name("structure-demo.json").read_bytes())
        preview = self.api("preview", dict(demo=False, dataset=template))
        self.assertEqual(preview["counts"]["universe"], 2)
        self.assertTrue(all("虚构" in r["source"] and "虚构" in r["license"] for r in template["records"]))
        args = dict(demo=False, q="MKT.US", day="2026-06-12", at="2026-06-13T06:00:00+08:00",
                    revision=self.submit(template))
        view = self.api("view", args)
        previous = self.api("view", dict(args, day="2026-05-29"))
        def members(v):
            return [r for r in v["records"] if r["kind"] == "universe"][-1]["members"]
        self.assertEqual(len(members(previous)), 7)
        self.assertEqual(len(members(view)), 8)
        self.assertEqual(len({r["sector"] for r in members(view)}), 2)
        self.assertEqual(view["exposure"]["uncovered"], 1)
        self.assertEqual(view["counts"]["calendar"], 54)
        self.assertIn("GAP", str(view["issues"]))

    def test_structure_template_strict_revision(self):
        template = q.parse(q.DEMO.with_name("structure-demo.json").read_bytes())
        args = dict(demo=False, q="PEAK.US", day="2026-06-12", at="2026-06-13T05:15:00+08:00",
                    revision=self.submit(template))
        def latest(**changes):
            v = self.api("view", dict(args, **changes))
            return [r for r in v["records"] if r["kind"]=="tape"][-1]
        self.assertLess(latest()["net_flow"], 0)
        self.assertGreater(latest(strict=True)["net_flow"], 0)
        self.assertEqual(latest(strict=True, at="2026-06-13T05:30:00+08:00"), latest())
        self.assertIsNone(latest(q="FLAT")["band_low"])
        self.assertEqual(latest()["version"], 2)

    def test_supply_template_historical_weights_and_equities(self):
        template = q.parse(q.DEMO.with_name("supply-demo.json").read_bytes())
        result = self.api("preview", dict(demo=False, dataset=template))
        self.assertFalse(result["issues"])
        self.assertTrue(all("虚构" in r["source"] and "虚构" in r["license"] for r in template["records"]))
        k = self.submit(template)
        args = dict(demo=False, revision=k, q="DRAM.US", day="2026-06-12", at="2026-06-12T10:30:00+08:00")
        early = self.api("view", dict(args, strict=True))
        later = self.api("view", args)
        self.assertEqual(early["identity"]["asset"], "etf")
        self.assertEqual(early["exposure"]["weights"], {"MU":.5,"HYNIX":.3,"SAMSUNG":.1})
        self.assertEqual(early["exposure"]["uncovered"], .1)
        self.assertEqual(later["exposure"]["weights"], {"MU":.325,"HYNIX":.5,"SAMSUNG":.125})
        self.assertEqual(later["exposure"]["uncovered"], .05)
        self.assertEqual(self.api("view", dict(args, day="2026-06-10"))["exposure"], early["exposure"])
        self.assertEqual(self.api("view", dict(args, q="000660.KS"))["identity"]["id"], "HYNIX")
        stock = self.api("view", dict(args, q="MU.US"))
        self.assertEqual(stock["identity"]["asset"], "stock")
        self.assertEqual({r["product"] for r in stock["records"] if r["kind"]=="supply"},
                         {"DRAM","NAND","HBM"})
        self.assertEqual({r["instrument"] for r in stock["records"] if r["kind"]=="commitment"},
                         {"warrant","prepayment","contract","expansion","financing"})
        self.assertEqual(k, self.submit(template))


if __name__ == "__main__":
    unittest.main()
