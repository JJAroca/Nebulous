# Instalación

Todo se ejecuta **en tu PC con Windows**. Los pasos marcados como *(opcional)* se pueden saltar.

## 1. OpenJarvis y el modelo local

```powershell
git clone https://github.com/open-jarvis/openjarvis C:\Proyectos\OpenJarvis
cd C:\Proyectos\OpenJarvis
uv sync --extra inference-cloud --extra server --extra voice --extra speech
ollama pull gemma3:4b
```
Para no ocupar la GPU de más, conviene que el modelo se descargue de la memoria al rato de no usarlo:
`[Environment]::SetEnvironmentVariable('OLLAMA_KEEP_ALIVE','2m','User')`.

## 2. Nebulous

```powershell
git clone https://github.com/JJAroca/Nebulous C:\Proyectos\Nebulous
cd C:\Proyectos\Nebulous
Copy-Item nebulous.example.toml nebulous.toml      # y ajústalo (si OpenJarvis está en otra carpeta, etc.)
```

**Personalidad:**
1. Copia `persona\SOUL.example.md` a `%USERPROFILE%\.openjarvis\SOUL.md`.
2. Pon el texto de `persona\system_prompt.example.txt` en `[agent] default_system_prompt` de `%USERPROFILE%\.openjarvis\config.toml`.

**Skill de modo gaming:**
```powershell
Copy-Item -Recurse skills\modo-gaming "$env:USERPROFILE\.openjarvis\skills\"
```

**Arranque.** Crea un acceso directo en el escritorio con este destino e icono `pc\nebulous.ico`:
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\Proyectos\Nebulous\pc\nebulous-inicio.ps1`

## 3. Firewall (como administrador, una sola vez)

Solo hace falta si usarás el móvil, la tablet o Termux. Abre los puertos solo para tu red local:
```powershell
$py  = & C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe -c "import sys; print(sys._base_executable)"
$red = (Get-NetIPConfiguration | ? { $_.IPv4DefaultGateway } | Select -First 1).IPv4Address.IPAddress -replace '\.\d+$','.0/24'
New-NetFirewallRule -DisplayName "Nebulous HTTP (TCP 8765)"  -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress $red -Profile Private -Program $py
New-NetFirewallRule -DisplayName "Nebulous HTTPS (TCP 8443)" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress $red -Profile Private -Program $py
```
La red WiFi debe estar marcada como **Privada** en Windows.

## 4. Voz rápida en GPU *(opcional, NVIDIA)*

```powershell
cd C:\Proyectos\OpenJarvis
uv pip install --python .venv\Scripts\python.exe nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"
```
Son unos 1,9 GB. Whisper pasa de 2,8 s a 0,6 s por frase. **Un `uv sync` en OpenJarvis los borra**; si eso pasa, Whisper vuelve solo a la CPU.

## 5. Spotify *(opcional, Premium)*

1. En [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard), crea una app:
   - Redirect URI: exactamente `http://127.0.0.1:8765/spotify/callback` (Spotify no acepta `localhost`);
   - API: **Web API**.
2. Guarda el Client ID, que queda cifrado: `python puente\spotify.py configurar`.
3. Con Nebulous abierto, abre en el PC `http://127.0.0.1:8765/spotify/conectar` y acepta.

## 5b. Recordatorios, el tiempo y el fútbol *(gratis)*

- **Recordatorios:** no hay que configurar nada. Son 100 % locales (`~/.openjarvis/recordatorios.json`). Avisan con la voz del PC, una notificación de Windows y un aviso con sonido en el panel.
- **Avisos en el móvil o la tablet** *(opcional)*, aunque el panel esté cerrado:
  1. En el PC: `cd C:\Proyectos\OpenJarvis; uv pip install --python .venv\Scripts\python.exe pywebpush` y reinicia Nebulous. Como con cuBLAS, **un `uv sync` lo borra**.
  2. En el teléfono, abre el panel por **HTTPS** (en casa `https://<ip-del-pc>:8443/panel` o fuera la dirección de Tailscale), pulsa **Avisos aquí** y permite las notificaciones. Llega un aviso de prueba.
  3. Viajan por el servicio de push del navegador (en Android, Google), **cifrados de extremo a extremo**: no puede leer el texto. Para quitarlos, pulsa otra vez **Avisos aquí**.
- **El tiempo** ([Open-Meteo](https://open-meteo.com), sin clave ni cuenta): pon tu ciudad en `nebulous.toml` → `[ubicacion] ciudad = "…"`. También puedes preguntar por otra: "¿qué tiempo hace en Valparaíso?".
- **Fútbol** ([football-data.org](https://www.football-data.org), plan gratuito para uso personal: grandes ligas europeas y Champions):
  1. Regístrate en football-data.org; la clave llega por correo.
  2. Guárdala cifrada: `python puente\futbol.py configurar`.
  3. Prueba: `python puente\futbol.py barca`.
- **Estrenos de cine y series** ([TMDB](https://www.themoviedb.org), gratis para uso personal citando la fuente):
  1. Crea una cuenta en themoviedb.org y, en Ajustes → API, pide una clave de tipo **Developer** (uso personal).
  2. Guárdala cifrada (no se muestra al escribirla): `python puente\cine.py configurar`. Vale la «API Key» o el «API Read Access Token».
  3. Prueba: `python puente\cine.py avengers`. Las fechas son las de tu país (`[cine] pais = "CL"`, o la región de Windows).

**Búsqueda en internet:** funciona sin configurar nada, gratis y sin cuenta: `ddgs`, que ya viene con OpenJarvis, y de respaldo noticias RSS + Wikipedia. Opcional en `nebulous.toml`: `[busqueda] pais = "CL"` (noticias de tu país), `region = "es-es"` (ddgs) o `activa = false` ("busca…" abre el navegador).

Opcional, más estable: **Tavily** (plan gratis de 1.000 búsquedas al mes, sin tarjeta, se renueva el día 1; compruébalo en su página de precios antes de registrarte):
1. Crea la cuenta en [app.tavily.com](https://app.tavily.com) y copia tu API key (empieza por `tvly-`).
2. Guárdala cifrada, sin pegarla en ningún chat: `python puente\busqueda.py configurar`.
3. Comprueba el gasto cuando quieras: `python puente\busqueda.py uso`, "¿cuántas búsquedas me quedan?" o el panel.

Nebulous deja de usar Tavily al llegar a `[busqueda] tavily_limite` (1.000 por defecto) y sigue con los buscadores libres hasta el día 1. Para quitar la clave: `python puente\busqueda.py olvidar`.

## 6. Luces LED *(opcional, controladores ELK-BLEDOM/MELK)*

```powershell
cd C:\Proyectos\OpenJarvis; uv pip install --python .venv\Scripts\python.exe bleak
C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe C:\Proyectos\Nebulous\puente\luces.py buscar
```
Copia la dirección que aparezca en `[luces]` de `nebulous.toml`. Cierra la app del móvil (por ejemplo LotusLamp X) mientras Nebulous las usa: el controlador solo admite una conexión a la vez.

## 7. WhatsApp *(opcional)*

```powershell
C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe C:\Proyectos\Nebulous\puente\contactos.py agregar
```
Pide un alias (por ejemplo `mama`) y el número con código de país. El número no se ve mientras lo escribes y se guarda cifrado.

## 8. Móvil o tablet con micrófono (HTTPS) *(opcional)*

1. Genera los certificados: `powershell -ExecutionPolicy Bypass -File pc\crear_certificados.ps1`. Apunta la huella SHA-256 que muestra.
2. Reinicia Nebulous.
3. En el móvil, abre `http://IP-DEL-PC:8765/ca.crt` para descargar el certificado.
4. Instálalo desde **Ajustes → Seguridad y privacidad → Más ajustes de seguridad → Instalar desde almacenamiento → Certificado de CA**. Comprueba la huella.
5. En el centro de mando del PC, pulsa **Vincular dispositivo** → ponle un nombre → aparece un código de 6 cifras.
6. En el móvil, abre `https://IP-DEL-PC:8443` y escribe el código.
7. En Chrome, menú ⋮ → **Añadir a pantalla de inicio**.
8. *(Opcional)* **Panel táctil**: abre `…:8443/panel` (o pulsa **Panel** en el centro de mando) y añádelo también a la pantalla de inicio. Se instala como una app aparte ("Panel"), que se abre a pantalla completa. Usa el mismo vínculo, así que no hay que repetir el código. Activa **Pantalla encendida** si la tablet va a quedarse fija como panel.

**Consejo:** fija la IP del PC con una reserva DHCP en el router. Si cambia, vuelve a generar los certificados.

## 9. Fuera de casa con Tailscale *(opcional, gratis)*

[Tailscale](https://tailscale.com) crea una red privada cifrada (WireGuard) **solo entre tus dispositivos**, sin abrir puertos en el router. Su plan Personal es gratis para uso personal no comercial.

1. **En el PC:** ejecuta `winget install tailscale.tailscale` e inicia sesión (Google, Microsoft o GitHub).
2. **En el móvil:** instala la app **Tailscale** e inicia sesión con la **misma cuenta**.
3. **En [login.tailscale.com](https://login.tailscale.com) → DNS:** activa **MagicDNS** y, más abajo, **HTTPS Certificates**.
4. **Firewall** (como administrador, una vez): abre el puerto HTTPS solo en la interfaz de Tailscale:
   ```powershell
   $py = & C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe -c "import sys; print(sys._base_executable)"
   New-NetFirewallRule -DisplayName "Nebulous Tailscale (TCP 8443)" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress 100.64.0.0/10 -InterfaceAlias "Tailscale" -Program $py
   ```
5. **Reinicia Nebulous.** El panel mostrará `Fuera de casa (Tailscale): https://tu-pc.tu-red.ts.net:8443`. El puente pide y renueva solo el certificado (`tailscale cert`), que es real: no hay que instalar ninguna CA.
6. **En el móvil:** abre esa dirección, vincúlalo con un código (para el navegador es otra dirección) y añádelo a la pantalla de inicio. Funciona igual en casa y fuera.

Por esa vía solo se sirve HTTPS, y cada dispositivo necesita además su token de Nebulous. Para desactivarlo: `[tailscale] activo = false` en `nebulous.toml`.

## 10. Teléfono con Termux *(opcional)*

Ver [movil/README.md](../movil/README.md).

## Comprobar

```powershell
C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe C:\Proyectos\Nebulous\tests\probar_acciones.py
C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe C:\Proyectos\Nebulous\tests\probar_tailscale.py
```
