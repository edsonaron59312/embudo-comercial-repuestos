param(
    [switch]$IncluirTunel
)

$RootDir = Split-Path -Parent $PSScriptRoot
Write-Host "=== Deteniendo Servicios Embudo Comercial ===" -ForegroundColor Cyan

$pyProcs = Get-CimInstance Win32_Process -Filter "Name LIKE '%python%'" |
    Where-Object { $_.CommandLine -like "*app_embudo.main*" -or $_.CommandLine -like "*app_embudo.worker*" }

foreach ($p in $pyProcs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "[DETENIDO] PID $($p.ProcessId) -> $($p.CommandLine)" -ForegroundColor Yellow
}

if ($IncluirTunel) {
    $cfProcs = Get-CimInstance Win32_Process -Filter "Name = 'cloudflared.exe'"
    foreach ($c in $cfProcs) {
        Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "[DETENIDO] Tunel Cloudflare PID $($c.ProcessId)" -ForegroundColor Yellow
    }
} else {
    Write-Host "[INFO] Tunel Cloudflare conservado activo para mantener la URL publica (usa -IncluirTunel para cerrarlo)." -ForegroundColor Gray
}
