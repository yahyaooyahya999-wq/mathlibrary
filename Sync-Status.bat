@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Statut de synchronisation

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

echo ============================================
echo   Statut de la synchronisation
echo ============================================
echo.

%PY% -m sync.main status

echo.
echo ---- 20 dernieres lignes du journal ----
powershell -NoProfile -Command "if (Test-Path 'sync\sync.log') { Get-Content 'sync\sync.log' -Tail 20 } else { Write-Host 'Aucun journal.' }"

echo.
pause
