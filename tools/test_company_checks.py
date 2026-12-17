"""只让公司报告命令生成虚构输入。独立复算和错误注入均不调用业务模块。"""
import copy
import json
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
