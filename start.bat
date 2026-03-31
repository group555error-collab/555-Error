@echo off
echo ============================================
echo   RSU Link — Starting Backend
echo ============================================

REM ── Paste your Anthropic API key below ──────
set ANTHROPIC_API_KEY=AIzaSyA0SADVwNnmKoEAEMUZj3UL0y4JMAnJUJE

REM ── Start the Flask server ──────────────────
python backend.py

pause
