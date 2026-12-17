"""美股面板股数单位测试。仅使用虚构行情和已披露每股收益。"""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import us_share_units as units


class Units(unittest.TestCase):
    def test_before_split_future_adjustment_cancels(self):
        for unit in (1,2,7,21):
            quotes = {("X","2013-09-27"):(490,490/unit),("X","2014-03-03"):(700,700/unit)}
            v,_ = units.fair("X","2013-09-28",40,"2014-03-03",100,18*40*unit/7,quotes)
            self.assertAlmostEqual(float(v),18*40/7,places=6)

    def test_split_only_with_verified_earnings_and_effective_date(self):
        for (s,period),(eps,day,n) in units.VERIFIED.items():
            quotes = {(s,period):(700,700/n),(s,day):(110,110)}
            result,reason = units.fair(s,period,eps,day,110,18*eps,quotes)
            self.assertEqual(reason,"corrected")
            self.assertAlmostEqual(float(result),18*eps/n,places=6)
            self.assertEqual(units.fair(s,period,eps/2,day,110,9*eps,quotes),("","unconfirmed"))
            quotes[s,period] = (700,350)
            self.assertEqual(units.fair(s,period,eps,day,110,18*eps,quotes),("","unconfirmed"))

    def test_no_anticipation(self):
        quotes = {("AAPL","2013-09-27"):(700,100),("AAPL","2014-06-06"):(110,110)}
        args = ("AAPL","2013-09-28",40.03,"2014-06-06",110,18*40.03)
        self.assertEqual(units.fair(*args,quotes),("","unconfirmed"))
        self.assertIsNone(units.lookup(quotes,"AAPL","2013-09-26"))
        self.assertIsNone(units.lookup(quotes,"AAPL","2013-10-05"))

    def test_missing_or_conflicting(self):
        args = ("X","2013-09-28",40,"2014-03-03",100,0)
        self.assertEqual(units.fair(*args,{}),("","missing"))
        with self.assertRaises(ValueError):
            units.fair(*args,{("X","2013-09-27"):(100,100),("X","2014-03-03"):(120,120)})

    def test_refuse_overwrite_and_changed_source(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            with self.assertRaises(ValueError):
                units.build(p,p)
            (p/"nyse.zip").write_bytes(b"unknown")
            with self.assertRaises(ValueError):
                units.build(p,p/"derived")
            self.assertFalse((p/"derived").exists())


if __name__=="__main__":
    unittest.main()
