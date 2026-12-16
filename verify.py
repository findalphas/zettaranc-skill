"""离线核对公开版文件和市场行为。"""
from pathlib import Path
from hashlib import sha256
import subprocess
import sys
import os

# 官方离线验收只用仓库内置日历，不读取个人补表。
os.environ.pop("ZETTARANC_CALENDAR", None)

root = Path(__file__).resolve().parent
files = set()
for line in (root/"SHA256SUMS").read_text("utf8").splitlines():
    expected, rel = line.split("  ",1)
    path = (root/rel).resolve()
    if path in files or root not in path.parents or sha256(path.read_bytes()).hexdigest()!=expected:
        raise SystemExit("文件校验失败 "+rel)
    files.add(path)
for folder in [root,root/"zettaranc-research",root/"docs",root/"examples",root/"tools"]:
    entries = folder.iterdir() if folder==root else folder.rglob("*")
    for p in entries:
        if p.is_file() and p!=root/"SHA256SUMS" and "__pycache__" not in p.parts and p not in files:
            raise SystemExit("发现清单外文件 "+p.name)
print(f"通过 {len(files)} 项文件校验",flush=True)
scripts = root/"zettaranc-research"/"scripts"
py = [sys.executable,"-B","-X","utf8"]
for script in ("dossier.py","cohort.py","paper.py","market.py","analyze.py","casebook.py","study.py","portfolio.py",
               "workflow.py","schedule_review.py","knowledge.py","rule_review.py","atlas.py",
               "report_evidence.py","quality.py","valuation.py","supply.py","events.py","structure.py","macro.py","allocation.py","monitor.py","journal.py","compare.py",root/"tools"/"automation.py",root/"tools"/"source_archive.py",
               "evidence_layers.py",root/"start.py"):
    version = subprocess.check_output(py+[str(scripts/script),"--version"],encoding="utf8")
    if version.strip() != "zettaranc-research "+(root/"VERSION").read_text().strip():
        raise SystemExit("版本不符")
extra = sorted(scripts.glob("test_*215*.py")) + sorted((root/"tools").glob("test_*215*.py"))
extra += sorted(scripts.glob("test_*216*.py")) + sorted((root/"tools").glob("test_*216*.py"))
for suite in (*extra,"test_evidence_214.py","test_note_pool.py",root/"tools"/"test_public_markets.py","test_dossier.py","test_thesis.py","test_paper.py","test_cohort.py",root/"tools"/"test_v2_audit.py",
              "test_market.py","test_review.py","test_casebook.py","test_study.py","test_portfolio.py",
              "test_scan.py","test_tracking.py","test_schedule_review.py","test_workflow.py",
              "check_notes.py","test_notes.py","test_updates.py","test_discovery.py",
              "test_note_versions.py","test_rule_review.py","test_knowledge.py","test_atlas_terms.py",
              "test_atlas_evidence.py","test_atlas.py","test_trading_calendar.py","test_note_replay.py",
              "test_automation_engine.py",root/"tools"/"test_job_actions.py",root/"tools"/"test_automation.py",
              "test_quality_engine.py","test_quality.py","test_valuation_engine.py","test_valuation.py",
              "test_supply_engine.py","test_supply.py","test_event_window.py","test_events.py","test_korea.py",
              "test_structure_phase.py","test_structure_market.py","test_structure.py",
              "test_macro_data.py","test_macro_engine.py","test_macro.py",
              "test_attribution.py","test_exposure_risk.py","test_account_data.py","test_allocation.py",
              "test_monitor_data.py","test_monitor_windows.py","test_monitor_stats.py","test_monitor.py",
              "test_journal_store.py","test_journal_evidence.py","test_journal.py",
              "test_compare_technical.py","test_compare_fundamental.py","test_compare.py",
              "test_report_evidence.py","test_provenance.py",root/"tools"/"test_local_backup.py",
              root/"tools"/"test_archive_integrity.py",root/"tools"/"test_source_archive.py",
              root/"tools"/"test_originals.py",root/"tools"/"test_start.py",root/"tools"/"test_desk_pools.py",
              root/"tools"/"test_desk_library.py",root/"tools"/"test_desk_research.py",
              root/"tools"/"test_desk_server.py"):
    subprocess.run(py+[str(scripts/suite)], check=True)
print("PASS  v"+(root/"VERSION").read_text().strip()+" 公开版离线验收")
