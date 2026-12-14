@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Smart Workspace AI Dataset Collector (ai\collect_data.py)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Missing virtual environment: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv ^&^& .\.venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

echo [INFO] Launching guided dataset collection from SQLite WAL (keep run_gateway.bat running)...
".venv\Scripts\python.exe" "ai\collect_data.py" %*
echo.
echo [INFO] Collector exited with code %ERRORLEVEL%.
pause
