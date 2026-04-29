@echo off
chcp 65001 > nul
cd /d "%~dp0"
title CGV Monitor v2 - Stop All

echo === Stopping CGV Monitor v2 ===
echo.

REM 1) backend port 9876 -- kill the whole process tree
echo [1/3] backend (port 9876)...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:9876.*LISTENING"') do (
    echo   killing PID=%%a (tree)
    taskkill /F /T /PID %%a >nul 2>&1
)

REM 2) frontend port 5173 -- kill the whole process tree
echo [2/3] frontend (port 5173)...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:5173.*LISTENING"') do (
    echo   killing PID=%%a (tree)
    taskkill /F /T /PID %%a >nul 2>&1
)

REM 3) Residual python / vite processes that are not listening anymore
REM    (e.g. v1 cgv-monitor monitor.py, alembic CLI, e2e leak)
echo [3/3] residual python / vite processes...
powershell -NoProfile -Command "& { Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'monitor\.py|cgv-monitor|app\.main|app\.bootstrap|run_backend|alembic' } | ForEach-Object { Write-Host ('  killing python PID=' + $_.ProcessId); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Get-CimInstance Win32_Process -Filter \"Name='node.exe'\" | Where-Object { $_.CommandLine -match 'vite|cgv-monitor' } | ForEach-Object { Write-Host ('  killing node PID=' + $_.ProcessId); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } }"

echo.
echo === Done. Verifying ports are free... ===
netstat -ano | findstr /C:"127.0.0.1:9876" /C:"127.0.0.1:5173" | findstr LISTENING
if %ERRORLEVEL%==0 (
    echo   [WARN] some ports are still LISTENING. Check the PIDs above.
) else (
    echo   [OK] 9876 / 5173 both free
)
echo.
pause
