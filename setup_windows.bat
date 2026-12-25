@echo off
setlocal
cd /d "%~dp0"
echo Slinger Viewer - one-time setup.
echo This window closes by itself when it finishes. It takes a few minutes the first time.
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python was not found.
    echo Install 64-bit Python 3.9 - 3.13 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" in the installer.
    goto :fail
)

if exist ".venv\setup_ok" del ".venv\setup_ok"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)

echo Installing libraries...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto :fail

".venv\Scripts\python.exe" -c "import PySide6"
if errorlevel 1 goto :fail

echo ok> ".venv\setup_ok"
exit /b 0

:fail
echo.
echo ===== SETUP FAILED =====
echo If the message above says "No matching distribution found for PySide6",
echo your Python is 32-bit, or too old / too new. Install 64-bit Python 3.12,
echo delete the ".venv" folder here, and try again.
echo Otherwise, please send the message above to the developer.
pause
exit /b 1
