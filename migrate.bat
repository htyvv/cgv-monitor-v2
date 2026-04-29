@echo off
chcp 65001 > nul
cd /d "%~dp0\backend"
title CGV Monitor v2 - DB Migrate
set PYTHONIOENCODING=utf-8

echo === Apply pending migrations to DB ===
python -m alembic upgrade head
echo.
echo Done. Press any key to close.
pause > nul
