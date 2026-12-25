@echo off
chcp 65001 >nul
if not exist "%~dp0install_windows.ps1" (
    echo [ERROR] install_windows.ps1 was not found next to this script.
    echo Please EXTRACT ALL files from the .zip archive first, then double-click again.
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %EXIT_CODE%
