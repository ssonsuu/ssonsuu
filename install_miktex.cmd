@echo off
setlocal
cd /d "%~dp0"
title MathGenerator LaTeX setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_miktex.ps1" %*
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
    echo LaTeX setup completed.
 ) else (
    echo LaTeX setup failed. Exit code: %RESULT%
 )
pause
exit /b %RESULT%
