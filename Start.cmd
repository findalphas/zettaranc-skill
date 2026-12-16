@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
python -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_python
py -3 -I -B -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
if not errorlevel 1 goto run_py
echo 需要 Python 3.9 或以上版本。请阅读 docs\getting-started.md 后重试。
goto fail
:run_py
py -3 -I -B -X utf8 start.py --workbench --open
goto check
:run_python
python -I -B -X utf8 start.py --workbench --open
:check
if errorlevel 1 goto fail
popd
exit /b 0
:fail
echo 初始化未完成，请保留窗口中的提示。
pause
popd
exit /b 1
