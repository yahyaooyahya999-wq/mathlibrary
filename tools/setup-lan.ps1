$port = 8765
$ruleName = "MathLibrary (TCP $port)"

try {
    $existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if (-not $existing) {
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Profile Any | Out-Null
        Write-Host "Regle pare-feu ajoutee pour le port $port." -ForegroundColor Green
    } else {
        Write-Host "La regle pare-feu existe deja." -ForegroundColor Green
    }
} catch {
    Write-Host "ERREUR pare-feu : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Adresses a utiliser depuis l'iPad / le telephone (meme Wi-Fi) :" -ForegroundColor Cyan
$ips = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
    Select-Object -ExpandProperty IPAddress -Unique

foreach ($ip in $ips) {
    Write-Host ("  http://{0}:{1}" -f $ip, $port)
}
