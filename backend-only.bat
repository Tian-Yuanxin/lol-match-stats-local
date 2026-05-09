@echo off
REM ASCII-only - avoids cmd encoding issues.
title lol-backend-only
cd /d "%~dp0backend"

echo ========================================
echo   Flask backend only - keep this window open
echo   Expect: Running on http://127.0.0.1:5050
echo ========================================
echo.

where python >nul 2>nul
if not errorlevel 1 (
  python -u app.py
) else (
  py -3 -u app.py
)

echo.
echo Process exited. Check errors above.
pause
