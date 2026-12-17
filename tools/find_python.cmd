@echo off
rem 由项目根目录中的入口调用。调用方已 setlocal 并关闭延迟展开。
rem 只搜索 PATH，跳过应用商店占位和项目目录中同名的程序。
set "ZETTA_EXE="
for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe "$PATH:python.exe" 2^>nul ^| %SystemRoot%\System32\findstr.exe /i /v /l /c:"\Microsoft\WindowsApps"') do if not defined ZETTA_EXE if /i not "%%~dpP"=="%CD%\" (
  set "ZETTA_CANDIDATE=%%~fP"
  call :probe
)
if defined ZETTA_EXE exit /b 0
rem 只枚举 py -3.14 等已注册的解释器，直接执行绝对路径，不触发安装。
for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe "$PATH:py.exe" 2^>nul ^| %SystemRoot%\System32\findstr.exe /i /v /l /c:"\Microsoft\WindowsApps"') do if not defined ZETTA_EXE if /i not "%%~dpP"=="%CD%\" (
  set "ZETTA_LAUNCHER=%%~fP"
  call :registered
)
if defined ZETTA_EXE exit /b 0
echo 未找到可用的 Python 3.14 或更高版本。请在支持 Python 3.14 的系统上安装完整版并加入 PATH，或使用 Open.cmd 便携入口。
exit /b 1

:registered
for /f "tokens=1,*" %%V in ('^""%%ZETTA_LAUNCHER%%" -0p 2^>nul ^| %SystemRoot%\System32\findstr.exe /i /v /l /c:"\Microsoft\WindowsApps"^"') do if not defined ZETTA_EXE (
  set "ZETTA_CANDIDATE=%%W"
  for /f "tokens=1,*" %%X in ("%%W") do if "%%X"=="*" set "ZETTA_CANDIDATE=%%Y"
  if defined ZETTA_CANDIDATE call :probe
)
exit /b 0

:probe
if not "%ZETTA_CANDIDATE:~1,2%"==":\" exit /b 1
if /i not "%ZETTA_CANDIDATE:~-11%"=="\python.exe" exit /b 1
if not exist "%ZETTA_CANDIDATE%" exit /b 1
"%ZETTA_CANDIDATE%" -I -S -B -c "import sys;sys.exit(sys.version_info[:2] < (3,14))" >nul 2>&1
if errorlevel 0 if not errorlevel 1 set "ZETTA_EXE=%ZETTA_CANDIDATE%"
exit /b 0
