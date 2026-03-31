@echo off
echo ============================================
echo   RSU Link — Backend Setup (Windows)
echo ============================================
echo.
echo Installing Python dependencies...
pip install flask flask-cors numpy anthropic
echo.
echo ============================================
echo   Setup complete!
echo   Next: edit start.bat and add your
echo         ANTHROPIC_API_KEY, then run it.
echo ============================================
pause
