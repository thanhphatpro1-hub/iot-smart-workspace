@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Flash Hardware Verification Firmware (firmware\test_hardware)
echo ============================================================

set "PIO_CMD="
where pio >nul 2>nul
if %ERRORLEVEL%==0 (
    set "PIO_CMD=pio"
) else if exist "%USERPROFILE%\.platformio\penv\Scripts\pio.exe" (
    set "PIO_CMD=%USERPROFILE%\.platformio\penv\Scripts\pio.exe"
)

if "%PIO_CMD%"=="" (
    echo [ERROR] PlatformIO CLI not found in PATH or "%USERPROFILE%\.platformio\penv\Scripts\pio.exe".
    echo Please install PlatformIO IDE extension in VS Code or PlatformIO Core CLI.
    pause
    exit /b 1
)

echo [INFO] Using PlatformIO: "%PIO_CMD%"
"%PIO_CMD%" run -d "firmware\test_hardware" -t upload
if not %ERRORLEVEL%==0 (
    echo.
    echo [ERROR] Upload failed with code %ERRORLEVEL%. Check USB-C data cable and COM port.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo [OK] Hardware verification firmware uploaded successfully.
set /p OPEN_MON=Open Serial Monitor at 115200 baud now to inspect 0x38 and LED logs? (Y/N): 
if /i "%OPEN_MON%"=="Y" (
    echo [INFO] Starting Serial Monitor (press Ctrl+C to exit)...
    "%PIO_CMD%" device monitor -d "firmware\test_hardware" -b 115200
)

echo.
pause
