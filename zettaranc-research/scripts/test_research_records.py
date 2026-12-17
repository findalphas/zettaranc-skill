"""跨页、冷启动、旧记录、截断和本机边界。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import research_records as v
from test_dossier import CASE, lab


class RecordsTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()

    def request(self,method,**options):
        return v.dispatch(self.root,"records216."+method,dict({"demo":False},**options))

    def save(self,**options):
        report=lab.handle("lab.study",dict(CASE,**options),self.root)
        info=self.request("save",confirmed=True,fingerprint=report["fingerprint"])
        return report,info["id"]

    def test_cold_open_no_network_and_no_recalculation(self):
        a,key=self.save()
        self.assertEqual(key,self.save()[1])
        self.assertEqual(len(self.request("list")["items"]),1)
        v._CACHE.clear()
        with patch("dossier.run",side_effect=AssertionError),patch("socket.create_connection",side_effect=AssertionError):
            b=self.request("open",id=key)
        self.assertEqual(json.loads(b["document"]),json.loads(v.enc(a)))
        self.assertEqual(self.request("export",fingerprint=a["fingerprint"])["document"],b["document"])

    def test_compares_inputs_revisions_and_answers(self):
        a,k=self.save()
        b,m=self.save(stock_csv=CASE["stock_csv"].replace("21,7000","20.5,7000"),pe=12)
        diff=self.request("diff",before=k,after=m)
        self.assertTrue(diff["comparable"])
        self.assertTrue({"价格","输入 · pe","行情与资料版本"}<={x["field"] for x in diff["changes"]})
        self.assertNotEqual(a["fingerprint"],b["fingerprint"])

    def test_same_identity_required(self):
        k=self.save()[1]
        m=self.save(q="ABC.US")[1]
        with self.assertRaises(ValueError):
            self.request("diff",before=k,after=m)

    def test_file_tampering_is_isolated(self):
        a,k=self.save()
        a["markdown"]+="x"
        v.atomic(v.path(self.root,k),a)
        with self.assertRaises(ValueError):
            self.request("open",id=k)
        self.assertEqual(self.request("list")["damaged"],[k+".json"])
        with self.assertRaises(ValueError):
            self.request("open",id="../other")

    def test_forgery_and_confirmation(self):
        a=lab.handle("lab.study",CASE,self.root)
        with self.assertRaises(ValueError):
            self.request("save",fingerprint=a["fingerprint"])
        a["price"]=999
        with self.assertRaises(ValueError):
            v.remember(self.root,a)
        with self.assertRaises(ValueError):
            self.request("save",fingerprint="0"*64,confirmed=True)
        self.assertFalse((self.root/"local"/"records216").exists())

    def test_demo_isolated(self):
        r=lab.handle("lab.study",dict(demo=True),self.root)
        self.assertEqual(len(r["decision"]["brief"]),5)
        raw=self.request("export",demo=True,fingerprint=r["fingerprint"])["document"]
        self.assertEqual(json.loads(raw)["fingerprint"],r["fingerprint"])
        for action in ("list","save","diff","open"):
            with self.assertRaises(ValueError):
                self.request(action,demo=True,confirmed=True,fingerprint=r["fingerprint"])
        with self.assertRaises(ValueError):
            self.request("export",fingerprint=r["fingerprint"])

    def test_personal_ledger_can_be_reopened(self):
        a,k=self.save(record=True,confirmed=True)
        v._CACHE.clear()
        b=lab.handle("lab.saved",dict(fingerprint=a["fingerprint"],demo=False),self.root)
        self.assertEqual(b["fingerprint"],a["fingerprint"])
        self.assertTrue(b["recorded"])
        self.assertEqual(self.request("open",id=k)["report"]["receipt"],a["receipt"])

    def test_guide_downloads(self):
        src=Path(__file__).resolve().parents[2]/"examples"/"research"
        report,key=self.save(q="AAA.US",benchmark="MKT.US",sector="IND.US",day="",basis="raw",
            stock_csv=(src/"AAA.US.csv").read_text("utf8"),
            market_csv=(src/"MKT.US.csv").read_text("utf8"),
            sector_csv=(src/"IND.US.csv").read_text("utf8"))
        self.assertEqual(report["day"],"2026-12-11")
        self.assertEqual([v["count"] for v in report["checks"].values()],[238]*3)
        self.assertFalse(report["decision"]["executable"])

    def test_etf_and_korea_round_trip(self):
        for sym,asset in (("DRAM.US","etf"),("000660.KS","stock"),("2330.TW","stock"),("8035.T","stock")):
            a,k=self.save(q=sym,asset=asset,product="DRAM")
            v._CACHE.clear()
            x=self.request("open",id=k)["report"]
            self.assertEqual((x["symbol"],x["asset"]),(sym,asset))
            self.assertEqual(a["decision"],x["decision"])
            self.assertFalse(x["decision"]["executable"])
            self.assertEqual(len(x["decision"]["fields"]),15)


if __name__=="__main__":
    unittest.main()
