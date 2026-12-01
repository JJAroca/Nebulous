<#
.SYNOPSIS
  Certificados HTTPS para el centro de mando de Nebulous en tu red (micrófono en el móvil y la tablet).

.DESCRIPTION
  Crea en %USERPROFILE%\.openjarvis\https:
    ca.crt          CA local "Nebulous CA" -> se instala en el teléfono/tablet (es pública)
    servidor.crt    certificado del PC (IP de la red local, 127.0.0.1, localhost)
    servidor.key    clave privada del PC (solo legible por tu usuario)

  Seguridad:
    * La CA tiene "Name Constraints": SOLO puede certificar tu red local (/24), 127.0.0.0/8 y localhost.
      Aunque alguien la robara, no serviría para suplantar webs de internet en tus dispositivos.
    * La clave privada de la CA se BORRA al terminar: nadie (ni este PC) puede firmar más certificados.
      Para renovar o si cambia la IP, se vuelve a ejecutar y se reinstala ca.crt en los dispositivos.
    * Usa el openssl que trae Git (no instala nada).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File crear_certificados.ps1
#>
param([string]$Ip = "")

# "Continue": openssl escribe avisos normales en stderr; los fallos se detectan con $LASTEXITCODE (Paso).
$ErrorActionPreference = "Continue"
$openssl = "C:\Program Files\Git\usr\bin\openssl.exe"
function Paso([string]$que) { if ($LASTEXITCODE) { throw "openssl falló: $que" } }
if (-not (Test-Path $openssl)) { throw "No encuentro openssl de Git en $openssl" }
if (-not $Ip) {
    # IP del PC en la red local: la de la interfaz con puerta de enlace (WiFi o cable)
    $Ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } |
           Select-Object -First 1).IPv4Address.IPAddress
}
if (-not $Ip -or -not ([System.Net.IPAddress]::Parse($Ip).ToString() -match '^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)')) {
    throw "La IP '$Ip' no es de una red local privada."
}
$Red = $Ip -replace '\.\d+$', '.0'   # la /24 del PC: lo unico (ademas del propio PC) que la CA podra certificar

$dest = Join-Path $env:USERPROFILE ".openjarvis\https"
New-Item -ItemType Directory -Force $dest | Out-Null
$tmp = Join-Path $env:TEMP ("nebulous-ca-" + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null

try {
    # --- CA con restricciones de nombre (solo tu red) ---
    @"
[req]
distinguished_name = dn
x509_extensions = ext_ca
prompt = no
[dn]
CN = Nebulous CA (red local)
O = Nebulous
[ext_ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
nameConstraints = critical, permitted;IP:$Red/255.255.255.0, permitted;IP:127.0.0.0/255.0.0.0, permitted;DNS:localhost
"@ | Set-Content "$tmp\ca.cnf" -Encoding ascii
    & $openssl ecparam -name prime256v1 -genkey -noout -out "$tmp\ca.key" 2>&1 | Out-Null; Paso "clave de la CA"
    & $openssl req -x509 -new -key "$tmp\ca.key" -sha256 -days 3650 -config "$tmp\ca.cnf" -out "$tmp\ca.crt" 2>&1 | Out-Null
    Paso "crear la CA"

    # --- Certificado del PC ---
    @"
[req]
distinguished_name = dn
prompt = no
[dn]
CN = Nebulous ($Ip)
[ext]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = IP:$Ip, IP:127.0.0.1, DNS:localhost
authorityKeyIdentifier = keyid
"@ | Set-Content "$tmp\srv.cnf" -Encoding ascii
    & $openssl ecparam -name prime256v1 -genkey -noout -out "$tmp\servidor.key" 2>&1 | Out-Null; Paso "clave del PC"
    & $openssl req -new -key "$tmp\servidor.key" -config "$tmp\srv.cnf" -out "$tmp\servidor.csr" 2>&1 | Out-Null
    Paso "solicitud del PC"
    & $openssl x509 -req -in "$tmp\servidor.csr" -CA "$tmp\ca.crt" -CAkey "$tmp\ca.key" -CAcreateserial `
        -days 825 -sha256 -extfile "$tmp\srv.cnf" -extensions ext -out "$tmp\servidor.crt" 2>&1 | Out-Null
    Paso "firmar el certificado del PC"
    & $openssl verify -CAfile "$tmp\ca.crt" "$tmp\servidor.crt" 2>&1 | Out-Host; Paso "verificar la cadena"

    Copy-Item "$tmp\ca.crt", "$tmp\servidor.crt", "$tmp\servidor.key" $dest -Force
    # La clave del PC: solo tu usuario puede leerla.
    icacls "$dest\servidor.key" /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null
    Write-Host "`nListo en $dest (IP $Ip)." -ForegroundColor Green
    Write-Host "La clave de la CA se ha borrado: no se pueden firmar más certificados con ella."
    Write-Host "Huella SHA-256 de ca.crt (compárala en el teléfono al instalarla):"
    & $openssl x509 -in "$dest\ca.crt" -noout -fingerprint -sha256 | Out-Host
}
finally {
    Remove-Item $tmp -Recurse -Force   # incluye ca.key: nunca sale de aquí
}
