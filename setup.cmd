@echo off
setlocal
cd /d "%~dp0"
title MathGenerator Setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
    echo Setup completed.
 ) else (
    echo Setup failed. Exit code: %RESULT%
 )
pause
exit /b %RESULT%
