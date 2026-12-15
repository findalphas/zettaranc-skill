"""离线核对原段、概念、发布时间和反面依据。只使用公开基础库。"""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import history
import ledger
import note_history as notes
import note_ledger
import views
from lookup import data, entries


class NoteTests(unittest.TestCase):
    def command(self, script, *args, code=0):
        target = Path(__file__).with_name(script + ".py")
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(target), *args],
                              capture_output=True, encoding="utf8")
        self.assertEqual(proc.returncode, code, proc.stderr)
        return proc.stdout

    def test_separate_modules(self):
        self.assertTrue(callable(history.analogues))
        self.assertTrue(callable(ledger.amount))
        self.assertEqual(note_ledger.ROOT, data.parent.parent / "local" / "updates")
        self.assertNotIn(data, note_ledger.ROOT.parents)

    def test_corpus(self):
        sessions = notes.sessions()
        self.assertEqual(len(sessions), 146)
        self.assertEqual(sum(s["local"] for s in sessions.values()), 60)
        self.assertEqual(len(notes.articles()), 647)
        self.assertFalse(notes.eligible("20250906", "99991231"))

    def test_graph_and_references(self):
        graph = notes.graph()
        self.assertEqual(len(graph), 106)
        self.assertEqual(sum(bool(n["git"]) for n in graph.values()), 88)
        for n in graph.values():
            self.assertTrue(set(n["K"] + n["W"]) <= graph.keys())
            self.assertTrue(set(n["hits"] + n["cited"]) <= notes.articles().keys())
        refs = {e["ref"] for t in views.dataset([]).values() for e in t["events"] if ":" in e["ref"]}
        self.assertEqual(notes.MATERIALS.keys(), notes.BOOK.keys())
        for topic in notes.BOOK:
            proof = notes.proof(topic, "99991231")
            self.assertTrue(set(proof["concepts"]) <= graph.keys())
            refs.update(proof["notes"])
        for ref in refs:
            self.assertIn(ref[9:], dict(entries(data / "notes" / (ref[:8] + ".md"))))

    def test_material_clock(self):
        self.assertNotIn("20260412:W2", notes.proof("位置版", "20260412")["notes"])
        self.assertIn("20260412:W2", notes.proof("位置版", "20260413")["notes"])
        for end in ("20240101", "20251230", "20260416"):
            for topic in notes.BOOK:
                proof = notes.proof(topic, end)
                for q in proof["notes"]:
                    self.assertLessEqual(notes.sessions()[q[:8]]["cut"], end)
                    self.assertLessEqual(q[:8], end)
                for key in proof["materials"]:
                    self.assertLessEqual(notes.articles()[key]["date"], end)

    def test_strict_proof(self):
        base = notes.proof("B2", "20261214")
        strict = notes.proof("B2", "20261214", strict=True)
        self.assertIn("20250824:L23", base["notes"])
        self.assertNotIn("20250824:L23", strict["notes"])
        self.assertIn("20260325:W1", strict["notes"])
        self.assertEqual(base["materials"], strict["materials"])

    def test_strict_lookup(self):
        flags = ("--base-only", "--strict", "--end", "20261214")
        self.command("lookup", "--at", "20250824:L23", *flags, code=2)
        self.assertIn("20260325:W1", self.command("lookup", "--at", "20260325:W1", *flags))
        self.command("lookup", "--name", "688981", *flags, code=2)

    @patch("views.records", return_value=[])
    @patch("note_ledger.records", return_value=[])
    def test_text_cutoff(self, *_):
        self.assertNotIn("20260322", str(notes.timeline("20260315", "铜", "江铜")))
        self.assertIn("20260322:L16", str(notes.timeline("20260322", "铜", "江铜")))
        self.assertNotIn("20260322:L16", str(notes.timeline("20260322", "铜", "江铜", strict=True)))

    def test_topic_cli(self):
        args = ("--topic", "B2", "--end", "20260416", "--strict", "--json")
        result = json.loads(self.command("note_history", *args))
        self.assertEqual(result, notes.proof("B2", "20260416", strict=True))
        self.command("note_history", "--topic", "B2", code=2)
        self.command("note_history", "B2", "--end", "20260230", code=2)

    def test_concept_cli(self):
        result = json.loads(self.command("note_history", "B2", "--json"))
        self.assertIn("b2战法", result)
        self.assertEqual(result["b2战法"], notes.graph()["b2战法"])

    def test_analysis_uses_last_available_bar(self):
        result = json.loads(self.command("analyze", str(data/"examples"/"sh601138.csv"),
                            "--as-of", "2026-03-22", "--mode", "cn", "--format", "json"))
        self.assertEqual(result["note_cutoff"], {"day":"20260320", "strict":False})
        for judgment in result["judgments"]:
            self.assertEqual(judgment["knowledge"], notes.proof(judgment["topic"], "20260320"))
        self.assertNotIn("20260322:L16", str(result))

    def test_analysis_strict_references(self):
        result = self.command("analyze", str(data/"examples"/"sh601138.csv"), "--as-of",
                              "2026-08-31", "--mode", "cn", "--strict-notes")
        self.assertIn("data/notes/20260415.md#W2", result)
        self.assertNotIn(".md#L", result)

    @patch("views.records", return_value=[])
    @patch("note_ledger.refs", return_value={})
    def test_term_integration(self, *_):
        import analyze
        args = analyze.make_parser().parse_args([str(data/"examples"/"sh600362.csv"),
                    "--mode", "cn", "--as-of", "2026-03-23", "--term", "江铜"])
        report = analyze.analyze(args)
        self.assertIn("data/notes/20260322.md#L16", analyze.render(report))
        args.term = "   "
        with self.assertRaises(ValueError):
            analyze.analyze(args)


if __name__ == "__main__":
    unittest.main()
