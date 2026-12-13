@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Virtual environment not found. Run setup.bat first.
  pause
  exit /b 1
)
if "%~1"=="" (
  echo Usage: run_agent.bat "C:\path\to\your\project"
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m nemotron_agent %*
pause
