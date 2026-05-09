@echo off
REM ASCII-only messages avoid cmd.exe encoding issues on Chinese Windows.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] python or py not found. Install Python 3 and add to PATH.
    pause
    exit /b 1
  )
)

echo [1/3] pip install -r requirements.txt ...
python -m pip install -r requirements.txt -q 2>nul
if errorlevel 1 py -3 -m pip install -r requirements.txt -q
if errorlevel 1 (
  echo [ERROR] pip failed. Run manually: pip install -r requirements.txt
  pause
  exit /b 1
)

echo [2/3] Starting Flask backend - window title lol-backend - keep it open.
echo       Frontend needs http://127.0.0.1:5050 or you get ECONNREFUSED.
where python >nul 2>nul
if not errorlevel 1 (
  start "lol-backend" cmd /k "cd /d %~dp0backend && python -u app.py"
) else (
  start "lol-backend" cmd /k "cd /d %~dp0backend && py -3 -u app.py"
)

echo Waiting 6s for backend...
timeout /t 6 /nobreak >nul

echo Probing http://127.0.0.1:5050/api/ping ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5050/api/ping' -TimeoutSec 5 -UseBasicParsing; Write-Host '[OK]' $r.Content } catch { Write-Host '[FAIL] No backend on 5050. Read errors in lol-backend window or run backend-only.bat'; exit 1 }"
if errorlevel 1 (
  echo.
  echo Frontend will still start; API proxy will fail until backend runs.
  pause
)

echo [3/3] Starting Vue dev server - window lol-frontend ...
if not exist "%~dp0frontend\node_modules" (
  echo First run: npm install ...
  pushd "%~dp0frontend"
  call npm install
  popd
)
start "lol-frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo Open in browser when ready: http://127.0.0.1:5173

echo.
echo Keep BOTH lol-backend and lol-frontend windows open.
echo If you only run npm run dev, you get ECONNREFUSED 127.0.0.1:5050
pause
