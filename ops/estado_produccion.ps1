$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

Write-Host "`n=== Estado Operativo: Embudo Comercial v5 ===" -ForegroundColor Cyan

# 1. Procesos activos
$procs = Get-CimInstance Win32_Process -Filter "Name LIKE '%python%' OR Name = 'cloudflared.exe'" |
    Where-Object { $_.CommandLine -like "*app_embudo*" -or $_.Name -eq "cloudflared.exe" } |
    Select-Object ProcessId, Name, CommandLine
if ($procs) {
    $procs | Format-Table -AutoSize -Wrap
} else {
    Write-Host "No se detectaron procesos activos de app_embudo." -ForegroundColor Red
}

# 2. Healthcheck HTTP
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:5050/api/health" -TimeoutSec 5
    Write-Host "Healthcheck (/api/health):" -ForegroundColor Green
    $health | ConvertTo-Json -Depth 4
} catch {
    Write-Host "Healthcheck fallo: $($_.Exception.Message)" -ForegroundColor Red
}

# 3. Ultimos eventos de logs estructurados
foreach ($logName in @("web.log", "worker.log")) {
    $p = Join-Path $RootDir "logs\$logName"
    if (Test-Path $p) {
        Write-Host "`nUltimos 5 eventos en logs\$logName :" -ForegroundColor Yellow
        Get-Content -Path $p -Tail 5
    }
}
