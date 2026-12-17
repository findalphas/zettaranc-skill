@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%SystemRoot%\System32\chcp.com" 65001 >nul
pushd "%~dp0" || exit /b 1
set "ZETTA_EXE="
call tools\find_python.cmd
if defined ZETTA_EXE goto run_python
echo 请阅读 docs\getting-started.md 后重试。
goto fail
:run_python
"%ZETTA_EXE%" -I -B -X utf8 start.py --workbench --open
if errorlevel 1 goto fail
popd
exit /b 0
:fail
echo 初始化未完成，请保留窗口中的提示。
pause
popd
exit /b 1
