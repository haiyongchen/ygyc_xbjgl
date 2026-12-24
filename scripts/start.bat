@echo off
cd /d "%~dp0.."
node backend/service.js start
set "rc=%errorlevel%"
if /i not "%~1"=="nopause" pause
exit /b %rc%
