$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

New-Item -ItemType Directory -Force -Path "$RootDir\logs" | Out-Null
$PythonExe = (Get-Command python).Source

$existing = Get-CimInstance Win32_Process -Filter "Name LIKE '%python%'" |
    Where-Object { $_.CommandLine -like "*agente_pulso_whatsapp.py*" -and $_.CommandLine -like "*--loop*" }

if ($existing) {
    Write-Host "[OK] Agente Horario (Telegram + WhatsApp) ya se encuentra activo (PID $($existing[0].ProcessId))" -ForegroundColor Yellow
    exit 0
}

$proc = Start-Process -FilePath $PythonExe `
    -ArgumentList "-u", "agente_pulso_whatsapp.py", "--loop", "--canal", "auto", "--intervalo", "3600", "--hora-inicio", "8", "--hora-fin", "20" `
    -WorkingDirectory $RootDir `
    -RedirectStandardOutput "$RootDir\logs\pulso_stdout.log" `
    -RedirectStandardError "$RootDir\logs\pulso_stderr.log" `
    -WindowStyle Hidden `
    -PassThru

Write-Host "[OK] Agente Horario iniciado en segundo plano (PID $($proc.Id)) — canales configurados cada 1 hora (08:00-20:00)" -ForegroundColor Green
Write-Host "Logs: $RootDir\logs\pulso_alertas.log" -ForegroundColor Cyan
