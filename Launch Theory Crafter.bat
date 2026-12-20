@echo off
cd /d "%~dp0" || exit /b 1
py -3 -m arena
if errorlevel 1 pause
