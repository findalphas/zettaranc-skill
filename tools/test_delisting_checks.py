"""V2.15 增补实验，固定原实验指纹并验证反例、真实交易日与输入边界。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import delisting_checks as rc


def chart(day="2025-05-16",code="DFS",v="2,500"):
    return (f"<title>{code} Historical Prices - Discover Financial Services</title>"
            "<tr><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Change</th><th>Volume</th></tr>"
            f'<tr id="{day}"><td>{day}</td><td>11</td><td>12</td><td>9</td><td>10</td><td>-1</td>'
            f'<td>{v}</td><td>x</td></tr>').encode()


def japan(value):
    return ("<title>（1712）の株価チャート</title><tr><th>日付</th><th>始値</th><th>高値</th><th>安値</th>"
            "<th>終値</th><th>前日比</th><th>出来高</th></tr><tr><td>2025</td></tr><tr><td>07/15</td>"
            f"<td>10</td><td>12</td><td>7</td><td>{value}</td><td>1</td><td>1,000</td></tr>").encode()


class Recheck(unittest.TestCase):
    def test_original_intact(self):
        d=rc.published(rc.ROOT)["review"]
        self.assertEqual(d["original"],"a35785411240d3553ab0281b99c1990850c017c3790d48a21193eb836027d785")
        for market,extra in [("US",715),("JP",1037)]:
            original=rc.u.public(rc.ROOT)["markets"][market]
            self.assertEqual(original["data"],d[market]["base"])
            self.assertEqual(original["rows"]+extra,d[market]["rows"])
            self.assertEqual(original["early"]["D"]["summary"],d[market]["periods"]["early"]["D"]["before"])

    def test_bad_code(self):
        self.assertRaises(ValueError,list,rc.prices("DFS",chart(code="JNPR")))

    def test_exclude_post_cut(self):
        day="2025-05-16"
        with patch.dict(rc.INTERVALS,DFS=(day,day)):
            series,d=rc.parse("DFS",[chart("2025-05-23")+chart()],"2025-05-19",[day])
        self.assertEqual(series["dates"],[day])
        self.assertEqual(d["excluded"],["2025-05-23"])

    def test_zero_volume(self):
        self.assertRaises(ValueError,rc.parse,"DFS",[chart(v="0")],"2025-05-19",[])

    def test_overlap(self):
        day="2025-07-15"
        with patch.dict(rc.INTERVALS,{"1712.T":(day,day)}):
            self.assertRaises(ValueError,rc.parse,"1712.T",[japan(10),japan(9)],"2025-12-19",[day])
            doc,info=rc.parse("1712.T",[japan(10)]*2,"2025-12-19",[day])
            self.assertEqual((len(doc["prices"]),info["rows"]),(1,1))

    def test_no_synthetic_trades(self):
        self.assertFalse(rc.evidence([]))
        self.assertFalse(rc.evidence(["0050","基金","200","0","400","3","4","2","3"]))
        self.assertFalse(rc.evidence(["0050","基金","200","1","400","3","3","3","3"]))
        self.assertTrue(rc.evidence(["0050","基金","200","1","400","3","4","2","3"]))

    def test_monthly_evidence(self):
        j=rc.published(rc.ROOT)["review"]
        for symbol,months in [("5251.T",21),("7125.T",2)]:
            entries=[x for x in j["months"] if x["code"]==symbol]
            self.assertEqual(len(set(x["period"] for x in entries)),months)
            self.assertTrue(all(x["all_dash"] and x["source"].startswith("https://www.jpx.co.jp/") for x in entries))
        self.assertEqual(len(j["JP"]["events"]),4)
        x=next(x for x in j["JP"]["events"] if x["symbol"]=="260A.T")
        self.assertEqual((x["day"],x["start"],x["end"]),("2025-07-18","2025-07-22","2025-08-20"))
        self.assertAlmostEqual(x["net"],-91.029195519,8)

    def test_state_file(self):
        report=rc.published(rc.ROOT)["review"]["TW"]
        raw=(rc.ROOT/rc.STATUS).read_text("utf8")
        symbols=rc.u.fixed(rc.ROOT,"TW")["members"]+["0050.TW"]
        states=rc.u.states(raw,set(symbols))
        self.assertEqual(len(states),report["states"])
        self.assertEqual(report["total"],139)
        self.assertEqual(sum(x["after"]["checked"] for x in report["periods"].values()),report["accepted"])
        self.assertEqual({d for _,d in states},set(report["sources"]))
        for (_,d),item in states.items():
            self.assertEqual(item["source"],rc.table_url(d))
            self.assertEqual(item["state"],"open")
            self.assertLessEqual(d,item["known_on"])


if __name__=="__main__":
    unittest.main()
