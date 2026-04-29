@echo off
chcp 65001 > nul
cd /d "%~dp0\backend"
title CGV Monitor v2 - Bootstrap (catalog sync + default monitor + 1 poll)
set PYTHONIOENCODING=utf-8

echo === Initializing DB + syncing catalog + creating default monitor ===
echo This takes about 30-40 seconds.
echo.
python -u -m app.bootstrap poll-once
echo.
echo === Done. Now run start-backend.bat then start-frontend.bat. ===
pause
