"""只让公司报告命令生成虚构输入。独立复算和错误注入均不调用业务模块。"""
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import check_company as audit


class CompanyAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.tmp.name) / "report"
        script = Path(__file__).resolve().parents[1] / "zettaranc-research/scripts/company_research.py"
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), "--output", str(cls.folder)],
                       check=True, stdout=subprocess.DEVNULL)
        cls.example = json.loads((cls.folder/"report.json").read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.r = copy.deepcopy(self.example)

    def changed(self, area):
        # 重新生成指纹。即使错误输入被重新封装，也应能从数字本身识别错误。
        old = self.r["fingerprint"]
        self.r["fingerprint"] = audit._hash(self.r)
        self.r["markdown"] = self.r["markdown"].replace(old, self.r["fingerprint"])
        result = audit.check(self.r)
        self.assertFalse(result["ok"])
        self.assertTrue(any(s.startswith(area) for s in result["errors"]), result)
        self.assertFalse(any(s.startswith("指纹") for s in result["errors"]))

    def test_offline_directory(self):
        result = audit.check(self.r, self.folder)
        self.assertTrue(result["ok"], result)
        self.assertGreater(result["counts"]["折现"], 10)
        self.assertAlmostEqual(self.r["model"]["scenarios"][1]["eps"], 92 * 1.05 / 40)
        self.r["signal"]["ma20"] += 10
        self.assertTrue(any("日均线" in e for e in audit.check(self.r, self.folder)["errors"]))

    def test_missing_share_sensitivity_after_upgrade(self):
        for version in ("2.16.1", self.example["version"]):
            with self.subTest(version=version):
                report = copy.deepcopy(self.example)
                report["version"] = version
                year = report["annual"][-1]
                year["diluted"] = year["shares"]
                year["shares"] *= 2
                report["model"].pop("share_sensitivity", None)
                report["fingerprint"] = audit._hash(report)
                self.assertIn("业务 · 分母差异敏感性", audit.check(report)["errors"])

    def test_wrong_margin(self):
        self.r["model"]["scenarios"][0]["margin"] += 2
        self.changed("估值")

    def test_one_step_error_in_converted_price(self):
        row=self.r["model"]["scenarios"][1]
        row["quote_value"]=math.nextafter(row["quote_value"],0)
        self.changed("估值")

    def test_cash(self):
        self.r["annual"][-1]["fcf"] += 1000
        self.changed("财务")

    def test_discount(self):
        self.r["model"]["cash_sensitivity"][-1]["terminal_pct"] = 0
        self.changed("折现")

    def test_future(self):
        self.r["source"]["forecast"]["received"] = "2027-01-01T00:00:00Z"
        self.changed("时点")

    def test_markdown(self):
        self.r["markdown"] = self.r["markdown"].replace("每股盈利 ", "每股盈利 1", 1)
        self.changed("中文报告")

    def test_disclosure_gap(self):
        self.r["supplements"] = [dict(period="2026-01", published="2026-02-20", currency="USD",
                                       kind="月营收", sales=120e6)]
        self.changed("桥接")

    def test_bridge_with_months_and_ytd(self):
        # 一季度缺单季，半年采用当地累计。七月报收入，余下五个月按上半年月均。
        a = dict(period="2025-12-31", currency="USD", sales=1200)
        q = [dict(period="2026-06-30", currency="USD", sales=340, income=35)]
        supplements = [dict(period="2026Q2", currency="USD", kind="本年累计", sales=660, income=65),
                       dict(period="2026-06", currency="USD", kind="月营收", sales=100),
                       dict(period="2026-07", currency="USD", kind="月营收", sales=115)]
        obj = audit.Audit(dict(quarterly=q, supplements=supplements))
        bridge = dict(months=6, reported=660, earned=65, through="2026Q2", reference=550,
                      fixed_sales=115, fixed_months=[7])
        self.assertEqual(obj.bridge(a, bridge), (660, 65, 550, 115))
        self.assertFalse(obj.errors, obj.errors)

    def test_partial_profit_old_report_is_readable_with_warning(self):
        self.r.update(version="2.16.2", valuation_policy=2,
                      quarterly=[dict(period="2026-03-31",currency="USD",common=-200e6,income=-200e6)])
        missing = audit._pretty(None)
        self.r["markdown"] += (f"\n- 单季 2026-03-31 USD · 收入 {missing}，净利润 {audit._pretty(-200e6)}，"
                               f"经营现金 {missing}，库存 {missing}。\n")
        old = self.r["fingerprint"]
        self.r["fingerprint"] = audit._hash(self.r)
        self.r["markdown"] = self.r["markdown"].replace(old, self.r["fingerprint"])
        result = audit.check(self.r)
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("未计入" in msg for msg in result["limits"]))
        # 同一数据不能通过新版复核，即使重算了指纹。
        self.r.update(version="2.16.3", valuation_policy=3)
        self.changed("桥接")

    def test_new_report_cannot_request_old_calculation(self):
        self.r.update(version="2.16.3", valuation_policy=2)
        self.changed("业务")

    def test_sec_loss_hidden_from_bridge_and_checks(self):
        self.r["facts"]=[dict(tag="income",start="2026-01-01",period="2026-03-31",unit="USD",value=-200e6,
                              filed="2026-04-30",interval="Q",accession="0000123456-26-000012",form="10-Q")]
        self.changed("披露")
        # 伪造一份有核对行、已提示冲突、仍然保留估值的报告。
        self.r["sec_checks"]=[dict(fact=0,metric="income",base=None,reason="缺单季")]
        self.changed("业务")

    def test_sec_legacy_limits_and_policy_downgrade(self):
        self.r.update(version="2.16.4",valuation_policy=3)
        self.r.pop("sec_checks",None)
        self.r["facts"]=[dict(tag="income",period="2026-03-31",value=0,filed="2026-04-30",interval="Q")]
        old=self.r["fingerprint"]
        self.r["fingerprint"]=audit._hash(self.r)
        self.r["markdown"]=self.r["markdown"].replace(old,self.r["fingerprint"])
        result=audit.check(self.r)
        self.assertTrue(result["ok"],result)
        self.assertTrue(any("SEC 年报后损益" in msg for msg in result["limits"]))
        self.r["version"]="2.16.5"
        self.changed("业务")

    def test_partial_ytd_and_profit_after_gap(self):
        a = dict(period="2025-12-31", currency="USD", sales=1200, common=100)
        q = [dict(period="2026-03-31", currency="USD", common=-55),
             dict(period="2026-06-30", currency="USD", sales=340, common=35)]
        ytd = dict(period="2026Q1", currency="USD", kind="本年累计", sales=320, income=-55)
        bridge = dict(months=6, reported=660, earned=-20, through="2026-06-30", reference=660)
        r = dict(quarterly=q, supplements=[ytd], valuation_policy=3)
        obj = audit.Audit(r)
        self.assertEqual(obj.bridge(a, bridge), (660, -20, 660, 0))
        self.assertFalse(obj.errors)
        ytd["income"] = 55
        obj = audit.Audit(r)
        obj.bridge(a, bridge)
        self.assertTrue(any("累计与单季数不符" in msg for msg in obj.errors))

    def test_split(self):
        self.r["actions"].append(dict(day="2026-07-15", kind="splits"))
        self.changed("估值")

    def test_fiscal_year_completed(self):
        self.r["day"]="2027-01-05"
        self.changed("业务")

    def test_unreconciled_stock(self):
        self.r["quarterly"]=[dict(period="2026-09-30",currency="USD",shares=80e6)]
        self.changed("业务")

    def test_profit_attribution(self):
        self.r["annual"][-1]["common"]=46e6
        self.changed("业务")

    def test_eps_crossed_zero(self):
        self.r["estimates"][0].update(eps=-.5,eps_30=.5,revision30=-200,change30=-1)
        self.changed("预期")

    def test_broken_json(self):
        self.assertFalse(audit.check({})["ok"])


if __name__ == "__main__":
    unittest.main()
