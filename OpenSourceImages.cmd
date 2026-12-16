@echo off
setlocal
chcp 65001 >nul
if not exist "%~dp0local\source-media\index.html" (
  echo 本机还没有来源图片。请从自己的备份恢复 local\source-media，详情见 docs\originals.md。
  pause
  exit /b 1
)
start "" "%~dp0local\source-media\index.html"
