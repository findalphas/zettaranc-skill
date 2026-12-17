"""在公开的教学数据上核对文件整理、归档读取与拒绝条件。"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from casebook import encoded, sha
import decision_policy
import prospect_ledger
import report_evidence
import selection_report
import source_layout as layout
import study


ROOT = Path(__file__).resolve().parents[2]


def reviewed_changes():
    data = (study.HERE/"fixtures"/"study-replay.json").read_bytes()
    if sha(data) != "0136fbf070021b97d6a3f4f034e78231f14a08d48c0f03e7f516629abc8957fa":
        raise AssertionError("战法研究重放依据已改变")
    return json.loads(data)["previous"]


def boundary_changes():
    data = (study.HERE/"fixtures"/"boundary-replay.json").read_bytes()
    if sha(data) != "ba6e567ab66f14e5acceec95019eea64238a13dd6863a89877fee38448cf5ac5":
        raise AssertionError("边界修订版重放依据已改变")
    return json.loads(data)["previous"]


def final_changes():
    data = (study.HERE/"fixtures"/"final-replay.json").read_bytes()
    if sha(data) != "151b9aed1ad0e3884cf6027d42ff03502cfe1bb7721e5a229c0cc37a097d7d60":
        raise AssertionError("收官版重放依据已改变")
    return json.loads(data)["previous"]


def corrections():
    data = (study.HERE/"fixtures"/"maintenance-replay.json").read_bytes()
    if sha(data) != "420a1a7c5b070954204a03640820a1ad59c3d3a42d9f6a435c844e4982a2dbe5":
        raise AssertionError("维护版重放依据已改变")
    return json.loads(data)["previous"]


def release_changes():
    data = (study.HERE/"fixtures"/"release-replay.json").read_bytes()
    if sha(data) != "dab0463e9516029b0bde94cab0f2d39913ac8dea006f28c67698d7943b4427a1":
        raise AssertionError("发布前的战法重放依据已改变")
    return json.loads(data)["previous"]


class LayoutTests(unittest.TestCase):
    def test_renames_are_exact_and_one_to_one(self):
        table = json.loads(layout.TABLE.read_bytes())
        files = table["files"]
        self.assertEqual(table["adapter"], sha256(Path(layout.__file__).read_bytes()).hexdigest())
        self.assertEqual(len(files), len({row["previous_path"] for row in files.values()}))
        for key, row in files.items():
            with self.subTest(path=key):
                actual = sha256((ROOT / key).read_bytes()).hexdigest()
                if key.startswith(layout.PREFIX) and Path(key).name in boundary_changes():
                    self.assertIsNone(layout.archive_paths({key: actual}))
                    actual = boundary_changes()[Path(key).name]
                if key.startswith(layout.PREFIX) and Path(key).name in final_changes():
                    self.assertIsNone(layout.archive_paths({key: actual}))
                    actual = final_changes()[Path(key).name]
                if key.startswith(layout.PREFIX) and Path(key).name in corrections():
                    self.assertIsNone(layout.archive_paths({key: actual}))
                    actual = corrections()[Path(key).name]
                if key.startswith(layout.PREFIX) and Path(key).name in release_changes():
                    self.assertIsNone(layout.archive_paths({key: actual}))
                    actual = release_changes()[Path(key).name]
                if key.startswith(layout.PREFIX) and Path(key).name in reviewed_changes():
                    self.assertIsNone(layout.archive_paths({key: actual}))
                    actual = reviewed_changes()[Path(key).name]
                self.assertEqual(row["current"], actual)
                self.assertEqual(layout.archive_paths({key: actual}),
                                 {row["previous_path"]: row["previous"]})
                self.assertIsNone(layout.archive_paths({key: "0" * 64}))

    def test_mutated_mapping_does_not_grant_compatibility(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "layout.json"
            table = json.loads(layout.TABLE.read_bytes())
            key = "tools/exchange_checks.py"
            row = table["files"][key]
            row["previous"] = "f" * 64
            path.write_text(json.dumps(table), "utf8")
            with patch.object(layout, "TABLE", path):
                self.assertIsNone(layout.archive_paths({key: row["current"]}))

    def test_unknown_and_duplicate_files_cannot_disappear(self):
        current = {"another.py": "0" * 64}
        self.assertEqual(layout.archive_scripts(current), current)
        entry = json.loads(layout.TABLE.read_bytes())["files"]["tools/delisting_checks.py"]
        self.assertIsNone(layout.archive_paths({"tools/delisting_checks.py": entry["current"],
                                                entry["previous_path"]: entry["previous"]}))
        self.assertIsNone(layout.archive_scripts({"source_layout.py": "0" * 64}))

    def test_old_method_and_prospect(self):
        # 取自整理前导出的旧计划，不能在测试中用现有代码计算期望值。
        self.assertEqual(prospect_ledger.PRIOR_POLICY,
                         "6a5e3bfe1ffb4c5ab95bc0e80dc0b55eb59e85051ea2e3398a3d6049c7a90e29")
        self.assertEqual(prospect_ledger.PRIOR_METHOD,
                         "95703077474c79f29afbebeb6b1b88facf3f8331c0966c5e9a10ed6d81d8a685")

        self.assertEqual(prospect_ledger.ARCHIVED_POLICY,
                         "a23c2cf2d629233dc6305778f68d1933b1498cbb6f9848dfbf14ce8fa1f782fd")
        self.assertEqual(prospect_ledger.ARCHIVED_METHOD,
                         "3c9296c9355810fb355e815b27f4c160f5f7dd35fd462e42905b79d894d83b82")

        self.assertEqual(decision_policy.identity(), "f8d9b74dbe3740d17ef173a7ef615ffb3acf5738b568e67f757af60ae33e8d34")
        self.assertEqual(prospect_ledger.method(), "fad3eafffc47dc3a15da311e1a63bc9386675a5f5fc53b103144b574161b98ba")

    def test_archived_plan_requires_full_identity(self):
        plan = dict(version="2.16.2", method=prospect_ledger.ARCHIVED_METHOD,
                    horizons=list(prospect_ledger.HORIZONS), rule="POLICY", guard=True,
                    policy=prospect_ledger.ARCHIVED_POLICY)
        self.assertFalse(prospect_ledger.current(plan))
        self.assertTrue(prospect_ledger.legacy(plan))
        self.assertTrue(prospect_ledger.legacy(dict(plan, version="2.16.1")))
        for changes in (dict(version="2.16.3"), dict(method=""), dict(guard=False),
                        dict(policy=prospect_ledger.PRIOR_POLICY), dict(horizons=[5])):
            self.assertFalse(prospect_ledger.legacy(dict(plan, **changes)))

    def test_prior_plans_price_only(self):
        plan = dict(version="2.16.1", method=prospect_ledger.PRIOR_METHOD,
                    horizons=list(prospect_ledger.HORIZONS), rule="B1")
        self.assertFalse(prospect_ledger.current(plan))
        self.assertTrue(prospect_ledger.legacy(plan))
        plan.update(rule="POLICY", guard=True, policy=prospect_ledger.PRIOR_POLICY)
        self.assertTrue(prospect_ledger.legacy(plan))
        for changes in (dict(method=""), dict(version="2.16.0"), dict(policy=""),
                        dict(guard=False), dict(horizons=[5])):
            self.assertFalse(prospect_ledger.legacy(dict(plan, **changes)))

    def test_previous_daily_context(self):
        current = report_evidence.versions()
        # 研究锁兼容性处理已改变，原日报如实提示复盘程序有变化。
        self.assertIsNone(layout.archive_scripts(current["context"]))
        # 还原整理前证据时，先确认发布前维护副本的完整上下文，保留原始断言。
        import archive_rules
        current["signal"] = dict(archive_rules.DAILY)
        changes = boundary_changes() | final_changes() | corrections() | release_changes()
        previous = {k: changes.get(k, v) for k, v in current["context"].items() if k != "quote_identity.py"}
        current["registry"] = dict(version="2.16.1",
                                   sha256="b3463cf0abc0f083c7f224f0eb8b8dc205d511fe3954485018e80f1a37d09da3")
        self.assertEqual(sha(encoded(dict(current, context=previous))),
                         "3cdd6a8072db97f6a1b0e877ff2d97cb7cb3669579acdaa16b6ab866f156d416")
        prior = layout.archive_scripts(dict(previous, **{"study.py": reviewed_changes()["study.py"]}))
        self.assertNotEqual(prior, current["context"])
        self.assertEqual(sha(encoded(dict(current, context=prior))),
                         "1ac0bcf32936290f13352cf2e7b283355f3bb28b688f2330503cb54b7bbe30f9")

    def test_previous_boundary_replay_requires_original_implementation(self):
        import archive_rules
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = study.demo_inputs(root)
            current,_ = study.prepare(manifest)
            old = study.before_patch(current["code"])
            self.assertEqual(sha(encoded(old)), "b0783b171eafdfd8745e70ae67b124e3c84e285ac435aed4c38fba6a44b3a732")
            for filename in ("price_math.py","engine.py","execution.py","extra.py"):
                self.assertIsNone(study.before_patch(current["code"] | {filename:"0"*64}))
            lock = dict(current,version="2.16.4",code=old)
            target = root/"old.json"
            target.write_bytes(encoded(lock) + b"\n")
            study.run(manifest, study.DEFAULT, target, root/"old")
            self.assertEqual((root/"old"/"lock.json").read_bytes(),target.read_bytes())
            with patch.dict(archive_rules.FROZEN, {"engine.py":"0"*64}):
                with self.assertRaisesRegex(ValueError,"冻结记录不匹配"):
                    study.run(manifest, study.DEFAULT, target, root/"bad")

    def test_latest_original_methods(self):
        plan = dict(version="2.16.4",method=prospect_ledger.METHOD_164,rule="POLICY",
                    horizons=list(prospect_ledger.HORIZONS),policy=prospect_ledger.POLICY_164,guard=True)
        self.assertTrue(prospect_ledger.legacy(plan))
        self.assertFalse(prospect_ledger.current(plan))
        self.assertFalse(prospect_ledger.legacy(dict(plan,policy=decision_policy.identity())))

    def test_frozen_research_before_final(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = study.demo_inputs(base)
            current, _ = study.prepare(manifest)
            old = study.before_final(current["code"])
            self.assertEqual(sha(encoded(old)), "ce365bb2e342926c288ca94c6fc1674ed99ac20286d0ea8a331eaf4e693ffa28")
            for name in ("engine.py", "quote_identity.py", "extra.py", "casebook.py"):
                self.assertIsNone(study.before_final(current["code"] | {name: "0"*64}))
            path = base / "sealed.json"
            lock = dict(current, version="2.16.3", code=old)
            path.write_bytes(encoded(lock) + b"\n")
            study.run(manifest, study.DEFAULT, path, base/"out")
            self.assertEqual((base/"out"/"lock.json").read_bytes(), path.read_bytes())
            for bad in (dict(lock, version="2.16.2"), dict(lock, version=current["version"]),
                        dict(lock, manifest="0"*64), dict(lock, code=current["code"])):
                path.write_bytes(encoded(bad) + b"\n")
                with self.assertRaisesRegex(ValueError, "冻结记录不匹配"):
                    study.run(manifest, study.DEFAULT, path, base/"bad")

    def test_last_public_lock_exact_replay(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = study.demo_inputs(base)
            current, _ = study.prepare(manifest)
            prior = study.before_corrections(current["code"])
            self.assertIsNotNone(prior)
            self.assertEqual(sha(encoded(prior)), "9da0574a2a1def19639f8c635ce999917eafc6499ed65e326b2a6d69a9d2bd94")
            self.assertIsNone(study.before_corrections(current["code"] | {"engine.py":"0"*64}))
            self.assertIsNone(study.before_corrections(current["code"] | {"extra.py":"0"*64}))
            lock = dict(current, version="2.16.2", code=prior)
            path = base / "prior.json"
            sealed = encoded(lock) + b"\n"
            path.write_bytes(sealed)
            study.run(manifest, study.DEFAULT, path, base/"out")
            self.assertEqual((base/"out"/"lock.json").read_bytes(), sealed)
            for bad in (dict(lock, version=current["version"]), dict(lock, manifest="0"*64),
                        dict(lock, code=current["code"]), dict(lock, version="2.16.1")):
                path.write_bytes(encoded(bad) + b"\n")
                with self.assertRaisesRegex(ValueError, "冻结记录不匹配"):
                    study.run(manifest, study.DEFAULT, path, base/"untrusted")

    def test_previous_release_lock_preserves_version_and_rejects_mixed_inputs(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = study.demo_inputs(base)
            current, _ = study.prepare(manifest)
            code = study.before_corrections(current["code"])
            old = study.before_release(code)
            self.assertEqual(old, code | release_changes())
            self.assertIsNone(study.before_release(code | {"casebook.py": "0"*64}))
            self.assertIsNone(study.before_release(code | {"extra.py": "0"*64}))
            prior = dict(current, version="2.16.1", code=old)
            sealed = encoded(prior) + b"\n"
            self.assertEqual(sha(sealed), "e098bce9acf08834cff8e2d0c062c0df9b7d50c73dee67aa40def26c1339b2d7")
            path = base / "maintenance.json"
            path.write_bytes(sealed)
            study.run(manifest, study.DEFAULT, path, base / "result")
            self.assertEqual((base/"result"/"lock.json").read_bytes(), sealed)
            for bad in (dict(current, code=old), dict(prior, code=code),
                        dict(prior, manifest="0"*64), dict(prior, version="2.16.0")):
                path.write_bytes(encoded(bad) + b"\n")
                with self.assertRaisesRegex(ValueError, "冻结记录不匹配"):
                    study.run(manifest, study.DEFAULT, path, base / "rejected")

    def test_runtime_replay_requires_exact_code_and_original_inputs(self):
        raw = (study.HERE/"fixtures"/"runtime-replay.json").read_bytes()
        self.assertEqual(sha(raw), "9d8524e772b64a687f8109cce7e5df01ec6729e693dd3b90020eabf6a2973403")
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = study.demo_inputs(base)
            current, _ = study.prepare(manifest, study.DEFAULT)
            code = study.before_release(study.before_corrections(current["code"]))
            current["version"] = "2.16.1"
            prior = study.before_runtime_upgrade(code)
            self.assertEqual(sha(encoded(prior)), "7de4b43040e19847fbd3c6d6976cc56d73674fb9561c3dc3bb3fea2f61e7caab")
            self.assertIsNone(study.before_runtime_upgrade(code | {"engine.py": "f"*64}))
            self.assertIsNone(study.before_runtime_upgrade(code | {"note_ledger.py": "0"*64}))
            path = base / "before.json"
            sealed = encoded(dict(current, code=prior)) + b"\n"
            path.write_bytes(sealed)
            study.run(manifest, study.DEFAULT, path, base / "replay")
            self.assertEqual((base / "replay" / "lock.json").read_bytes(), sealed)
            path.write_bytes(encoded(dict(current, code=prior, manifest="f"*64)) + b"\n")
            with self.assertRaisesRegex(ValueError, "冻结记录不匹配"):
                study.run(manifest, study.DEFAULT, path, base / "changed")

    def test_original_lock_runs_and_preserves_bytes(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = study.demo_inputs(base)
            current, _ = study.prepare(manifest, study.DEFAULT)
            self.assertIn("source_layout.py", current["code"])
            current["version"] = "2.16.1"
            pre_runtime = study.before_runtime_upgrade(study.before_release(study.before_corrections(current["code"])))
            self.assertIsNotNone(pre_runtime)
            before = study.previous_study_code(pre_runtime)
            self.assertIsNotNone(before)
            self.assertIsNone(study.previous_study_code(pre_runtime | {"engine.py": "f"*64}))
            clean = encoded(dict(current, code=before)) + b"\n"
            (base/"clean.json").write_bytes(clean)
            study.run(manifest, study.DEFAULT, base/"clean.json", base/"clean")
            self.assertEqual((base/"clean"/"lock.json").read_bytes(), clean)
            prior = dict(current, code=layout.archive_scripts(before))
            sealed = encoded(prior) + b"\n"
            self.assertEqual(sha(sealed), "94ba594a20181dfd79bf9a6a4b441447aaa549ace44c45225c5eae4ae2b3abd2")
            path = base / "original.json"
            path.write_bytes(sealed)
            study.run(manifest, study.DEFAULT, path, base / "output")
            self.assertEqual((base / "output" / "lock.json").read_bytes(), sealed)
            prior["code"]["study.py"] = "0" * 64
            path.write_bytes(encoded(prior) + b"\n")
            with self.assertRaisesRegex(ValueError, "冻结记录不匹配"):
                study.run(manifest, study.DEFAULT, path, base / "rejected")

    def test_altered_source_or_data_blocks_the_whole_experiment(self):
        actual = selection_report.digests(ROOT)
        from archive_rules import historical_inputs
        self.assertIsNone(layout.archive_paths(actual))
        self.assertIsNotNone(layout.archive_paths(historical_inputs(actual,"selection_report",paths=True)))
        for key in ("tools/selection_batch.py", "zettaranc-research/data/selection-events.json.gz",
                    "zettaranc-research/scripts/selection_report.py", "zettaranc-research/scripts/engine.py"):
            with self.subTest(path=key), patch.object(selection_report, "digests",
                                                     return_value={**actual, key: "f" * 64}):
                with self.assertRaisesRegex(ValueError, "实验数据或算法已变化"):
                    selection_report.current(ROOT)


if __name__ == "__main__":
    unittest.main()
