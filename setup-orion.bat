@echo off
REM ORION — first-time setup (Windows). Run once, then use start-orion.bat.
cd /d %~dp0
python --version >nul 2>&1 || (echo Install Python 3.12 or newer from python.org first. & pause & exit /b 1)
if not exist .venv (
    echo Creating virtual environment…
    python -m venv .venv
)
call .venv\Scripts\activate.bat
echo Installing requirements…
python -m pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Setting up PostgreSQL…
python scripts\setup_postgres.py
echo.
echo Setup done. Start ORION with start-orion.bat
pause
