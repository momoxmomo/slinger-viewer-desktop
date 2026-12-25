@echo off
rem ============================================================
rem  Slinger Viewer - build SlingerViewer.exe (double-click)
rem  Needs: Python 3.10+ 64bit (python.org) on this PC.
rem  Result: dist\SlingerViewer\SlingerViewer.exe  (no console window)
rem  Building needs VLC (64bit) in C:\Program Files\VideoLAN\VLC.
rem  The exe carries its own copy, so other PCs do not need VLC.
rem ============================================================
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Install Python 3.10+ 64bit from https://www.python.org/
  pause
  exit /b 1
)
if not exist .venv_build\Scripts\python.exe (
  py -3 -m venv .venv_build || goto :err
)
call .venv_build\Scripts\activate.bat
python -m pip install --upgrade pip || goto :err
pip install -r requirements.txt pyinstaller || goto :err
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
pyinstaller --noconfirm --clean SlingerViewer.spec || goto :err
echo.
echo Done: %~dp0dist\SlingerViewer\SlingerViewer.exe
echo Copy the whole dist\SlingerViewer folder to use it elsewhere.
explorer "%~dp0dist\SlingerViewer"
pause
exit /b 0
:err
echo.
echo [ERROR] build failed. See the messages above.
pause
exit /b 1
