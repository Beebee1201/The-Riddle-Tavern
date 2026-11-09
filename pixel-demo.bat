@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" tools\demo_server.py
) else (
  python tools\demo_server.py
)
pause
