@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%SystemRoot%\System32\chcp.com" 65001 >nul
pushd "%~dp0" || exit /b 1
set "ZETTA_EXE="
call tools\find_python.cmd
if defined ZETTA_EXE goto run_python
echo 请查阅 docs\local-backup.md。
set "result=2"
goto end
:run_python
"%ZETTA_EXE%" -I -B -X utf8 tools\local_backup.py restore --confirm
set "result=%errorlevel%"
:end
pause
popd
exit /b %result%
