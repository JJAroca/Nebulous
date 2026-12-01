# nebulous-code.ps1 - Asistente de desarrollo LOCAL para tus proyectos.
# Por defecto todo se queda en el PC (Ollama). Solo usa Claude si pasas -Nube.
#
# Uso:
#   .\nebulous-code.ps1 -Indexar -Proyecto C:\Proyectos\MiApp          # indexa (una vez o tras cambios grandes)
#   .\nebulous-code.ps1 "Explica la arquitectura" -Proyecto C:\Proyectos\MiApp
#   .\nebulous-code.ps1 "Por que falla test_login?"                    # usa la carpeta actual
#   .\nebulous-code.ps1 "Revisa este modulo a fondo" -Nube             # envia fragmentos a Claude (explicito)
#
# Como funciona: indexar-codigo.py guarda fragmentos en ~/.openjarvis/knowledge.db (SQLite local) y
# consulta-codigo.py busca los relevantes y se los pasa al modelo (no depende de que use herramientas).
# (Sin tildes a proposito: Windows PowerShell 5.1 lee el archivo como ANSI.)

param(
    [Parameter(Position = 0)][string]$Pregunta,
    [string]$Proyecto = (Get-Location).Path,
    [switch]$Indexar,
    [switch]$Nube
)

$ErrorActionPreference = 'Stop'
$OJRepo      = if ($env:NEBULOUS_OPENJARVIS) { $env:NEBULOUS_OPENJARVIS } else { 'C:\Proyectos\OpenJarvis' }
$Python      = Join-Path $OJRepo '.venv\Scripts\python.exe'
$Aqui        = $PSScriptRoot
$Ollama      = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$GamingState = Join-Path $env:USERPROFILE '.openjarvis\modo-gaming.state.json'
# Las mismas que security.allowed_dirs de ~/.openjarvis/config.toml
$Cfg = Join-Path $env:USERPROFILE '.openjarvis\config.toml'
$RaicesPermitidas = @()
$linea = Select-String -Path $Cfg -Pattern '^\s*allowed_dirs\s*=\s*\[(.*)\]' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($linea) { $RaicesPermitidas = [regex]::Matches($linea.Matches[0].Groups[1].Value, "['""]([^'""]+)['""]") | ForEach-Object { $_.Groups[1].Value -replace '\\\\', '\' } }
if (-not $RaicesPermitidas) { throw "Define security.allowed_dirs en $Cfg (carpetas que el asistente puede leer)." }

$Proyecto = (Resolve-Path $Proyecto).Path
if (-not ($RaicesPermitidas | Where-Object { $Proyecto -like "$_*" })) {
    throw "La carpeta '$Proyecto' no esta dentro de las carpetas permitidas: $($RaicesPermitidas -join ', ')"
}

if ($Indexar) {
    Write-Host "Indexando $Proyecto (local, sin nube)..."
    & $Python "$Aqui\indexar-codigo.py" $Proyecto
    if (-not $Pregunta) { return }
}
if (-not $Pregunta) { throw 'Falta la pregunta. Ejemplo: .\nebulous-code.ps1 "Explica la arquitectura"' }

$extra = @()
if ($Nube) {
    if (-not $env:ANTHROPIC_API_KEY -and -not [Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User')) {
        throw 'ANTHROPIC_API_KEY no esta definida.'
    }
    $extra = @('--nube')
    Write-Host "AVISO: los fragmentos de codigo encontrados se enviaran a Claude." -ForegroundColor Yellow
} else {
    if (Test-Path $GamingState) {
        throw 'Modo gaming activo: el modelo local esta apagado. Desactivalo (accion=off) o usa -Nube.'
    }
    if (-not (Get-Process -Name 'ollama' -ErrorAction SilentlyContinue)) {
        # Ollama hereda OLLAMA_KEEP_ALIVE / OLLAMA_MAX_LOADED_MODELS del ambito Usuario.
        foreach ($v in 'OLLAMA_KEEP_ALIVE', 'OLLAMA_MAX_LOADED_MODELS') {
            $val = [Environment]::GetEnvironmentVariable($v, 'User'); if ($val) { Set-Item "env:$v" $val }
        }
        Start-Process -FilePath $Ollama -ArgumentList 'serve' -WindowStyle Hidden
        for ($i = 0; $i -lt 20; $i++) {
            Start-Sleep -Milliseconds 500
            try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; break } catch {}
        }
    }
}

& $Python "$Aqui\consulta-codigo.py" --proyecto $Proyecto --pregunta $Pregunta @extra
