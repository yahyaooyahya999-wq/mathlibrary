$ErrorActionPreference = 'SilentlyContinue'
$project = Split-Path -Parent $PSScriptRoot
$startup = [Environment]::GetFolderPath('Startup')
$lnkPath = Join-Path $startup 'MathLibrary Sync.lnk'

if (Test-Path $lnkPath) {
    Remove-Item $lnkPath -Force
    Write-Host "Raccourci de demarrage supprime." -ForegroundColor Green
} else {
    Write-Host "Aucun raccourci de demarrage trouve."
}

# Stop only the sync agent, never the local web server.
$procs = Get-CimInstance Win32_Process -Filter "Name like '%python%'" |
    Where-Object { $_.CommandLine -match 'sync\.main\s+run' }
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force
    Write-Host "Agent arrete (PID $($p.ProcessId))."
}

Write-Host ""
Write-Host "La synchronisation automatique est desactivee."
