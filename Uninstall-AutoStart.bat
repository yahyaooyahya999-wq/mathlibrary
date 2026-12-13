@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Desinstallation du demarrage automatique

echo ============================================
echo   MathLibrary - Arret et suppression
echo ============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\uninstall-autostart.ps1"

echo.
pause
