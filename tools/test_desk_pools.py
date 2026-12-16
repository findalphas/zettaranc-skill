"""工作台自选与日线测试。使用临时项目、人工行情，不接触个人文件或行情接口。"""
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE),str(BASE/"zettaranc-research"/"scripts")]

from casebook import load_series
from report_evidence import verify
from test_market import sample
import workflow
from tools.desk import pools


DAY = "2026-12-11"


def series(symbol, cut=None, day=DAY):
    rows = sample(symbol,None,date.fromisoformat(day))["bars"]
    text = "date,open,high,low,close,volume\n"
    for row in rows[cut:]:
        text += ",".join(str(v) for v in row[:6])+"\n"
    return dict(symbol=symbol,text=text)


class PoolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.out=self.root/"local"/"reports"
        self.stop=patch("urllib.request.urlopen",side_effect=AssertionError("不应联网"))
        self.stop.start()
        self.addCleanup(self.stop.stop)

    def call(self,op,**data):
        data.setdefault("demo",False)
        return pools.handle("pool."+op,data,self.root)

    def create(self,text="DRAM.US",**opts):
        args=dict(name="示例",basis="split",text=text)
        return self.call("save",**dict(args,**opts))["pool"]

    def upload(self,pool,files=None,op="bars"):
        return self.call(op,id=pool["id"],revision=pool["revision"],
                         series=files or [series("DRAM.US"),series("SPY.US")])

    def test_csv_and_codes(self):
        result=self.call("preview",demo=True,name="科技",text=(
            "\ufeffsymbol,benchmark,sector,kind,label\n"
            "DRAM,SPY,SOXX,ETF,芯片\nDRAM.US,SPY.US,SOXX.US,ETF,芯片\nNVDA.US"))
        self.assertEqual(result["count"],2)
        self.assertEqual(result["duplicates"],["DRAM.US"])
        self.assertEqual(result["rows"][0]["sector"],"SOXX.US")
        self.assertEqual(result["rows"][1]["kind"],"EQUITY")
        self.assertFalse((self.root/"local").exists())
        self.assertEqual(self.create("代码,基准\n00700.HK")["rows"][0]["benchmark"],"2800.HK")
        cn=self.create("510300.SS",basis="qfq",name="沪深")
        self.assertEqual(cn["rows"][0]["benchmark"],"510500.SH")

    def test_reject_ambiguous(self):
        for text in ("ABC,DEF\nABC,SPY","ABC,ABC","DRAM.US,SPY.US,SPY.US","AAPL\n0700.HK","../xx",""):
            with self.subTest(text=text),self.assertRaises(ValueError):
                self.create(text)
        with self.assertRaises(ValueError):
            self.create(basis="qfq")
        with self.assertRaises(ValueError):
            self.create("DRAM,SPY,,指数")
        self.assertFalse(self.call("list")["pools"])

    def test_demo_preview_only(self):
        p=self.create()
        self.assertEqual(self.call("list",demo=True)["pools"],[])
        for op in ("save","delete","bars","checkbars"):
            with self.assertRaisesRegex(ValueError,"个人模式"):
                self.call(op,id=p["id"],demo=True)
        self.assertEqual(self.call("list")["pools"],[p])

    def test_reopen_edit_and_remove(self):
        p=self.create()
        self.assertEqual(pools.handle("pool.list",{},self.root)["pools"],[p])
        with self.assertRaises(ValueError):
            self.create()
        p2=self.create("SMH",name="修改",id=p["id"],revision=p["revision"])
        with self.assertRaisesRegex(ValueError,"刷新"):
            self.call("delete",id=p["id"],revision=p["revision"])
        self.call("delete",id=p2["id"],revision=p2["revision"])
        self.assertEqual(self.call("list")["pools"],[])
        self.assertIsNone(pools.manifest(self.root,"SMH",p2["id"]))
        self.assertEqual(len(list((self.root/"local"/"workbench"/"pools"/"versions").glob("*.json"))),2)

    def test_validate_without_saving_and_retain_first_observation(self):
        p=self.create()
        result=self.upload(p,op="checkbars")
        self.assertIn("SPY.US",result["checked"])
        self.assertEqual(self.call("list")["pools"],[p])
        saved=self.upload(p)["pool"]
        self.assertEqual(saved["latest"],DAY)
        self.assertEqual(self.upload(saved)["pool"],saved)
        updated=self.create(id=saved["id"],revision=saved["revision"],basis="total")
        self.assertEqual(updated["ready"],0)
        self.assertIsNone(pools.manifest(self.root,"DRAM",p["id"]))

    def test_validate_all_before_writing(self):
        p=self.create()
        for bad in (series("MSFT"),series("SPY",-60),series("DRAM",-90),
                    dict(symbol="SPY",text="date,open\n"),
                    dict(symbol="SPY",text=series("SPY")["text"]+"2026-12-12,10,12,8,10,15\n"),
                    dict(symbol="SPY",text=series("SPY")["text"].replace(",20,22,",",20,10,"))):
            with self.assertRaises(ValueError):
                self.upload(p,[series("DRAM"),bad])
        self.assertFalse((self.root/"local"/"workbench"/"pools"/"data").exists())

    def test_partial_daily_and_history(self):
        p=self.create("DRAM,SPY,SOXX,ETF,半导体\nAAPL")
        p=self.upload(p,[series("DRAM"),series("SPY"),series("SOXX")])["pool"]
        self.assertEqual(p["ready"],1)
        self.assertIsNone(pools.manifest(self.root,"AAPL"))
        meta, bars=load_series(pools.manifest(self.root,"DRAM",p["id"]),self.root)
        self.assertIn("sector",bars)
        self.assertEqual(meta["symbol"],"DRAM.US")
        report=pools.generate(self.root,p["id"],DAY,self.out,"csv")
        self.assertEqual(report["requested"],2)
        self.assertIs(report["synthetic"],False)
        self.assertEqual(report["failures"][0]["id"],"AAPL.US")
        self.assertEqual(report["rows"][0]["sector_label"],"半导体")
        self.assertTrue(verify(self.out/DAY,replay=True)["replayed"])
        with self.assertRaises(workflow.Duplicate):
            pools.generate(self.root,p["id"],DAY,self.out,"csv")

    def test_matches_existing_workflow(self):
        p=self.upload(self.create())["pool"]
        report=pools.generate(self.root,p["id"],DAY,self.out,"csv")
        self.assertFalse(report["partial"])
        cfg,=(self.root/"local"/"workbench"/"pools"/"configs").glob("daily-*.json")
        cli=workflow.daily(cfg,DAY,self.root/"local"/"cli")
        self.assertEqual(report["rows"],cli["rows"])
        period=workflow.summary(self.out,DAY,"week")
        self.assertEqual(period["dates"],[DAY])
        self.assertTrue(verify(self.out/("week-"+DAY))["verified"])

    def test_missing_and_mismatched_days_do_not_lock_the_archive(self):
        p=self.create()
        for mode in ("csv","cache","unknown"):
            with self.assertRaises(ValueError):
                pools.generate(self.root,p["id"],DAY,self.out,mode)
        p=self.upload(p,[series("DRAM"),series("SPY",day="2026-12-10")])["pool"]
        with self.assertRaises(ValueError):
            pools.generate(self.root,p["id"],DAY,self.out,"csv")
        self.assertFalse((self.out/DAY).exists())

    def test_live_then_cached(self):
        p=self.create()
        with patch("market.download",side_effect=sample) as mock:
            live=pools.generate(self.root,p["id"],DAY,self.out,"live")
            self.assertEqual(mock.call_count,2)
        cached=pools.generate(self.root,p["id"],DAY,self.root/"local"/"offline","cache")
        self.assertFalse(cached["partial"])
        self.assertTrue(live["live"])
        self.assertFalse(cached["live"])
        self.assertEqual(live["rows"][0]["signal"],cached["rows"][0]["signal"])

    def test_blob_tamper_and_path_escape(self):
        p=self.upload(self.create())["pool"]
        path=Path(pools.manifest(self.root,"DRAM")["stock"])
        self.assertIn(self.root/"local",path.parents)
        path.write_bytes(b"tamper")
        with self.assertRaises(ValueError):
            pools.manifest(self.root,"DRAM")
        with self.assertRaises(ValueError):
            pools.generate(self.root,"../../example",DAY,self.out,"csv")

    def test_untrusted_portfolio_or_price_basis(self):
        p=self.upload(self.create(basis="raw"))["pool"]
        with self.assertRaises(ValueError):
            pools.generate(self.root,p["id"],DAY,self.out,"live")
        with self.assertRaises(ValueError):
            pools.generate(self.root,p["id"],DAY,self.out,"csv","../../example")


if __name__=="__main__":
    unittest.main()
