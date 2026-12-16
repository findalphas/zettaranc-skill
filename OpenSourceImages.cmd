@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
python -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_python
py -3 -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_py
echo 需要 Python 3.9 或更高版本。请查阅 docs\source-archive.md。
set "result=2"
goto end
:run_py
py -3 -I -B -X utf8 tools\source_archive.py open
goto done
:run_python
python -I -B -X utf8 tools\source_archive.py open
:done
set "result=%errorlevel%"
:end
if not "%result%"=="0" pause
popd
exit /b %result%
