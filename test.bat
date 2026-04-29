@echo off
chcp 65001 > nul
cd /d "%~dp0\backend"
title CGV Monitor v2 - Tests
set PYTHONIOENCODING=utf-8
python -m tests.test_scenarios
echo.
pause
