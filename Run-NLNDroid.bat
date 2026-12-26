@echo off
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
  echo Khong tim thay Python. Hay cai Python 3.12+ truoc.
  pause
  exit /b 1
)
start "" pythonw "%~dp0NLNDroid.pyw"
