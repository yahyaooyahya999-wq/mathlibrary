@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM Permanent sync agent (hidden, auto-restart). Launched by MathLibrary-Sync.vbs.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

:loop
%PY% -m sync.main run
timeout /t 15 /nobreak >nul
goto loop
