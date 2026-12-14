@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Smart Workspace Chapter 4 Benchmark (gateway\benchmark.py)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Missing virtual environment: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv ^&^& .\.venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

echo [INFO] Running Chapter 4 latency, packet-loss, and microclimate benchmarks...
".venv\Scripts\python.exe" "gateway\benchmark.py" %*
echo.
echo [INFO] Benchmark exited with code %ERRORLEVEL%.
pause
