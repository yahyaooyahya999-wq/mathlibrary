@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title MathLibrary - Synchronisation vers le site public

echo ============================================
echo   MathLibrary - Agent de synchronisation
echo ============================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

%PY% --version >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERREUR] Python est introuvable. Installez Python 3 puis relancez.
    echo.
    pause
    exit /b 1
)

%PY% -c "import requests, watchdog" >nul 2>nul
if %errorlevel% neq 0 (
    echo Installation des dependances de synchronisation...
    %PY% -m pip install --user -r requirements-sync.txt
    if %errorlevel% neq 0 (
        echo [ERREUR] Impossible d'installer les dependances.
        pause
        exit /b 1
    )
)

if not exist "sync\sync_config.json" (
    %PY% -m sync.main init-config
    echo.
    echo ============================================================
    echo  IMPORTANT : ouvrez sync\sync_config.json et renseignez :
    echo    - api_base : l'adresse https du site public
    echo    - token    : le SYNC_TOKEN fourni par le serveur
    echo  Puis relancez ce fichier.
    echo ============================================================
    echo.
    pause
    exit /b 1
)

%PY% -m sync.main check
if errorlevel 1 (
    echo.
    echo La connexion a echoue. Verifiez api_base / token / Internet.
    echo.
    pause
    exit /b 1
)

echo.
echo Synchronisation en continu (Ctrl+C pour arreter)...
echo.
%PY% -m sync.main run

echo.
echo Agent arrete.
pause
