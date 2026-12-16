@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Flash Production Yolo:UNO Firmware (firmware\yolouno_node)
echo ============================================================

set "PIO_CMD=%USERPROFILE%\.platformio\penv\Scripts\pio.exe"
if exist "%PIO_CMD%" goto check_config

set "PIO_CMD="
for /f "delims=" %%I in ('where pio 2^>nul') do (
    if not defined PIO_CMD set "PIO_CMD=%%I"
)
if defined PIO_CMD goto check_config

echo [ERROR] PlatformIO CLI not found at "%USERPROFILE%\.platformio\penv\Scripts\pio.exe" or in PATH.
echo Please install PlatformIO IDE extension in VS Code or PlatformIO Core CLI.
pause
exit /b 1

:check_config
if not exist "firmware\yolouno_node\include\config.h" (
    echo [ERROR] Missing firmware\yolouno_node\include\config.h
    echo Please copy firmware\yolouno_node\include\config.example.h to config.h and enter your 2.4GHz Hotspot credentials.
    pause
    exit /b 1
)

findstr /C:"YOUR_PHONE_2_4GHZ_HOTSPOT_SSID" "firmware\yolouno_node\include\config.h" >nul 2>nul
if errorlevel 1 goto do_flash

echo [WARN] config.h still contains placeholder SSID "YOUR_PHONE_2_4GHZ_HOTSPOT_SSID"!
echo Please edit firmware\yolouno_node\include\config.h with your real 2.4GHz Wi-Fi Hotspot before flashing.
set "CONT_FLASH="
set /p "CONT_FLASH=Continue flashing anyway? [Y/N]: "
if /i "%CONT_FLASH%"=="Y" goto do_flash

echo [INFO] Aborted by user. Edit config.h and run flash_yolouno.bat again.
pause
exit /b 1

:do_flash
echo [INFO] Using PlatformIO: "%PIO_CMD%"
"%PIO_CMD%" run -d "firmware\yolouno_node" -t upload
set "UPLOAD_RC=%ERRORLEVEL%"
if not "%UPLOAD_RC%"=="0" (
    echo.
    echo [ERROR] Upload failed with code %UPLOAD_RC%. Check USB-C data cable and close any open Serial Monitor or Gateway process.
    pause
    exit /b %UPLOAD_RC%
)

echo.
echo [OK] Production firmware uploaded to Yolo:UNO successfully.
pause
exit /b 0
