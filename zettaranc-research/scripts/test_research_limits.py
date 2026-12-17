"""研究门槛的输入边界。所有资料为教学夹具，账户和快照仅写临时目录。"""
from decimal import Decimal
import unittest

import company_store as store
import decision_policy
import paper
import research_lens
import test_decision_policy as demo


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.study = demo.Calibration()
        self.addCleanup(self.study.doCleanups)
        self.study.setUp()

    def company(self, eps, earnings=92e6, omit=False, **overrides):
        b = demo.batch()
        b["data"]["annual"][-1].update(common=earnings, income=earnings, ocf=1.1*earnings)
        b["sources"]["annual"]["sha256"] = store.digest(b["data"]["annual"])
        if not omit:
            record = dict(period="2025-12-31", unit_sales=1080e6, unit_shares=40e6, eps=eps)
            b["data"]["earnings"] = [record]
            b["sources"]["earnings"] = dict(name="教学", url="", received=b["collected"],
                                             sha256=store.digest([record]))
        return self.study.company(b, asp=-50, **overrides)

    def test_eps_unknown_cannot_improve_eligibility(self):
        for eps, omit in ((2.30,False), (None,False), (None,True)):
            with self.subTest(eps=eps, omit=omit):
                r = self.company(eps, omit=omit)
                self.assertAlmostEqual(r["cycle"]["revenue_change"], -42.5)
                self.assertEqual(r["policy"]["decision"], "缺项")
                self.assertIn("量价与盈利", r["policy"]["reason"])
                self.assertEqual(r["permission"]["personal"], 0)

    def test_explanation_does_not_recreate_unknown_eps(self):
        for omit in (True, False):
            r = self.company(None, omit=omit, earnings_basis="虚构年报中提到成本改善")
            self.assertEqual(r["policy"]["decision"], "缺项")
            self.assertEqual(r["permission"]["personal"], 0)
            self.assertIn("基期", r["markdown"])

    def test_roundoff_and_documented_offsetting_changes(self):
        r = self.company(2, earnings=80e6)
        self.assertAlmostEqual(r["valuation"]["scenarios"][1]["eps"], 2)
        self.assertEqual(r["policy"]["decision"], "缺项")
        self.assertEqual(r["permission"]["personal"], 0)
        explained = self.company(2, earnings=80e6, earnings_basis="虚构公告，降本抵消收入下滑")
        self.assertEqual(explained["policy"]["decision"], "入选")
        self.assertEqual(explained["permission"]["personal"], 177)

    def test_real_decline_and_break_even(self):
        for forecast, expect in ((2-1e-7,"入选"),(2,"缺项"),(2+1e-7,"缺项")):
            r = self.study.manual(asp=-50, eps=2, forecast=forecast)
            self.assertEqual(r["policy"]["decision"], expect)
        r = self.study.manual(asp=-20, volume=25, forecast=2.3)
        self.assertTrue(r["policy"]["selection"])

    def test_personal_lot_and_cost(self):
        paper.update(self.study.root/"local"/"paper", [
            dict(symbol="OTHER.US", date="2026-06-10", close=15, passed=False)], cost_bps=0)
        for pct, cap, qty in [(0.1599,99,0), (0.16,100,100), (0.1601,100,100)]:
            r = self.study.manual(lot=100, risk_pct=pct)
            self.assertEqual(r["position"]["cap"], cap)
            self.assertEqual(r["permission"]["personal"], qty)
        r = self.study.manual(lot=100, shares=100, risk_pct=0.32, cap_pct=20)
        self.assertEqual(r["position"]["cap"], 177)
        self.assertEqual(r["permission"]["personal"], 0)
        r = self.study.manual(lot=100, shares=100, risk_pct=0.32, cap_pct=25)
        self.assertEqual(r["position"]["cap"], 200)
        self.assertEqual(r["permission"]["personal"], 100)

    def test_fee_not_erased_by_rounding(self):
        r = self.study.manual(lot=100, risk_pct=0.16)
        self.assertGreater(r["permission"]["fee_bps"], 0)
        self.assertEqual(r["position"]["cap"], 100)
        self.assertEqual(r["permission"]["personal"], 0)

    def test_exposure_used_risk_and_decimal_boundaries(self):
        for p, stop in (("11.26","11.10"), ("0.0113","0.0100"), ("99.99","99.89")):
            for n in [1, 100, 700]:
                price, line = Decimal(p), Decimal(stop)
                spent, exposure = Decimal("0.31"), Decimal("0.49")
                budget = spent + (price-line)*n
                max_cost = price*n + exposure
                for change in ("-0.000001","0","0.000001"):
                    diff=Decimal(change)
                    want=n-int(diff < 0)
                    # 净值 100000，百分比输入除以 1000。
                    self.assertEqual(research_lens.holding_cap(100000,100,float(exposure),float(price),
                                     float(spent),float((budget+diff)/1000),float(line)),want)
                    self.assertEqual(research_lens.holding_cap(100000,float((max_cost+diff)/1000),
                                     float(exposure),float(price),float(spent),100,float(line)),want)

    def test_single_security_command_uses_exact_budget(self):
        import analyze
        stock = str(demo.BASE.parents[1]/"zettaranc-research"/"data"/"synthetic.csv")
        for fee, budget, max_units in [("0","15.99",99),("0","16",100),
                                      ("0","16.01",100),("0.01","17",100),(None,"16",None)]:
            args = [stock,"--as-of","2026-06-10","--symbol","SIM.US","--cost","10",
                    "--shares","100","--stop","11.10","--budget",budget]
            if fee is not None:
                args.extend(["--fee",fee])
            text = analyze.render(analyze.analyze(analyze.make_parser().parse_args(args)))
            if max_units is not None:
                self.assertIn(f"理论总量上限{max_units}单位",text)
            else:
                self.assertIn("费用未知",text)
            self.assertEqual("超预算" in text, max_units == 99)

    def test_low_price_earnings_are_compared_proportionally(self):
        cycle = dict(stage="降价去库", revenue_change=-5)
        def verdict(x):
            v=dict(eps=1e-8, scenarios=[dict(name="基准",eps=x)])
            return decision_policy.earnings_check(v,cycle)
        self.assertIsNone(verdict(0.9999999e-8))
        self.assertTrue(verdict(0.9999999999999999e-8))


if __name__ == "__main__":
    unittest.main()
