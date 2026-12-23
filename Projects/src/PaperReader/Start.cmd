@echo off
setlocal
cd /d "%~dp0"
"python\python.exe" -B "manage.py" start
if errorlevel 1 (
 echo Failed. Please read the message above.
 pause
 exit /b 1
)
