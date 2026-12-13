@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MathLibrary - Synchronisation automatique

echo ============================================
echo   MathLibrary - Synchronisation automatique
echo ============================================
echo.
echo Ceci va :
echo   1. Demarrer la synchronisation en arriere-plan (sans fenetre)
echo   2. La relancer automatiquement a chaque ouverture de session Windows
echo.
echo Prerequis : sync\sync_config.json doit deja contenir api_base et token.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install-sync-autostart.ps1"

echo.
pause
