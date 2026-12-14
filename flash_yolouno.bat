@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Flash Production Yolo:UNO Firmware (firmware\yolouno_node)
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

if not exist "firmware\yolouno_node\include\config.h" (
    echo [ERROR] Missing firmware\yolouno_node\include\config.h
    echo Please copy firmware\yolouno_node\include\config.example.h to config.h and enter your 2.4GHz Hotspot credentials.
    pause
    exit /b 1
)

findstr /C:"YOUR_PHONE_2_4GHZ_HOTSPOT_SSID" "firmware\yolouno_node\include\config.h" >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [WARN] config.h still contains placeholder SSID "YOUR_PHONE_2_4GHZ_HOTSPOT_SSID"!
    echo Please edit firmware\yolouno_node\include\config.h with your real 2.4GHz Wi-Fi Hotspot before flashing.
    set /p CONT_FLASH=Continue flashing anyway? (Y/N): 
    if /i not "%CONT_FLASH%"=="Y" (
        echo [INFO] Aborted by user. Edit config.h and run flash_yolouno.bat again.
        pause
        exit /b 1
    )
)

echo [INFO] Using PlatformIO: "%PIO_CMD%"
"%PIO_CMD%" run -d "firmware\yolouno_node" -t upload
if not %ERRORLEVEL%==0 (
    echo.
    echo [ERROR] Upload failed with code %ERRORLEVEL%. Check USB-C data cable and close any open Serial Monitor or Gateway process.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo [OK] Production firmware uploaded to Yolo:UNO successfully.
pause
