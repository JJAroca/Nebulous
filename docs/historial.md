# Historial de decisiones

Qué se hizo, en qué orden y **por qué**. Útil para personas y para herramientas de IA que retomen el proyecto.

## Noviembre de 2026: de OpenJarvis a asistente propio

| Fecha | Cambio | Por qué |
|---|---|---|
| 26-11 | OpenJarvis instalado con `uv sync`, sin el instalador | Aislado y reversible |
| 26-11 | Modelo local `qwen2.5:3b` en Ollama, con enrutado híbrido a Claude | Cabe en 6 GB de VRAM, y la nube queda solo para cuando se pida |
| 26-11 | Skill `modo-gaming` | Liberar la GPU al jugar sin cerrar nada a mano |
| 27-11 | Puente HTTP propio para el teléfono (Termux) | OpenJarvis no expone endpoints para ejecutar skills; hacía falta una lista cerrada propia |
| 27-11 | Transcripción con Whisper en el PC en vez del reconocimiento de Android | El de Android cortaba frases; Whisper con VAD es más fiable y la voz no pasa por Google |
| 27-11 | Voz Kokoro `em_alex`, personalidad formal en español ("señor") | El estilo de mayordomo que se buscaba. El prompt de fábrica forzaba "OpenJarvis", por eso se sobrescribe |
| 27-11 | Arranque unificado con Job Object | Una ventana que lo arranca todo, y al cerrarla se apaga todo |
| 27-11 | Centro de mando web con nebulosa de partículas | Interfaz propia; la nebulosa hace de botón para hablar y reacciona a la voz |
| 30-11 | **Rendimiento:** Ollama directo en vez de `jarvis ask` | Arrancar la CLI costaba unos 12 s por consulta; las respuestas pasaron de 40 s a 1-2 s |
| 30-11 | Voz frase a frase | Empieza a hablar en ~1 s en vez de ~3,5 s |
| 30-11 | **Acciones** por reglas, con niveles verde y amarillo, y auditoría | Un modelo de 3B no debe ejecutar nada; los efectos salen solo de reglas revisables |
| 30-11 | WhatsApp solo deja el mensaje escrito | Leer o enviar solo exige herramientas no oficiales que pueden **banear el número** |
| 30-11 | Whisper en GPU, precarga ordenada con pruebas de calentamiento | La primera consulta tras abrir pasó de 16 s a 3 s; la transcripción, de 2,8 s a 0,6 s |
| 30-11 | Spotify con la API oficial (PKCE) | La automatización no oficial es frágil; la API oficial exige Premium para controlar la reproducción |
| 30-11 | Juegos: "juega X" activa el modo gaming; cierre seguro en dos pasos | Petición del usuario; cerrar como al pulsar la X da al juego la oportunidad de guardar |
| 30-11 | Luces LED por Bluetooth LE desde el PC | El controlador (familia ELK/MELK) se probó con una secuencia visual de 9 comandos |
| 30-11 | Luces y volumen por **palabras clave** | Las frases reales ("enciende las luces de la habitación porfavor") no encajaban en reglas exactas, y el modelo inventaba que no tenía acceso |
| 30-11 | HTTPS en la red local, tokens por dispositivo, vinculación con código, PWA | Micrófono en el móvil, revocación por dispositivo y nada de tokens largos tecleados a mano |

## Descartado (y por qué)

- **Automatizar claude.ai o gemini.google.com** (navegador, cookies de sesión o controlar la app de escritorio): viola sus condiciones de uso, expone la sesión completa y es frágil. La alternativa prevista son las CLI oficiales (`claude -p`, `gemini -p`).
- **Inventar un algoritmo de cifrado propio:** la criptografía casera suele tener fallos. Lo que debe ser propio son las **claves**, usando algoritmos estándar (WireGuard, TLS, ChaCha20-Poly1305).
- **Abrir puertos en el router** para usarlo fuera de casa: expondría el puente a internet.

## Diciembre de 2026

| Fecha | Cambio | Por qué |
|---|---|---|
| 01-12 | Renombrado a **Nebulous** y publicado en GitHub | "Jarvis" es un personaje de Marvel; hacía falta un nombre propio para un repo público. Además, compartirlo y dar contexto a otras herramientas de IA |
| 01-12 | Datos de cada PC en `nebulous.toml`; las apps se buscan en el menú Inicio | Que el repo funcione en cualquier PC y no contenga datos personales |
| 01-12 | **Regla del proyecto: todo debe ser 100% gratis** | Petición del dueño. Antes de proponer algo se comprueba el precio actual y la letra pequeña |
| 01-12 | Acceso fuera de casa con **Tailscale** (plan Personal gratuito) | WireGuard con claves en cada dispositivo, sin abrir puertos y con certificado HTTPS real. Si dejara de ser gratis, la alternativa es Headscale (libre y autoalojado) |
| 01-12 | **Panel táctil** (`/panel`) para tablet y móvil | El centro de mando, pensado para conversar, quedaba incómodo en un teléfono. El panel es para controlar con el dedo. Sus botones mandan texto por `/consulta`, así no hay un segundo camino de ejecución que proteger. Su seña de identidad: toma el color de las luces |
| 01-12 | **Recordatorios, el tiempo y el fútbol** | Recordatorios 100 % locales. El tiempo con Open-Meteo (sin clave). Fútbol con football-data.org (clave gratuita). **Descartado: la búsqueda general con Gemini**, porque el grounding con Google Search solo está en el plan de pago (comprobado el 01-12-2026) y no cumple la regla del 100 % gratis |
| 01-12 | **Probada y descartada: la búsqueda web de Ollama** | Pide solo una cuenta gratuita, pero con una clave válida la primera búsqueda devolvió 402: "Add usage credits to use web search". No tiene cupo gratuito y no cumple la regla del 100 % gratis. No hubo cobro: la cuenta se creó sin tarjeta, a propósito |
| 01-12 | **Buscador gratuito**: `ddgs` + noticias RSS en español + Wikipedia, resumido por el modelo local | Sin cuenta ni clave. Las noticias, primero por RSS (medios en español); la web, por `ddgs` con el texto de las 2 primeras páginas. Si `ddgs` (no oficial) falla, Wikipedia + RSS. SearXNG queda como opción si algún día hay Docker |
| 01-12 | **Satélites y telemetría en el panel** | Ver de un vistazo cómo va el PC (CPU, gráfica, VRAM, RAM) y qué dispositivos están conectados, desde casa o por Tailscale. La consola del panel también manda texto por `/consulta`: no se añadió ningún endpoint de acciones |
| 01-12 | **Modelo local: `gemma3:4b`** en vez de `qwen2.5:3b` | Con 10 preguntas en español y la personalidad de Nebulous, en una RTX 3050 de 6 GB: gemma3:4b acertó 9 de 10 (~1-2 s y 2,9 GB de VRAM); qwen2.5:3b, 7 de 10 (0,8 s); qwen3.5:4b, 7 de 10 (2,5 s); qwen3:8b, 7 de 10, y no cabía entero en la GPU. Ninguno sabe lo reciente: eso es tarea del buscador |
| 01-12 | **Avisos al móvil con Web Push** | Los recordatorios solo llegaban al teléfono con el panel abierto. Web Push es el estándar de los navegadores: gratis, sin cuenta ni app nueva, y el contenido va cifrado de extremo a extremo. Descartados: ntfy.sh (el texto pasaría por un servidor ajeno; autoalojarlo exige Docker o WSL) y Termux (debe estar siempre abierto) |
| 01-12 | La RAM del panel dice "RAM del PC" y cuánto gasta Nebulous | El 80 % de la captura era el PC entero (navegador, Claude, Spotify…); Nebulous usaba unos 2,3 GB |
| 01-12 | **Recordatorios: más formas de pedirlos, campanilla y voz** | "Haz un recordatorio dentro de un minuto" no se reconocía: iba al modelo, que contestaba como si lo hubiera creado. Ahora se aceptan haz/pon/crea/programa + recordatorio/alarma y "dentro de"; si falta la hora, se pregunta. Al vencer suena una campanilla y luego "Señor, recordatorio: …", en el PC y en el panel |
| 01-12 | **Fútbol: el próximo partido de verdad** | Con `limit=3`, football-data.org devuelve los ÚLTIMOS partidos de la temporada: en diciembre decía que el Barça jugaba en mayo. Ahora se piden todos y se ordenan por fecha; el partido en juego va primero. Los `SCHEDULED` (solo día, hora 00:00 UTC) se dan como "hora por confirmar" y sin ofrecer recordatorio. Probado: Barça–Atleti, mañana a las 17:30 de Chile |
| 01-12 | **Eventos: cine y series (TMDB), "¿cuándo es…?" y fechas concretas** | Películas y series con TMDB (gratis para uso personal): fecha exacta de tu país y oferta de recordatorio. El resto de "¿cuándo es/sale…?" busca **noticias** recientes (la web general daba primero Wikipedia, sin la fecha) y no ofrece recordatorio: la web puede dar fechas viejas o de otro país. Los recordatorios entienden "el 18 de diciembre", "el 24/12" y "el día 15" |
| 17-12 | **Búsqueda con Tavily (opcional) y contador de búsquedas** | `ddgs` no es oficial y a veces devuelve "No results found". Tavily es una API pensada para asistentes; su plan gratis da 1.000 créditos al mes, **no pide tarjeta** y se renueva el día 1 (comprobado el 17-12-2026). Va primero si hay clave; un contador local deja de usarla al llegar al límite, así nunca se pasa, y entonces sigue con `ddgs` y RSS. El panel y "¿cuántas búsquedas me quedan?" muestran el gasto del mes. **Descartados:** Brave Search API (pide tarjeta) y Exa (cupo gratis menos claro) |
| 17-12 | **Coherencia con la fecha de hoy en las búsquedas** | gemma3:4b decía que GTA 6 "está programado" para el 19-11 y que "el próximo Mundial será" en junio de 2026, ya el 17-12: muchos artículos se escribieron antes y hablan en futuro. Un aviso en el prompt no bastó. Ahora el código hace la comparación: marca cada fecha de los resultados en el propio texto (`[YA PASÓ]`, `[FUTURA]`), da una lista ya calculada y **revisa la respuesta**. Si cuenta en futuro una fecha pasada, se pide una corrección. Si sigue mal, se añade una frase fija ("Ojo, señor: … ya pasó"). Con resultados reales: de 3 de 4 respuestas mal a 6 de 6 bien |

## Pendiente

- SearXNG autoalojado como buscador sin límites, si algún día hay Docker.
- Avisos de recordatorios en el móvil aunque el panel esté cerrado (por ejemplo ntfy, libre y autoalojable).
- Capa de cifrado propia encima de Tailscale, con claves acordadas al vincular el dispositivo (ChaCha20-Poly1305).
- Conector con las CLI oficiales de Claude y Gemini (búsqueda web y código complejo).
- Efectos de luces ("modo fiesta"), botón Bixby en el teléfono Termux, tablet con HTTPS.
