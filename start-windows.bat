@echo off
setlocal EnableExtensions

title MangaPilot Launcher

set "ROOT=%~dp0"
if not defined PORT set "PORT=3001"
if not defined CONFIG_DIR set "CONFIG_DIR=%ROOT%config"
if not defined MANGAPILOT_DEV_PROXY_TARGET set "MANGAPILOT_DEV_PROXY_TARGET=http://127.0.0.1:%PORT%"

echo ========================================
echo   MangaPilot Windows Launcher
echo ========================================
echo Root:       %ROOT%
echo Backend:    http://127.0.0.1:%PORT%
echo Frontend:   http://127.0.0.1:5173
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

where yarn >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Yarn 1 not found. Install it with: npm install -g yarn@1.22.22
    pause
    exit /b 1
)

if not exist "%CONFIG_DIR%" (
    mkdir "%CONFIG_DIR%"
)

if not exist "%ROOT%backend\.venv\Scripts\python.exe" (
    echo [INFO] Installing backend dependencies...
    pushd "%ROOT%backend"
    uv sync --locked --no-dev --no-install-project --python 3.14
    if errorlevel 1 (
        popd
        echo [ERROR] Backend dependency installation failed.
        pause
        exit /b 1
    )
    popd
)

if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
    echo [INFO] Installing frontend dependencies...
    pushd "%ROOT%frontend"
    call yarn install --frozen-lockfile --non-interactive
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend dependency installation failed.
        pause
        exit /b 1
    )
    popd
)

set "HOST=127.0.0.1"
set "PYTHONUTF8=1"

echo [INFO] Starting backend window...
start "MangaPilot Backend" /D "%ROOT%backend" cmd /d /k "uv run --locked --no-dev --python 3.14 python -m app.main"

echo [INFO] Starting frontend window...
start "MangaPilot Frontend" /D "%ROOT%frontend" cmd /d /k "yarn vite --host 127.0.0.1 --port 5173 --strictPort"

echo [INFO] Waiting for both services (up to 45s)...
powershell -NoProfile -Command "$deadline=(Get-Date).AddSeconds(45); while((Get-Date) -lt $deadline){ try { $api=Invoke-WebRequest -Uri ('http://127.0.0.1:'+$env:PORT+'/health/ready') -UseBasicParsing -TimeoutSec 2; $web=Invoke-WebRequest -Uri 'http://127.0.0.1:5173' -UseBasicParsing -TimeoutSec 2; if($api.StatusCode -eq 200 -and $web.StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Milliseconds 800 }; exit 1" >nul 2>&1
if errorlevel 1 (
    echo [WARN] Services were not ready within 45s. Check both service windows.
) else (
    echo [INFO] Opening browser...
    start "" "http://127.0.0.1:5173"
)

echo.
echo [DONE] Services launched in separate windows:
echo   - MangaPilot Backend  (http://127.0.0.1:%PORT%)
echo   - MangaPilot Frontend (http://127.0.0.1:5173)
echo Close those two windows to stop the app.
echo.
pause
