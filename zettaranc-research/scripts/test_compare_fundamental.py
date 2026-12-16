"""校验四种外部视角共享时点，同时避免财报、产品或事件互相替代。"""
from copy import deepcopy
import unittest

import compare_fundamental as cf
import quality_engine as qe


DAY = "2026-06-12"
AT = DAY + "T23:00:00+08:00"
FINANCE = dict(currency="CNY", standard="CAS", scope="consolidated", unit=1000)


def row(kind, day, known, **kw):
    stamp = known + ":00+08:00"
    return dict(dict(kind=kind, date=day, known=stamp, collected=stamp, id="A", source="教学模拟"), **kw)


def annual(year, revenue, profit):
    return row("statement", f"{year}-12-31", f"{year+1}-03-01T12:00", **FINANCE,
               period="FY", revenue=revenue, net_income=profit, cfo=profit*1.2, capex=1, fcff=8, equity=65,
               ebitda=20, cash=30, debt=10, minority=0, preferred=0, shares=50)


def forecast(known="2026-04-01T12:00", **kw):
    values = dict(FINANCE, revenue=150, net_income=30, fcff=15)
    return row("estimate", "2026-12-31", known, **dict(values, **kw))


def monthly(month, price, units, inv):
    return row("supply", "2026-04-30" if month == 4 else "2026-05-31", f"2026-{month+1:02d}-08T12:00",
               product="DRAM", spec="教学样品", volume_unit="件", currency="CNY", asp=price, spot=price,
               contract=price, shipments=units, inventory=inv, capacity=100, capex=1, unit_cost=10)


def event(role, value, hour, **kw):
    fields = dict(metric="合同规模", unit="件", event="E1")
    if role == "expectation":
        fields.update(value=value)
    else:
        fields.update(role=role, category="contract", headline="模拟签约", detail="合同量", actual=value,
                      direction="higher", related=[])
    return row("expectation" if role == "expectation" else "event", DAY, DAY+"T"+hour, **dict(fields, **kw))


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.target = row("identity", "2020-01-01", "2020-01-01T11:00", symbol="000001.SZ", market="CN",
                          name="虚构甲", currency="CNY", aliases=[], asset="stock", state="listed")
        self.finance = [annual(2023, 80, 8), annual(2024, 100, 10), annual(2025, 125, 20), forecast()]
        self.industry = [monthly(4, 20, 100, 40), monthly(5, 18, 95, 55)]
        self.news = [event("expectation", 110, "11:00"), event("release", 125, "18:00")]

    def compare(self, records, day=DAY, at=AT, product="DRAM", strict=False):
        dataset = dict(schema=1, records=[self.target, *records])
        view = qe.snapshot(dataset, day, at, strict)
        target = qe.resolve(view, "A")
        cards = cf.evaluate(view, target, day, at, product, strict)
        self.assertEqual([r["key"] for r in cards], ["growth", "cycle", "supply", "event"])
        visible = {r["sha256"] for r in view["history"]}
        for r in cards:
            self.assertTrue(set(r["refs"]) <= visible)
            self.assertEqual(len(r["refs"]), len(set(r["refs"])))
            self.assertTrue(r["summary"] and r["facts"] and r["invalidation"] and r["counter"])
        return {r["key"]: r for r in cards}

    def test_independent_stances(self):
        rows = self.finance + self.industry + self.news
        result = self.compare(rows)
        self.assertEqual([r["stance"] for r in result.values()], ["support", "oppose", "oppose", "support"])
        self.assertEqual(result, self.compare(rows[::-1]))
        self.assertEqual(result["cycle"], self.compare(self.finance)["cycle"])
        self.assertEqual(result["supply"], self.compare(self.industry)["supply"])
        self.assertAlmostEqual(result["cycle"]["metrics"]["spread"], 0.06)
        self.assertAlmostEqual(result["growth"]["metrics"]["cash_conversion"], 1.2)

    def test_empty_view(self):
        self.assertTrue(all(r["stance"] == "insufficient" for r in self.compare([]).values()))

    def test_other_companies_excluded(self):
        records = [dict(self.target, id="B", symbol="000002.SZ")]
        records.extend(dict(r, id="B") for r in self.finance + self.industry + self.news)
        self.assertEqual(self.compare(records), self.compare([]))

    def test_delisted(self):
        self.target["state"] = "delisted"
        result = self.compare(self.finance + self.industry + self.news)
        self.assertTrue(all(r["stance"] == "insufficient" for r in result.values()))

    def test_normalize_units_and_forecast_revision(self):
        # 同一预测由千元改成元，不得当作上调。
        equivalent = forecast("2026-06-01T12:00", unit=1, revenue=150000, net_income=30000)
        self.assertEqual(self.compare(self.finance + [equivalent])["growth"]["stance"], "support")
        for cut in (forecast("2026-06-12T17:00", revenue=140), forecast("2026-06-12T17:00", net_income=25)):
            cards = self.compare(self.finance + [cut])
            self.assertEqual(cards["growth"]["stance"], "neutral")
            self.assertIn("下修", "".join(cards["growth"]["counter"]))
            self.assertEqual(self.compare(self.finance + [cut], at=DAY+"T08:59:59Z")["growth"]["stance"], "support")

    def test_cash_and_growth_decline(self):
        self.finance[-2]["cfo"] = 11
        self.assertEqual(self.compare(self.finance)["growth"]["stance"], "neutral")
        down = forecast("2026-06-11T10:00", revenue=110, net_income=15)
        self.assertEqual(self.compare(self.finance + [down])["growth"]["stance"], "oppose")

    def test_incomplete_revision_no_backfill(self):
        for kw in (dict(revenue=None, reason="缺预测"), dict(currency="USD"), dict(standard="IFRS"),
                   dict(scope="standalone")):
            revised = forecast("2026-06-11T10:00", **kw)
            self.assertEqual(self.compare(self.finance + [revised])["growth"]["stance"], "insufficient")

    def test_annual_gap_and_coverage(self):
        no_year = [self.finance[0], *self.finance[2:]]
        gap = self.compare(no_year)
        self.assertEqual(gap["growth"]["stance"], "insufficient")
        self.assertEqual(gap["cycle"]["stance"], "insufficient")
        self.assertEqual(self.compare(self.finance[1:])["growth"]["stance"], "support")
        self.assertEqual(self.compare(self.finance[1:])["cycle"]["stance"], "insufficient")
        cross = [*self.finance[:-1], dict(forecast(), date="2027-12-31")]
        self.assertEqual(self.compare(cross)["growth"]["stance"], "insufficient")

    def test_recovering_margin_and_exact_boundary(self):
        records = [annual(2023, 100, 10), annual(2024, 100, 5), annual(2025, 100, 8)]
        self.assertEqual(self.compare(records)["cycle"]["stance"], "support")
        records[-1]["net_income"] = 12
        self.assertEqual(self.compare(records)["cycle"]["stance"], "oppose")
        records[-1]["net_income"] = 11.9
        self.assertEqual(self.compare(records)["cycle"]["stance"], "neutral")

    def test_stale_and_missing_financials(self):
        result = self.compare(self.finance, "2027-07-03", "2027-07-03T23:00:00+08:00")
        self.assertEqual(result["cycle"]["stance"], "insufficient")
        self.finance[-2].update(cfo=None, reason="缺经营现金流")
        self.assertEqual(self.compare(self.finance)["growth"]["stance"], "insufficient")
        self.finance[-2].update(period="Q")
        self.assertEqual(self.compare(self.finance)["cycle"]["stance"], "insufficient")

    def test_distinct_products_and_missing_specs(self):
        hbm = [dict(r, product="HBM") for r in [monthly(4, 19, 50, 12), monthly(5, 22, 60, 8)]]
        mixed = hbm + self.industry
        self.assertEqual(self.compare(mixed, product="HBM")["supply"]["stance"], "support")
        self.assertEqual(self.compare(mixed, product="NAND")["supply"]["stance"], "insufficient")
        for patch in (dict(spec="其他规格"), dict(volume_unit="箱"), dict(currency="USD"),
                      dict(asp=None, reason="当月只有现货价"), dict(unit_cost=None, reason="缺单位成本")):
            changed = deepcopy(mixed)
            changed[-1].update(patch)
            self.assertEqual(self.compare(changed)["supply"]["stance"], "insufficient")

    def test_zero_baseline_and_stale_month(self):
        self.assertEqual(self.compare(self.industry, "2026-08-10", "2026-08-10T22:00:00+08:00")["supply"]["stance"],
                         "insufficient")
        for key, value in (("unit_cost", 20), ("shipments", 0)):
            old = dict(self.industry[0], **{key: value})
            self.assertEqual(self.compare([old, self.industry[1]])["supply"]["stance"], "insufficient")

    def test_supply_price_vs_volume(self):
        rows = [monthly(4, 20, 100, 40), monthly(5, 18, 120, 35)]
        rows[-1]["spot"] = 24
        result = self.compare(rows)["supply"]
        self.assertEqual(result["stance"], "neutral")
        self.assertIn("方向相反", "".join(result["counter"]))
        rows[-1]["inventory"] = 55
        self.assertEqual(self.compare(rows)["supply"]["stance"], "oppose")

    def test_pre_release_expectation_only(self):
        after = event("expectation", 130, "18:01")
        reprint = event("repost", 99, "19:00")
        result = self.compare(self.news + [after, reprint])["event"]
        self.assertEqual(result["stance"], "support")
        self.assertEqual(result["metrics"]["releases"], 1)
        self.assertEqual(self.compare(self.news, at=DAY+"T09:59:59Z")["event"]["stance"], "insufficient")
        self.assertEqual(self.compare([self.news[0], reprint])["event"]["stance"], "insufficient")

    def test_late_expectations_counted_per_release_and_cutoff(self):
        rows = self.news + [
            event("expectation", 200, "16:00", collected=DAY+"T10:00:00Z"),
            event("expectation", 230, "18:00"), event("expectation", 250, "19:00"),
            event("expectation", 999, "20:00", event="OTHER"),
        ]
        early = self.compare(rows, at=DAY+"T10:00:00Z", strict=True)["event"]
        self.assertEqual(early["stance"], "support")
        self.assertEqual(early["metrics"]["post_release_expectations"], 1)
        self.assertEqual(early["metrics"]["late_collections"], 1)
        self.assertIn("1 条事前预期", "".join(early["facts"]))
        full = self.compare(rows)["event"]
        self.assertEqual(full["stance"], "oppose")
        self.assertEqual(full["metrics"]["post_release_expectations"], 2)
        self.assertEqual(full["metrics"]["late_collections"], 0)
        self.assertIn("2 条预期仅供追溯，未纳入方向判断", "".join(full["facts"]))

    def test_ineligible_latest_pre_event_forecast(self):
        for update in (event("expectation", 999, "15:00", unit="箱"), event("expectation", 20, "16:00", metric="单价"),
                       event("expectation", None, "17:00", reason="已撤去预期")):
            self.assertEqual(self.compare(self.news + [update])["event"]["stance"], "insufficient")
        same_instant = event("expectation", 90, "18:00")
        self.assertEqual(self.compare([same_instant, self.news[1]])["event"]["stance"], "insufficient")

    def test_revised_and_withdrawn(self):
        records = self.news + [event("revision", 115, "19:00")]
        self.assertEqual(self.compare(records)["event"]["stance"], "support")
        records.append(event("revision", 100, "19:30"))
        self.assertEqual(self.compare(records)["event"]["stance"], "neutral")
        records.append(event("withdrawn", None, "20:00"))
        records.append(event("revision", 150, "21:00"))
        self.assertEqual(self.compare(records)["event"]["stance"], "insufficient")

    def test_event_mixed_signals_and_inverted_direction(self):
        second = [dict(r, event="E2") for r in self.news]
        second[-1]["direction"] = "lower"
        self.assertEqual(self.compare(second)["event"]["stance"], "oppose")
        self.assertEqual(self.compare(self.news + second)["event"]["stance"], "neutral")
        second[-1]["direction"] = "neutral"
        self.assertEqual(self.compare(second)["event"]["stance"], "neutral")

    def test_event_expiry(self):
        for d, stance in (("2026-07-11", "support"), ("2026-07-12", "insufficient")):
            self.assertEqual(self.compare(self.news, day=d, at=d+"T23:00:00+08:00")["event"]["stance"], stance)

    def test_strict_collection_after_first_release(self):
        self.news[0]["collected"] = DAY + "T18:00:00+08:00"
        self.assertEqual(self.compare(self.news)["event"]["stance"], "support")
        self.assertEqual(self.compare(self.news, strict=True)["event"]["stance"], "insufficient")

    def test_strict_collection_excludes_later_updates(self):
        late = "2026-06-13T01:00:00+08:00"
        self.industry[-1]["collected"] = late
        rows = [*self.finance, *self.news, *self.industry,
                forecast("2026-06-12T12:00", collected=late, revenue=115, net_income=15),
                event("revision", 99, "19:00", collected=late)]
        full, strict = self.compare(rows), self.compare(rows, strict=True)
        self.assertEqual([full[k]["stance"] for k in ("growth", "supply", "event")], ["oppose", "oppose", "neutral"])
        self.assertEqual([strict[k]["stance"] for k in ("growth", "supply", "event")],
                         ["support", "insufficient", "support"])

    def test_extreme_base_does_not_block_supply_or_cycle(self):
        self.finance[-1]["net_income"] = 1e80
        self.finance[-2]["net_income"] = 1e-305
        self.news[0]["value"] = 1e-320
        result = self.compare(self.news + self.industry + self.finance)
        self.assertEqual(result["event"]["stance"], "insufficient")
        self.assertEqual(result["growth"]["stance"], "insufficient")
        self.assertEqual(result["cycle"]["stance"], "oppose")
        self.assertEqual(result["supply"]["stance"], "oppose")

    def test_extreme_product_price_does_not_block_earnings(self):
        self.industry[-1]["asp"] = 1e-320
        self.industry[-1]["spot"] = 1e60
        result = self.compare(self.industry + self.finance)
        self.assertEqual(result["growth"]["stance"], "support")
        self.assertEqual(result["supply"]["stance"], "insufficient")


if __name__ == "__main__":
    unittest.main()
