"""六地事件复核，离线构造日线和已知路径，禁止网络。"""
import csv
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_markets as pm
import public_exchanges as px
import twse_check as tw
import forward_study as forward


def bar_payload(region="CN", n=3, symbol=None):
    key = symbol or pm.SAMPLES[region][0]
    currency, zone, offset = pm.ZONES[region]
    start = datetime(2022, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=offset)))
    values = dict(open=[5]*n, high=[6]*n, low=[3]*n, close=[4]*n, volume=[12]*n)
    node = dict(meta=dict(symbol=key, currency=currency, dataGranularity="1d", exchangeTimezoneName=zone),
                timestamp=[int((start+timedelta(days=i)).timestamp()) for i in range(n)],
                indicators={"quote":[values]})
    return dict(chart=dict(result=[node], error=None))


def parse(payload, region="CN"):
    return pm.parse(json.dumps(payload).encode(), region, pm.SAMPLES[region][0])


class Coverage(unittest.TestCase):
    def test_exchange_day_in_six_markets(self):
        for region in pm.SAMPLES:
            source = parse(bar_payload(region), region)
            self.assertEqual(list(source["prices"]), ["2022-01-03", "2022-01-04", "2022-01-05"])
            self.assertFalse(source["prices"]["2022-01-03"]["status"])

    def test_identity_and_currency(self):
        for key, wrong in (("symbol", "600584.SS"), ("currency", "JPY"),
                           ("exchangeTimezoneName", "Asia/Seoul"), ("dataGranularity", "5m")):
            data = bar_payload()
            data["chart"]["result"][0]["meta"][key] = wrong
            with self.assertRaises(ValueError):
                parse(data)

    def test_empty_volume_and_price_gaps(self):
        data = bar_payload()
        values = data["chart"]["result"][0]["indicators"]["quote"][0]
        values["volume"][0] = 0
        values["high"][1] = 0
        values["close"][2] = None
        result = parse(data)
        self.assertEqual(result["dropped"], {"invalid":2, "null":1})
        self.assertEqual(len(result["dates"]), 3)
        self.assertEqual(result["prices"], {})

    def test_duplicate_or_ragged_series(self):
        for key in ("duplicate", "length", "nan"):
            data = bar_payload()
            row = data["chart"]["result"][0]
            if key == "duplicate":
                row["timestamp"][1] = row["timestamp"][0]
            elif key == "length":
                row["indicators"]["quote"][0]["low"].pop()
            else:
                row["indicators"]["quote"][0]["open"][0] = float("nan")
            with self.assertRaises(ValueError):
                parse(data)

    def test_cutoff(self):
        self.assertIn("period1=1640908800&period2=1790812800", pm.endpoint("SPY"))
        self.assertIn("range=5y", pm.endpoint("SPY", rolling=True))
        data = bar_payload()
        data["chart"]["result"][0]["timestamp"][-1] = int(datetime(2026,10,1,tzinfo=timezone.utc).timestamp())
        self.assertEqual(len(parse(data)["dates"]), 2)

    def test_offline_and_tampering(self):
        with self.assertRaises(ValueError):
            pm.endpoint("../unknown")
        with tempfile.TemporaryDirectory() as name, patch.object(pm,"urlopen") as network:
            folder = Path(name)
            with self.assertRaises(OSError):
                pm.run(folder, ["CN"])
            network.assert_not_called()
            key = "510300.SS"
            (folder/(key+".json")).write_bytes(b"{}")
            (folder/(key+".info")).write_text(json.dumps(
                ["2026-12-01T01:00:00+00:00", None, pm.endpoint(key), "0"*64]), encoding="utf8")
            with self.assertRaisesRegex(ValueError,"指纹"):
                pm.run(folder, ["CN"], download=True)
            network.assert_not_called()

    def test_export_preserves_source_and_prevents_overwrite(self):
        with tempfile.TemporaryDirectory() as name:
            dest = Path(name)/"new"
            batch = parse(bar_payload())
            batch["source"] = dict(publication_time=None)
            pm.export_to(dest, {"510300.SS":batch}, {}, [])
            with (dest/"510300.SS.csv").open(encoding="utf8") as source:
                self.assertEqual(next(csv.reader(source)), ["date","open","high","low","close","volume"])
            self.assertIsNone(json.loads((dest/"sources.json").read_text("utf8"))[0]["publication_time"])
            with self.assertRaises(FileExistsError):
                pm.export_to(dest, {}, {}, [])


class Windows(unittest.TestCase):
    def test_costs_and_delay(self):
        stock = {"1":{"o": 10}, "2":{"o":11}}
        ref = {"1":{"o":100}, "2":{"o":102}}
        r = pm.evaluate_window(stock, ref, ["1","2"], 1)
        self.assertEqual(r["state"],"assumed")
        self.assertAlmostEqual(r["net_pct"], 100*(1.1*(.9995/1.0005)**2-1))
        self.assertAlmostEqual(r["matched_pct"], 100*(1.02*(.9995/1.0005)**2-1))
        self.assertLess(r["stress_pct"], r["net_pct"])

    def test_unknown_and_unfinished(self):
        both = {"1":{"o":10}, "3":{"o":11}}
        r = pm.evaluate_window(both, both, ["1","2","3"], 2)
        self.assertEqual(r["state"],"incomplete")
        late = pm.evaluate_window(both, both, ["1"], 2)
        self.assertEqual(late["state"],"immature")
        report = pm.summarize([r,late])
        self.assertEqual((report["observed"],report["confirmed"]), (0,0))
        self.assertIsNone(report["mean_pct"])
        self.assertIsNone(report["paired_pp"])

    def test_entry_time_purge_and_forward_order(self):
        dates = [str(date(2024,12,1)+timedelta(days=i)) for i in range(100)]
        def sample():
            return dict(prices={d:{"o":i+1} for i,d in enumerate(dates)}, dates=dates,
                        source={"normalized_sha256":"sample"})
        def mock_features(*args):
            return {d:{"j":10,"b1":True} for d in dates}
        with patch.object(pm, "features", side_effect=mock_features):
            batches = {key:sample() for key in pm.SAMPLES["CN"]}
            del batches["510300.SS"]["prices"][dates[40]]
            result, records = pm.calculate("CN", batches)
            self.assertEqual(result["train"]["D"]["immature"], 21*5)
            selected = [x for x in records if x["group"]=="D" and x["split"]=="test" and x["symbol"]=="603986.SS"]
            self.assertEqual(selected[0]["state"],"incomplete")
            self.assertTrue(selected[0]["first_in_window"])
            self.assertFalse(selected[20]["first_in_window"])
            self.assertTrue(selected[21]["first_in_window"])
            self.assertEqual(selected[21]["start"],dates[31+22])
            self.assertEqual(selected[21]["end"],dates[31+42])
            self.assertEqual(result["test"]["D"]["spaced"],10)

    def test_signed_excess_and_spacing(self):
        rows = [dict(state="assumed", net_pct=n, matched_pct=2, stress_pct=n-1,
                     first_in_window=i==0) for i,n in enumerate((-4,2,11))]
        stats = pm.summarize(rows)
        self.assertEqual(stats["losses"],1)
        self.assertAlmostEqual(stats["paired_pp"],1)
        self.assertEqual(stats["median_paired_pp"],0)
        self.assertEqual(stats["spaced_pp"],-6)
        self.assertEqual(stats["confirmed"],0)


class Exchanges(unittest.TestCase):
    def test_day_and_symbol(self):
        raw = json.dumps(dict(code="510300",kline=[[20250107,10,11,9,10,100]]))
        self.assertEqual(px.parse_sse(raw, "510300")["2025-01-07"]["h"],11)
        with self.assertRaises(ValueError):
            px.parse_sse(raw, "603986")
        with self.assertRaises(ValueError):
            px.sse_url("unknown")

    def test_split_adjustments_do_not_replace_input(self):
        stock = {"x":dict(o=5, h=6, l=4, c=5, v=500)}
        official = {"x":dict(o=25, h=30, l=20, c=25, v=100)}
        result = px.compare(stock, official, 5)
        self.assertEqual((result["direct"],result["adjusted"],result["exact_volume"]), (0,1,1))
        self.assertEqual(stock["x"]["v"],500)

    def test_pdf_drift(self):
        with tempfile.TemporaryDirectory() as name:
            file = Path(name)/"unknown.pdf"
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"版本"):
                px.parse_jpx(file, "2026-09-02", pm.SAMPLES["JP"])


class TaiwanCheck(unittest.TestCase):
    def sample(self):
        return dict(stat="OK",date="20250901",title="114年09月 2330 模拟",
                    fields=["日期","成交股數","成交金額","開盤價","最高價","最低價","收盤價"],
                    data=[[f"114/09/{i:02d}","1,000","0","12.2","13","11","12"] for i in range(1, 16)])

    def test_calendar_and_volume(self):
        rows = tw.twse_month(json.dumps(self.sample()),"20250901","2330.TW")
        self.assertEqual(rows["2025-09-01"]["v"],1000)
        self.assertEqual(rows["2025-09-15"]["o"],12.2)

    def test_month_code_or_layout_changed(self):
        for field, bad in (("title","114年09月 0050 模拟"), ("date","20250801"), ("fields",[])):
            with self.assertRaises(ValueError):
                tw.twse_month(json.dumps({**self.sample(), field:bad}),"20250901","2330.TW")

    def test_duplicate_or_malformed(self):
        for index, bad in ((0,"114/09/01"),(0,"114/08/02"),(4,"inf"),(1,"0")):
            data = self.sample()
            data["data"][1][index] = bad
            with self.assertRaises(ValueError):
                tw.twse_month(json.dumps(data),"20250901","2330.TW")

    def test_no_implicit_network(self):
        with tempfile.TemporaryDirectory() as name, patch.object(tw,"urlopen") as network:
            with self.assertRaises(OSError):
                tw.official(Path(name),"20250901","2330.TW",False,None)
            with self.assertRaises(ValueError):
                tw.official(Path(name),"20250901","../other",True,None)
            network.assert_not_called()


class ForwardStudyTest(unittest.TestCase):
    def test_registered_signals_are_isolated(self):
        import engine
        bound = forward.markets.features.__globals__
        self.assertIs(bound["signals"],forward.original_engine.signals)
        self.assertIs(bound["indicators"],forward.original_engine.indicators)
        self.assertIsNot(bound["signals"],engine.signals)
        self.assertIsNot(pm.features,forward.markets.features)

    def test_frozen_inputs(self):
        self.assertEqual(len(forward.verify()), 64)
        with patch.object(forward.markets, "HORIZON", 21), self.assertRaises(ValueError):
            forward.verify()

    def test_out_of_range_stops_before_fetch(self):
        with tempfile.TemporaryDirectory() as name, patch.object(forward.quotes,"fetch") as network:
            folder = Path(name)/"future"
            for cutoff in ("2026-12-31","2028-01-01"):
                with self.assertRaises(ValueError):
                    forward.receive(folder,cutoff)
            network.assert_not_called()
            self.assertFalse(folder.exists())

    def test_clock_must_allow_at_least_one_full_day(self):
        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return cls(2027,1,4,0,0,tzinfo=tz)
        with patch.object(forward.protocol,"datetime",Clock):
            forward.validate_time("2027-01-02")
            with self.assertRaises(ValueError):
                forward.validate_time("2027-01-03")

    def test_split_excludes_warmup_and_tracks_missing(self):
        batch = {key:dict(dates=["2026-12-31","2027-01-01"],prices={},
                          source=dict(normalized_sha256="x")) for key in pm.SAMPLES["TW"]}
        result, paths = pm.calculate("TW",batch,start=forward.SPLIT,split=forward.SPLIT,end="2027-01-03")
        self.assertEqual(result["train"]["sessions"],0)
        self.assertEqual(result["test"]["candidates"],5)
        self.assertEqual(result["test"]["missing"],5)
        self.assertEqual(paths,[])

    def test_synthetic_six_market_roundtrip_and_tamper(self):
        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return cls(2028,1,5,tzinfo=tz)

        def synthetic(link):
            key = link.split("?")[0].split("/")[-1]
            region = next(k for k,v in pm.SAMPLES.items() if key in v)
            data = bar_payload(region, 3, key)
            offset = timezone(timedelta(hours=pm.ZONES[region][-1]))
            days = ["2026-12-29","2026-12-30","2027-01-04"]
            data["chart"]["result"][0]["timestamp"] = [
                int(datetime.fromisoformat(d+"T09:30:00").replace(tzinfo=offset).timestamp()) for d in days]
            return json.dumps(data).encode()

        with tempfile.TemporaryDirectory() as name, patch.object(forward.protocol,"datetime",Clock), \
                patch.object(forward.quotes,"fetch",side_effect=synthetic), patch.object(forward.time,"sleep"):
            folder = Path(name)/"future"
            lock = forward.verify()
            forward.receive(folder,"2027-01-04")
            result = forward.replay(folder,"2027-01-04",lock)
            self.assertEqual(len(result["sources"]),36)
            self.assertTrue(all(s["test"]["missing"]==5 for s in result["markets"].values()))
            self.assertFalse(result["whole_period_requested"])
            (folder/"SPY.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                forward.replay(folder,"2027-01-04",lock)


if __name__ == "__main__":
    unittest.main()
