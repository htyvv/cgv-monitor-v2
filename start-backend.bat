@echo off
chcp 65001 > nul
cd /d "%~dp0\backend"
title CGV Monitor v2 - Backend (port 9876)
set PYTHONIOENCODING=utf-8

REM === ntfy.sh push notification (recommended) ===
REM See README. Subscribe to a unique topic in the ntfy app and set it here.
set NTFY_TOPIC=

python -u -m app.main
set EXITCODE=%ERRORLEVEL%

REM === Safety cleanup ===
REM Ctrl+C exits cleanly (no LISTENING leftovers).
REM Window-X / abnormal exit can leak a child; kill anything still on 9876.
echo.
echo === backend exited (code %EXITCODE%) -- cleaning up port 9876 ===
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:9876.*LISTENING"') do (
    echo   killing leftover PID=%%a
    taskkill /F /T /PID %%a >nul 2>&1
)
echo === done ===
pause
