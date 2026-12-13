$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$vbs = Join-Path $project 'MathLibrary-Sync.vbs'
$config = Join-Path $project 'sync\sync_config.json'

if (-not (Test-Path $vbs)) {
    Write-Host "ERREUR: MathLibrary-Sync.vbs introuvable." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $config)) {
    Write-Host "ERREUR: sync\sync_config.json introuvable." -ForegroundColor Red
    Write-Host "Lancez d'abord Sync-MathLibrary.bat pour creer et configurer le fichier." -ForegroundColor Yellow
    exit 1
}

$startup = [Environment]::GetFolderPath('Startup')
$lnkPath = Join-Path $startup 'MathLibrary Sync.lnk'

$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnkPath)
$sc.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
$sc.Arguments = '"' + $vbs + '"'
$sc.WorkingDirectory = $project
$sc.Description = 'MathLibrary - synchronisation vers le site public'
$sc.WindowStyle = 7
$sc.Save()

# Start it right now (hidden)
Start-Process -FilePath 'wscript.exe' -ArgumentList ('"' + $vbs + '"') -WindowStyle Hidden

Write-Host ""
Write-Host "OK - La synchronisation demarre en arriere-plan et se relancera a chaque ouverture de session." -ForegroundColor Green
Write-Host "Raccourci cree : $lnkPath"
Write-Host ""
Write-Host "Statut : sync\status.json  |  Journal : sync\sync.log"
