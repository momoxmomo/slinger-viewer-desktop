@echo off
rem  Run SlingerViewer without building an exe
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  py -3 -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
start "" ".venv\Scripts\pythonw.exe" run.py
