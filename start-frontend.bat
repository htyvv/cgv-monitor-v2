@echo off
chcp 65001 > nul
cd /d "%~dp0\frontend"
title CGV Monitor v2 - Frontend (port 5173)

REM npm wraps vite in a 4-step chain (npm.cmd -> cmd -> npm-cli.js -> node vite)
REM which often leaks child processes on Windows when the cmd window is closed.
REM npx -> node vite is a 2-step chain so the child dies with cmd.
call npx vite
set EXITCODE=%ERRORLEVEL%

REM === Safety cleanup: kill any leftover process still on 5173 ===
echo.
echo === frontend exited (code %EXITCODE%) -- cleaning up port 5173 ===
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:5173.*LISTENING"') do (
    echo   killing leftover PID=%%a
    taskkill /F /T /PID %%a >nul 2>&1
)
echo === done ===
pause
