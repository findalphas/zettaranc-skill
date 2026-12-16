"""在一般批次、纯宏观面板和混合批次中核验首发、修订、撤回与暴露表。"""
import tempfile
import unittest
from pathlib import Path

import quality as q
import quality_engine as qe


DAY = "2026-06-12"
END = DAY + "T23:59:59+08:00"


def batch(*rows):
    return {"schema": 1, "records": list(rows)}


def snapshot(*rows, day=DAY, at=END, strict=False):
    return qe.snapshot(batch(*rows), day, at, strict)


class MacroDataTests(unittest.TestCase):
    def setUp(self):
        self.demo = q.parse(q.DEMO.with_name("macro-demo.json").read_bytes())
        self.rows = self.demo["records"]
        self.first, self.rev = [r for r in self.rows if r.get("metric") == "credit" and r["date"] == DAY]
        self.table = next(r for r in self.rows if r["kind"] == "exposure")
        self.member = self.table["members"][0]

    def test_import_template_and_version_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            preview = q.preview(root, self.demo)
            self.assertFalse(preview["issues"])
            self.assertEqual(preview["counts"], {"macro": 26, "exposure": 2})
            self.assertTrue(all("虚构" in r["source"] and "虚构" in r["license"] for r in self.rows))
            version = q.save(root, self.demo, preview["token"])["revision"]
            older = batch(*(r for r in self.rows if r != self.rev))
            q.save(root, older, q.preview(root, older)["token"])
            now = q.view(root, {"day": DAY, "at": END})
            saved = q.view(root, {"day": DAY, "at": END, "revision": version, "q": "GLOBAL"})
            self.assertEqual((now["panel"], now["q"], now["panels"]), ("GLOBAL", "GLOBAL", ["GLOBAL"]))
            self.assertIsNone(saved["identity"])
            self.assertNotIn("证券身份", str(saved["issues"]))
            self.assertEqual((len(now["history"]), len(saved["history"])), (27, 28))
            self.assertEqual(now["counts"], saved["counts"])
            self.assertNotEqual(now["fingerprint"], saved["fingerprint"])

    def test_mixed_batch_and_panel_selection(self):
        stock = q.parse(q.DEMO.read_bytes())["records"]
        mixed = batch(*stock, *self.rows, dict(self.table, id="PACIFIC"))
        security = q.inspect_dataset(mixed, DAY, END)
        self.assertTrue(security["identity"])
        self.assertEqual(security["panel"], "")
        self.assertFalse(any(r["kind"] in qe.PANEL_KINDS for r in security["history"]))
        self.assertEqual(security["issues"], q.inspect_dataset(batch(*stock), DAY, END)["issues"])
        panel = q.inspect_dataset(mixed, DAY, END, "PACIFIC")
        self.assertEqual(panel["panels"], ["GLOBAL", "PACIFIC"])
        self.assertEqual(len(panel["records"]), 1)
        self.assertEqual(panel["records"][0]["id"], "PACIFIC")
        self.assertIn("缺可见的宏观", str(panel["issues"]))
        self.assertNotIn("GLOBAL", str(panel["issues"]))
        self.assertIsNone(panel["exposure"])  # ETF 穿透另存，不能混用。

    def test_separate_panel_and_security_ids(self):
        stock = next(r for r in q.parse(q.DEMO.read_bytes())["records"] if r["kind"] == "identity")
        for panel in (self.table, self.first):
            with self.assertRaisesRegex(ValueError, "编号"):
                snapshot(dict(panel, id=stock["id"]), stock)

    def test_hidden_panel_is_not_listed(self):
        data = batch(self.table, dict(self.first, id="LATER"))
        view = q.inspect_dataset(data, DAY, DAY + "T18:59:59+08:00")
        self.assertEqual(view["panels"], ["GLOBAL"])
        with self.assertRaises(ValueError):
            q.inspect_dataset(data, DAY, DAY + "T18:59:59+08:00", "LATER")
        self.assertEqual(q.inspect_dataset(data, DAY, END, "LATER")["panels"], ["GLOBAL", "LATER"])

    def test_three_clocks_and_fingerprints(self):
        def credit(t, strict=False):
            return snapshot(self.rev, self.first, at=DAY + "T" + t, strict=strict)["records"][0]
        old = credit("21:59:59+08:00")
        new = credit("14:00:00Z")
        self.assertEqual((old["value"], new["value"]), (120, 138))
        self.assertEqual(old, credit("22:29:59+08:00", True))
        self.assertEqual(new, credit("22:30:00+08:00", True))
        self.assertEqual(new["first_known"], old["known"])
        self.assertEqual(new["previous_known"], old["known"])
        self.assertEqual(new["sha256"], q.digest(self.rev))
        self.assertFalse(snapshot(self.rev, self.first, day="2026-06-11")["records"])

    def test_external_zone_and_intraday_cutoffs(self):
        def metrics(at, strict=False):
            return {r["metric"] for r in snapshot(*self.rows, at=DAY+"T"+at, strict=strict)["records"]
                    if r["date"] == DAY}
        self.assertEqual(metrics("16:00:00+08:00"), {"rate", "fx", "liquidity"})
        self.assertNotIn("risk", metrics("08:29:59-04:00"))
        self.assertEqual(metrics("08:30:00-04:00"), set(qe.MACRO_METRICS))
        self.assertNotIn("risk", metrics("12:39:59Z", True))
        self.assertEqual(metrics("12:40:00Z", True), set(qe.MACRO_METRICS))

    def test_disclosure_day_uses_original_timezone(self):
        # UTC 尚未跨日，但当地已经进入观测日。
        allowed = dict(self.first, known=DAY+"T00:01:00+09:00")
        self.assertTrue(snapshot(allowed)["records"])
        with self.assertRaisesRegex(ValueError, "观测日"):
            snapshot(dict(self.first, known="2026-06-11T23:59:59-04:00"))
        with self.assertRaisesRegex(ValueError, "采集时刻"):
            snapshot(dict(self.first, collected=DAY+"T18:59:59+08:00"))

    def test_same_instant_conflicting_versions(self):
        with self.assertRaisesRegex(ValueError, "冲突"):
            snapshot(self.first, dict(self.rev, known=DAY+"T19:00:00+08:00"))
        with self.assertRaisesRegex(ValueError, "一次首发"):
            snapshot(self.first, dict(self.rev, release="first"))
        with self.assertRaisesRegex(ValueError, "晚于首发"):
            snapshot(dict(self.rev, known=DAY+"T10:59:59Z"), self.first)

    def test_revision_only_does_not_imply_first(self):
        only = snapshot(self.rev)
        late = dict(self.first, collected="2026-06-13T02:00:00+08:00")
        self.assertEqual(only, snapshot(self.rev, late, strict=True))
        self.assertIsNone(only["records"][0]["first_known"])
        self.assertEqual(only["records"][0]["release"], "revision")
        self.assertIn("缺当时可见的首发", str(only["issues"]))

    def test_withdrawal_and_reinstatement(self):
        cancel = dict(self.rev, release="withdrawn", value=None, reason="统计口径待核")
        state = snapshot(self.first, cancel)
        self.assertIsNone(state["records"][0]["value"])
        self.assertEqual([r["release"] for r in state["history"]], ["first", "withdrawn"])
        redo = dict(self.rev, known=DAY+"T22:15:00+08:00")
        final = snapshot(redo, cancel, self.first)
        self.assertEqual(final["records"][0]["version"], 3)
        self.assertEqual(final["records"][0]["previous_known"], cancel["known"])
        self.assertEqual(final, snapshot(cancel, self.first, redo))

    def test_missing_values_and_reasons(self):
        for edit in (dict(value=None), dict(release="revision"), dict(release="withdrawn", value=None),
                     dict(value=None, reason=" "), dict(release="withdrawn", reason="原表撤销")):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                snapshot(dict(self.first, **edit))
        missing = dict(self.first, value=None, reason="未披露")
        self.assertIn("未披露", str(snapshot(missing)["issues"]))
        self.assertIsNone(snapshot(missing)["records"][0]["value"])

    def test_factor_definition_cannot_drift_within_observation(self):
        for change in (dict(name="另一组利差"), dict(unit="%"), dict(max_age=5), dict(direction=1)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "口径"):
                snapshot(self.first, dict(self.rev, **change))
            prior = dict(self.first, date="2026-06-11", **change)
            self.assertEqual(len(snapshot(prior, self.first)["records"]), 2)

    def test_numeric_limits_and_field_types(self):
        bad = {"metric": ("unknown", [], 1), "unit": ("", " bp"), "name": (None, False),
               "value": (True, "12", float("inf"), float("nan")), "direction": (1.0, 0, True),
               "max_age": (False, 0, 367, 1.0), "release": ("", "repost"), "unused": (None,)}
        for key, values in bad.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    snapshot(dict(self.first, **{key: value}))
        for value, age in ((0, 1), (-1.5, 366)):
            self.assertEqual(snapshot(dict(self.first, value=value, max_age=age))["records"][0]["value"], value)

    def test_exposure_replacement_and_effective_date(self):
        def latest(**kwargs):
            return qe._latest(snapshot(*self.rows, **kwargs), "exposure")["GLOBAL"]["members"]
        early = latest(day="2026-06-10")
        self.assertEqual(early, latest(at="2026-06-11T07:59:59+08:00"))
        self.assertEqual(early, latest(at="2026-06-11T08:04:59+08:00", strict=True))
        now = latest(at="2026-06-11T08:05:00+08:00", strict=True)
        self.assertNotIn("HK", {m["market"] for m in early})
        self.assertEqual({m["market"] for m in now}, {"CN", "KR", "HK", "US"})
        self.assertEqual([next(m for m in group if m["market"] == "KR")["weights"]["liquidity"]
                          for group in (early, now)], [0, 1])

    def test_exposure_full_revision_and_empty_table(self):
        cancel = dict(self.table, known=DAY+"T01:00:00Z", collected=END, members=[])
        with self.assertRaisesRegex(ValueError, "空表"):
            snapshot(cancel)
        result = snapshot(self.table, dict(cancel, reason="旧假设全部失效"))
        self.assertEqual(result["records"][0]["members"], [])
        self.assertEqual(result["history"][0]["members"], self.table["members"])
        self.assertEqual(result["records"][0]["version"], 2)

    def test_exposure_direction_vector(self):
        base = self.member["weights"]
        for weights in (None, {}, list(base), dict(base, other=0),
                        *(dict(base, rate=x) for x in (-2, 0.2, 1.0, True, None, "0"))):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                snapshot(dict(self.table, members=[dict(self.member, weights=weights)]))
        zero = dict(self.member, weights=dict.fromkeys(qe.MACRO_METRICS, 0))
        self.assertEqual(snapshot(dict(self.table, members=[zero]))["records"][0]["members"], [zero])

    def test_exposure_combinations_and_size(self):
        items = [dict(self.member, style="Style"+str(i)) for i in range(41)]
        self.assertEqual(len(snapshot(dict(self.table, members=items[:40]))["records"][0]["members"]), 40)
        for members in (items, [None], [dict(self.member, style="")], [dict(self.member, sector=" ")],
                        [dict(self.member, market="XX")], [dict(self.member, thesis="")],
                        [items[0], dict(items[0], style="ＳＴＹＬＥ0", thesis="重复假设")]):
            with self.assertRaises(ValueError):
                snapshot(dict(self.table, members=members))


if __name__ == "__main__":
    unittest.main()
