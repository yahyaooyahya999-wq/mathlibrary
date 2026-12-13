@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title MathLibrary - Tronc Commun Scientifique

echo ============================================
echo   MathLibrary - Tronc Commun Scientifique
echo ============================================
echo.

REM Use Python launcher if available, fallback to python
where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

REM Check Python
%PY% --version >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERREUR] Python est introuvable. Installez Python 3 puis relancez.
    echo.
    pause
    exit /b 1
)

REM Install dependency (watchdog) if missing
%PY% -c "import watchdog" >nul 2>nul
if %errorlevel% neq 0 (
    echo Installation de la dependance watchdog...
    %PY% -m pip install --user watchdog
    if %errorlevel% neq 0 (
        echo [ERREUR] Impossible d'installer watchdog.
        echo Verifiez votre connexion Internet pour la premiere installation.
        pause
        exit /b 1
    )
)

echo Demarrage de MathLibrary...
echo Le site s'ouvrira automatiquement dans votre navigateur.
echo Pour arreter le serveur : fermez cette fenetre ou appuyez sur Ctrl+C.
echo.

%PY% -m app.main

echo.
echo MathLibrary est arrete.
pause
