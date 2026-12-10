@echo off
setlocal
cd /d "%~dp0"
title MathGenerator Build
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
    echo Build completed.
 ) else (
    echo Build failed. Exit code: %RESULT%
 )
pause
exit /b %RESULT%
