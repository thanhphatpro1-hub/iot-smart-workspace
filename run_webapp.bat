@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Smart Workspace IoT - Local Streamlit Web App (T10, N06)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Missing virtual environment: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv ^&^& .\.venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

echo [INFO] Starting Streamlit dashboard on http://localhost:8501 ...
".venv\Scripts\python.exe" -m streamlit run "gateway\web_app.py" --server.port 8501
echo.
echo [INFO] Streamlit web app exited with code %ERRORLEVEL%.
pause
