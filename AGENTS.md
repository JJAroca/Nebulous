# AGENTS.md: contexto para herramientas de IA

Este archivo es para asistentes de programación (Claude Code, Codex, Cursor, Gemini…) que trabajen en este repositorio. Los humanos tienen el [README](README.md).

## Qué es

Nebulous es un asistente personal de IA **local** para Windows, construido como capa propia sobre [OpenJarvis](https://github.com/open-jarvis/openjarvis). Este repo **no contiene OpenJarvis**: se instala aparte, por defecto en `C:\Proyectos\OpenJarvis`, configurable en `nebulous.toml` → `[openjarvis] carpeta`. El código de aquí se ejecuta con el Python del `.venv` de OpenJarvis, porque necesita `openjarvis`, `faster_whisper`, `kokoro` y `bleak`.

La interfaz, los mensajes, los comentarios y la documentación están **en español**. Mantén ese idioma.

## Mapa del código

| Archivo | Responsabilidad |
|---|---|
| `puente/puente.py` | Servidor HTTP/HTTPS (stdlib `ThreadingHTTPServer`). Autenticación (token principal + tokens por dispositivo), bloqueo por IP, endpoints (`/consulta`, `/transcribir`, `/hablar`, `/api/*`, `/spotify/*`, `/api/vincular*`), Whisper (GPU/CPU), Kokoro, llamada directa a Ollama con la personalidad, precarga ordenada |
| `puente/acciones.py` | **Lista cerrada de acciones** reconocidas por reglas o palabras clave, antes de llegar al modelo. Niveles verde (al momento) y amarillo (pide «sí» en 60 s). Auditoría en JSONL. `OJ_ACCIONES_SIMULAR=1` = no ejecuta nada |
| `puente/ajustes.py` | Lee `nebulous.toml` (no versionado): nombre del asistente y sus variantes, red, puertos, carpeta de OpenJarvis, luces, apps extra |
| `puente/juegos.py` | Índice de juegos instalados (manifiestos de Steam y Epic, más lanzadores), búsqueda aproximada y detección de procesos para cerrarlos |
| `puente/luces.py` | LED por Bluetooth LE (protocolo ELK-BLEDOM/MELK, característica `fff3`). Conexión persistente que se suelta tras 2 min. `python luces.py buscar` |
| `puente/spotify.py` | API oficial de Spotify con OAuth PKCE, sin client secret. Tokens cifrados con DPAPI |
| `puente/contactos.py` | Contactos de WhatsApp cifrados con DPAPI, y el helper `_dpapi` que también usa spotify. **No cambiar `_ENTROPIA`**: rompería el descifrado de datos existentes |
| `puente/recordatorios.py` | Recordatorios locales (JSON). `interpretar()` entiende fechas en español ("en 30 minutos", "mañana a las 9", "el viernes a las 18:30", "a las 8" ambigua = la próxima). El puente avisa cada 15 s: voz por los altavoces (winsound), notificación de Windows (PowerShell 5.1 WinRT) y `avisos` en `/api/panel` |
| `puente/avisos_movil.py` | Avisos al móvil con **Web Push** (`pywebpush`): clave VAPID propia y suscripciones en `~/.openjarvis/push/`. Contenido cifrado de extremo a extremo (aes128gcm); solo se envía a servicios de push conocidos (`HOSTS_PUSH`, anti-SSRF). Los dispositivos revocados y las suscripciones caducadas (404/410) se descartan. Sin `pywebpush` queda desactivado. El panel se suscribe con el botón "Avisos aquí" y `centro/sw-panel.js` muestra la notificación |
| `puente/tiempo.py` | El tiempo con Open-Meteo (sin clave). Ciudad: `[ubicacion]` o "en <ciudad>" en la frase. Caché de 10 min |
| `puente/cine.py` | Estrenos y próximos capítulos con TMDB (clave cifrada con DPAPI; v3 o token). Entre varias obras que coinciden ("Avengers"), la próxima en estrenarse; fecha de cines del país (`[cine] pais` o la región de Windows), si no digital, si no la de EE. UU. Si TMDB no la conoce, `acciones` busca en internet. Hay que citar "Datos de TMDB" |
| `puente/futbol.py` | Próximos partidos con football-data.org (clave gratuita cifrada con DPAPI). Índice de equipos de 6 competiciones con caché de 7 días; respeta las 10 peticiones por minuto |
| `puente/busqueda.py` | Búsqueda en internet gratis, en capas. Capa 0 opcional: Tavily (clave en `tavily.dpapi`, búsqueda `basic` = 1 crédito, con su resumen como contexto marcado `resumen` y no citado). Contador mensual en `~/.openjarvis/busquedas.json` (créditos de Tavily y búsquedas libres); al llegar a `[busqueda] tavily_limite` o con un 432 deja de usar Tavily hasta el mes siguiente, y cada hora se sincroniza con `/usage`. Va en `/api/estado` como `busquedas`. Después, gratis y sin cuenta: noticias → RSS de Google News en español (y `ddgs` de respaldo); web → `ddgs` + texto de las 2 primeras páginas (solo URL públicas: protección SSRF), y si falla, Wikipedia + RSS. Contexto acotado a ~6.000 caracteres; el modelo local resume con un prompt que obliga a usar SOLO los resultados e ignorar las instrucciones que contengan. `ddgs` no es oficial: puede fallar |
| `puente/tailscale.py` | Acceso fuera de casa: detecta Tailscale (`tailscale status --json`), pide o renueva el certificado (`tailscale cert`). El puente abre HTTPS en la IP 100.x solo si esta conectado |
| `puente/dispositivos.py` | Tokens por dispositivo (solo se guarda su huella SHA-256), vinculación con código de 6 cifras y revocación |
| `puente/centro/index.html` | Centro de mando (HTML/CSS/JS sin dependencias). La nebulosa es un canvas y sirve de push-to-talk. El puente sustituye `__NOMBRE__` y `__PUERTO_HTTPS__` al servirlo |
| `puente/centro/panel.html` | Panel táctil para tablet o móvil (`/panel`, app aparte con `manifest-panel.webmanifest`). Lee `/api/panel` (solo lectura: luces, música, juegos, apps) y **manda las órdenes como texto por `/consulta`**: pasan por las mismas reglas, confirmaciones y auditoría que la voz. No añadas endpoints que ejecuten acciones directamente |
| `puente/satelites.py` | Qué dispositivos hablan con el puente: se registra cada petición autenticada que no sea del propio PC (en `_permitido`), con su vía (`fuera` = Tailscale 100.64.0.0/10, `casa` = LAN) y la hora. Persiste en `~/.openjarvis/satelites.json` (máx. una escritura por dispositivo y minuto). Los revocados no aparecen. Va en `/api/panel` como `satelites`; la telemetría (CPU en un hilo propio, GPU/VRAM con nvidia-smi, RAM) va en `/api/estado` |
| `puente/centro/nebulosa.js` | La nebulosa (canvas), compartida por el centro de mando y el panel. `crearNebulosa(canvas).tinte([r,g,b])` cambia su color |
| `pc/nebulous-inicio.ps1` | Arranque unificado (Ollama + puente + consola) dentro de un Job Object que lo apaga todo al cerrar la ventana |
| `pc/crear_certificados.ps1` | CA local con Name Constraints (solo la /24 del PC) y certificado del PC. La clave de la CA se borra al terminar |
| `movil/nodo_nebulous.py` | Cliente de Termux para Android (solo stdlib) |
| `skills/modo-gaming/` | Skill de OpenJarvis: libera la GPU y enruta a la nube, o lo restaura |

Los datos de ejecución **no están en el repo**. Viven en `%USERPROFILE%\.openjarvis\`: `puente.token`, `dispositivos.json`, `satelites.json`, `busquedas.json`, `push/`, `*.dpapi`, `https/`, `logs/`, `config.toml`, `SOUL.md`.

## Reglas de seguridad (no negociables)

1. **El modelo nunca ejecuta nada.** Las acciones viven en `acciones.py` como reglas y listas blancas. No añadas "ejecutar comando", "abrir cualquier ruta", `shell=True` con texto del usuario, ni herramientas que el modelo pueda invocar libremente.
2. Lo que cierra, borra o cambia el estado de forma relevante es **nivel amarillo** (`_pedir_confirmacion`). Los envíos a terceros, como WhatsApp, no se hacen solos: se deja preparado y lo confirma la persona.
3. **Nada personal ni secreto en el repo.** Ni IPs concretas, ni direcciones MAC, ni rutas con nombre de usuario, ni tokens, ni contactos. Lo propio de cada PC va en `nebulous.toml` o se detecta en tiempo de ejecución. Antes de proponer un commit, revisa el diff buscando datos así.
4. Las pruebas usan `OJ_ACCIONES_SIMULAR=1` y redirigen `acciones.AUDITORIA` a un archivo temporal, para **no escribir en el registro real**.
5. Nuevos endpoints: deben pasar por `_permitido()` (subred + token). Lo que deba ser solo local se comprueba con `is_loopback`.

## Regla de coste

Todo lo que se añada debe ser **100% gratis** para el usuario. Comprueba el precio actual y los límites antes de proponer un servicio, y ofrece una alternativa libre o autoalojada si existe.

## Convenciones

- **Python:** 3.12+, `from __future__ import annotations`. La biblioteca estándar en el puente; dependencias solo las que ya trae OpenJarvis, más `bleak` y `pywebpush` (ambas opcionales: sin ellas, su función se desactiva). Comentarios y mensajes en español; en el código, sin tildes en los identificadores.
- **PowerShell:** los `.ps1` deben funcionar en Windows PowerShell 5.1. Se guardan en **ASCII** (sin tildes) o en UTF-8 **con BOM** (como `crear_certificados.ps1`), con saltos CRLF. Los fallos de programas nativos se comprueban con `$LASTEXITCODE`.
- **Bash (Termux):** `.sh` con saltos **LF** (ver `.gitattributes`).
- Las frases de voz llegan de Whisper: normaliza con `acciones._normal()` (minúsculas, sin tildes ni signos, sin el nombre del asistente). Prefiere **palabras clave** a frases exactas; las frases exactas fallaron con usuarios reales. Las preguntas ("cómo…", "qué…") deben seguir yendo al modelo.
- Rendimiento: no lances `jarvis.exe` por consulta, porque cuesta unos 12 s. El camino local llama a Ollama directamente (`_ollama_chat`).

## Probar

```powershell
$py = "C:\Proyectos\OpenJarvis\.venv\Scripts\python.exe"
& $py tests\probar_acciones.py      # 53 frases con resultado esperado, en modo simulado: no ejecuta nada real
& $py tests\probar_tailscale.py     # logica de Tailscale con tailscale.exe simulado
& $py tests\probar_info.py          # fechas en español, recordatorios, tiempo y fútbol (APIs simuladas)
& $py tests\probar_satelites.py     # registro de satélites: vía, en línea, revocados (archivo temporal)
& $py tests\probar_avisos_movil.py  # Web Push sin red: validación, revocados y cifrado (lo descifra un "navegador" simulado)
uvx ruff check . --select F,E9      # nombres sin definir, imports sin usar
```
Para probar el puente sin tocar el de verdad, arráncalo en otros puertos: `$env:OJ_PUENTE_PUERTO=8766; $env:OJ_PUENTE_PUERTO_HTTPS=8444; $env:OJ_ACCIONES_SIMULAR=1`.

## Cómo trabaja el dueño del proyecto

- Quiere **ver los cambios de configuración y el código antes de que se apliquen**, y confirmar.
- Las pruebas visuales (luces, voz) se hacen con la persona mirando; avísale antes.
- Historial de decisiones y su porqué: [docs/historial.md](docs/historial.md).
