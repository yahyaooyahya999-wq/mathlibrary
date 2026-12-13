@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM Runs MathLibrary in permanent/background mode (no console window, auto-restart).
REM This file is launched hidden by MathLibrary-Background.vbs.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

:loop
%PY% -m app.supervisor
timeout /t 5 /nobreak >nul
goto loop
