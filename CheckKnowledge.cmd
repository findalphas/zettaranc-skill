@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
echo 将联网检查公开知识库、RSS 和搜索结果，只生成本地候选报告。
python -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_python
py -3 -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_py
echo 需要 Python 3.9 或更高版本，请先阅读 docs\getting-started.md。
goto fail
:run_py
py -3 -E -s -B -X utf8 zettaranc-research\scripts\knowledge.py scan --live --open
goto check
:run_python
python -E -s -B -X utf8 zettaranc-research\scripts\knowledge.py scan --live --open
:check
if errorlevel 2 goto fail
if errorlevel 1 goto partial
popd
exit /b 0
:partial
echo 有来源未完成，现有报告可读。请查看报告中的缺项。
pause
popd
exit /b 1
:fail
echo 本次扫描没有完成。请保留提示并查看 docs\knowledge-updates.md。
pause
popd
exit /b 2
