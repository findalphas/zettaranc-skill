"""本地工作台端到端路由、图表和任务。仅使用随机端口的回环服务及临时项目。"""
from contextlib import redirect_stdout
from datetime import datetime
from http.client import HTTPConnection
from io import StringIO
import re
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE),str(BASE/"zettaranc-research"/"scripts")]
from casebook import sha
from portfolio import read, serialize
from tools.desk import archive, pools, preferences, server
import workflow


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        stop = patch("urllib.request.urlopen", side_effect=AssertionError("验收禁止联网"))
        stop.start()
        self.addCleanup(stop.stop)


class LoopbackTests(Fixture):
    def setUp(self):
        super().setUp()
        for name in ("tools/desk/index.html","tools/desk/app.js","docs/guide.md",
                     "docs/extra.md","local/starter/pages/p10.html","local/starter/atlas.html",
                     "local/starter/pages/20260819.html","local/starter/pages/originals.html",
                     "local/starter/index.html","local/workbench/preferences.json","private/sample.json"):
            file=self.root/name
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_bytes(name.encode())
        (self.root/"SHA256SUMS").write_text(sha(b"docs/guide.md")+"  docs/guide.md\n","utf8")
        self.app=server.LocalServer(self.root)
        self.addCleanup(self.app.server_close)
        loop=threading.Thread(target=self.app.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        loop.start()
        self.addCleanup(loop.join,3)
        self.addCleanup(self.app.shutdown)

    def request(self,path,*,body=None,headers=None):
        connection=HTTPConnection("127.0.0.1",self.app.server_port,timeout=8)
        try:
            if body is None:
                connection.request("GET",path,headers=headers or {})
            else:
                params={"Origin":self.app.url,"X-Desk-Key":self.app.secret,"Content-Type":"application/json"}
                params.update(headers or {})
                raw=body if isinstance(body,bytes) else json.dumps(body).encode()
                connection.request("POST",path,body=raw,headers=params)
            response=connection.getresponse()
            return response.status,response.headers,response.read()
        finally:
            connection.close()

    def test_loopback_and_static_resources(self):
        self.assertEqual(self.app.server_address,("127.0.0.1",self.app.server_port))
        self.assertGreater(self.app.server_port,0)
        self.assertEqual(self.app.entry,self.app.url+"/#start="+self.app.secret)
        for url,target in [("/","tools/desk/index.html"),("/desk/app.js","tools/desk/app.js"),
                           ("/docs/guide.md","docs/guide.md"),("/reader/index.html","local/starter/index.html"),
                           ("/reader/pages/p10.html","local/starter/pages/p10.html"),
                           ("/reader/pages/20260819.html","local/starter/pages/20260819.html"),
                           ("/reader/pages/originals.html","local/starter/pages/originals.html"),
                           ("/reader/atlas.html","local/starter/atlas.html")]:
            status,headers,body=self.request(url)
            self.assertEqual(status,200,url)
            self.assertEqual(body,target.encode())
            self.assertEqual(headers.get("Cache-Control"),"no-store")
            self.assertEqual(headers.get("Referrer-Policy"),"no-referrer")
            self.assertIn("frame-ancestors 'none'",headers.get("Content-Security-Policy"))
            if url=="/":
                self.assertNotIn("unsafe-inline",headers.get("Content-Security-Policy"))

    def test_page_allowlist_matches_assets_and_entry_point(self):
        desk = BASE / "tools" / "desk"
        assets = {p.name for p in desk.iterdir() if p.suffix in (".css", ".js")}
        links = re.findall(r'(?:src|href)="/desk/([^"]+)"', (desk / "index.html").read_text("utf8"))
        self.assertEqual(set(links), assets)
        self.assertEqual(len(links), len(assets))
        self.assertEqual(server.PAGES, assets)
        self.assertEqual(len(set(server.SERVICES.values())), len(server.SERVICES))
        for module in server.SERVICES.values():
            self.assertTrue((BASE / "zettaranc-research" / "scripts" / (module + ".py")).is_file())

    def test_research_routes_and_personal_boundary(self):
        for name in ("selection-timing.js","research-records.js","prospective-study.js","blind-study.js","sectors.js","research-panels.css"):
            self.assertIn(name,server.PAGES)
            self.assertTrue((BASE/"tools"/"desk"/name).is_file())
        code,_,body=self.request("/api/blind216.info",body={"demo":True})
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body)["market"],10)
        self.assertEqual(self.request("/api/records216.list",body={"demo":True})[0],400)
        self.assertEqual(self.request("/api/records216.list",body={"demo":False})[0],200)
        self.assertEqual(self.request("/api/records216.list",body={"demo":False},
                                     headers={"X-Desk-Key":"no"})[0],403)
        self.assertEqual(self.request("/api/factor216.run",body={"demo":True})[0],200)
        self.assertEqual(self.request("/local/records216/"+"0"*64+".json")[0],404)

    def test_personal_data_not_routed(self):
        for path in ("/local/workbench/preferences.json","/private/sample.json","/docs/extra.md",
                     "/reader/preferences.json","/desk/server.py","/api/desk.state"):
            self.assertEqual(self.request(path)[0],404,path)
        self.assertEqual(self.request("/",headers={"Host":"example.invalid"})[0],403)

    def test_session_boundary_and_mode(self):
        body=dict(demo=True)
        route="/api/desk.state"
        for rejected in ({"X-Desk-Key":""},{"Origin":"https://example.invalid"},{"Host":"localhost"}):
            self.assertEqual(self.request(route,body=body,headers=rejected)[0],403)
        for malformed in ({},{"demo":1},{"demo":None},{"demo":"False"}):
            self.assertEqual(self.request(route,body=malformed)[0],400)
        status,headers,raw=self.request(route,body=body)
        self.assertEqual(status,200)
        self.assertEqual(headers.get_content_type(),"application/json")
        self.assertEqual(json.loads(raw)["archives"],[])

    def test_invalid_requests_do_not_save(self):
        path="/api/settings.save"
        before=(self.root/"local/workbench/preferences.json").read_bytes()
        for raw in (b'{"demo":false,"demo":true}',b'{"demo":false,"test":NaN}',b'{',b'\xff'):
            self.assertEqual(self.request(path,body=raw)[0],400)
        self.assertEqual(self.request(path,body=b"",headers={"Content-Length":"0"})[0],413)
        self.assertEqual(self.request(path,body={},headers={"Content-Type":"text/plain"})[0],400)
        self.assertEqual((self.root/"local/workbench/preferences.json").read_bytes(),before)

    def test_pool_dispatch_and_mode_isolation(self):
        inp=dict(demo=False,text="AAA.US",name="临时股票池",basis="raw")
        self.assertEqual(self.request("/api/pool.save",body=inp)[0],200)
        for demo,count in [(False,1),(True,0)]:
            result=self.request("/api/pool.list",body=dict(demo=demo))
            self.assertEqual(result[0],200)
            self.assertEqual(len(json.loads(result[2])["pools"]),count)
        self.assertEqual(self.request("/api/unknown.action",body={"demo":True})[0],400)

    def test_retry_browser_reserved_port(self):
        bind=server.LocalServer.server_bind
        ports=[]
        def reserved_first(app):
            bind(app)
            ports.append(app.server_port)
            app.server_port=6697 if len(ports)==1 else app.server_port
        with patch.object(server.LocalServer,"server_bind",reserved_first):
            with server.LocalServer(self.root) as app:
                self.assertGreaterEqual(len(ports),2)
                self.assertNotIn(app.server_port,server.BROWSER_RESERVED)
                self.assertEqual(app.server_port,app.socket.getsockname()[1])

    def test_macro_assets_and_session_boundary(self):
        for name in ("macro.js","macro.css","report-tools.js"):
            path=self.root/"tools"/"desk"/name
            path.write_bytes((BASE/"tools"/"desk"/name).read_bytes())
            code,headers,raw=self.request("/desk/"+name)
            self.assertEqual(code,200)
            self.assertEqual(headers.get_content_type(),"text/css" if name.endswith(".css") else "text/javascript")
            self.assertEqual(raw,path.read_bytes())
        query=dict(demo=True,q="GLOBAL")
        self.assertEqual(self.request("/api/macro.run",body=query,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/macro.run",body=dict(query,demo=False))[0],400)
        self.assertEqual(self.request("/api/macro.list",body=dict(demo=False))[0],200)
        self.assertFalse((self.root/"local/quality").exists())

    def test_macro_verify_mode_and_tampering(self):
        code,_,raw=self.request("/api/macro.run",body=dict(demo=True,q="GLOBAL"))
        self.assertEqual(code,200)
        result=json.loads(raw)
        self.assertEqual(result["first"]["status"],"偏支持")
        self.assertEqual(result["latest"]["status"],"方向冲突")
        req=dict(demo=True,report_text=result["json_text"])
        code,_,raw=self.request("/api/macro.verify",body=req)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["fingerprint"],result["fingerprint"])
        self.assertEqual(self.request("/api/macro.verify",body=dict(req,demo=False))[0],400)
        report=json.loads(req["report_text"])
        report["latest"]["status"]="偏支持"
        req["report_text"]=json.dumps(report)
        self.assertEqual(self.request("/api/macro.verify",body=req)[0],400)

    def test_macro_strict_at_collection_delay(self):
        query=dict(demo=True,q="GLOBAL",day="2026-06-12",at="2026-06-12T22:15:00+08:00")
        for strict,status in [(True,"偏支持"),(False,"方向冲突")]:
            code,_,raw=self.request("/api/macro.run",body=dict(query,strict=strict))
            self.assertEqual(code,200)
            report=json.loads(raw)
            self.assertEqual(report["latest"]["status"],status)
            self.assertEqual(report["history"][-1]["latest"],status)
            self.assertEqual("信用" in report["revisions"],not strict)

    def test_macro_quality_roundtrip(self):
        dataset=(BASE/"zettaranc-research/data/macro-demo.json").read_text("utf8")
        body=dict(demo=False,dataset_text=dataset)
        code,_,raw=self.request("/api/quality.preview",body=body)
        self.assertEqual(code,200)
        body.update(confirmed=True,token=json.loads(raw)["token"])
        code,_,raw=self.request("/api/quality.save",body=body)
        self.assertEqual(code,200)
        query=dict(demo=False,q="GLOBAL",day="2026-06-12",at="2026-06-12T21:00:00+08:00",
                   revision=json.loads(raw)["revision"])
        code,_,raw=self.request("/api/quality.view",body=query)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["panel"],"GLOBAL")
        code,_,raw=self.request("/api/macro.run",body=query)
        self.assertEqual(code,200)
        study=json.loads(raw)
        self.assertEqual(study["latest"]["status"],"偏支持")
        self.assertEqual(study["revision"],query["revision"])
        self.assertFalse(study["demo"])
        req=dict(demo=False,report_text=study["json_text"])
        self.assertEqual(self.request("/api/macro.verify",body=req)[0],200)
        self.assertEqual(self.request("/api/macro.verify",body=dict(req,demo=True))[0],400)

    def journal(self, action, data, expected=200):
        code, _, raw = self.request("/api/journal." + action, body=data)
        self.assertEqual(code, expected, raw[:180])
        return json.loads(raw)

    def journal_input(self):
        stamp = "2025-03-14T16:30:00+08:00"
        payload = dict(decided=stamp, title="测试回踩", symbol="900091.SH", rule="B1 · 演示规则",
                       environment="弱势", judgment="等待确认", assumption="支撑成立", observe="收盘位置",
                       counter="领涨减少", invalidation="跌破前低", plan="只观察",
                       evidence=[dict(kind="manual", title="当时观察", source="本机模拟",
                                      known=stamp, text="逐笔测试材料")])
        return dict(demo=False, kind="decision", expected="", id="LOCAL-01", payload=payload)

    def journal_append(self, data):
        preview = self.journal("preview", data)
        return self.journal("save", dict(data, token=preview["token"], confirmed=True))

    def test_journal_public_assets_and_auth(self):
        for name in ("journal.css", "journal.js"):
            path = self.root/"tools"/"desk"/name
            path.write_bytes((BASE/"tools/desk"/name).read_bytes())
            code, headers, raw = self.request("/desk/" + name)
            self.assertEqual(code, 200)
            self.assertEqual(headers.get_content_type(), "text/css" if name.endswith(".css") else "text/javascript")
            self.assertEqual(raw, path.read_bytes())
        for action in ("list", "run", "preview", "save", "verify"):
            code, _, _ = self.request("/api/journal." + action, body=dict(demo=True), headers={"X-Desk-Key":""})
            self.assertEqual(code, 403)
            self.journal(action, {}, 400)
        self.journal("delete", dict(demo=False, id="LOCAL-01"), 400)
        self.journal("run", dict(demo=False, id="../local"), 400)

    def test_journal_read_only_demo(self):
        data = dict(self.journal_input(), demo=True)
        self.journal("preview", data, 400)
        self.journal("save", dict(data, token="", confirmed=True), 400)
        self.assertEqual(self.journal("list", dict(demo=False))["items"], [])
        listed = self.journal("list", dict(demo=True))
        self.assertEqual(listed["summary"]["failed"], 1)
        self.assertEqual(listed["summary"]["proposals"], 1)
        self.assertEqual(listed["summary"]["causes"]["judgment"], 1)
        self.assertFalse((self.root/"local/journal").exists())

    def test_journal_time_restore_and_experiment(self):
        args = dict(demo=True, id="FAIL-01")
        r = self.journal("run", args)
        first, review, experiment = r["events"]
        self.assertEqual(experiment["payload"]["scope"], "experiment")
        self.assertEqual(experiment["payload"]["review_hash"], review["sha256"])
        then = self.journal("run", dict(args, at=first["recorded"]))
        self.assertEqual(then["item"]["status"], "open")
        self.assertEqual(then["events"], [first])
        self.assertNotIn(review["payload"]["outcome"], then["json_text"])
        self.assertEqual(then["head"], first["sha256"])
        before = self.journal("run", dict(args, at=review["recorded"]))
        self.assertEqual(before["events"], [first,review])
        self.assertEqual(before["item"]["status"], "failed")
        self.assertEqual(before["item"]["proposal_count"], 0)
        self.assertNotIn(experiment["payload"]["change"], before["json_text"])

    def test_journal_verify_rejects_tamper_and_wrong_mode(self):
        report = self.journal("run", dict(demo=True, id="FAIL-01"))
        data = dict(demo=True, report_text=report["json_text"])
        result = self.journal("verify", data)
        self.assertTrue(result["verified"])
        self.assertEqual(result["head"], report["head"])
        self.journal("verify", dict(data, demo=False), 400)
        tampered = json.loads(report["json_text"])
        tampered["events"][0]["payload"]["judgment"] += "调整"
        self.journal("verify", dict(data, report_text=json.dumps(tampered, ensure_ascii=False)), 400)

    def test_journal_preview_save_confirmation_and_no_overwrite(self):
        data = self.journal_input()
        preview = self.journal("preview", data)
        self.assertFalse((self.root/"local/journal").exists())
        request = dict(data, token=preview["token"])
        self.journal("save", request, 400)
        changed = dict(data["payload"], judgment="改变判断")
        self.journal("save", dict(request, confirmed=True, payload=changed), 400)
        saved = self.journal("save", dict(request, confirmed=True))
        self.assertEqual(saved["seq"], 1)
        self.journal("save", dict(request, confirmed=True), 400)
        self.journal("preview", dict(data, expected=saved["head"]), 400)
        self.assertEqual(self.request("/local/journal/LOCAL-01.json")[0], 404)
        self.assertEqual(self.request("/private/journal/append.lock")[0], 404)
        personal = self.journal("run", dict(demo=False, id=data["id"]))
        self.assertEqual(personal["head"], saved["head"])
        self.assertEqual(personal["events"][0]["payload"], preview["payload"])
        self.journal("run", dict(demo=True, id=data["id"]), 400)

    def test_journal_append_review_and_proposal(self):
        data = self.journal_input()
        saved = self.journal_append(data)
        query = dict(demo=False, id=data["id"])
        first = self.journal("run", query)
        def now():
            return datetime.now().astimezone().isoformat()
        suggestion = dict(change="补充量能", rationale="量能不支持", test="留出独立样本", reject="相对表现未提升")
        self.journal("preview", dict(query, kind="proposal", expected=saved["head"],
                                     payload=dict(suggestion, proposed=now())), 400)
        review = dict(reviewed=now(), status="failed", primary="execution", execution="提前",
                      deviation="未等收盘", outcome="不符合", judgment_effect="支撑未失效",
                      execution_effect="过早", environment_effect="指数回落", evidence=data["payload"]["evidence"],
                      returns=dict(planned=3, actual=-2, benchmark=-1))
        updated = self.journal_append(dict(query, kind="review", expected=saved["head"], payload=review))
        last = self.journal_append(dict(query, kind="proposal", expected=updated["head"],
                                        payload=dict(suggestion, proposed=now())))
        self.assertEqual(last["seq"], 3)
        result = self.journal("run", query)
        self.assertEqual(result["events"][0], first["events"][0])
        self.assertEqual(result["events"][1]["payload"]["attribution"],
                         dict(judgment=4, execution=-5, environment=-1, actual=-2))
        self.assertEqual(result["events"][2]["payload"]["review_hash"], updated["head"])
        self.assertTrue(self.journal("verify", dict(demo=False, report_text=first["json_text"]))["verified"])

    def test_journal_bad_file_excluded_from_summary(self):
        data = self.journal_input()
        self.journal_append(data)
        (self.root/"local/journal/BAD-02.json").write_bytes(b"{}")
        listed = self.journal("list", dict(demo=False))
        self.assertEqual(listed["summary"]["total"], 1)
        self.assertEqual(listed["items"][0]["id"], data["id"])
        self.assertEqual(listed["errors"][0]["id"], "BAD-02")
        self.journal("run", dict(demo=False, id="BAD-02"), 400)

    def comparison(self, **options):
        query = dict(demo=True, q="900091.SH", benchmark="900099.SH", sector="900098.SH", product="DRAM",
                     cost_bps=25, budget_bps=100, stress_pct=8, day="2026-06-12", at="2026-06-12T23:00:00+08:00")
        query.update(options)
        code, _, raw = self.request("/api/compare.run", body=query)
        self.assertEqual(code, 200, raw[:240])
        return json.loads(raw)

    def test_compare_routes_and_template(self):
        for name in ("compare.js", "compare.css"):
            path = self.root/"tools/desk"/name
            path.write_bytes((BASE/"tools/desk"/name).read_bytes())
            code, headers, raw = self.request("/desk/"+name)
            self.assertEqual(code, 200)
            self.assertEqual(headers.get_content_type(), "text/javascript" if name.endswith(".js") else "text/css")
            self.assertEqual(raw, path.read_bytes())
        rel = "zettaranc-research/data/compare-demo.json"
        path = self.root/rel
        path.parent.mkdir(parents=True)
        path.write_bytes((BASE/rel).read_bytes())
        self.assertEqual(self.request("/"+rel)[0], 404)
        self.app.public.add(rel)
        self.assertEqual(self.request("/"+rel)[2], path.read_bytes())
        self.assertEqual(self.request("/api/compare.run", body=dict(demo=True), headers={"X-Desk-Key": ""})[0], 403)
        self.assertEqual(self.request("/api/compare.save", body=dict(demo=True))[0], 400)
        self.assertEqual(self.request("/api/compare.list", body=dict(demo=False))[0], 200)
        self.assertFalse((self.root/"local/quality").exists())

    def test_compare_cards_and_conflicts(self):
        r = self.comparison()
        self.assertEqual(r["schema"], "compare-1")
        self.assertEqual([c["key"] for c in r["cards"] if c["family"] == "proxy"], ["z"])
        self.assertEqual(len([c for c in r["cards"] if c["family"] == "external"]), 6)
        self.assertEqual(sum(r["counts"].values()), 7)
        self.assertEqual({c["envelope_hash"] for c in r["cards"]}, {r["envelope_hash"]})
        self.assertEqual(len({(p["left"], p["right"]) for p in r["pairs"]}), 21)
        self.assertTrue(r["conflicts"])
        self.assertEqual(r["conflicts"], [p for p in r["pairs"] if p["relation"] == "conflict"])
        refs = {c["key"]: set(c["refs"]) for c in r["cards"]}
        for p in r["pairs"]:
            self.assertEqual(p["shared"], len(refs[p["left"]] & refs[p["right"]]))
            self.assertTrue(p["reason"] and p["check"])

    def test_compare_parameters_and_refusal(self):
        r = self.comparison(cost_bps=60, budget_bps=200, stress_pct=9.4)
        self.assertAlmostEqual(r["risk"]["ceiling"], .2)
        p = r["performance"]
        self.assertEqual(p["n"], 20)
        self.assertAlmostEqual(p["excess"], p["gross"] - p["benchmark"] - .006)
        for bad in (dict(benchmark="900091.SH"), dict(cost_bps=True), dict(stress_pct=0),
                    dict(budget_bps=10001), dict(weights={"growth": 1}), dict(product="unknown")):
            with self.subTest(bad=bad):
                self.assertEqual(self.request("/api/compare.run", body=dict(bad, demo=True))[0], 400)
        self.assertFalse((self.root/"local/quality").exists())

    def test_compare_presets_and_disclosure(self):
        early = self.comparison(at="2026-06-12T16:00:00+08:00")
        regular = self.comparison()
        strict = self.comparison(strict=True)
        self.assertFalse(strict["reading"])
        self.assertNotEqual(regular["evidence_hash"], early["evidence_hash"])
        self.assertNotEqual(regular["evidence_hash"], strict["evidence_hash"])
        for result in (early, strict):
            at = datetime.fromisoformat(result["at"])
            for e in result["evidence"]:
                self.assertLessEqual(datetime.fromisoformat(e["known"].replace("Z", "+00:00")), at)
                if result["strict"]:
                    self.assertLessEqual(datetime.fromisoformat(e["collected"].replace("Z", "+00:00")), at)
        pull = self.comparison(q="900092.SH")
        self.assertEqual(pull["identity"]["symbol"], "900092.SH")
        self.assertGreaterEqual(pull["counts"]["insufficient"], 4)
        self.assertEqual({p["relation"] for p in pull["pairs"] if "growth" in (p["left"], p["right"])}, {"missing"})

    def test_compare_export_verify_and_tampering(self):
        r = self.comparison()
        request = dict(demo=True, report_text=r["json_text"])
        code, _, raw = self.request("/api/compare.verify", body=request)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["fingerprint"], r["fingerprint"])
        self.assertEqual(self.request("/api/compare.verify", body=dict(request, demo=False))[0], 400)
        changed = json.loads(request["report_text"])
        changed["cards"][0]["family"] = "external"
        changed["conflicts"] = []
        request["report_text"] = json.dumps(changed, ensure_ascii=False)
        self.assertEqual(self.request("/api/compare.verify", body=request)[0], 400)

    def test_compare_personal_batch(self):
        raw_data = (BASE/"zettaranc-research/data/compare-demo.json").read_text("utf8")
        req = dict(demo=False, dataset_text=raw_data)
        code, _, raw = self.request("/api/quality.preview", body=req)
        self.assertEqual(code, 200)
        req.update(confirmed=True, token=json.loads(raw)["token"])
        with patch("quality.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat("2026-07-01T00:00:00+00:00")
            code, _, raw = self.request("/api/quality.save", body=req)
        self.assertEqual(code, 200)
        revision = json.loads(raw)["revision"]
        code, _, raw = self.request("/api/compare.list", body=dict(demo=False, vintage="2026-06-30T23:59:59Z"))
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(raw)["revisions"])
        result = self.comparison(demo=False, revision=revision)
        self.assertEqual(result["revision"], revision)
        req = dict(demo=False, report_text=result["json_text"])
        self.assertEqual(self.request("/api/compare.verify", body=req)[0], 200)
        self.assertEqual(self.request("/api/compare.verify", body=dict(req, demo=True))[0], 400)
        self.assertEqual(self.request("/local/quality/"+revision+".json")[0], 404)

    def test_monitor_routes_and_permissions(self):
        for name in ("monitor.css","monitor.js"):
            path=self.root/"tools/desk"/name
            path.write_bytes((BASE/"tools/desk"/name).read_bytes())
            code,headers,raw=self.request("/desk/"+name)
            self.assertEqual(code,200)
            self.assertEqual(headers.get_content_type(),"text/css" if name.endswith(".css") else "text/javascript")
            self.assertEqual(raw,path.read_bytes())
        body=dict(demo=True,q="WATCH")
        self.assertEqual(self.request("/api/monitor.run",body=body,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/monitor.run",body=dict(body,demo=False))[0],400)
        self.assertEqual(self.request("/api/monitor.run",body=dict(body,cost_bps=0))[0],400)
        self.assertEqual(self.request("/api/monitor.save",body=body)[0],400)
        self.assertEqual(self.request("/api/monitor.list",body=dict(demo=False))[0],200)
        self.assertFalse((self.root/"local/quality").exists())

    def test_monitor_export_and_verification(self):
        code,_,raw=self.request("/api/monitor.run",body=dict(demo=True,q="WATCH"))
        self.assertEqual(code,200)
        result=json.loads(raw)
        self.assertEqual(result["schema"],"monitor-1")
        self.assertEqual({w["horizon"] for w in result["windows"]},{5,10,20,60})
        self.assertTrue(result["summary"]["failures"])
        self.assertTrue(any(g["state"]=="alert" and g["high"]<=-result["plan"]["decay"]
                            and g["control_recent"]["n"] for g in result["groups"]))
        req=dict(demo=True,report_text=result["json_text"])
        code,_,raw=self.request("/api/monitor.verify",body=req)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["fingerprint"],result["fingerprint"])
        self.assertEqual(self.request("/api/monitor.verify",body=dict(req,demo=False))[0],400)
        changed=json.loads(req["report_text"])
        changed["windows"].pop()
        req["report_text"]=json.dumps(changed,ensure_ascii=False)
        self.assertEqual(self.request("/api/monitor.verify",body=req)[0],400)

    def test_monitor_presets_and_cutoff(self):
        def run(day,strict=False):
            req=dict(demo=True,q="WATCH",day=day,at=day+"T23:00:00+08:00",strict=strict)
            code,_,raw=self.request("/api/monitor.run",body=req)
            self.assertEqual(code,200)
            return json.loads(raw)
        early=run("2026-01-30")
        self.assertEqual({w["period"] for w in early["windows"]},{"reference"})
        self.assertEqual(early["summary"]["alerts"],0)
        regular=run("2026-05-29")
        strict=run("2026-05-29",True)
        self.assertGreater(strict["summary"]["counts"]["missing"],regular["summary"]["counts"]["missing"])
        self.assertFalse(strict["reading"])

    def test_monitor_personal_replay_and_frozen_plan(self):
        dataset=(BASE/"zettaranc-research/data/monitor-demo.json").read_text("utf8")
        req=dict(demo=False,dataset_text=dataset)
        code,_,raw=self.request("/api/quality.preview",body=req)
        self.assertEqual(code,200)
        req.update(confirmed=True,token=json.loads(raw)["token"])
        with patch("quality.datetime",wraps=datetime) as clock:
            clock.now.return_value=datetime.fromisoformat("2026-07-01T00:00:00+00:00")
            code,_,raw=self.request("/api/quality.save",body=req)
        self.assertEqual(code,200)
        query=dict(demo=False,q="WATCH",day="2026-06-12",at="2026-06-12T23:00:00+08:00",
                   revision=json.loads(raw)["revision"])
        code,_,raw=self.request("/api/quality.view",body=query)
        self.assertEqual(code,200)
        view=json.loads(raw)
        self.assertEqual(view["monitor"],"WATCH")
        self.assertIn("WATCH",view["monitors"])
        self.assertEqual({r["kind"] for r in view["records"]},{"monitor","observation","trackbar"})
        changed=json.loads(dataset)
        next(row for row in changed["records"] if row["kind"]=="monitor")["cost_bps"]+=1
        self.assertEqual(self.request("/api/quality.preview",body=dict(
            demo=False,dataset_text=json.dumps(changed,ensure_ascii=False)))[0],400)
        code,_,raw=self.request("/api/monitor.run",body=query)
        self.assertEqual(code,200)
        result=json.loads(raw)
        self.assertEqual(result["revision"],query["revision"])
        self.assertEqual(result["registration"]["mode"],"replay")
        self.assertEqual(result["summary"]["alerts"],0)
        req=dict(demo=False,report_text=result["json_text"])
        self.assertEqual(self.request("/api/monitor.verify",body=req)[0],200)
        self.assertEqual(self.request("/api/monitor.verify",body=dict(req,demo=True))[0],400)

    def test_allocation_assets_and_permissions(self):
        for name in ("allocation.js","allocation.css"):
            path=self.root/"tools"/"desk"/name
            path.write_bytes((BASE/"tools"/"desk"/name).read_bytes())
            code,headers,raw=self.request("/desk/"+name)
            self.assertEqual(code,200)
            self.assertEqual(headers.get_content_type(),"text/css" if name.endswith(".css") else "text/javascript")
            self.assertEqual(raw,path.read_bytes())
        query=dict(demo=True,q="SIMBOOK")
        self.assertEqual(self.request("/api/allocation.run",body=query,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/allocation.run",body=dict(query,demo=False))[0],400)
        self.assertEqual(self.request("/api/allocation.list",body=dict(demo=False))[0],200)
        self.assertFalse((self.root/"local/quality").exists())

    def test_allocation_export_and_integrity(self):
        code,_,raw=self.request("/api/allocation.run",body=dict(demo=True,q="SIMBOOK"))
        self.assertEqual(code,200)
        result=json.loads(raw)
        b=result["book"]
        self.assertEqual(b["reconciliation"],"matched")
        self.assertEqual(b["attribution"]["residual"],0)
        self.assertEqual(b["attribution"]["total"],b["pnl"])
        self.assertGreater(result["risk"]["overlap"],0)
        req=dict(demo=True,report_text=result["json_text"])
        code,_,raw=self.request("/api/allocation.verify",body=req)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["fingerprint"],result["fingerprint"])
        self.assertEqual(self.request("/api/allocation.verify",body=dict(req,demo=False))[0],400)
        edited=json.loads(req["report_text"])
        edited["book"]["history"][-1]["nav"]=0
        req["report_text"]=json.dumps(edited)
        self.assertEqual(self.request("/api/allocation.verify",body=req)[0],400)

    def test_allocation_correction_and_strict_time(self):
        for day,hour,strict,complete in [("11","23:00",False,False),("12","20:30",False,False),
                                          ("12","21:15",True,False),("12","21:15",False,True)]:
            with self.subTest(day=day,hour=hour,strict=strict):
                date="2026-06-"+day
                query=dict(demo=True,q="SIMBOOK",day=date,at=date+"T"+hour+":00+08:00",strict=strict)
                code,_,raw=self.request("/api/allocation.run",body=query)
                self.assertEqual(code,200)
                book=json.loads(raw)["book"]
                self.assertEqual(book["reconciliation"],"mismatch" if day=="11" else "matched")
                self.assertEqual(book["attribution"] is not None,complete)
                self.assertEqual(book["coverage"]==1,complete)

    def test_allocation_quality_and_personal_restore(self):
        dataset=(BASE/"zettaranc-research/data/allocation-demo.json").read_text("utf8")
        req=dict(demo=False,dataset_text=dataset)
        code,_,raw=self.request("/api/quality.preview",body=req)
        self.assertEqual(code,200)
        req.update(confirmed=True,token=json.loads(raw)["token"])
        code,_,raw=self.request("/api/quality.save",body=req)
        self.assertEqual(code,200)
        query=dict(demo=False,q="SIMBOOK",day="2026-06-12",at="2026-06-12T23:00:00+08:00",
                   revision=json.loads(raw)["revision"])
        code,_,raw=self.request("/api/quality.view",body=query)
        self.assertEqual(code,200)
        view=json.loads(raw)
        self.assertEqual(view["account"],"SIMBOOK")
        self.assertIn("SIMBOOK",view["accounts"])
        self.assertEqual({r["kind"] for r in view["records"]},{"account"})
        code,_,raw=self.request("/api/allocation.run",body=query)
        self.assertEqual(code,200)
        study=json.loads(raw)
        self.assertEqual(study["revision"],query["revision"])
        self.assertFalse(study["demo"])
        req=dict(demo=False,report_text=study["json_text"])
        self.assertEqual(self.request("/api/allocation.verify",body=req)[0],200)
        self.assertEqual(self.request("/api/allocation.verify",body=dict(req,demo=True))[0],400)

    def test_structure_report_and_isolation(self):
        query=dict(demo=True,q="PEAK.US",benchmark="MKT.US")
        code,_,raw=self.request("/api/structure.run",body=query)
        self.assertEqual(code,200)
        result=json.loads(raw)
        self.assertEqual(result["phase"]["pattern"],"假突破")
        req=dict(demo=True,report_text=result["json_text"])
        self.assertEqual(self.request("/api/structure.verify",body=req)[0],200)
        self.assertEqual(self.request("/api/structure.verify",body=dict(req,demo=False))[0],400)
        self.assertEqual(self.request("/api/structure.run",body=query,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/structure.list",body=dict(demo=False))[0],200)
        self.assertEqual(self.request("/api/structure.run",body=dict(query,demo=False))[0],400)
        self.assertFalse((self.root/"local/quality").exists())

    def test_structure_earlier_turn(self):
        query=dict(demo=True,q="WAVE",day="2026-06-11")
        code,_,raw=self.request("/api/structure.run",body=query)
        self.assertEqual(code,200)
        r=json.loads(raw)
        self.assertEqual(r["phase"]["stage"],"洗盘")
        self.assertEqual(r["history"][-1]["date"],"2026-06-11")
        self.assertNotIn("洗盘转弱",r["markdown"])

    def test_event_replay_and_mode_boundary(self):
        query=dict(demo=True,q="NOVA.US",benchmark="BASE.US")
        code,_,data=self.request("/api/events.run",body=query)
        self.assertEqual(code,200)
        result=json.loads(data)
        self.assertEqual(result["counts"]["events"],6)
        self.assertEqual(json.loads(result["json_text"])["fingerprint"],result["fingerprint"])
        body=dict(demo=True,report_text=result["json_text"])
        verified=self.request("/api/events.verify",body=body)
        self.assertEqual(verified[0],200)
        self.assertTrue(json.loads(verified[2])["verified"])
        self.assertEqual(self.request("/api/events.verify",body=dict(body,demo=False))[0],400)
        self.assertEqual(self.request("/api/events.run",body=query,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/events.run",body=dict(query,demo=False))[0],400)
        self.assertFalse((self.root/"local/quality").exists())

    def test_event_history_cutoff(self):
        query=dict(demo=True,q="NOVA.US",strict=True,day="2026-06-03",at="2026-06-04T04:20:00+08:00")
        code,_,data=self.request("/api/events.run",body=query)
        self.assertEqual(code,200)
        study=json.loads(data)
        self.assertEqual(study["pending"],["E1"])
        self.assertNotIn("E1",[i["event"] for i in study["events"]])
        self.assertEqual(self.request("/api/events.list",body={"demo":False})[0],200)
        self.assertEqual(self.request("/api/events.save",body=query)[0],400)

    def test_supply_personal_isolation_and_report(self):
        q=dict(demo=True,q="DRAM.US",product="DRAM")
        code,_,data=self.request("/api/supply.run",body=q)
        self.assertEqual(code,200)
        r=json.loads(data)
        self.assertEqual(r["identity"]["asset"],"etf")
        self.assertAlmostEqual(r["coverage"],.825)
        payload=dict(demo=True,report_text=r["json_text"])
        self.assertEqual(self.request("/api/supply.verify",body=payload)[0],200)
        self.assertEqual(self.request("/api/supply.verify",body=dict(payload,demo=False))[0],400)
        self.assertEqual(self.request("/api/supply.run",body=q,headers={"X-Desk-Key":""})[0],403)
        self.assertEqual(self.request("/api/supply.run",body=dict(q,demo=False))[0],400)
        self.assertFalse((self.root/"local/quality").exists())

    def test_valuation_routes_and_replay(self):
        q = dict(demo=True, q="CYCLE")
        status, _, data = self.request("/api/valuation.run",body=q)
        self.assertEqual(status, 200)
        result=json.loads(data)
        self.assertAlmostEqual(result["price"],18)
        self.assertIsNone(result["metrics"]["pe"]["value"])
        req=dict(demo=True,report_text=result["json_text"])
        code,_,response=self.request("/api/valuation.verify",body=req)
        self.assertEqual(code,200)
        self.assertTrue(json.loads(response)["verified"])
        for mode in (False,None):
            self.assertEqual(self.request("/api/valuation.verify",body=dict(req,demo=mode))[0],400)
        self.assertEqual(self.request("/api/valuation.run",body=dict(q,demo=False))[0],400)
        self.assertEqual(self.request("/api/valuation.run",body=q,headers={"X-Desk-Key":""})[0],403)
        self.assertFalse((self.root/"local/quality").exists())

    def test_vault_personal_only_and_no_static_route(self):
        path="/api/vault.status"
        self.assertEqual(self.request(path,body={"demo":True})[0],400)
        self.assertEqual(self.request(path,body={"demo":False},headers={"X-Desk-Key":""})[0],403)
        with patch.object(server.source_archive,"status",return_value={"state":"missing"}) as check:
            status,_,data=self.request(path,body={"demo":False})
            self.assertEqual((status,json.loads(data)),(200,{"state":"missing"}))
            check.assert_called_once_with(self.root)
        for op in ("open","migrate","restore","backup"):
            self.assertEqual(self.request("/api/vault."+op,body={"demo":False})[0],400)
        for url in ("/source-media/index.html","/private/archive.json","/../zettaranc-archive/SHA256SUMS"):
            self.assertNotEqual(self.request(url)[0],200)

    def test_shutdown_requires_confirmation(self):
        path="/api/system.stop"
        self.assertEqual(self.request(path,body={"demo":False})[0],400)
        self.assertFalse(self.app.stopped.is_set())
        response=self.request(path,body={"demo":False,"confirmed":True})
        self.assertEqual(response[0],200)
        self.assertTrue(json.loads(response[2])["closed"])
        self.assertTrue(self.app.stopped.wait(2))


class ArchiveTests(Fixture):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.source=Path(tmp.name)/"five-days"
        with patch("urllib.request.urlopen",side_effect=AssertionError("禁止联网")):
            workflow.demo(cls.source)

    def setUp(self):
        super().setUp()
        self.demo=archive.starter(self.root)
        shutil.copytree(self.source,self.demo)

    def query(self,action,**params):
        args=dict(demo=True,archive="demo",name="2026-06-12")
        return archive.handle("desk."+action,dict(args,**params),self.root)

    def rewrite(self,day,obj):
        data=serialize(obj)
        (self.demo/day/"report.json").write_bytes(data)
        (self.demo/day/"digest").write_text(sha(data),"ascii")

    def test_report_navigation_and_cutoff(self):
        current=self.query("state",day="2026-06-10")
        self.assertEqual(current["report"]["as_of"],"2026-06-10")
        self.assertEqual([h["day"] for h in current["history"]],["2026-06-10","2026-06-09","2026-06-08"])
        self.assertEqual(self.query("state",demo=False)["archives"],[])
        with self.assertRaises(ValueError):
            self.query("report",demo=False)
        for name in ("week-2026-06-12","month-2026-06-12"):
            self.assertEqual(self.query("verify",name=name)["days"],5)
            self.assertTrue(self.query("report",name=name)["text"])
        with self.assertRaises(ValueError):
            self.query("period",day="2026-06-12",frequency="month")

    def test_shared_archive_separates_cli_demo(self):
        shutil.copytree(self.source,self.root/"local/review/demo20")
        current=self.query("state")
        match=next(x for x in current["archives"] if x["name"]=="review/demo20")
        self.assertEqual(self.query("verify",archive=match["id"],name="week-2026-06-12")["days"],5)
        self.assertFalse(self.query("state",demo=False)["archives"])

    def test_no_live_use_after_stock_pool_revision(self):
        item=pools.handle("pool.save",dict(demo=False,name="本地",text="DRAM.US",basis="split"),self.root)["pool"]
        pools.handle("pool.save",dict(demo=False,id=item["id"],revision=item["revision"],
                                     name="更新",text="SMH.US",basis="split"),self.root)
        with patch.object(pools,"generate",side_effect=AssertionError("未同意新代码")):
            with self.assertRaisesRegex(ValueError,"变动"):
                self.query("generate",demo=False,confirmed=True,pool=item["id"],mode="live",
                           day="2026-06-12",revision=item["revision"])

    def test_key_candles_and_invalidation(self):
        view=self.query("chart",id="sim1")
        self.assertFalse(view["warning"])
        points=view["points"]
        keys=[p for p in points if p.get("key")]
        self.assertTrue(keys)
        self.assertTrue(all(p["key"]["date"]==p["date"] for p in keys))
        self.assertEqual([p["signal"]["step"] for p in points[-5:-2]],[1,2,3])
        self.assertIn("失效",points[-2]["events"][0]["event"])
        self.assertEqual(view["detail"]["date"],points[-1]["date"])
        self.assertTrue(view["detail"]["hypotheses"])
        self.assertTrue(self.query("verify",replay=True)["replayed"])

    def test_recovery_branches_and_time_boundary(self):
        for key,signal in (("sim4","SB1"),("sim5","超级B1")):
            result=self.query("chart",id=key,name="2026-06-10")
            self.assertTrue(result["points"][-1]["signal"]["type"].startswith(signal))
            self.assertEqual(max(p["date"] for p in result["points"]),"2026-06-10")
        with self.assertRaises(ValueError):
            self.query("chart",id="missing")

    def test_221_archive_reopens_and_rule_drift_stops_replay(self):
        day="2026-06-08"
        obj=read(self.demo/day/"report.json")
        obj["version"]="2.2.1"
        self.rewrite(day,obj)
        self.assertEqual(self.query("report",name=day)["report"]["version"],"2.2.1")
        self.assertTrue(self.query("verify",name=day,replay=True)["replayed"])
        older=self.demo.parent/"demo-2.2.1"
        if older!=self.demo:
            shutil.copytree(self.demo/day,older/day)
            old_id=next(uid for uid,path,_ in archive.locations(self.root,True) if path==older)
            self.assertEqual(self.query("state",archive=old_id)["report"]["version"],"2.2.1")
            with self.assertRaises(ValueError):
                self.query("report",archive=old_id,demo=False,name=day)
        obj["evidence_lock"]["versions"]["signal"]["engine.py"]="0"*64
        self.rewrite(day,obj)
        prices=self.query("chart",name=day,id="sim1")
        self.assertTrue(prices["points"])
        self.assertTrue(prices["warning"])
        self.assertIsNone(prices["detail"])
        with self.assertRaises(ValueError):
            self.query("verify",name=day,replay=True)

    def test_damaged_snapshot_retains_previous_dates(self):
        (self.demo/"2026-06-12"/"inputs.json.gz").write_bytes(b"bad")
        state=self.query("state")
        self.assertIsNone(state["report"])
        self.assertTrue(state["warnings"])
        self.assertEqual(len(state["history"]),4)
        with self.assertRaises(ValueError):
            self.query("chart",id="sim1")
        with self.assertRaises(ValueError):
            self.query("verify",name="week-2026-06-12")

    def test_report_modes_and_period_creation(self):
        with self.assertRaises(ValueError):
            self.query("generate",day="2026-06-10",mode="csv",pool="sample")
        with self.assertRaises(ValueError):
            self.query("generate",demo=False,day="2026-06-10",mode="live",pool="sample")
        result=self.query("period",day="2026-06-10",frequency="week")
        self.assertEqual(self.query("verify",name=result["name"])["days"],3)
        with self.assertRaises(ValueError):
            self.query("report",name="2026-06-13")


class FixedTime(datetime):
    @classmethod
    def now(cls,tz=None):
        return cls(2026,6,12,16,50,tzinfo=archive.BEIJING).astimezone(tz)


class TaskTests(Fixture):
    def setUp(self):
        super().setUp()
        clock=patch.object(preferences,"datetime",FixedTime)
        clock.start()
        self.addCleanup(clock.stop)
        self.prefs=preferences.Preferences(self.root)
        self.pool=pools.handle("pool.save",dict(demo=False,name="测试",text="600000.SH",basis="raw"),
                               self.root)["pool"]

    def call(self,action,**params):
        defaults=dict(pool=self.pool["id"],mode="csv",demo=False,time="16:45")
        return self.prefs.handle("settings."+action,dict(defaults,**params))

    def start(self):
        plan=self.call("preview")
        self.call("start",confirmed=True,revision=plan["revision"])

    def test_calendar_and_market_timezone(self):
        self.assertEqual(self.call("calendar",region="HK",day="2026-12-24")["ready"],"2026-12-24 12:40")
        self.assertEqual(self.call("calendar",region="US",day="2026-11-27")["ready"],"2026-11-28 02:30")
        self.assertIsNone(self.call("calendar",region="CN",day="2026-10-01")["ready"])
        with self.assertRaises(ValueError):
            self.call("calendar",region="INVALID",day="2026-06-12")

    def test_saved_preferences_do_not_enable_tasks(self):
        saved=self.call("save")
        self.assertEqual(self.call("get")["config"],saved)
        self.assertIsNone(self.call("get")["active"])
        self.assertNotIn("config",self.call("get",demo=True))
        for args in ({"time":"26:30"},{"demo":True},{"mode":"other"}):
            with self.assertRaises(ValueError):
                self.call("save",**args)
        self.start()
        reopened=preferences.Preferences(self.root).handle("settings.get",{"demo":False})
        self.assertEqual(reopened["config"],saved)
        self.assertIsNone(reopened["active"])
        self.prefs.path.write_bytes(b"[]")
        self.assertTrue(self.call("get")["warning"])

    def test_preview_activation_and_pause(self):
        preview=self.call("preview")
        self.assertEqual(preview["slot"]["status"],"due")
        self.assertIsNone(self.call("get")["active"])
        with self.assertRaises(ValueError):
            self.call("start",revision=preview["revision"])
        with self.assertRaises(ValueError):
            self.call("start",revision="wrong",confirmed=True)
        with self.assertRaises(ValueError):
            self.call("start",revision=preview["revision"],confirmed=True,time="16:50")
        self.start()
        self.assertTrue(self.prefs.active)
        self.call("stop")
        self.assertIsNone(self.prefs.active)
        with self.assertRaises(ValueError):
            self.call("start",revision=preview["revision"],confirmed=True)

    def test_single_run_and_pool_revision(self):
        self.start()
        with patch.object(archive,"generate",return_value=dict(count=1,failures=[])) as generate:
            for _ in range(2):
                self.prefs.tick(FixedTime.now(archive.BEIJING))
            self.assertEqual(generate.call_count,1)
            self.assertEqual(generate.call_args.args[1]["day"],"2026-06-12")
            pools.handle("pool.save",dict(demo=False,name="改版",text="600001.SH",basis="raw",
                         id=self.pool["id"],revision=self.pool["revision"]),self.root)
            self.prefs.tick(FixedTime.now(archive.BEIJING))
            self.assertIsNone(self.prefs.active)
            self.assertIn("暂停",self.prefs.last)
            self.assertEqual(generate.call_count,1)

    def test_failures_suspend_task(self):
        self.start()
        with patch.object(archive,"generate",side_effect=ValueError("无可用行情")) as generate:
            self.prefs.tick(FixedTime.now(archive.BEIJING))
            self.prefs.tick(FixedTime.now(archive.BEIJING))
            self.assertEqual(generate.call_count,1)
            self.assertIn("无可用行情",self.prefs.last)
            self.assertIsNone(self.prefs.active)

    def test_local_backup_requires_confirmation(self):
        with self.assertRaises(ValueError):
            self.call("backup")
        self.assertFalse((self.root/"private").exists())
        with redirect_stdout(StringIO()):
            saved=self.call("backup",confirmed=True)
            verified=self.call("verify",confirmed=True)
        self.assertEqual(saved,verified)
        self.assertTrue(saved["path"].startswith("private/backups/"))


if __name__=="__main__":
    unittest.main()
