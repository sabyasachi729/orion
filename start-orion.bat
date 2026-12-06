@echo off
REM ORION — double-click to start (Windows).
REM First time: run setup-orion.bat once, then use this file.
cd /d %~dp0
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe start.py
) else (
    python start.py
)
pause
