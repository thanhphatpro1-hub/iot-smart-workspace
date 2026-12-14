@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Smart Workspace IoT - PC Gateway Service (T08, T09, T15)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Missing virtual environment: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv ^&^& .\.venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

if not exist ".env" (
    echo [ERROR] Missing local configuration file: .env
    echo Please copy .env.example to .env and configure COREIOT_GATEWAY_TOKEN.
    pause
    exit /b 1
)

echo [INFO] Starting gateway\gateway_service.py using .venv...
".venv\Scripts\python.exe" "gateway\gateway_service.py"
echo.
echo [INFO] Gateway service exited with code %ERRORLEVEL%.
pause
