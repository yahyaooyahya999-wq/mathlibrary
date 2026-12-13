@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Acces iPad / reseau local

echo ============================================
echo   MathLibrary - Acces depuis iPad / telephone
echo ============================================
echo.
echo Ceci va autoriser le port 8765 dans le pare-feu Windows
echo (necessite les droits administrateur).
echo.

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Demande des droits administrateur...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup-lan.ps1"

echo.
pause
