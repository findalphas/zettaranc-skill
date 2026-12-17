"""案例库行为和 CLI 端到端验收。只使用模拟日线。"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import casebook as cb

HERE = Path(__file__).resolve().parent
DATA = HERE.parent/"data"/"synthetic.csv"


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.store.cleanup)
        cls.file = Path(cls.store.name)/"demo.cases.json"
        cls.result = cb.demo(cls.file,"base")
        cls.book = cb.read_book(cls.file)
        cls.target = dict(cls.book["items"]["rise"]["points"][22],date="2026-06-10")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.out = self.root/"cases.json"
        self.entry = dict(id="x01",symbol="TEST.US",kind="EQUITY",currency="USD",
                          basis="raw",source="SYN",observed_at="2026-06-12T22:00:00Z",stock=str(DATA))

    def create(self,entries,prior=None,out=None):
        path = self.root/"input.json"
        path.write_bytes(cb.encoded(entries))
        return cb.build(path,out or self.out,prior=prior)

    def search(self,book=None,**overrides):
        options=dict(query=self.target,symbol="DEMO.US",kind="EQUITY",basis="raw",limit=2)
        options.update(overrides)
        return cb.search(book or self.book,**options)

    def test_older_features_require_new_book(self):
        prior = dict(self.book,version="1.4.0")
        sealed = cb.encoded(dict(book=prior,sha256=cb.sha(cb.encoded(prior))))
        path = self.root/"original.json"
        path.write_bytes(sealed)
        for fn in (lambda: cb.read_book(path), lambda: self.create([self.entry],path),
                   lambda: self.search(prior)):
            with self.assertRaisesRegex(ValueError, "案例库版本"):
                fn()
        self.assertEqual(path.read_bytes(),sealed)
        self.assertFalse(self.out.exists())

    def test_demo_reproducible(self):
        self.assertEqual(cb.demo(self.out,"base"),self.result)
        self.assertEqual(self.out.read_bytes(),self.file.read_bytes())
        self.assertEqual(self.result["cases"],325)

    def test_controls_and_failures(self):
        r = self.search()
        self.assertEqual(len(r["nearest"]),2)
        self.assertTrue({"未触发","退市截尾","信号失效","后续上涨"}<=set(r["controls"]))
        lost = r["controls"]["信号失效"]["outcome"]
        self.assertTrue(lost["terminal"]["event"].endswith("失效"))
        self.assertLess(lost["returns"]["20"],0)
        self.assertEqual(r["controls"]["未触发"]["state"]["signal"],None)

    def test_delisted(self):
        x = self.search()["controls"]["退市截尾"]
        self.assertEqual(x["id"],"old")
        self.assertEqual(x["outcome"]["bars"],2)
        self.assertTrue(all(v is None for v in x["outcome"]["returns"].values()))
        early = self.search(query=dict(self.target,date="2022-06-14"))["nearest"][0]
        self.assertIsNone(early["delisted"])
        self.assertEqual(early["outcome"]["window"],"观察中")

    def test_same_anchor_different_paths(self):
        results=[]
        for key in ("rise","fall"):
            item=self.book["items"][key]
            self.assertEqual(cb.distance(self.target,item["points"][22])[0],0)
            results.append(cb.outcome(item["points"],22,self.target["date"],False)["returns"]["20"])
        self.assertGreater(results[0],0)
        self.assertLess(results[1],0)

    def test_date_cutoff(self):
        target=dict(self.target,date="2024-06-14")
        r=self.search(query=target,limit=10)
        for x in r["nearest"]+list(r["controls"].values()):
            self.assertLess(x["date"],target["date"])
            self.assertLessEqual(x["outcome"]["through"],target["date"])
            self.assertTrue(all(y["date"]<=target["date"] for y in x["outcome"]["path"]+x["outcome"]["events"]))
        recent=next(x for x in r["nearest"] if x["id"]=="rise")
        self.assertIsNone(recent["outcome"]["returns"]["5"])

    def test_future_changes_do_not_rerank(self):
        altered=copy.deepcopy(self.book)
        for item in altered["items"].values():
            for x in item["points"]:
                if x["date"]>"2024-06-14":
                    x.update(close=900,stage="隔离",events=[])
                    x["features"]["j"]=999
        q=dict(self.target,date="2024-06-14")
        a,b=self.search(query=q),self.search(altered,query=q)
        for field in ("nearest","eligible","controls"):
            self.assertEqual(a[field],b[field])

    def test_strict_cutoff(self):
        target=dict(self.target,date="2024-06-13")
        x=self.search(query=target,strict_at="2024-06-13T22:00:00Z")
        self.assertEqual(x["candidate_ids"],1)
        self.assertTrue(all(t["id"]=="old" for t in x["nearest"]))
        with self.assertRaises(ValueError):
            self.search(strict_at="2025-02-01T22:00:00Z")

    def test_no_future_day_can_extend_visible_overlap(self):
        from datetime import date, timedelta
        import csv
        from quotes import available

        with DATA.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))

        def item(name, end, extra=()):
            last = date.fromisoformat(end)
            days = [last-timedelta(days=n) for n in range(160)
                    if available("US",last-timedelta(days=n))][:91][::-1]
            path = self.root/(name+".csv")
            with path.open("w",newline="",encoding="utf8") as f:
                out = csv.DictWriter(f,fieldnames=rows[0].keys())
                out.writeheader()
                for d,r in zip(days+list(extra),rows):
                    out.writerow(dict(r,date=str(d)))
            return cb.ingest(dict(self.entry,id=name,symbol=name+".US",stock=path.name),
                             self.root,"base")

        a = item("AAA","2026-06-09")
        query = item("QQQ","2026-06-10")["points"][0]
        for independent in (False, True):
            for future in ([],["2026-06-11"],["2026-06-11","2026-06-12"]):
                b = item("BBB","2026-05-20",future)
                r = self.search(dict(profile="base",items={"AAA":a,"BBB":b}), query=query,
                                independent=independent)
                self.assertEqual([(x["id"],x["outcome"]["through"]) for x in r["nearest"]],
                                 [("AAA","2026-06-09"),("BBB","2026-05-20")])

    def test_overlap(self):
        for mode in (True,False):
            r=self.search(independent=mode,limit=20)
            selected=r["nearest"]+list(r["controls"].values())
            self.assertGreater(len(selected),1)
            for i,x in enumerate(selected):
                for y in selected[:i]:
                    if mode or x["id"]==y["id"]:
                        self.assertTrue(x["outcome"]["through"]<y["date"] or y["outcome"]["through"]<x["date"])

    def test_identity_and_scope(self):
        x=self.search(symbol="REUSE.US",exclude_id="rise")
        self.assertEqual(x["excluded"]["同一证券或同代码"],3)
        self.assertFalse(self.search(kind="ETF")["nearest"])
        self.assertFalse(self.search(symbol="0700.HK")["nearest"])
        self.assertFalse(self.search(basis="split")["nearest"])
        with self.assertRaises(ValueError): self.search(profile="volume")
        with self.assertRaises(ValueError): self.search(limit=0)

    def test_reused_ticker(self):
        self.assertEqual(self.book["items"]["old"]["meta"]["symbol"],self.book["items"]["new"]["meta"]["symbol"])
        with self.assertRaises(ValueError):
            self.create([self.entry,dict(self.entry,id="x02")])
        with self.assertRaises(ValueError):
            self.create([self.entry,self.entry])
        with self.assertRaises(ValueError):
            self.create([dict(self.entry,delisted="2026-06-11")])
        self.assertFalse(self.out.exists())

    def test_immutable_updates(self):
        self.create([self.entry])
        before=self.out.read_bytes()
        self.assertFalse(self.create([self.entry],prior=self.out)["changes"])
        fresh=dict(self.entry,observed_at="2026-06-13T22:00:00Z")
        with self.assertRaises(ValueError): self.create([fresh],prior=self.out)
        new=self.root/"second.json"
        self.assertEqual(self.create([fresh],prior=self.out,out=new)["changes"],{"x01":"更新"})
        with self.assertRaises(ValueError): self.create([self.entry],prior=new,out=self.root/"third.json")
        self.assertEqual(self.out.read_bytes(),before)

    def test_integrity(self):
        self.create([self.entry])
        raw=json.loads(self.out.read_bytes())
        raw["book"]["items"]["x01"]["points"][0]["close"]=500
        self.out.write_bytes(cb.encoded(raw))
        with self.assertRaises(ValueError): cb.read_book(self.out)
        with self.assertRaises(ValueError): self.create([dict(self.entry,currency="CNY")])

    def test_market_import(self):
        from datetime import date
        folder=self.root/"export"
        folder.mkdir()
        info=dict(symbol="EXAMPLE.US",kind="EQUITY",currency="USD",provider="模拟",
                  count=115,first="2026-01-05",last="2026-06-12")
        audit=dict(observed_at=self.entry["observed_at"],snapshot="test",basis="total",blocked=[],
                   series=dict(stock=info,market=dict(info,symbol="REF.US")),csv_sha256={})
        for role in ("stock","market"):
            (folder/(role+".csv")).write_bytes(DATA.read_bytes())
            audit["csv_sha256"][role]=cb.sha(DATA.read_bytes())
        f=folder/"audit.json"
        f.write_bytes(cb.encoded(audit))
        self.create([dict(id="x",export="export")])
        entry = dict(id="x",export="export")
        end = date(2026,6,10)
        cb.load_series(entry, self.root, end=end)
        pts=cb.read_book(self.out)["items"]["x"]["points"]
        self.assertEqual(cb.outcome(pts,0,"2026-06-12",False)["excess20"],0)
        (folder/"stock.csv").write_bytes(DATA.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"指纹"):
            cb.load_series(entry, self.root, end=end)
        with self.assertRaisesRegex(ValueError,"指纹"):
            self.create([dict(id="x",export="export")])
        audit["blocked"]=["数据陈旧"]
        f.write_bytes(cb.encoded(audit))
        with self.assertRaisesRegex(ValueError,"阻断"):
            self.create([dict(id="x",export="export")])

    def test_cli(self):
        py=[sys.executable,"-B","-X","utf8"]
        cmd=py+[str(HERE/"analyze.py"),str(DATA),"--as-of","2026-06-10","--symbol","DEMO.US",
                "--kind","EQUITY","--basis","raw","--casebook",str(self.file),"--case-limit","2"]
        r=json.loads(subprocess.check_output(cmd+["--format","json"]))["cross_cases"]
        self.assertEqual(len(r["nearest"]),2)
        self.assertIn("退市截尾",subprocess.check_output(cmd,encoding="utf8"))
        x=r["nearest"][0]
        detail=json.loads(subprocess.check_output(py+[str(HERE/"casebook.py"),"inspect",str(self.file),
                          "--id",x["id"],"--day",x["date"],"--as-of","2026-06-10"]))
        self.assertEqual(detail["state"],x["state"])
        self.assertEqual(detail["outcome"],x["outcome"])


if __name__=="__main__":
    unittest.main()
