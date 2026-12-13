@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Installation du demarrage automatique

echo ============================================
echo   MathLibrary - Demarrage automatique
echo ============================================
echo.
echo Ceci va :
echo   1. Demarrer MathLibrary en arriere-plan (sans fenetre)
echo   2. Le relancer automatiquement a chaque ouverture de session Windows
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install-autostart.ps1"

echo.
echo Pour rendre le site accessible depuis l'iPad, lancez une fois :
echo   Setup-LAN-Access.bat
echo.
pause
