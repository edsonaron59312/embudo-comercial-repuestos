$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

New-Item -ItemType Directory -Force -Path "$RootDir\logs" | Out-Null
$PythonExe = (Get-Command python).Source

Write-Host "=== Iniciando Plataforma Embudo Comercial (Arquitectura v5) ===" -ForegroundColor Cyan

# 1. Worker ETL e Indexacion Analitica
$existingWorker = Get-CimInstance Win32_Process -Filter "Name LIKE '%python%'" | Where-Object { $_.CommandLine -like "*app_embudo.worker*" }
if (-not $existingWorker) {
    $wkProc = Start-Process -FilePath $PythonExe -ArgumentList "-m", "app_embudo.worker" -WorkingDirectory $RootDir -WindowStyle Hidden -PassThru
    Write-Host "[OK] Worker ETL iniciado (PID $($wkProc.Id))" -ForegroundColor Green
} else {
    Write-Host "[OK] Worker ETL ya se encuentra activo (PID $($existingWorker[0].ProcessId))" -ForegroundColor Yellow
}

# 2. Servidor Web FastAPI
$existingWeb = Get-CimInstance Win32_Process -Filter "Name LIKE '%python%'" | Where-Object { $_.CommandLine -like "*app_embudo.main*" }
if (-not $existingWeb) {
    $webProc = Start-Process -FilePath $PythonExe -ArgumentList "-m", "app_embudo.main" -WorkingDirectory $RootDir -WindowStyle Hidden -PassThru
    Write-Host "[OK] Servidor Web FastAPI iniciado (PID $($webProc.Id))" -ForegroundColor Green
} else {
    Write-Host "[OK] Servidor Web FastAPI ya se encuentra activo (PID $($existingWeb[0].ProcessId))" -ForegroundColor Yellow
}

# 3. Tunel Cloudflare (si existe cloudflared.exe)
$CfExe = Join-Path $RootDir "cloudflared.exe"
$CfLog = Join-Path $RootDir "logs\tunnel_stdout.log"
$existingCf = Get-CimInstance Win32_Process -Filter "Name = 'cloudflared.exe'"
if ((Test-Path $CfExe) -and (-not $existingCf)) {
    $cfProc = Start-Process -FilePath $CfExe -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:5050" -WorkingDirectory $RootDir -RedirectStandardError $CfLog -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 6
    if (Test-Path $CfLog) {
        $match = Select-String -Path $CfLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -Last 1
        if ($match) {
            $pubUrl = $match.Matches[0].Value
            Set-Content -Path "$RootDir\logs\public_url.txt" -Value $pubUrl -Encoding UTF8
            Write-Host "[OK] Tunel Cloudflare activo (PID $($cfProc.Id)): $pubUrl" -ForegroundColor Green
        }
    }
} elseif ($existingCf) {
    Write-Host "[OK] Tunel Cloudflare ya se encuentra activo (PID $($existingCf[0].ProcessId))" -ForegroundColor Yellow
}

Start-Sleep -Seconds 3
& "$PSScriptRoot\estado_produccion.ps1"
