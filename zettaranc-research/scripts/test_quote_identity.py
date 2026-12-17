"""同一标的经不同 CSV 入口仍须有相同的证券身份。只用虚构行情。"""
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

import analyze
import casebook
import dossier
import market
import research_inputs
import test_decision_policy as teaching

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.desk import pools

HEADER = "date,open,high,low,close,volume"
BAR = "2026-06-10,20,22,19,21,7000"
DAY = date.fromisoformat(BAR[:10])


def annotated(name, symbol, column="symbol"):
    lines = teaching.csv_text(name).splitlines()
    return "\n".join([lines[0]+","+column, *(line+","+symbol for line in lines[1:])])


class IdentityTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def calibration(self):
        sample = teaching.Calibration()
        self.addCleanup(sample.doCleanups)
        sample.setUp()
        return sample

    def test_metadata_follows_visible_rows(self):
        for column,good,bad in (("basis","raw","split"),("flag","open","halt"),
                                (" CLOSE_FLAG ","open","halt"),("flag","open","closed")):
            data = f"{HEADER},{column}\n{BAR},{good}\n2026-06-11{BAR[10:]},{bad}"
            with self.subTest(column=column, bad=bad):
                self.assertEqual(len(research_inputs.read_csv(data, DAY, "AAA.US", "raw")), 1)
                with self.assertRaises(ValueError):
                    research_inputs.read_csv(data,date(2026,6,11),"AAA.US")

    def test_manual_conflict_or_halt_rejected_before_registration(self):
        sample = self.calibration()
        for column,value,reason in (("basis","split","复权"),("close_flag","halt","停牌")):
            with self.subTest(column=column), self.assertRaisesRegex(ValueError,reason):
                sample.manual(stock_csv=annotated("AAA",value,column),basis="raw",record=True)
        self.assertFalse((sample.root/"local/paper").exists())

    def test_equivalent_codes_and_bom(self):
        for expected, raw in (("BRK-B.US", "brk.b"), ("0700.HK", "00700.hk"), ("0700.HK", "700"),
                              ("600362.SH", "600362.ss"), ("000660.KS", "000660"), ("2330.TW","2330"),
                              ("AAA.US", "aaa.us"), ("8035.T","8035")):
            with self.subTest(expected=expected, raw=raw):
                data = f"\ufeff{HEADER},ticker, SYMBOL \n{BAR},{raw},{expected}\n"
                self.assertEqual(research_inputs.read_csv(data, DAY, expected)[0]["c"], 21)

    def test_ambiguous_columns_and_conflicts(self):
        for columns, values in (("symbol, Symbol ","AAA.US,AAA.US"), ("ticker,证券代码","AAA,XYZ.US"),
                                ("code","XYZ"), ("股票代码",""), ("ticker","AAA.HK"), ("证券代码","   "),
                                ("symbol","AAA.US,OTHER.US")):
            with self.subTest(columns=columns, values=values), self.assertRaises(ValueError):
                research_inputs.read_csv(f"{HEADER},{columns}\n{BAR},{values}", DAY, "AAA.US")

    def test_cutoff_does_not_inspect_future_security(self):
        data = f"{HEADER},symbol\n{BAR},AAA.US\n{BAR.replace('06-10', '06-11')},XYZ.US"
        self.assertEqual(len(research_inputs.read_csv(data, DAY, "AAA.US")), 1)
        with self.assertRaisesRegex(ValueError, "第 3 行"):
            research_inputs.read_csv(data, date(2026,6,11), "AAA.US")

    def test_extended_stock_and_both_references(self):
        tagged = f"{HEADER},ticker\n{BAR},XYZ.US"
        for symbol in ("1234.T","1234.TW","1234.TWO","111111.KQ"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, "证券代码"):
                dossier.run(self.root, dict(q=symbol,mode="csv",demo=False,stock_csv=tagged))
        case = dict(q="1234.TW", mode="csv", demo=False, benchmark="2234.TW", sector="3234.TW")
        for key, code in zip(("stock_csv","market_csv","sector_csv"), ("1234","2234","3234")):
            case[key] = tagged.replace("XYZ.US",code)
        self.assertTrue(dossier.run(self.root, case)["read_only"])
        for key in ("market_csv", "sector_csv"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "证券代码"):
                dossier.run(self.root, dict(case, **{key:tagged}))

    def test_plan_rejects_wrong_sector_before_capture(self):
        sample = self.calibration()
        plan = sample.plan()
        with self.assertRaisesRegex(ValueError, "IND.US"):
            sample.company(prospect_id=plan, sector_csv=annotated("MKT","OTHER.US","ticker"))
        self.assertFalse((sample.root/"local"/"records216").exists())
        report = sample.company(prospect_id=plan, sector_csv=annotated("IND","IND.US"))
        self.assertEqual(report["policy"]["decision"],"入选")

    def test_replay_checks_stock_and_market_beyond_anchor(self):
        sample = self.calibration()
        key = sample.save(sample.manual())
        sample.now = datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        opts = dict(stock_csv=annotated("AAA","AAA.US"), market_csv=annotated("MKT","SPY.US"),
                    symbol="AAA.US", benchmark="SPY.US", basis="split")
        self.assertAlmostEqual(sample.history(key, **opts)["rows"][0]["excess"], -.04359593, 7)
        for field in ("stock_csv","market_csv"):
            lines = opts[field].splitlines()
            bad = "\n".join("2026-11-20,97,97.2,96.8,97,100,OTHER.US" if line.startswith("2026-11-20,")
                            else line for line in lines)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "证券代码"):
                sample.history(key, **dict(opts, **{field:bad}))

    def test_manifest_explicit_roles_and_old_six_columns(self):
        item = dict(id="sample", symbol="AAA.US", kind="EQUITY", currency="USD", basis="raw",
                    source="教学", observed_at="2026-12-12T22:00:00Z", benchmark="MKT.US",
                    stock="AAA.csv", market="MKT.csv", sector="IND.csv", sector_symbol="IND.US")
        for code in ("AAA","MKT","IND"):
            (self.root/(code+".csv")).write_text(teaching.csv_text(code),"utf8")
        self.assertEqual(casebook.load_series(item,self.root)[0]["symbol"], "AAA.US")
        for role in ("stock","market","sector"):
            path = self.root/item[role]
            raw = path.read_bytes()
            path.write_text(annotated("AAA","OTHER.US"),"utf8")
            with self.subTest(role=role), self.assertRaisesRegex(ValueError,"证券代码"):
                casebook.load_series(item,self.root)
            path.write_bytes(raw)

    def test_only_visible_features_are_compared(self):
        feat = self.root/"columns.csv"
        feat.write_text("date,observed_at,turnover,ticker\n2026-06-10,2026-06-10T21:00:00Z,1,XYZ.US\n","utf8")
        bars = [["2026-06-10",20,22,19,21,7000]]
        with self.assertRaisesRegex(ValueError, "证券代码"):
            market.add_features(feat,bars,datetime.fromisoformat("2026-06-11T22:00:00Z"),"US","AAA.US")
        _, _, excluded = market.add_features(feat,bars,datetime.fromisoformat("2026-06-10T20:00:00Z"),"US","AAA.US")
        self.assertEqual(excluded, 1)

    def test_analyze_claimed_stock(self):
        path = self.root/"stock.csv"
        path.write_text(annotated("AAA","XYZ.US"),"utf8")
        args = analyze.make_parser().parse_args([str(path),"--as-of",teaching.DAY,"--symbol","AAA.US"])
        with self.assertRaisesRegex(ValueError,"证券代码"):
            analyze.analyze(args)

    def test_implicit_basis_conflicts_across_roles(self):
        stock,market = self.root/"a.csv",self.root/"b.csv"
        stock.write_text(annotated("AAA","raw","basis"),"utf8")
        for value in ("split","invalid"):
            market.write_text(annotated("MKT",value,"basis"),"utf8")
            opts = analyze.make_parser().parse_args([str(stock),"--market",str(market),"--as-of",teaching.DAY])
            with self.assertRaisesRegex(ValueError,"复权"):
                analyze.analyze(opts)

    def test_cn_mode_checks_each_role_without_casebook(self):
        plain = self.root/"plain.csv"
        plain.write_text(teaching.csv_text("MKT"), "utf8")
        tagged = self.root/"tagged.csv"
        for symbol in ("AAA.US", "0700.HK", "000660.KS", "111111.KQ"):
            tagged.write_text(annotated("AAA", symbol), "utf8")
            for args in ([str(tagged), "--symbol", symbol],
                         ["--market", str(tagged), "--market-symbol", symbol],
                         ["--market", str(plain), "--sector", str(tagged), "--sector-symbol", symbol]):
                with self.subTest(symbol=symbol, role=args[-2]):
                    opts = analyze.make_parser().parse_args([*args, "--as-of", teaching.DAY, "--mode", "cn"])
                    with self.assertRaisesRegex(ValueError, "--mode cn"):
                        analyze.analyze(opts)
                    opts.mode = "other"
                    generic = analyze.analyze(opts)
                    self.assertTrue(any("通用模式禁用0AMV" in note for note in generic["notes"]))
                    if opts.market:
                        self.assertIn("跨市场禁用", generic["judgments"][0]["evidence"])

    def test_cn_mode_accepts_shanghai_and_shenzhen(self):
        path = self.root/"market.csv"
        for code in ("510300.SS", "159919.SZ"):
            path.write_text(annotated("MKT", code), "utf8")
            args = ["--market", str(path), "--market-symbol", code, "--as-of", teaching.DAY]
            cn = analyze.analyze(analyze.make_parser().parse_args([*args, "--mode", "cn"]))
            generic = analyze.analyze(analyze.make_parser().parse_args(args))
            self.assertNotIn("跨市场禁用", cn["judgments"][0]["evidence"])
            self.assertIn("跨市场禁用", generic["judgments"][0]["evidence"])

    def test_matching_us_csvs_cannot_enable_cn_flows(self):
        args = ["--as-of", teaching.DAY, "--cost", "10", "--source", "模拟"]
        for name, role, flag in (("AAA", "", "--symbol"), ("MKT", "--market", "--market-symbol"),
                                 ("IND", "--sector", "--sector-symbol")):
            path = self.root/(name+".csv")
            path.write_text(annotated(name, name+".US"), "utf8")
            if role:
                args.append(role)
            args.extend([str(path), flag, name+".US"])
        with self.assertRaisesRegex(ValueError, "--mode cn"):
            analyze.analyze(analyze.make_parser().parse_args([*args, "--mode", "cn"]))
        generic = analyze.analyze(analyze.make_parser().parse_args(args))
        judgments = {j["topic"]: j for j in generic["judgments"]}
        self.assertIn("跨市场禁用", judgments["环境"]["evidence"])
        self.assertIn("暂停新增", judgments["持仓"]["verdict"])

    def test_standalone_command_checks_every_visible_role(self):
        paths = {k: self.root/(k+".csv") for k in ("AAA","MKT","IND")}
        for role,flag in (("AAA","--symbol"),("MKT","--market-symbol"),("IND","--sector-symbol")):
            for key,path in paths.items():
                path.write_text(teaching.csv_text(key),"utf8")
            args = [str(paths["AAA"]),"--market",str(paths["MKT"]),"--sector",str(paths["IND"]),
                    "--as-of", teaching.DAY]
            tagged = annotated(role,role+".US")
            paths[role].write_text(tagged.replace(role+".US","OTHER.US",1),"utf8")
            with self.assertRaisesRegex(ValueError,"证券代码"):
                analyze.analyze(analyze.make_parser().parse_args(args))
            args.extend([flag,role+".US"])
            with self.assertRaisesRegex(ValueError,"证券代码"):
                analyze.analyze(analyze.make_parser().parse_args(args))
            paths[role].write_text(tagged,"utf8")
            self.assertEqual(analyze.analyze(analyze.make_parser().parse_args(args))["date"],teaching.DAY)

    def test_pool_import_identity(self):
        path = self.root/"demo.csv"
        now = datetime.fromisoformat("2026-12-14T22:00:00Z")
        with self.assertRaisesRegex(ValueError, "证券代码"):
            pools._validate_csv("AAA.US",annotated("AAA","XYZ.US").encode(),path,91,now)
        good = pools._validate_csv("AAA.US",annotated("AAA","aaa.us","证券代码").encode(),path,91,now)
        self.assertEqual(good["count"], 238)


if __name__ == "__main__":
    unittest.main()
