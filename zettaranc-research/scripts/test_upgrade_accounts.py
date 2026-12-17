"""在临时目录写入旧版样本，检查升级提示和只读边界。"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import paper
import paper_store as store
import simulation_account as accounts
from test_simulation_account import A, CFG, NOW, bar, item, plan
from test_simulation_risk import X, decision, quote
from upgrade_accounts import scan


class UpgradeAccountsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.paper = store.ledger(self.root / "local" / "paper")

    def _save(self, path, chain):
        with store.writing(path):
            store.commit(path, chain)

    def _plans(self, close=10, version="2.16.2", bars=True, personal=False, stop=9.7):
        row = dict(decision(8, X, stop), close=close)
        quotes = {X: [quote(9, 10), quote(10, 10)]} if bars else {}
        cfg = paper.config(10000, .3, 20, 0, 5)
        with patch.object(paper, "VERSION", version):
            payload = paper._prepare([], [row], quotes, cfg, True, NOW)[0]["payload"]
        p = payload["decisions"][0]
        if personal:
            p.update(channel=paper.plans_api.MANUAL,
                     allowance=dict(nav=10000, risk_pct=.3, shares=0, cost=None, cap=100,
                                    used_risk=0, cap_pct=20, overlap=0, planned=0, budget=30.,
                                    allocation=2000., block="个人可新增额度不足一手"))
        self._save(self.paper, store.extend([], payload, NOW))
        return p

    def _account(self, signal="无买点", pending=False, restore=False, watch=None, source="PRIVATE-SOURCE"):
        link = dict(id="PRIVATE-LINK", channel="收盘任务", close=100)
        if signal is not None:
            link.update(signal=signal)
        rows = [bar(8), plan(link=link, note="PRIVATE-NOTE")]
        if not pending:
            rows.append(bar(9))
        cfg = CFG
        if watch:
            cfg = dict(CFG, market="CN")
            rows = [item("watch", s=X, link=accounts.link_of(watch))]
        payload = dict(accounts.event(rows, source, config=cfg), version="2.16.2", schema="continuous-3")
        if restore:
            payload.update(rows=[], parts=[dict(rows=rows)], imported="PRIVATE-BACKUP")
        chain, _ = accounts.append([], None, payload, NOW)
        self._save(accounts.path(self.root, "PRIVATE-NAME"), chain)

    def _scan(self):
        def snapshot():
            return {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

        before = snapshot()
        with (patch.object(store, "writing", side_effect=AssertionError),
              patch.object(store, "commit", side_effect=AssertionError),
              patch.object(store, "now", return_value=NOW)):
            rows = scan(self.root)
            self.assertEqual(rows, scan(self.root))
        self.assertEqual(before, snapshot())
        for row in rows:
            self.assertEqual(set(row), {"area", "ref", "symbol", "day", "reason"})
            self.assertTrue(all(isinstance(v, str) for v in row.values()))
            self.assertRegex(row["ref"], r"^(?:[a-f0-9]{12})?$")
        public = json.dumps(rows, ensure_ascii=False)
        for secret in ("PRIVATE", self.root.name, "10000", "2000.0", "9.7", "30.0"):
            self.assertNotIn(secret, public)
        return rows

    def test_empty_leaves_no_directory(self):
        self.assertEqual(self._scan(), [])

    def test_closing_and_one_volume_warning_for_multiple_days(self):
        self._plans()
        rows = self._scan()
        self.assertEqual(len(rows), 2)
        volume, closing = rows
        self.assertIn("外查", volume["reason"])
        self.assertEqual((volume["symbol"], volume["day"]), ("", ""))
        self.assertEqual((closing["symbol"], closing["day"]), (X, "2026-06-08"))
        self.assertIn("收盘计划", closing["reason"])

    def test_opening_only(self):
        self._plans(close=9.9)
        self.assertIn("次开模拟成交", self._scan()[-1]["reason"])

    def test_no_boundary_difference(self):
        self._plans(stop=9.5, bars=False)
        self.assertEqual(self._scan(), [])

    def test_pre_stress_version_does_not_blame_rounding_alone(self):
        self._plans(version="2.15.1", bars=False)
        row, = self._scan()
        self.assertIn("受阻持仓", row["reason"])

    def test_automatic_capture_missing_volume_is_one_advisory(self):
        self._account(signal="B1", source="收盘任务")
        row, = self._scan()
        self.assertIn("外查", row["reason"])
        self.assertEqual(row["day"], "")

    def test_fixed_version_not_flagged(self):
        self._plans(version="2.16.3")
        self.assertEqual(self._scan(), [])

    def test_affected_personal_plan_traces_to_watch(self):
        p = self._plans(bars=False, personal=True)
        self._account(watch=p)
        rows = self._scan()
        self.assertEqual([v["area"] for v in rows], ["模拟账本", "个人模拟计划", "连续模拟账户"])
        self.assertIn("可新增整手数", rows[1]["reason"])
        self.assertIn("关联的个人模拟计划", rows[-1]["reason"])

    def test_pending_link_without_signal(self):
        self._account(pending=True)
        row, = self._scan()
        self.assertEqual((row["area"], row["symbol"], row["day"]), ("连续模拟账户", A, "2026-06-08"))
        self.assertIn("仍待执行", row["reason"])

    def test_invalid_signal_in_restored_batch(self):
        self._account(restore=True)
        row, = self._scan()
        self.assertIn("已模拟成交", row["reason"])

    def test_absent_signal_requires_external_check(self):
        self._account(signal=None)
        row, = self._scan()
        self.assertIn("未封存信号", row["reason"])

    def test_valid_signal_not_flagged(self):
        self._account(signal="B3")
        self.assertEqual(self._scan(), [])

    def test_previous_paper_placeholder_is_reported(self):
        with patch.object(paper,"VERSION","2.16.3"):
            chain = paper._prepare([], [dict(decision(8,X),signal="无信号")], {X:[quote(9,10)]},
                                   paper.config(10000,2,20,0,5),True,NOW)
        self._save(self.paper,chain)
        row, = self._scan()
        self.assertIn("买点", row["reason"])

    def test_previous_personal_cap_edge(self):
        with patch.object(paper,"VERSION","2.16.3"):
            data=paper._prepare([], [dict(decision(8,X,11.10),close=11.26)], {},
                                paper.config(10000,2,20,0,5),True,NOW)[0]["payload"]
        p=data["decisions"][0]
        p.update(channel=paper.plans_api.MANUAL,
                 allowance=dict(nav=10000, risk_pct=.16, shares=0, cost=None, cap=99,
                                used_risk=0, cap_pct=20, overlap=0, planned=0, budget=16.,
                                allocation=2000.,block="个人可新增额度不足一手"))
        self._save(self.paper,store.extend([],data,NOW))
        row, = self._scan()
        self.assertIn("可新增整手数",row["reason"])

    def test_previous_close_halt_and_same_day_missed(self):
        for label,cfg,rows in [
            ("HALT",CFG,[[bar(8),plan(),dict(bar(9,close=90),close_flag="halt")]]),
            ("MISS",dict(CFG,cap=.5),[[bar(8),plan(),item("tick",9,None)],[bar(9,100,close=120)]])]:
            payload = dict(accounts.event([],"演练",config=cfg),version="2.16.3", schema="continuous-3",
                           imported="PRIVATE-BACKUP",parts=[dict(rows=x) for x in rows])
            chain,_=accounts.append([],None,payload,NOW)
            self._save(accounts.path(self.root,label),chain)
        a,stale,b = self._scan()
        self.assertIn("停牌",a["reason"])
        self.assertIn("漏记",stale["reason"])
        self.assertIn("旁观",b["reason"])

    def test_prior_unclassified_halt_and_missing_basis(self):
        from test_simulation_risk import Y
        with patch.object(paper, "VERSION", "2.16.4"):
            inputs=[dict(decision(8,X,9.9),sector="未知",basis=""),
                    dict(decision(8,Y,9.9),sector="",basis="")]
            chain=paper._prepare([],inputs,{X:[quote(9,10)]},paper.config(10000,2,40,0,5),True,NOW)
        self._save(self.paper,chain)
        notes=[x["reason"] for x in self._scan()]
        self.assertTrue(any("复权" in v and "无法追溯" in v for v in notes))
        self.assertTrue(any("未分类行业" in v for v in notes))
        self.assertEqual([x["planned"] for x in paper._result(chain,NOW)["rows"]],[400,400])

    def test_prior_halted_decision_and_old_intervals(self):
        with patch.object(paper, "VERSION", "2.16.4"):
            inputs=[dict(decision(8,X),passed=False),decision(9,X)]
            bars={X:[quote(9,10,close_flag="halt"),quote(10,10)]}
            chain=paper._prepare([],inputs,bars,paper.config(10000,2,40,0,5),True,NOW)
        self._save(self.paper,chain)
        self.assertEqual(paper._result(chain,NOW)["rows"][1]["filled"],400)
        row,=self._scan()
        self.assertIn("判断日收盘停牌",row["reason"])

    def test_corruption_does_not_hide_other_accounts(self):
        self._account()
        for p in [self.paper, accounts.path(self.root, "PRIVATE-BROKEN")]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"PRIVATE-DAMAGED")
        rows = self._scan()
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum("未通过" in r["reason"] for r in rows), 2)
        self.assertIn("已模拟成交", rows[-1]["reason"])


if __name__ == "__main__":
    unittest.main()
