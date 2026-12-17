@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%SystemRoot%\System32\chcp.com" 65001 >nul
pushd "%~dp0" || exit /b 1
set "ZETTA_EXE="
set "ZETTA_FORCE="
set "ZETTA_CHECK="
if /i "%~1"=="--portable" (
  set "ZETTA_FORCE=-Portable"
  shift
)
if /i "%~1"=="--check" set "ZETTA_CHECK=-Check"
if defined ZETTA_FORCE goto portable
call tools\find_python.cmd
if not defined ZETTA_EXE goto portable
if defined ZETTA_CHECK goto check
"%ZETTA_EXE%" -I -B -X utf8 start.py --workbench --open --no-install
goto done
:check
"%ZETTA_EXE%" -I -B -X utf8 start.py --no-install
if errorlevel 1 goto done
"%ZETTA_EXE%" -I -B -X utf8 start.py --no-install --check
goto done
:portable
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "tools\portable.ps1" %ZETTA_FORCE% %ZETTA_CHECK%
:done
set "ZETTA_STATUS=%errorlevel%"
popd
if "%ZETTA_STATUS%"=="0" exit /b 0
echo 初始化未完成。请查看上方提示及 docs\portable.md，或安装 Python 3.14 或更高版本后重试。
if not defined ZETTA_CHECK pause
exit /b %ZETTA_STATUS%
