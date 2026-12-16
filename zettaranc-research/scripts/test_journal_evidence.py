"""日志证据的原段、版本、时间边界和模拟/个人隔离。"""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import allocation
import events
import journal_evidence as evidence
import macro
import compare
import monitor
import quality
import structure
import supply
import valuation


AT = "2026-06-16T19:00:00+08:00"
MANUAL = dict(kind="manual", title="收盘记录", source="本人观察", known="2026-06-12T15:30:00+08:00",
              text="模拟回踩支撑。\n成交量不足。")
NOTE = dict(kind="note", note="20250105", anchor="L153")


def attachment(r):
    return dict(kind="report", report_text=quality.encoded(r).decode())


def refresh_digest(row):
    row["sha256"] = quality.digest({k: v for k, v in row.items() if k != "sha256"})


class JournalEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def freeze(self, *items, at=AT, demo=True):
        return evidence.freeze(self.root, list(items), at, demo)

    def test_manual_at_utc_cutoff(self):
        rows = self.freeze(MANUAL, at="2026-06-12T07:30:00Z")
        self.assertEqual(rows, [dict(MANUAL, sha256=quality.digest(MANUAL))])
        self.assertIsNot(rows[0], MANUAL)
        with self.assertRaisesRegex(ValueError, "晚于"):
            self.freeze(MANUAL, at="2026-06-12T07:29:59.999999Z")
        self.assertEqual(self.freeze(dict(MANUAL, text="第一行\r\n第二行"))[0]["text"], "第一行\n第二行")
        self.assertFalse(list(self.root.iterdir()))

    def test_manual_fields(self):
        for patch_fields in (dict(title=""), dict(known="2026-06-01"), dict(title=" \n"), dict(text=""),
                             dict(source="资料" * 300), dict(text="标题\x00"), dict(text="长" * 4001),
                             dict(hash="xx"), dict(text={}), dict(kind="path")):
            with self.subTest(patch_fields=list(patch_fields)), self.assertRaises(ValueError):
                self.freeze(dict(MANUAL, **patch_fields))

    def test_bundle_limit(self):
        rows = [dict(MANUAL, title=str(i), text="甲" * 4000, source="乙" * 300) for i in range(8)]
        self.assertEqual(len(self.freeze(*rows[:7])), 7)
        with self.assertRaisesRegex(ValueError, "96 KiB"):
            self.freeze(*rows)
        for items in ([], [MANUAL, MANUAL], [MANUAL] * 9, [None]):
            with self.assertRaises(ValueError):
                self.freeze(*items)
        with self.assertRaises(ValueError):
            self.freeze(MANUAL, demo=1)

    def test_original_paragraph_and_standalone_replay(self):
        rows = self.freeze(NOTE, at="2025-01-05T16:00:00Z")
        self.assertIn("突破失败", rows[0]["text"])
        self.assertIn("未核实", rows[0]["source"])
        self.assertEqual(rows[0]["known"], "2025-01-06T00:00:00+08:00")
        with patch.object(evidence.lookup, "load", side_effect=AssertionError):
            self.assertEqual(evidence.validate(rows, AT), rows)
        with self.assertRaises(ValueError):
            self.freeze(NOTE, at="2025-01-05T15:59:59Z")

    def test_web_summary_latest_material_day(self):
        note = dict(kind="note", note="20250712", anchor="W3")
        with self.assertRaisesRegex(ValueError, "最晚资料日"):
            self.freeze(note, at="2026-02-11T15:59:59Z")
        row = self.freeze(note, at="2026-02-11T16:00:00Z")[0]
        self.assertEqual(row["cut"], "20260211")
        self.assertIn("失败情形", row["text"])
        self.assertIn("公开摘要", row["source"])

    def test_bad_anchor_and_unknown_publication(self):
        for note, anchor in (("20250906", "W1"), ("20250105", "W153"), ("20250105", "L153/.."),
                             ("../notes", "L1"), ("20261314", "L2"), ("20010101", "L123"), ("20250105", "L99999")):
            with self.subTest(note=note, anchor=anchor), self.assertRaises(ValueError):
                self.freeze(dict(kind="note", note=note, anchor=anchor))
        with self.assertRaises(ValueError):
            self.freeze(dict(NOTE, path="file.md"))

    def test_material_tamper(self):
        rows = self.freeze(MANUAL, NOTE)
        for field, value in (("text", "事后摘要"), ("sha256", "x"), ("title", "新标题"), ("extra", 3)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                evidence.validate([dict(rows[0], **{field: value})], AT)
        row = dict(rows[1], known="2025-01-01T00:00:00Z")
        refresh_digest(row)
        with self.assertRaisesRegex(ValueError, "日期"):
            evidence.validate([row], AT)

    def test_all_supported_modules(self):
        for module in (compare, monitor, macro, allocation, events, structure, valuation, supply):
            with self.subTest(module=module.__name__):
                report = module.run(self.root, dict(demo=True))
                row = self.freeze(attachment(report))[0]
                self.assertTrue(row["demo"])
                self.assertEqual(row["fingerprint"], report["fingerprint"])
                self.assertEqual(row["revision"], report["revision"])
                self.assertEqual(row["evidence_hash"], report["evidence_hash"])
                self.assertNotIn("report_text", row)
                self.assertIn(report["day"], row["text"])
                if module is monitor:
                    self.assertIn("衰减预警 2 组", row["text"])
                    self.assertIn("95%", row["text"])
        self.assertFalse(list(self.root.iterdir()))

    def test_origin_recomputed_even_after_rehash(self):
        report = macro.run(self.root, dict(demo=True))
        report["summary"][0] = "伪造的结论"
        report["fingerprint"] = quality.digest({k: v for k, v in report.items() if k not in ("fingerprint", "markdown")})
        report["markdown"] = macro.render(report)
        with self.assertRaisesRegex(ValueError, "复算"):
            self.freeze(attachment(report))

    def test_previous_monitoring_version(self):
        current = monitor.run(self.root, dict(demo=True))
        source = {k: v for k, v in current.items() if k not in ("fingerprint", "markdown")}
        source["version"] = "2.10.0"
        source["fingerprint"] = quality.digest(source)
        source["markdown"] = monitor.render(source)
        frozen = self.freeze(attachment(source))
        self.assertEqual(frozen[0]["version"], "2.10.0")
        self.assertEqual(frozen[0]["fingerprint"], source["fingerprint"])
        with self.assertRaisesRegex(ValueError, "复算"):
            self.freeze(attachment(dict(source, markdown="更改的原报告")))

    def test_report_times(self):
        report = monitor.run(self.root, dict(demo=True))
        with self.assertRaisesRegex(ValueError, "晚于"):
            self.freeze(attachment(report), at=report["at"])
        row = self.freeze(attachment(report))[0]
        self.assertEqual(row["known"], "2026-06-15T12:00:00+08:00")
        strict = monitor.run(self.root, dict(demo=True, strict=True))
        self.assertEqual(self.freeze(attachment(strict), at=strict["at"])[0]["known"], strict["at"])
        with self.assertRaisesRegex(ValueError, "晚于"):
            self.freeze(attachment(strict), at="2026-06-12T22:59:59+08:00")

    def test_session_isolation(self):
        payload = attachment(macro.run(self.root, dict(demo=True)))
        with self.assertRaisesRegex(ValueError, "混用"):
            self.freeze(payload, demo=False)
        with self.assertRaisesRegex(ValueError, "混用"):
            self.freeze(attachment(dict(schema="monitor-1", demo=False)))
        with self.assertRaisesRegex(ValueError, "混用"):
            self.freeze(attachment(dict(schema="monitor-1", demo=1)))

    def test_personal_report_batch_and_archive(self):
        data = quality.parse(macro.DEMO.read_bytes())
        stamp = "2026-06-14T01:00:00+00:00"
        with patch.object(quality, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime.fromisoformat(stamp)
            token = quality.preview(self.root, data)["token"]
            quality.save(self.root, data, token)
        report = macro.run(self.root, dict(demo=False, q="GLOBAL", at=macro.AT, day=macro.DAY))
        with self.assertRaisesRegex(ValueError, "晚于"):
            self.freeze(attachment(report), demo=False, at="2026-06-14T00:59:59Z")
        rows = self.freeze(attachment(report), demo=False, at=stamp)
        self.assertFalse(rows[0]["demo"])
        self.assertEqual(rows[0]["known"], stamp)
        with patch.object(macro, "verify_report", side_effect=AssertionError):
            self.assertEqual(evidence.validate(rows, AT), rows)
        with TemporaryDirectory() as new:
            with self.assertRaisesRegex(ValueError, "复算"):
                evidence.freeze(Path(new), [attachment(report)], AT, False)

    def test_bad_json_and_unsupported_report(self):
        for raw in ("", "xx", '{"demo":true,"demo":true}', '{"demo":true,"schema":"other-1"}',
                    '{"demo":true,"schema":true}', '{"demo":true,"schema":[]}', " " * (6 * 1024 * 1024 + 1)):
            with self.assertRaises(ValueError):
                self.freeze(dict(kind="report", report_text=raw))

    def test_report_fields_checked_without_external_reads(self):
        row = self.freeze(attachment(macro.run(self.root, dict(demo=True))))[0]
        for k, value in (("strict", 1), ("schema", False), ("revision", "x"),
                         ("known", "2026-01-01T12:00:00Z"), ("collected", "2026-07-01T12:00:00Z")):
            item = dict(row, **{k: value})
            refresh_digest(item)
            with self.subTest(field=k), self.assertRaises(ValueError):
                evidence.validate([item], AT)


if __name__ == "__main__":
    unittest.main()
