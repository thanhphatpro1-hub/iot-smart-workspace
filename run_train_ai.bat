@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Smart Workspace AI Trainer & Evaluator (ai\train_model.py)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Missing virtual environment: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv ^&^& .\.venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

echo [INFO] Training RandomForestClassifier and exporting 300 DPI charts...
".venv\Scripts\python.exe" "ai\train_model.py" %*
echo.
echo [INFO] Trainer exited with code %ERRORLEVEL%.
pause
