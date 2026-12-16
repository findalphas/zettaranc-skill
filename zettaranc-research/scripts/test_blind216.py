"""离线盲题、双份一致性及匿名试用记录的合成校验。没有真人试用数据。"""
from copy import deepcopy
from html import unescape
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import blind216 as b


DATA=Path(__file__).resolve().parents[1]/"data"


def response(cards,slot,batch="a"*24,updates=None):
    meta,ids,_=b.pairing(cards,batch,slot)
    spec=b.TRIAL if slot=="T" else b.RESEARCH
    answers={k:{name:opts[0] for name,(_,opts) in spec.items()} for k in ids}
    for i,fields in (updates or {}).items():
        answers[ids[i]].update(fields)
    return encode(dict(meta,answers=answers))


def encode(obj):
    obj.pop("sha256",None)
    return json.dumps(dict(obj,sha256=b.digest(obj)),ensure_ascii=False)


class Blind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards=b.prompts(DATA)
        cls.a=response(cls.cards,"A")
        cls.b=response(cls.cards,"B",updates={1:{"status":"到期","why":"量能"}})
        cls.tasks=[(x,None) for x in b.TASKS]

    def test_isolated_machine_rehearsal(self):
        folder=DATA.parents[1]/"examples"/"validation216"
        files=[(folder/("machine-"+v+".json")).read_text("utf8") for v in "AB"]
        rep=b.review(DATA,files)
        self.assertEqual(len(rep["results"]),14)
        compared={(x["axis"],x["left"],x["right"]):x["same"] for x in rep["comparisons"] if x["kind"]=="行情截面"}
        self.assertEqual(compared["研究态度","A","program"],9)
        self.assertEqual(compared["当日新信号","B","program"],10)

    def test_file_contains_neither_identity_nor_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(b,"reveal",side_effect=AssertionError):
            root=Path(tmp)
            result=b.dispatch(root,"blind216.pack",dict(kind="research",demo=True))
            self.assertFalse(list(root.iterdir()))
        self.assertEqual(result["count"],14)
        self.assertEqual([x["slot"] for x in result["files"]],["A","B"])
        for x in result["files"]:
            doc=x["html"]
            self.assertIn("default-src 'none'",doc)
            self.assertEqual(doc.count("<fieldset "),14)
            for k in ("工业富联","江西铜业","601138.SH","600362.SH","2026-08-31","2025-12-14",
                      "还赚了一个点","2026-09-02","sh601138.csv","https://","fetch(","localStorage"):
                self.assertNotIn(k,doc)
            meta=json.loads(unescape(re.search('data-meta="([^"]+)"',doc)[1]))
            self.assertEqual(meta,b.pairing(self.cards,result["batch"],x["slot"])[0])

    def test_only_dates_at_or_before_cutoff(self):
        original=b.load_bars
        calls=[]
        def read(path,end):
            calls.append(end)
            rows=original(path,end)
            self.assertTrue(all(v["date"]<=str(end) for v in rows))
            return rows
        with patch.object(b,"load_bars",side_effect=read):
            b.prompts(DATA)
        self.assertEqual([str(k) for k in calls],[d for days in b.DAYS.values() for d in days for _ in range(2)])

    def test_reveal_and_conflicts(self):
        result=b.review(DATA,[self.b,self.a])
        market=[x for x in result["results"] if x["program"]]
        self.assertEqual(len(market),10)
        self.assertEqual({x["program"]["signal"] for x in market},{"B1","B2","B3","无新增"})
        self.assertIn("2026-09-02 B3 中继失效",next(x for x in market if x["program"]["signal"]=="B3")["after"])
        self.assertEqual(market[1]["diff"],["前序状态","主要依据"])
        self.assertEqual(len(result["comparisons"]),12)
        for x in result["comparisons"]:
            self.assertEqual(x["n"],sum(n["count"] for n in x["matrix"]))
            if x["kind"]=="纪要情景":
                self.assertEqual((x["left"],x["right"]),("A","B"))
        self.assertEqual(sum(x["program"] is None for x in result["results"]),4)
        for x in result["results"]:
            self.assertTrue((DATA.parents[1]/x["path"].split("#")[0]).is_file())

    def test_duplicate_mixed_or_single_no_reveal(self):
        with patch.object(b,"prompts",return_value=self.cards),patch.object(b,"reveal",side_effect=AssertionError):
            for pair in ([self.a],[self.a,self.a],[self.a,response(self.cards,"B","b"*24)]):
                with self.assertRaises(ValueError):
                    b.review(DATA,pair)

    def test_invalid_response(self):
        raw=json.loads(self.a)
        for edit in ("missing","wrong","arbitrary","private","changed"):
            obj=deepcopy(raw)
            k=next(iter(obj["answers"]))
            if edit=="missing":
                obj["answers"].pop(k)
            elif edit=="wrong":
                obj["answers"][k]["signal"]="错误"
            elif edit=="arbitrary":
                obj["answers"][k]["nickname"]="任意"
            elif edit=="private":
                obj["name"]="任意"
            elif edit=="changed":
                obj["stamp"]="0"*64
            with self.assertRaises(ValueError):
                b.parse(encode(obj),self.cards,False)
        with self.assertRaises(ValueError):
            b.parse(self.a.replace('"B1"','"B2"',1),self.cards,False)
        with self.assertRaises(ValueError):
            b.parse('{"slot":1,"slot":2}',self.cards,False)

    def test_kappa(self):
        self.assertIsNone(b.agreement(["x"],["x"])["kappa"])
        self.assertEqual(b.agreement("xxyy","xyxy")["kappa"],0)
        self.assertEqual(b.agreement("xy","yx")["kappa"],-1)
        self.assertEqual(b.agreement("xy","xy")["kappa"],1)

    def test_trial_deduplicates_sessions(self):
        a=response(self.tasks,"T")
        skipped={name:"未尝试" for name in b.TRIAL}
        second=response(self.tasks,"T","b"*24,{0:skipped,1:dict(outcome="提示后完成")})
        r=b.trials([a,second])
        self.assertEqual(r["stats"][0]["attempts"],1)
        self.assertEqual(r["stats"][1]["independent"],1)
        self.assertEqual(r["count"],2)
        for papers in ([],[a,a],[self.a],[response(self.tasks,"T",updates={1:{"outcome":"未尝试"}})]):
            with self.assertRaises(ValueError):
                b.trials(papers)

    def test_trial_file(self):
        doc=b.dispatch(None,"blind216.pack",dict(kind="trial"))["files"][0]["html"]
        self.assertEqual(doc.count("<fieldset "),5)
        self.assertIn("断网重开",doc)
        self.assertNotIn('type="text"',doc)
        self.assertNotIn("data/examples",doc)
        self.assertNotIn("收益率",doc)


if __name__=="__main__":
    unittest.main()
