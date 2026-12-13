@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Arret du serveur

echo ============================================
echo   MathLibrary - Arret du serveur
echo ============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\stop-service.ps1"

echo.
pause
