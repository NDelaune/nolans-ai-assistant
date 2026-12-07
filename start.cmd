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
".venv\Scripts\python.exe" launcher_dependencies.py
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m assistant_app
exit /b %errorlevel%
