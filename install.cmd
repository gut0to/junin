@echo off
rem Double-click to install and start Junin on Windows (needs Docker Desktop running).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
