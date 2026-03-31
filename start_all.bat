@echo off
echo.
echo =====================================================
echo   RSU Link — Starting All Servers (Python 3.12)
echo =====================================================
echo.

REM ── Environment variables ──────────────────────────────
set GEMINI_API_KEY=AIzaSyCUFAV94J1pr91HRj4_xhtXLfReGYtOH0M
set SECRET_KEY=c3ae71fb6b211453e73d76615bfa15786

REM ── Check Python 3.12 is available ─────────────────────
py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.12 not found.
    echo.
    echo Please download it from:
    echo https://www.python.org/downloads/release/python-3128/
    echo.
    echo Then run:
    echo   py -3.12 -m pip install -r requirements.txt
    echo   py -3.12 -m pip install -r requirements_ai.txt
    echo.
    pause
    exit /b 1
)

echo [1/2] Starting main backend  (Flask)   on http://127.0.0.1:5000
start "RSU-Flask" cmd /k "py -3.12 backend.py"

timeout /t 2 /nobreak >nul

echo [2/2] Starting AI backend    (FastAPI) on http://127.0.0.1:5001
start "RSU-AI" cmd /k "py -3.12 ai_backend.py"

echo.
echo Both servers are starting in separate windows.
echo.
echo   Main backend : http://127.0.0.1:5000
echo   AI backend   : http://127.0.0.1:5001
echo.
echo Keep both windows open while using the app.
echo Press any key to close this window...
pause >nul
