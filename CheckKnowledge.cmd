@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%SystemRoot%\System32\chcp.com" 65001 >nul
pushd "%~dp0" || exit /b 1
echo 将联网检查公开知识库、RSS 和搜索结果，只生成本地候选报告。
set "ZETTA_EXE="
call tools\find_python.cmd
if defined ZETTA_EXE goto run_python
echo 请先阅读 docs\getting-started.md。
goto fail
:run_python
"%ZETTA_EXE%" -E -s -B -X utf8 zettaranc-research\scripts\knowledge.py scan --live --open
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
