@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto check_deps
python -m venv .venv
if errorlevel 1 goto failed
:check_deps
".venv\Scripts\python.exe" -c "import aiohttp" >nul 2>&1
if not errorlevel 1 goto launch
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:launch
".venv\Scripts\python.exe" -X utf8 bc.py ui %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Could not start BC CLUB. Install Python 3.10+ and try again.
echo Please keep this window open to read the error above.
pause
exit /b 1
