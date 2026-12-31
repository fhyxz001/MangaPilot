@echo off
setlocal EnableExtensions

title MangaPilot Launcher

set "ROOT=%~dp0"
if not defined PORT set "PORT=3001"
if not defined CONFIG_DIR set "CONFIG_DIR=%ROOT%config"
if not defined MANGAPILOT_DEV_PROXY_TARGET set "MANGAPILOT_DEV_PROXY_TARGET=http://localhost:%PORT%"

echo ========================================
echo   MangaPilot Windows Launcher
echo ========================================
echo Root:       %ROOT%
echo Backend:    http://localhost:%PORT%
echo Frontend:   http://localhost:5173
echo Config dir: %CONFIG_DIR%
echo.

where uv >nul 2>&1
if errorlevel 1 (
    echo [ERROR] uv not found. Please install uv first:
    echo         https://docs.astral.sh/uv/getting-started/installation/
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js not found. Please install Node.js LTS first:
    echo         https://nodejs.org/
    pause
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm not found. Please reinstall Node.js.
    pause
    exit /b 1
)

if not exist "%CONFIG_DIR%" (
    mkdir "%CONFIG_DIR%"
)

if not exist "%ROOT%backend\.venv" (
    echo [INFO] Installing backend dependencies...
    pushd "%ROOT%backend"
    uv sync
    if errorlevel 1 (
        popd
        echo [ERROR] Backend dependency installation failed.
        pause
        exit /b 1
    )
    popd
)

if not exist "%ROOT%frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd "%ROOT%frontend"
    call npm install
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend dependency installation failed.
        pause
        exit /b 1
    )
    popd
)

echo [INFO] Starting backend window...
start "MangaPilot Backend" /D "%ROOT%backend" cmd /k "set PORT=%PORT%&& set CONFIG_DIR=%CONFIG_DIR%&& set PYTHONUTF8=1&& uv run python -m app.main"

echo [INFO] Starting frontend window...
start "MangaPilot Frontend" /D "%ROOT%frontend" cmd /k "set MANGAPILOT_DEV_PROXY_TARGET=%MANGAPILOT_DEV_PROXY_TARGET%&& npm run dev"

echo [INFO] Waiting for frontend server (up to 30s)...
powershell -NoProfile -Command "$deadline=(Get-Date).AddSeconds(30); while((Get-Date) -lt $deadline){ try { $r=Invoke-WebRequest -Uri 'http://localhost:5173' -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -ge 200){ exit 0 } } catch {}; Start-Sleep -Milliseconds 800 }; exit 1" >nul 2>&1
if errorlevel 1 (
    echo [WARN] Frontend did not respond within 30s. Check the Frontend window logs.
) else (
    echo [INFO] Opening browser...
    start "" "http://localhost:5173"
)

echo.
echo [DONE] Services launched in separate windows:
echo   - MangaPilot Backend  (http://localhost:%PORT%)
echo   - MangaPilot Frontend (http://localhost:5173)
echo Close those two windows to stop the app.
echo.
pause
