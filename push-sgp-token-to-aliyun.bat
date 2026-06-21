@echo off
setlocal

cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1

where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] python or py not found.
        pause
        exit /b 1
    )
    py -3 scripts\push_sgp_token_to_server.py --ssh-host aliyun %*
) else (
    python scripts\push_sgp_token_to_server.py --ssh-host aliyun %*
)

if errorlevel 1 (
    echo.
    echo [ERROR] Failed. Make sure League client is open and logged in, and ssh aliyun works.
    pause
    exit /b 1
)

echo.
echo [OK] Token pushed. You can use PUUID direct sync on the web page.
pause
