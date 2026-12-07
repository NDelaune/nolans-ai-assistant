@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Could not create a Python environment. Install Python 3.11 or newer from python.org.
    exit /b 1
  )
)
if not exist ".venv\assistant-deps.ready" (
  echo Installing dependencies into this project's virtual environment...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 exit /b 1
  type nul > ".venv\assistant-deps.ready"
)
".venv\Scripts\python.exe" -m assistant_app
exit /b %errorlevel%
