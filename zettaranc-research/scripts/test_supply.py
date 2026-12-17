"""用虚构整批资料核对供需、合同、普通股及报告复算边界。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quality
import supply as s


class SupplyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = quality.parse(s.DEMO.read_bytes())
        self.rows = self.data["records"]
        guard = patch("urllib.request.urlopen", side_effect=AssertionError("供需分析不能联网"))
        guard.start()
        self.addCleanup(guard.stop)

    def save(self):
        token = quality.preview(self.root, self.data)["token"]
        return quality.save(self.root, self.data, token)["revision"]

    def study(self, q="DRAM.US", **kwargs):
        return s.run(self.root, dict({"demo": True, "q": q, "day": s.DAY, "at": s.AT}, **kwargs))

    def local(self, q="MU", **kwargs):
        return self.study(q, demo=False, revision=self.save(), **kwargs)

    def test_fund_and_alias(self):
        r = s.run(self.root, {"demo": True})
        self.assertEqual(r, self.study("存储ETF"))
        self.assertEqual(r["identity"]["asset"], "etf")
        self.assertEqual(r["exposure"]["weights"], {"MU": .325, "HYNIX": .5, "SAMSUNG": .125})
        self.assertAlmostEqual(r["uncovered"], .05)
        self.assertEqual(len(r["holdings"]), 2)
        self.assertFalse(list(self.root.iterdir()))

    def test_directions_and_missing_member_do_not_renormalize(self):
        r = self.study()
        self.assertEqual(r["coverage"], .825)
        self.assertEqual(r["comparable_coverage"], .825)
        self.assertEqual(r["price_down_volume_up"], .325)
        self.assertEqual(r["both_down"], .5)
        self.assertIsNone(r["members"][2]["products"]["DRAM"]["latest"])
        self.assertNotIn("revenue", r)

    def test_weights_on_publication_vs_collection(self):
        at = "2026-06-12T10:30:00+08:00"
        public, strict = self.study(at=at), self.study(at=at, strict=True)
        self.assertEqual(public["both_down"], .5)
        self.assertEqual(strict["both_down"], .3)
        self.assertEqual(strict["price_down_volume_up"], .5)
        self.assertTrue(any("尚未采集" in x for x in public["warnings"]))
        self.assertFalse(any(r["date"] == "2026-06-11" for r in strict["holdings"]))

    def test_strict_revision(self):
        options = dict(at="2026-06-08T10:30:00+08:00")
        def volume(strict):
            r = self.study("美光", strict=strict, **options)
            return r["members"][0]["products"]["DRAM"]["latest"]["shipments"]
        self.assertEqual(volume(False), 130000000)
        self.assertEqual(volume(True), 120000000)

    def test_stocks_are_separate(self):
        r = self.study("SK hynix")
        self.assertEqual(r, self.study("000660.KS"))
        self.assertEqual(r["both_down"], 1)
        self.assertFalse(r["holdings"])
        self.assertEqual(r["members"][0]["identity"]["currency"], "KRW")
        self.assertAlmostEqual(r["members"][0]["products"]["DRAM"]["changes"]["revenue"], -.28)
        self.assertNotIn("MU.US", json.dumps(r))

    def test_operating_bridge(self):
        p = self.study("MU.US")["members"][0]["products"]["DRAM"]
        self.assertAlmostEqual(p["changes"]["revenue"], .04)
        self.assertEqual(p["revenue"], 416000000)
        self.assertAlmostEqual(p["gross_profit"], 52000000)
        self.assertEqual(p["bridge"]["interaction"], -24000000)
        self.assertEqual(p["bridge"]["total"], 16000000)
        self.assertIsNone(p["scenarios"][0]["gross_break_even_volume"])

    def test_separate_products(self):
        results = [self.study("MU", product=key) for key in s.PRODUCTS]
        self.assertEqual(len({r["fingerprint"] for r in results}), 3)
        for r in results:
            self.assertIn(r["product"], r["markdown"])
            self.assertEqual(r["members"], results[0]["members"])

    def test_lagging_supplier(self):
        self.rows[:] = [w for w in self.rows if not (w["id"] == "MU" and w.get("product") == "DRAM"
                                                       and w["date"] == "2026-05-31")]
        r = self.local("FUND")
        self.assertEqual(r["lagging"], .325)
        self.assertEqual(r["coverage"], .5)
        self.assertEqual(r["price_down_volume_up"], 0)

    def test_non_reporter(self):
        r = self.study("SAMSUNG")
        self.assertIsNone(r["month"])
        self.assertGreater(r["members"][0]["company"]["eps"], 0)
        self.assertEqual(r["coverage"], 0)
        self.assertTrue(any("无 DRAM" in w for w in r["warnings"]))

    def test_not_a_sum_of_components(self):
        r = self.study()
        self.assertEqual(r["return_start"], "2026-06-10")
        self.assertAlmostEqual(r["adjusted_return"], .02)
        self.assertAlmostEqual(r["members"][0]["company"]["adjusted_return"], .10)
        self.assertAlmostEqual(r["members"][1]["company"]["adjusted_return"], -.05)
        self.assertIsNone(self.study(day="2026-06-13")["adjusted_return"])

    def test_no_price_before_listing(self):
        next(w for w in self.rows if w["id"] == "MU" and w["kind"] == "identity")["date"] = "2026-06-11"
        self.assertIsNone(self.local()["adjusted_return"])

    def test_no_calendar_no_return(self):
        self.rows[:] = [r for r in self.rows if r["kind"] != "calendar"]
        self.assertIsNone(self.local()["adjusted_return"])

    def test_duplicate_active_ids(self):
        next(w for w in self.rows if w["id"] == "SAMSUNG" and w["kind"] == "identity")["symbol"] = "000660.KS"
        with self.assertRaises(ValueError):
            self.local("FUND")

    def test_circular_holdings(self):
        next(w for w in self.rows if w["id"] == "SUB" and w["kind"] == "holding")["members"] = [
            {"id": "FUND", "weight": 1}]
        r = self.local("FUND")
        self.assertAlmostEqual(r["uncovered"], .30)
        self.assertEqual(len(r["members"]), 2)

    def test_customer_counts_no_addition_of_amounts(self):
        r = self.study()
        d = next(c for c in r["relationships"] if c["customer"] == "模拟云客户甲")
        self.assertEqual(d["suppliers"], ["000660.KS", "MU.US"])
        self.assertEqual((d["agreements"], d["paid"]), (3, 1))
        self.assertNotIn("amount", d)
        self.assertNotIn("模拟投资人丁", str(r["relationships"]))
        deals = {w["deal"]: w for w in r["members"][1]["deals"]}
        self.assertEqual(deals["P1"]["status"], "paid")
        self.assertFalse(deals["F0"]["active"])

    def test_paid_and_cancelled_have_distinct_effective_dates(self):
        r = self.study("MU", day="2026-02-01")
        self.assertEqual([d["status"] for d in r["members"][0]["deals"]], ["signed"])
        self.assertEqual(self.study("MU", day="2026-05-01")["members"][0]["company"]["potential_shares"], 170000000)

    def test_paid_zero_is_not_payment(self):
        row = next(w for w in self.rows if w.get("status") == "paid")
        row["amount"] = 0
        with self.assertRaises(ValueError):
            self.save()
        row["amount"] = None
        self.assertTrue(self.local()["members"][0]["deals"][0]["active"])

    def test_no_statements(self):
        self.rows[:] = [w for w in self.rows if w["kind"] != "statement"]
        c = self.local()["members"][0]["company"]
        self.assertIsNone(c["eps"])
        self.assertIsNone(c["dilution"])

    def test_profit_and_dilution(self):
        c = self.study("MU")["members"][0]["company"]
        self.assertEqual(c["fcf"], -250000000)
        self.assertEqual(c["eps"], 1.21)
        self.assertAlmostEqual(c["contracted_dilution"], 50 / 1050)
        self.assertAlmostEqual(c["dilution"], 150 / 1150)
        self.assertAlmostEqual(c["pro_forma_eps"], 1210 / 1150)

    def test_post_agreement_split(self):
        self.rows.append(dict(kind="action", id="MU", date="2026-06-02", action="split", value=2,
                              known="2026-06-01T08:00:00Z", source="模拟拆股"))
        m = self.local()["members"][0]
        w = next(d for d in m["deals"] if d["deal"] == "W1")
        self.assertEqual(w["strike"], 120)
        self.assertEqual(w["adjusted_new_shares"], 100000000)
        self.assertEqual(m["company"]["shares"], 2000000000)
        self.assertAlmostEqual(m["company"]["dilution"], 150 / 1150)

    def test_unknown_share_count_does_not_mean_zero(self):
        next(w for w in self.rows if w.get("deal") == "F1")["new_shares"] = None
        c = self.local()["members"][0]["company"]
        self.assertIsNone(c["potential_shares"])
        self.assertIsNone(c["pro_forma_eps"])
        self.assertAlmostEqual(c["contracted_dilution"], 50 / 1050)

    def test_personal_revisions_and_vintage(self):
        old = self.local()
        next(w for w in self.rows if w.get("deal") == "F1")["new_shares"] = 100
        new = self.local()
        self.assertNotEqual(old["revision"], new["revision"])
        self.assertEqual(s.verify_report(self.root, old)["revision"], old["revision"])
        self.assertEqual(s.handle("supply.list", {"demo": False}, self.root)["revision"], new["revision"])
        with self.assertRaises(ValueError):
            self.study(demo=False, vintage="2000-01-01T00:00:00Z")

    def test_no_leaks(self):
        next(w for w in self.rows if w.get("deal") == "F1")["terms"] = "私有无关条款"
        self.assertNotIn("私有无关条款", str(self.local("HYNIX")))
        self.assertNotIn("私有无关条款", str(self.local("MU", day="2026-04-01")))

    def test_reject_invalid_filters(self):
        for case in ({"product": "all"}, {"strict": 1}, {"extra": True}, {"demo": False}, {"demo": 0},
                     {"day": "2026-02-30"}, {"at": "2026-01-02"}, {"revision": "none"}, {"q": " "}):
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.study(**case)

    def test_verification_requires_rebuilding(self):
        result = s.handle("supply.run", {"demo": True}, self.root)
        args = dict(demo=True, report_text=result["json_text"])
        self.assertTrue(s.handle("supply.verify", args, self.root)["verified"])
        with self.assertRaises(ValueError):
            s.handle("supply.verify", dict(args, demo=False), self.root)
        r = json.loads(args["report_text"])
        for field in ("fingerprint", "evidence_hash", "markdown", "version", "revision", "coverage"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                s.verify_report(self.root, dict(r, **{field: "tampered"}))

    def test_cli_and_no_overwrite(self):
        spec = self.root / "assumptions.json"
        out = self.root / "supply.json"
        spec.write_text('[{"price":-0.8,"volume":4,"cost":0},{"price":-0.7,"volume":-0.1,"cost":0}]', encoding="utf8")
        args = ["--demo", "--q", "MU", "--assumptions", str(spec), "--out", str(out)]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            s.main(args)
            raw = out.read_bytes()
            self.assertAlmostEqual(json.loads(raw)["members"][0]["products"]["DRAM"]["scenarios"][0]["break_even_volume"], 4)
            s.main(["--verify", str(out)])
            with self.assertRaises(SystemExit):
                s.main(args)
            self.assertEqual(raw, out.read_bytes())


if __name__ == "__main__":
    unittest.main()
