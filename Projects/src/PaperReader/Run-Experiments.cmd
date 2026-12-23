@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
"python\python.exe" -B -X utf8 -u "experiments\main.py" %*
set "rc=%errorlevel%"
if "%~1"=="" pause
exit /b %rc%
