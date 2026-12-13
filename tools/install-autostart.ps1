$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$vbs = Join-Path $project 'MathLibrary-Background.vbs'

if (-not (Test-Path $vbs)) {
    Write-Host "ERREUR: MathLibrary-Background.vbs introuvable." -ForegroundColor Red
    exit 1
}

$startup = [Environment]::GetFolderPath('Startup')
$lnkPath = Join-Path $startup 'MathLibrary.lnk'

$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnkPath)
$sc.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
$sc.Arguments = '"' + $vbs + '"'
$sc.WorkingDirectory = $project
$sc.Description = 'MathLibrary - bibliotheque locale (demarrage automatique)'
$sc.WindowStyle = 7
$sc.Save()

# Start it right now (hidden)
Start-Process -FilePath 'wscript.exe' -ArgumentList ('"' + $vbs + '"') -WindowStyle Hidden

Write-Host ""
Write-Host "OK - MathLibrary demarre en arriere-plan et se relancera a chaque ouverture de session." -ForegroundColor Green
Write-Host "Raccourci cree : $lnkPath"
Write-Host ""
Write-Host "Le site reste accessible sur ce PC : http://127.0.0.1:8765"
