"""跨期判断只能使用上次原样存档的状态。"""
from copy import deepcopy
import unittest

from tracking import compare, period


def bar(n, close=11, step=None):
    day = f"2026-06-{n:02d}"
    active = dict(date=day, type="B"+str(step), line=10+(step-1)*.2, step=step) if step else None
    return dict(date=day, c=close, active=active, today=[], _benchmark_close=100+n)


def report(bars, old=None):
    last = bars[-1]
    row = dict(id="aa", symbol="AA.US", region="US", kind="EQUITY", basis="raw", close=last["c"],
               date=last["date"], signal=last["active"], stage="待辨", environment="偏强待核")
    result = dict(as_of=last["date"], rows=[row])
    result["tracking"] = compare(old, result, {"aa": bars})
    return result


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.first = bar(8, 11, 1)
        self.previous = report([self.first])

    def follow(self, path):
        return report([self.first]+path, self.previous)["tracking"]["changes"][0]

    def test_step_validation(self):
        row = self.follow([bar(9, 12, 2), bar(10, 13, 3)])
        self.assertEqual(row["status"], "推进")
        self.assertEqual(len(row["progress"]), 2)
        self.assertAlmostEqual(row["return_pct"], 200/11)

    def test_no_retroactive_rebound(self):
        row = self.follow([bar(9, 12, 2), bar(10, 10.1), bar(11, 14, 1)])
        self.assertEqual(row["status"], "失效")
        self.assertEqual(row["terminal"]["date"], "2026-06-10")
        self.assertEqual(row["terminal"]["signal"]["line"], 10.2)
        self.assertEqual(row["original"]["signal"]["line"], 10)

    def test_expiry_not_failure(self):
        last = bar(9, 11)
        last["today"] = [dict(event="B1 观察到期")]
        self.assertEqual(self.follow([last])["status"], "到期")

    def test_absence_and_resume(self):
        missing = dict(as_of="2026-06-09", rows=[])
        missing["tracking"] = compare(self.previous, missing, {})
        self.assertIn("aa", missing["tracking"]["pending"])
        now = report([self.first, bar(9, 9.8), bar(10)], missing)
        self.assertEqual(now["tracking"]["changes"][0]["status"], "失效")

    def test_gap_and_revised_price(self):
        last = bar(10, 9)
        last["_calendar_gap"] = True
        self.assertEqual(self.follow([last])["status"], "缺历史")
        self.first["v"] = 9999
        self.assertEqual(self.follow([bar(9, 9)])["status"], "历史变化")

    def test_identity_must_match(self):
        earlier = deepcopy(self.previous)
        earlier["rows"][0]["basis"] = "total"
        later = report([self.first, bar(9)], earlier)
        self.assertEqual(later["tracking"]["changes"][0]["status"], "不可比")

    def test_future_path_and_report_excluded(self):
        later = report([self.first, bar(9, 12, 2)], self.previous)
        value = compare(self.previous, later, {"aa":[self.first, bar(9, 12, 2), bar(10, 8)]})
        self.assertEqual(value["changes"][0]["status"], "推进")
        stats, _ = period([later, self.previous], "2026-06-08", "month")
        self.assertEqual(stats["dates"], ["2026-06-08"])

    def test_notes_and_partial_days(self):
        old = dict(self.previous, review_notes={"aa":"核实|<原记录>"}, partial=True)
        summary, md = period([old], "2026-06-12", "week")
        self.assertEqual(summary["partial_days"], 1)
        self.assertIn("核实｜＜原记录＞", md)
        with self.assertRaises(ValueError):
            period([old, old], "2026-06-12", "week")


if __name__ == "__main__":
    unittest.main()
