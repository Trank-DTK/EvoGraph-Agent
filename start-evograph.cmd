@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing Python environment. See docs\windows.md
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -B -X utf8 -m workbench --open
if errorlevel 1 pause
