"""离线行为测试，只用公开模拟数据。"""
import json
from math import inf, nextafter
import tempfile
import unittest
from datetime import date
from pathlib import Path

import analyze
import engine
import market
from review import key_candle,line_state
from quotes import instant

SOURCE = Path(__file__).resolve().parents[1]/"data/synthetic.csv"
END = date(2026,6,12)


def run(*extra, day=str(END), source=SOURCE):
    parser = analyze.make_parser()
    args = parser.parse_args([str(source),"--as-of",day,"--source","模拟数据",*extra])
    return analyze.analyze(args)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"sample.csv"

    def test_no_lookahead(self):
        tail = run("--replay","100")["review"]["replay"]
        self.assertEqual(len(tail),25)
        for row in tail:
            with self.subTest(date=row["date"]):
                self.assertEqual(row,run("--compare",day=row["date"])["review"]["current"])

    def test_future_price_mutation(self):
        self.path.write_text(SOURCE.read_text(encoding="utf8").replace("11.26,11.31,10.95,11,55","1,5,0.5,2,99999"),encoding="utf8")
        self.assertNotEqual(self.path.read_bytes(),SOURCE.read_bytes())
        day="2026-06-10"
        self.assertEqual(run("--replay","8",day=day)["review"],
                         run("--replay","8",day=day,source=self.path)["review"])

    def test_independent_profiles(self):
        report = run("--compare",day="2026-06-10")
        branches = report["review"]["current"]["branches"]
        self.assertEqual(set(branches),set(engine.PROFILES))
        self.assertEqual(branches["base"]["signal"]["step"],3)
        self.assertEqual(branches["volume"]["signal"]["step"],1)
        self.assertIsNone(branches["dual30"]["signal"])
        for name in engine.PROFILES:
            other = run("--profile",name,day="2026-06-10")
            self.assertEqual(other["signal"],branches[name]["signal"])
            self.assertEqual(other["review"]["current"]["branches"][name],branches[name])

    def test_volume_boundary(self):
        for amount,step in [(50,1),(59.99,1),(60,2)]:
            self.path.write_text(SOURCE.read_text(encoding="utf8").replace("11.15,55,8",f"11.15,{amount},8"), encoding="utf8")
            self.assertEqual(run("--profile","volume",source=self.path,day="2026-06-09")["signal"]["step"],step)

    def test_b2_four_percent_no_tolerance(self):
        # 前收 10.66，上涨 4% 正好是 11.0864。紧邻的较低报价也不能通过。
        for close, expected in [(nextafter(11.0864, 0), False), (11.0864, True), (nextafter(11.0864, inf), True)]:
            with self.subTest(close=close):
                rows = engine.load_bars(SOURCE, date(2026, 6, 9))
                rows[-1]["c"] = close
                engine.indicators(rows)
                engine.signals(rows, {}, {}, "other")
                self.assertEqual(rows[-1]["b2"], expected)

    def test_b2_fractional_volume_and_subtype(self):
        for volume, expected in [(.20399, False), (.204, True), (.20401, True)]:
            with self.subTest(volume=volume):
                rows = engine.load_bars(SOURCE, date(2026, 6, 9))
                rows[-2]["v"], rows[-1]["v"] = .17, volume
                engine.indicators(rows)
                engine.signals(rows, {}, {}, "other", "volume")
                self.assertEqual(rows[-1]["b2"], expected)
                if expected:
                    self.assertIn("双口径", rows[-1]["active"]["type"])

    def test_b3_body_across_profiles_and_replay(self):
        for close, expected in [(11.329, True), (11.33, True), (11.331, False)]:
            with self.subTest(close=close):
                raw = SOURCE.read_text("utf8").replace("11.15,11.31,11.1,11.26", f"11,11.4,10.99,{close}")
                self.path.write_text(raw, "utf8")
                report = run("--compare", "--replay", "3", day="2026-06-10", source=self.path)
                row = report["review"]["replay"][-1]
                for branch in row["branches"].values():
                    self.assertEqual(branch["checks"]["B3"]["实体不超3%"], expected)
                self.assertEqual(report["signal"]["step"], 3 if expected else 2)

    def test_percentage_grid(self):
        for price in range(1, 101):
            boundary = price * 103 / 100
            with self.subTest(price=price):
                self.assertLess(engine.pct(nextafter(boundary, 0), price), 3)
                self.assertEqual(engine.pct(boundary, price), 3)
                self.assertGreater(engine.pct(nextafter(boundary, inf), price), 3)

    def test_midpoint_touch_expires(self):
        rows = engine.load_bars(SOURCE, date(2026, 6, 11))
        rows[-3]["c"] = 11.1
        rows[-1].update(l=10.85, c=10.88)
        engine.indicators(rows)
        events = engine.signals(rows, {}, {}, "other", "midpoint")
        self.assertEqual(events[-1], dict(date="2026-06-11", event="B3 中继失效", line=10.88))

    def test_volume_and_upper_shadow_risk(self):
        for close, danger in [(11.3799, True), (11.38, True), (11.3801, False)]:
            with self.subTest(close=close):
                rows = engine.load_bars(SOURCE, date(2026, 6, 10))
                rows[-1].update(h=11.45, l=11.25, o=11.3, c=close, v=114.8)
                engine.indicators(rows)
                engine.signals(rows, {}, {}, "other")
                self.assertEqual(rows[-1]["ratio"], 2)
                self.assertTrue(rows[-1]["s1"])
                self.assertEqual(rows[-1]["danger"], danger)
                if close == 11.38:
                    self.assertEqual(rows[-1]["upper"], .35)

    def test_dual30_cumulative_turnover(self):
        for turnover, expected in [(7.49, True), (7.50, True), (7.51, False)]:
            with self.subTest(turnover=turnover):
                rows = engine.load_bars(SOURCE, date(2026, 6, 8))
                leg = [r for r in rows if "2026-05-25" <= r["date"] <= "2026-05-28"]
                for row, value in zip(leg, (7.1, 7.3, 8.1, turnover), strict=True):
                    row["turnover"] = value
                engine.indicators(rows)
                engine.signals(rows, {}, {}, "other", "dual30")
                self.assertEqual(rows[-1]["all30"], expected)
                self.assertEqual(rows[-1]["b1"], expected)

    def test_midpoint_failure(self):
        r=run("--replay","4")["review"]["replay"]
        self.assertEqual(r[-2]["branches"]["base"]["events"][0]["event"],"B3 中继失效")
        self.assertAlmostEqual(r[-2]["branches"]["midpoint"]["signal"]["line"],10.905)
        self.assertIsNone(r[-1]["branches"]["midpoint"]["signal"])

    def test_turnover_distinction(self):
        c=run(day="2026-06-08")["review"]["current"]["chips"]
        self.assertEqual((c["turnover"],c["three"],c["three30"],c["all30"]),(32,24,True,False))
        self.assertEqual(len(c["impulse_days"]),4)

    def test_key_change(self):
        r=run("--replay","25")["review"]["replay"]
        candle=next(x["key"] for x in r if x["key"])
        self.assertEqual(candle["status"],"待验证")
        row=dict(c=candle["low"],l=8,h=10,o=10,floor=7,ratio=1,s1=False,breakout=False)
        k,old=key_candle(row,candle)
        self.assertIsNone(k)
        self.assertEqual(old["status"],"失效")
        self.assertEqual(candle["status"],"待验证")

    def test_bearish_key(self):
        r=dict(date="2026-06-01",c=8,l=7,h=10,o=10,floor=9,ratio=1.4,s1=False,breakout=False)
        k,_=key_candle(r,None)
        self.assertEqual(k["kind"],"放量破位")
        self.assertEqual(key_candle(dict(r,c=10,ratio=1),k)[1]["status"],"失效")
        self.assertEqual(key_candle(dict(r,c=8,ratio=1),dict(k,age=10))[1]["status"],"到期")

    def test_line_cross(self):
        p=dict(c=9,white=9,yellow=10)
        r=dict(c=12,l=10,white=11,yellow=10)
        x=line_state(r,p)
        self.assertEqual(x["cross"],"上穿")
        self.assertIn("收盘收复黄线",x["events"])
        self.assertIsNone(line_state(r,dict(p,white=None))["cross"])

    def test_missing_lines(self):
        self.path.write_text("\n".join(s.rsplit(",",2)[0] for s in SOURCE.read_text(encoding="utf8").splitlines()), encoding="utf8")
        r=run("--compare",day="2026-06-08",source=self.path)["review"]["current"]
        self.assertIsNone(r["branches"]["lines"]["signal"])
        self.assertIsNone(r["branches"]["lines"]["checks"]["B1"]["双线上行"])
        self.assertEqual(len(r["lines"]["missing"]),4)
        self.assertIsNone(r["position_b3"])

    def test_chips(self):
        lines=SOURCE.read_text(encoding="utf8").splitlines()
        lines[0]+=",chip_low,chip_high,holders,observed_on"
        lines[-3]+=",60,12,100,2026-06-10"
        lines[-2]+=",40,45,130,2026-06-12"
        lines[-1]+=",50,30,120,2026-06-12"
        self.path.write_text("\n".join(lines), encoding="utf8")
        x=run("--replay","2",source=self.path)["review"]["replay"]
        self.assertTrue(x[0]["late"])
        self.assertIsNone(x[0]["chips"]["low"])
        self.assertEqual(x[1]["chips"]["migration"],"向上迁移")
        self.assertEqual(x[1]["chips"]["changes"]["holders"]["delta"],20)
        self.path.write_text("\n".join(lines).replace("50,30,120","90,30,120"), encoding="utf8")
        with self.assertRaises(ValueError):
            engine.load_bars(self.path,END)

    def test_supplement_visibility(self):
        self.path.write_bytes(b"date,observed_at,white,yellow\n2026-06-11,2026-06-12T05:00:00Z,2,3\n"
                              b"2026-06-12,2026-06-12T22:00:00Z,3,2\n")
        rows=[["2026-06-11"],["2026-06-12"]]
        _,fields,excluded=market.add_features(self.path,rows,instant("2026-06-13T12:00:00Z"),"US")
        self.assertEqual(fields,["white","yellow"])
        self.assertEqual(excluded,1)
        self.assertEqual(rows[0][1:],[None,None])
        self.assertEqual(rows[1][1:],[3,2])

    def test_replay_render(self):
        result=run("--replay","4")
        self.assertIn("B3 中继失效",analyze.render(result))
        self.assertIn("逐日回放",analyze.render(result))
        self.assertEqual(len(json.loads(json.dumps(result,allow_nan=False))["review"]["replay"]),4)
        with self.assertRaises(ValueError):run("--replay","-1")

    def test_control_only(self):
        args=analyze.make_parser().parse_args(["--market",str(SOURCE),"--as-of",str(END)])
        report=analyze.analyze(args)
        self.assertNotIn("review",report)
        self.assertIn("环境",analyze.render(report))


if __name__=="__main__":
    unittest.main()
