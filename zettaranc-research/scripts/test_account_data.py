"""组合资料、其他数据类型及公开批次的隔离测试。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import account_data
import quality
import quality_engine as qe


DAY, AT = "2026-06-12", "2026-06-12T23:00:00+08:00"


class AccountDataTests(unittest.TestCase):
    def setUp(self):
        self.data = quality.parse(quality.DEMO.with_name("allocation-demo.json").read_bytes())
        self.rows = self.data["records"]
        self.account = [r for r in self.rows if r["kind"] == "account"]
        self.first, self.trades, self.end = self.account[0], self.account[1], self.account[7]

    def rejects(self, row, **options):
        for key, values in options.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    qe.validate(dict(schema=1, records=[dict(row, **{key: value})]))

    def test_schema_and_selection(self):
        result = quality.inspect_dataset(self.data, DAY, AT)
        self.assertEqual(result["account"], "SIMBOOK")
        self.assertEqual(result["accounts"], ["SIMBOOK"])
        self.assertEqual(len(result["records"]), 8)
        self.assertEqual(len(result["history"]), 10)
        self.assertFalse(result["identity"])
        self.assertFalse(result["panel"])

    def test_isolated_mixed_portfolio(self):
        other = dict(self.first, id="BOOK2", reason="另一个组合")
        self.rows.append(other)
        self.rows.extend(quality.parse(quality.DEMO.with_name("macro-demo.json").read_bytes())["records"])
        for query in ("C", "GLOBAL", "SIMBOOK"):
            view = quality.inspect_dataset(self.data, DAY, AT, query)
            self.assertNotIn("另一个组合", str(view))
            if query != "SIMBOOK":
                self.assertNotIn("events", str(view["history"]))
        self.assertEqual(quality.inspect_dataset(self.data, DAY, AT, "BOOK2")["account"], "BOOK2")

    def test_time_cutoffs(self):
        query = lambda at, strict: quality.inspect_dataset(self.data, DAY, at, "SIMBOOK", strict)
        a = query("2026-06-12T13:00:00Z", True)
        b = query("2026-06-12T13:00:00Z", False)
        c = query("2026-06-12T13:30:00Z", True)
        self.assertEqual(len(a["history"]) + 1, len(b["history"]))
        self.assertEqual(b["history"], c["history"])
        self.assertNotEqual(b["fingerprint"], c["fingerprint"])

    def test_id_collisions(self):
        for uid in ("C", "F"):
            with self.assertRaises(ValueError):
                qe.validate(dict(schema=1, records=self.rows + [dict(self.first, id=uid)]))
        self.rejects(self.first, id=["", "../private", "组合 A"])

    def test_date_and_schema(self):
        self.rejects(self.end, previous=[DAY, "2026-06-14", True, None], known=["2026-06-11T20:00Z"],
                     statement=[{}, 0, {"date": DAY, "cash": [], "shares": {}}], unsupported=[1])
        self.rejects(self.trades, previous=["", "2026-06-04"])

    def test_initial_and_duplicate_events(self):
        self.rejects(self.first, events=[[], [None], self.first["events"] * 2, "cash"])
        event = self.first["events"][0]
        self.rejects(self.first, events=[[dict(event, date="2026-06-03")], [dict(event, amount=100.0)],
                                        [dict(event, type="withdraw")], [dict(event, secret="unrelated")]])

    def test_malformed_buy_and_sell(self):
        for e in (self.trades["events"][0], self.account[5]["events"][0]):
            bad = [dict(e, **kw) for kw in (dict(shares=1.1), dict(fee=-1), dict(currency="JPY"),
                                            dict(price="0"), dict(id="bad id"), dict(extra="x"))]
            self.rejects(next(x for x in self.account if x["date"] == e["date"]), events=[[x] for x in bad])
        e = self.trades["events"][0]
        self.rejects(self.trades, events=[[dict(e, symbol=1)], [dict(e, chain=5)], [dict(e, book="test")]])

    def test_statement_values(self):
        stmt = self.end["statement"]
        self.rejects(self.end, statement=[dict(stmt, date=self.first["date"]), dict(stmt, cash={"GBP": "5"}),
                                         dict(stmt, shares={"0001.HK": -2}), dict(stmt, shares={"1.HK": 2}),
                                         dict(stmt, cash={"CNY": 45})])

    def test_fx_and_prices(self):
        self.rejects(self.end, fx=[{"USD": "0"}, {"CNY": "2"}, {"HKD": None}, {"HKD": ".9"}, []],
                     prices=[{"1.HK": "2"}, {"0900.HK": -1}, {"0900.HK": "0"}], benchmark=[False, "0", None],
                     benchmark_name=["", " a"], base=["EUR", []])
        self.end.update(fx={"HKD": None}, prices={"0900.HK": None}, benchmark=None, reason="未披露")
        qe.validate(self.data)

    def test_cannot_change_base(self):
        self.end.update(base="USD", fx={"USD": "1"})
        with self.assertRaisesRegex(ValueError, "本位币"):
            qe.validate(self.data)

    def test_budget_shocks(self):
        self.rejects(self.end, limits=[{"trade": 50}, {"single": None}, {"extra": 1}, {"loss": -1},
                                      {"loss": True}, {"invested": float("nan")}])
        s = self.end["scenarios"][0]
        self.rejects(self.end, scenarios=[[dict(s, **opt)] for opt in (
            dict(name=""), dict(price=-1.1), dict(price=False), dict(price=11), dict(fx={"CNY": .1}),
            dict(fx={"KRW": "5"}), dict(overrides={"0001.HK": -1.1}), dict(overrides={"1.HK": 0}))])
        self.rejects(self.end, scenarios=[[s, s], [s] * 13, 42])

    def test_estimation_limits(self):
        with self.assertRaises(ValueError):
            account_data.check_window([self.first] * 367)
        with self.assertRaises(ValueError):
            account_data.check_window([dict(self.first, events=self.first["events"] * 2000)])
        with self.assertRaises(ValueError):
            account_data.check_window([dict(self.first, events=[dict(type="buy", symbol=str(i)) for i in range(41)])])

    def test_import_old_version_without_replacing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = deepcopy(self.data)
            a = quality.save(root, raw, quality.preview(root, raw)["token"])["revision"]
            self.rows.pop()
            quality.save(root, self.data, quality.preview(root, self.data)["token"])
            self.assertEqual(quality.load(root, a)[1], raw)
            self.assertEqual(quality.load(root)[1], self.data)


if __name__ == "__main__":
    unittest.main()
