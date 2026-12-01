# nebulous-inicio.ps1 - Arranque unificado de Nebulous (sobre OpenJarvis) en una sola ventana.
#
# Levanta, bajo demanda:  Ollama (modelo local)  +  puente del telefono (8765)  +  consola web (8000)
# y muestra un panel de estado con el progreso del puente.
#
# Al cerrar esta ventana (Ctrl+C o la X) se apaga TODO lo que se arranco desde aqui:
# los procesos van dentro de un "Job Object" de Windows que el sistema cierra al morir la ventana.
# Lo que ya estaba corriendo antes de abrirla no se toca.
#
# Uso:  powershell -NoProfile -ExecutionPolicy Bypass -File nebulous-inicio.ps1 [-SinConsola] [-SinPuente]
# (Sin tildes a proposito: Windows PowerShell 5.1 lee el archivo como ANSI.)

param(
    [switch]$SinConsola,             # no levantar la consola web de la tablet
    [switch]$SinPuente,              # no levantar el puente del telefono
    [switch]$SinNavegador,           # no abrir el centro de mando en el navegador
    [int]$PuertoPuente = 8765,
    [int]$PuertoConsola = 8000,
    [switch]$Ventana                 # interno: ya estamos en la ventana dedicada
)

# Siempre en una ventana propia: asi el Job Object solo abarca a Nebulous y no a tu terminal.
if (-not $Ventana) {
    $args2 = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Ventana',
               '-PuertoPuente', $PuertoPuente, '-PuertoConsola', $PuertoConsola)
    if ($SinConsola) { $args2 += '-SinConsola' }
    if ($SinPuente)  { $args2 += '-SinPuente' }
    if ($SinNavegador) { $args2 += '-SinNavegador' }
    Start-Process powershell -ArgumentList $args2
    return
}

$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Nebulous'
$Raiz        = Split-Path $PSScriptRoot -Parent
# Carpeta de OpenJarvis: [openjarvis] carpeta de nebulous.toml (por defecto C:\Proyectos\OpenJarvis)
$OJRepo      = 'C:\Proyectos\OpenJarvis'
$Toml        = Join-Path $Raiz 'nebulous.toml'
if (Test-Path $Toml) {
    $mm = Select-String -Path $Toml -Pattern "^\s*carpeta\s*=\s*['""](.+?)['""]" | Select-Object -First 1
    if ($mm) { $OJRepo = $mm.Matches[0].Groups[1].Value }
}
$Py          = Join-Path $OJRepo '.venv\Scripts\python.exe'
$Jarvis      = Join-Path $OJRepo '.venv\Scripts\jarvis.exe'   # CLI de OpenJarvis
$Puente      = Join-Path $Raiz 'puente\puente.py'
$Static      = Join-Path $OJRepo 'src\openjarvis\server\static\index.html'
$Ollama      = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$OJ          = Join-Path $env:USERPROFILE '.openjarvis'
$GamingState = Join-Path $OJ 'modo-gaming.state.json'
$Cfg         = Join-Path $OJ 'config.toml'
$Logs        = Join-Path $OJ 'logs'
New-Item -ItemType Directory -Force $Logs | Out-Null

# --- 1) Job Object: todo lo que arranque esta ventana muere con ella --------------------------
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class NebulousJob {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr a, string n);
    [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr j, int c, IntPtr i, uint l);
    [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr j, IntPtr p);
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    [StructLayout(LayoutKind.Sequential)] struct Basic {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit; public uint LimitFlags;
        public UIntPtr MinWS, MaxWS; public uint ActiveProcessLimit; public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass; }
    [StructLayout(LayoutKind.Sequential)] struct Io { public ulong a, b, c, d, e, f; }
    [StructLayout(LayoutKind.Sequential)] struct Ext { public Basic B; public Io I; public UIntPtr m1, m2, m3, m4; }
    static IntPtr job;
    // KILL_ON_JOB_CLOSE (0x2000): al cerrarse el ultimo handle (esta ventana) mueren todos los procesos del job.
    public static bool Start() {
        job = CreateJobObject(IntPtr.Zero, null);
        var e = new Ext(); e.B.LimitFlags = 0x2000;
        int len = Marshal.SizeOf(typeof(Ext)); IntPtr p = Marshal.AllocHGlobal(len);
        Marshal.StructureToPtr(e, p, false);
        bool ok = SetInformationJobObject(job, 9, p, (uint)len);
        // La propia ventana entra en el job: asi cada hijo (y nieto) lo hereda desde que nace.
        return ok && AssignProcessToJobObject(job, GetCurrentProcess());
    }
}
'@
if (-not [NebulousJob]::Start()) { Write-Warning 'No pude crear el Job Object: al cerrar con la X podrian quedar procesos.' }

# --- 2) Utilidades ------------------------------------------------------------------------------
function Test-Url([string]$Url) {
    try { Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 2 | Out-Null; $true } catch { $false }
}
function Test-Puerto([int]$P) { [bool](Get-NetTCPConnection -LocalPort $P -State Listen -ErrorAction SilentlyContinue) }

# IP del PC en la red local: la de la interfaz con puerta de enlace (WiFi o cable).
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
       Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { throw 'No hay conexion de red local: conecta el PC a la WiFi de casa.' }

$propios = @{}   # lo que arranco esta ventana (nombre -> proceso)
$avisos  = @()

# --- 3) Ollama (salvo modo gaming) ---------------------------------------------------------------
$gaming = Test-Path $GamingState
if ($gaming) {
    $avisos += 'Modo gaming ACTIVO: no arranco Ollama; todo ira a la nube.'
} elseif (Test-Url 'http://127.0.0.1:11434/api/version') {
    $avisos += 'Ollama ya estaba corriendo (no lo apago al salir).'
} else {
    foreach ($v in 'OLLAMA_KEEP_ALIVE', 'OLLAMA_MAX_LOADED_MODELS') {
        $val = [Environment]::GetEnvironmentVariable($v, 'User'); if ($val) { Set-Item "env:$v" $val }
    }
    $propios.Ollama = Start-Process $Ollama -ArgumentList 'serve' -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\ollama.out.log" -RedirectStandardError "$Logs\ollama.log"
}

# --- 4) Puente del telefono ---------------------------------------------------------------------
if (-not $SinPuente) {
    if (Test-Puerto $PuertoPuente) {
        $avisos += "El puente ya estaba corriendo en $PuertoPuente (no lo apago al salir)."
    } else {
        $env:OJ_PUENTE_PUERTO = "$PuertoPuente"
        $propios.Puente = Start-Process $Py -ArgumentList '-u', $Puente -WindowStyle Hidden -PassThru `
            -WorkingDirectory (Split-Path $Puente) `
            -RedirectStandardOutput "$Logs\puente.log" -RedirectStandardError "$Logs\puente.err.log"
    }
}

# --- 5) Consola web (tablet) --------------------------------------------------------------------
if (-not $SinConsola) {
    if (-not (Select-String -Path $Cfg -Pattern '^\s*api_key\s*=\s*"oj_sk_' -Quiet)) {
        $avisos += 'Consola web NO arrancada: falta la clave de API (jarvis auth create-key).'
    } elseif (-not (Test-Path $Static)) {
        $avisos += 'Consola web NO arrancada: la interfaz no esta compilada.'
    } elseif (Test-Puerto $PuertoConsola) {
        $avisos += "Algo ya usa el puerto $PuertoConsola (no arranco la consola)."
    } else {
        # --agent simple: la consola de la tablet no tiene herramientas (ni shell ni archivos).
        $propios.Consola = Start-Process $Jarvis -ArgumentList 'serve', '--host', $ip, '--port', $PuertoConsola, '--agent', 'simple' `
            -WindowStyle Hidden -PassThru -WorkingDirectory $OJRepo `
            -RedirectStandardOutput "$Logs\consola.out.log" -RedirectStandardError "$Logs\consola.log"
    }
}

# --- 5b) Centro de mando en el navegador ---------------------------------------------------------
$Centro = "http://127.0.0.1:$PuertoPuente"
if (-not $SinPuente -and -not $SinNavegador) {
    for ($i = 0; $i -lt 30; $i++) { if (Test-Url "$Centro/salud") { break }; Start-Sleep -Milliseconds 500 }
    # A traves de explorer.exe: le pasa la direccion al escritorio de Windows y termina, asi el
    # navegador NO queda dentro del Job Object (si no, cerrar Nebulous cerraria tambien tu navegador).
    Start-Process explorer.exe -ArgumentList $Centro
}

# --- 6) Panel de estado -------------------------------------------------------------------------
function Show-Estado {
    $ok  = { param($b) if ($b) { 'OK ' } else { '-- ' } }
    $oll = Test-Url 'http://127.0.0.1:11434/api/version'
    $mod = 'ninguno'
    if ($oll) { try { $m = (Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 2).models
                      if ($m) { $mod = ($m | ForEach-Object { $_.name }) -join ', ' } } catch {} }
    # Por puerto, no por HTTP: asi el panel no llena el registro del puente de "GET /salud".
    $pue = if ($SinPuente) { $null } else { Test-Puerto $PuertoPuente }
    $con = if ($SinConsola) { $null } else { Test-Url "http://${ip}:$PuertoConsola/health" }
    $vram = try { (nvidia-smi --query-gpu=memory.used --format=csv,noheader 2>$null) } catch { '?' }
    try { Clear-Host } catch {}
    Write-Host "  NEBULOUS  $(Get-Date -Format 'HH:mm:ss')   (Ctrl+C o cerrar la ventana = apagar todo)" -ForegroundColor Cyan
    Write-Host '  ------------------------------------------------------------------------'
    Write-Host ("  [{0}] Modelo local (Ollama)   en memoria: {1}" -f (& $ok $oll), $mod)
    if ($null -ne $pue) {
        Write-Host ("  [{0}] Puente telefono         http://{1}:{2}" -f (& $ok $pue), $ip, $PuertoPuente)
        Write-Host ("  [{0}] Centro de mando         {1}   (tablet: http://{2}:{3})" -f (& $ok $pue), $Centro, $ip, $PuertoPuente)
    }
    if ($null -ne $con) { Write-Host ("  [{0}] Consola web (tablet)    http://{1}:{2}" -f (& $ok $con), $ip, $PuertoConsola) }
    Write-Host ("        Modo gaming: {0}    VRAM usada: {1}" -f $(if (Test-Path $GamingState) { 'ACTIVO' } else { 'inactivo' }), $vram)
    foreach ($a in $avisos) { Write-Host "  ! $a" -ForegroundColor Yellow }
    if (-not $SinPuente -and (Test-Path "$Logs\puente.log")) {
        Write-Host '  --- Actividad del puente -----------------------------------------------'
        Get-Content "$Logs\puente.log" -Tail 30 -ErrorAction SilentlyContinue |
            Where-Object { $_ -notmatch 'GET /salud' } | Select-Object -Last 10 |
            ForEach-Object { Write-Host "  $_" -ForegroundColor DarkGray }
    }
}

try {
    while ($true) {
        Show-Estado
        foreach ($n in @($propios.Keys)) {
            if ($propios[$n].HasExited -and $n -ne 'Ollama') {   # Ollama puede apagarlo el modo gaming
                Write-Host "  ! $n se detuvo. Revisa $Logs\$($n.ToLower()).log" -ForegroundColor Red
            }
        }
        Start-Sleep -Seconds 3
    }
} finally {
    # Ctrl+C o X: al terminar este proceso, el Job Object apaga todo lo arrancado desde aqui
    # (incluidos los procesos hijos de jarvis.exe/python.exe y lo que arranque el puente).
    Write-Host "`n  Apagando Nebulous..." -ForegroundColor Cyan
}
