@echo off
chcp 65001 > nul
cd /d "%~dp0\backend"
title CGV Monitor v2 - Make Migration
set PYTHONIOENCODING=utf-8

set /p MSG=Migration message (e.g. "add seat_data column"):
if "%MSG%"=="" (
  echo Aborted.
  pause
  exit /b 1
)
echo.
echo === Generating migration: %MSG% ===
python -m alembic revision --autogenerate -m "%MSG%"
echo.
echo Review the generated file in backend/alembic/versions/ then run migrate.bat to apply.
pause
