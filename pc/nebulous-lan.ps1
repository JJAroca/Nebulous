# nebulous-lan.ps1 - Consola web de OpenJarvis para la tablet (red local).
# Bajo demanda: se ejecuta en primer plano y se detiene con Ctrl+C (no deja nada en segundo plano).
# Abre en la tablet: http://<IP-del-PC>:8000  y pega la clave de API en Ajustes.
# (Sin tildes a proposito: Windows PowerShell 5.1 lee el archivo como ANSI.)

$ErrorActionPreference = 'Stop'
$OJRepo      = if ($env:NEBULOUS_OPENJARVIS) { $env:NEBULOUS_OPENJARVIS } else { 'C:\Proyectos\OpenJarvis' }
$Jarvis      = Join-Path $OJRepo '.venv\Scripts\jarvis.exe'
$Static      = Join-Path $OJRepo 'src\openjarvis\server\static\index.html'
$Ollama      = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$GamingState = Join-Path $env:USERPROFILE '.openjarvis\modo-gaming.state.json'
$Cfg         = Join-Path $env:USERPROFILE '.openjarvis\config.toml'
$Puerto      = 8000

# 1) IP del PC en la red local (se detecta en cada arranque por si el DHCP la cambia).
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
       Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { throw 'No hay conexion de red local.' }

# 2) Requisitos de seguridad: clave de API configurada y UI compilada.
if (-not (Select-String -Path $Cfg -Pattern '^\s*api_key\s*=\s*"oj_sk_' -Quiet)) {
    throw 'No hay clave de API. Ejecuta primero: jarvis auth create-key'
}
if (-not (Test-Path $Static)) { throw 'La interfaz web no esta compilada (npm run build en frontend).' }

# 3) Motor: local salvo que el modo gaming este activo.
if (Test-Path $GamingState) {
    Write-Host 'Modo gaming activo: la consola usara solo la nube (Claude).' -ForegroundColor Yellow
} elseif (-not (Get-Process -Name 'ollama' -ErrorAction SilentlyContinue)) {
    foreach ($v in 'OLLAMA_KEEP_ALIVE', 'OLLAMA_MAX_LOADED_MODELS') {
        $val = [Environment]::GetEnvironmentVariable($v, 'User'); if ($val) { Set-Item "env:$v" $val }
    }
    Start-Process -FilePath $Ollama -ArgumentList 'serve' -WindowStyle Hidden
}

Write-Host "Consola de OpenJarvis en http://${ip}:$Puerto  (Ctrl+C para detener)" -ForegroundColor Green
Set-Location $OJRepo
# --agent simple: la consola de la tablet no tiene herramientas (ni shell ni archivos).
& $Jarvis serve --host $ip --port $Puerto --agent simple
