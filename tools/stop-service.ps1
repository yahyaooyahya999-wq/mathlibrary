$ErrorActionPreference = 'SilentlyContinue'

$targets = Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -and (
        $_.CommandLine -like '*app.supervisor*' -or
        $_.CommandLine -like '*app.main*' -or
        $_.CommandLine -like '*MathLibrary-Service.bat*'
    ) -and $_.Name -notlike 'powershell*'
}
foreach ($t in $targets) {
    try { Stop-Process -Id $t.ProcessId -Force } catch {}
}

Start-Sleep -Milliseconds 500
$project = Split-Path -Parent $PSScriptRoot
Remove-Item (Join-Path $project 'server.lock') -ErrorAction SilentlyContinue

Write-Host "MathLibrary est arrete." -ForegroundColor Green
