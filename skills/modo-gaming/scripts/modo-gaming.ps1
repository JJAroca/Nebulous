# modo-gaming.ps1 - Activa/desactiva el "modo gaming" de OpenJarvis.
#   on  : descarga modelos de Ollama de la VRAM, cierra Ollama y la GUI de OpenJarvis,
#         y enruta todas las consultas a la nube (Claude). 0 % consumo local.
#   off : restaura el motor local (Ollama + modelo local) y vuelve a abrir Ollama.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File modo-gaming.ps1 -Accion on|off|estado
# (Sin tildes a proposito: Windows PowerShell 5.1 lee el archivo como ANSI.)

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('on', 'off', 'estado')]
    [string]$Accion
)

$ErrorActionPreference = 'Continue'

$OJRepo      = if ($env:NEBULOUS_OPENJARVIS) { $env:NEBULOUS_OPENJARVIS } else { 'C:\Proyectos\OpenJarvis' }
$Jarvis      = Join-Path $OJRepo '.venv\Scripts\jarvis.exe'   # CLI de OpenJarvis
$Ollama      = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$OllamaApp   = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
$StateFile   = Join-Path $env:USERPROFILE '.openjarvis\modo-gaming.state.json'
$CloudModel  = 'claude-sonnet-5-5'
$LocalModel  = 'qwen2.5:3b'

function Set-JarvisConfig([string]$Key, [string]$Value) {
    $out = & $Jarvis config set $Key $Value 2>&1 | Select-Object -First 1
    Write-Output "  config: $out"
}

function Get-OwnAncestry {
    # PIDs del propio proceso y sus padres (jarvis skill run, uv, terminal...) para no cerrarlos.
    $ids = @()
    $cur = $PID
    for ($i = 0; $i -lt 15 -and $cur; $i++) {
        $ids += $cur
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$cur" -ErrorAction SilentlyContinue
        if (-not $p) { break }
        $cur = $p.ParentProcessId
    }
    return $ids
}

function Get-JarvisGuiProcesses {
    $skip = Get-OwnAncestry
    Get-CimInstance Win32_Process | Where-Object {
        ($skip -notcontains $_.ProcessId) -and
        ($_.CommandLine -notmatch '(puente|satelite)\\puente\.py') -and (   # el puente de Nebulous sobrevive
            # App de escritorio empaquetada
            $_.Name -match '^OpenJarvis.*\.exe$' -or
            # jarvis gui / serve / start desde el checkout (python, jarvis.exe, uv, node/vite)
            ($_.Name -match '^(python|pythonw|jarvis|uv|node)\.exe$' -and
             $_.CommandLine -match 'OpenJarvis|openjarvis' -and
             $_.CommandLine -match '\b(gui|serve|start|vite|uvicorn)\b')
        )
    }
}

function Get-LoadedModels {
    # Usa la API HTTP con timeout: el CLI "ollama ps" se queda esperando si el servidor esta cerrado.
    try {
        $r = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/ps' -TimeoutSec 3 -ErrorAction Stop
        return @($r.models | ForEach-Object { $_.name } | Where-Object { $_ })
    } catch { return @() }
}

switch ($Accion) {
    'on' {
        Write-Output '== Activando MODO GAMING =='

        # 1) Guardar la configuracion local actual para poder restaurarla.
        $cfgPath = Join-Path $env:USERPROFILE '.openjarvis\config.toml'
        $model = $LocalModel
        if (Test-Path $cfgPath) {
            $m = Select-String -Path $cfgPath -Pattern '^\s*default_model\s*=\s*"([^"]+)"' | Select-Object -First 1
            if ($m -and $m.Matches[0].Groups[1].Value -notmatch 'claude') { $model = $m.Matches[0].Groups[1].Value }
        }
        if (-not (Test-Path $StateFile)) {
            @{ local_model = $model; activated = (Get-Date).ToString('s') } | ConvertTo-Json | Set-Content -Path $StateFile -Encoding UTF8
        }

        # 2) Descargar de la memoria los modelos cargados (ollama stop).
        $loaded = Get-LoadedModels
        if ($loaded) {
            foreach ($mdl in $loaded) { & $Ollama stop $mdl 2>&1 | Out-Null; Write-Output "  ollama stop $mdl" }
        } else { Write-Output '  Ningun modelo cargado en Ollama.' }

        # 3) Cerrar Ollama (servidor y bandeja) para 0 % de RAM/VRAM/CPU local.
        $oll = Get-Process -Name 'ollama', 'ollama app', 'ollama_llama_server' -ErrorAction SilentlyContinue
        if ($oll) { $oll | Stop-Process -Force -ErrorAction SilentlyContinue; Write-Output "  Ollama cerrado ($($oll.Count) procesos)." }
        else { Write-Output '  Ollama no estaba en ejecucion.' }

        # 4) Cerrar la GUI / servidor de OpenJarvis.
        & $Jarvis stop 2>&1 | Out-Null
        $gui = Get-JarvisGuiProcesses
        if ($gui) {
            foreach ($g in $gui) { Stop-Process -Id $g.ProcessId -Force -ErrorAction SilentlyContinue; Write-Output "  Cerrado $($g.Name) (PID $($g.ProcessId))" }
        } else { Write-Output '  No habia procesos de GUI de OpenJarvis.' }

        # 5) Enrutar solo a la nube.
        Set-JarvisConfig 'engine.default' 'cloud'
        Set-JarvisConfig 'intelligence.preferred_engine' 'cloud'
        Set-JarvisConfig 'intelligence.default_model' $CloudModel

        if (-not $env:ANTHROPIC_API_KEY -and -not [Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User')) {
            Write-Output '  AVISO: ANTHROPIC_API_KEY no esta definida; las consultas fallaran hasta que la configures.'
        }
        Write-Output "MODO GAMING ACTIVO: consultas -> nube ($CloudModel). Consumo local: 0."
    }

    'off' {
        Write-Output '== Desactivando MODO GAMING =='
        $model = $LocalModel
        if (Test-Path $StateFile) {
            try { $st = Get-Content $StateFile -Raw | ConvertFrom-Json; if ($st.local_model) { $model = $st.local_model } } catch {}
        }

        # 1) Volver a abrir Ollama (bajo demanda; el modelo se carga en la primera consulta).
        if (-not (Get-Process -Name 'ollama' -ErrorAction SilentlyContinue)) {
            # shell_exec usa un entorno reducido: recargar las variables de Ollama del ambito Usuario
            foreach ($v in 'OLLAMA_KEEP_ALIVE', 'OLLAMA_MAX_LOADED_MODELS') {
                $val = [Environment]::GetEnvironmentVariable($v, 'User'); if ($val) { Set-Item "env:$v" $val }
            }
            # "ollama serve" directo: la app de bandeja de Ollama 0.40.x a veces no levanta su servidor.
            Start-Process -FilePath $Ollama -ArgumentList 'serve' -WindowStyle Hidden
            $ok = $false
            for ($i = 0; $i -lt 20; $i++) {
                Start-Sleep -Milliseconds 500
                try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $ok = $true; break } catch {}
            }
            Write-Output ("  Ollama iniciado: " + $(if ($ok) { 'OK' } else { 'sin respuesta todavia' }))
        } else { Write-Output '  Ollama ya estaba en ejecucion.' }

        # 2) Restaurar el enrutamiento local.
        Set-JarvisConfig 'engine.default' 'ollama'
        Set-JarvisConfig 'intelligence.preferred_engine' 'ollama'
        Set-JarvisConfig 'intelligence.default_model' $model

        Remove-Item $StateFile -Force -ErrorAction SilentlyContinue
        Write-Output "MODO GAMING DESACTIVADO: consultas -> local ($model en Ollama)."
    }

    'estado' {
        $active = Test-Path $StateFile
        Write-Output ("Modo gaming: " + $(if ($active) { 'ACTIVO' } else { 'inactivo' }))
        Write-Output ("Ollama en ejecucion: " + [bool](Get-Process -Name 'ollama' -ErrorAction SilentlyContinue))
        $loaded = Get-LoadedModels
        Write-Output ("Modelos en memoria: " + $(if ($loaded) { $loaded -join ', ' } else { 'ninguno' }))
        $gui = Get-JarvisGuiProcesses
        Write-Output ("Procesos GUI/servidor OpenJarvis: " + $(if ($gui) { ($gui | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ', ' } else { 'ninguno' }))
    }
}
