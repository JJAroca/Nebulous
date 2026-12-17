# Nebulous

**Asistente personal de IA que funciona en tu propio PC**: responde con un modelo local, entiende tu voz, habla con voz propia y controla tus aplicaciones, juegos, música y luces. No hace falta ninguna API de pago, y lo que no pidas expresamente a la nube no sale de tu casa.

*A local AI orchestrator that routes tasks between local models and desktop tools without requiring API keys.*

Nebulous es una capa propia construida sobre [OpenJarvis](https://github.com/open-jarvis/openjarvis), que se encarga del motor de modelos, la memoria y las skills. A eso le añade el centro de mando, la voz, las acciones sobre el PC, los dispositivos y la seguridad.

```
 Tú (voz o texto) ─┬─ PC: centro de mando en el navegador (nebulosa animada = botón para hablar)
                   ├─ Móvil o tablet: la misma página como app (HTTPS en tu red local)
                   └─ Teléfono con Termux: botones en la pantalla de inicio
                              │
                              ▼
                  puente (Python, solo biblioteca estándar + OpenJarvis)
                   ├─ Whisper en GPU: voz → texto en ~0,6 s
                   ├─ Órdenes por reglas (lista cerrada): luces, música, apps, juegos, WhatsApp...
                   ├─ Resto → modelo local (Ollama, gemma3:4b) con la personalidad de Nebulous: ~1-2 s
                   └─ Kokoro: texto → voz, frase a frase (empieza a hablar en ~1 s)
```

## Qué puede hacer

| Área | Ejemplos |
|---|---|
| **Conversación** | "¿Qué es Docker?", "Explícame este error". Modelo local, o la nube si lo pides ("en la nube, …") |
| **Música (Spotify, API oficial)** | "Pon Bohemian Rhapsody", "pon música de Queen", "reproduce la playlist Gym", "¿qué suena?" |
| **Multimedia y volumen** | "Pausa", "siguiente canción", "volumen al 30", "baja un poco el audio", "silencia" |
| **Aplicaciones** | "Abre Discord", "cierra Steam" (pide «sí»), "abre la carpeta proyectos" |
| **Juegos** | "Juega PEAK", "quiero jugar a Fortnite": abre el juego y activa el **modo gaming** (libera la GPU). "Cierra Minecraft": cierre seguro y vuelta al modo normal |
| **Luces LED (Bluetooth)** | "Enciende las luces de la habitación", "luces en rojo", "luces al 30", "baja las luces" |
| **WhatsApp** | "Dile a mamá que llego en 10 minutos": deja el mensaje escrito y **tú** pulsas Enviar |
| **Web** | "Busca recetas de pizza", "pon lofi en YouTube" |
| **Ventanas** | "Minimiza todo", "restaura las ventanas", "haz una captura" |
| **Código** | `pc/nebulous-code.ps1`: asistente de programación local (RAG sobre tus proyectos) |
| **Recordatorios** | "Recuérdame en 30 minutos sacar la pizza", "haz un recordatorio dentro de 10 minutos…", "pon una alarma a las 7", "avísame mañana a las 9 que tengo dentista", "¿qué recordatorios tengo?". Avisa con una campanilla y la voz ("Señor, recordatorio: …") en el PC y en el panel, con una notificación de Windows, y **en el móvil o la tablet aunque el panel esté cerrado** (Web Push cifrado de extremo a extremo, gratis y sin cuenta). Los recordatorios se guardan solo en tu PC |
| **El tiempo** | "¿Qué tiempo hace?", "¿va a llover mañana?", "el tiempo en Valparaíso" (Open-Meteo, gratis y sin clave) |
| **Fútbol** | "¿Cuándo juega el Barça?": fecha, hora y rival, y se ofrece a recordártelo media hora antes (football-data.org, clave gratuita) |
| **Estrenos y series** | "¿Cuándo se estrena Avengers?", "¿cuándo sale el próximo capítulo de The Last of Us?": fecha de estreno **en los cines de tu país** o del próximo episodio, y se ofrece a recordártelo ese día ([TMDB](https://www.themoviedb.org), clave gratuita para uso personal) |
| **¿Cuándo es…?** | Para todo lo demás ("¿cuándo sale GTA 6?", "¿cuándo es el Lollapalooza?") busca noticias recientes y responde citando el medio. Es orientativo: no crea recordatorios solo |
| **Búsqueda en internet** | "Busca en internet quién ganó el último Gran Premio", "últimas noticias del Barça", "averigua quién es…". Gratis: [Tavily](https://tavily.com) si guardas una clave (1.000 búsquedas al mes, sin tarjeta) y, sin clave o al agotarse, el metabuscador libre `ddgs` con noticias RSS en español + Wikipedia de respaldo. **Tu modelo local** redacta la respuesta y cita las fuentes. "¿Cuántas búsquedas me quedan?" y el panel muestran el gasto del mes |
| **Panel táctil** | `/panel`: tablet o móvil como panel de control, con luces (gemas de color y brillo), música (portada de Spotify y volumen), juegos y apps a un toque, y la nebulosa para hablar. Todo el panel toma el color de tus luces |
| **Sistema y satélites** | En el panel: CPU, gráfica (uso y temperatura), VRAM y RAM del PC; tus dispositivos con su última conexión y si entran desde casa o por Tailscale; el registro de actividad y una consola para escribirle |

## Seguridad, en resumen

- **La IA nunca ejecuta comandos.** Las acciones salen de una lista cerrada y se reconocen con reglas. Cerrar cosas pide «sí», y lo que no está en la lista no existe.
- **Auditoría:** cada acción queda registrada en `~/.openjarvis/logs/acciones.jsonl`, sin el texto de los mensajes.
- **Acceso:** con token, y cada dispositivo tiene el suyo, revocable. Se vinculan con un código de 6 cifras que vale 2 minutos y un solo uso. Tras 5 fallos, esa IP queda bloqueada 15 minutos.
- **Red:** solo tu red local. HTTPS con una CA propia que **solo puede certificar tu red** y cuya clave privada se borra al crearla.
- **Datos sensibles cifrados con DPAPI**, ligados a tu usuario de Windows: contactos y el permiso de Spotify.

Detalles en [docs/seguridad.md](docs/seguridad.md).

## Empezar

Requisitos: Windows 10/11, Python 3.12+, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com), Git y una GPU NVIDIA (opcional, pero recomendable para la voz).

1. Instala OpenJarvis (por ejemplo en `C:\Proyectos\OpenJarvis`) con `uv sync` y descarga el modelo: `ollama pull gemma3:4b`.
2. Clona este repo y copia `nebulous.example.toml` como `nebulous.toml`.
3. Personalidad: copia `persona/SOUL.example.md` a `~/.openjarvis/SOUL.md` y pon `persona/system_prompt.example.txt` en `[agent] default_system_prompt` de `~/.openjarvis/config.toml`.
4. Arranca todo con `pc/nebulous-inicio.ps1`, o con un acceso directo que apunte a él.

Guía completa (voz en GPU, Spotify, luces, HTTPS, móvil): [docs/instalacion.md](docs/instalacion.md).

## Estructura

```
puente/        Servidor central: centro de mando (centro/), acciones, juegos, luces, Spotify, contactos, dispositivos
pc/            Arranque unificado, consola web, asistente de código, certificados HTTPS, icono
movil/         Cliente de voz para Android con Termux, y sus botones de pantalla de inicio
skills/        Skill de OpenJarvis «modo-gaming» (libera la GPU, todo a la nube)
persona/       Ejemplos de personalidad (SOUL.md y prompt de sistema)
tests/         Pruebas en modo simulado (no ejecutan nada real)
docs/          Arquitectura, seguridad, instalación e historial de decisiones
AGENTS.md      Contexto para herramientas de IA que trabajen en este repo
```

## Licencia

[Apache-2.0](LICENSE). Ver [NOTICE](NOTICE) para los créditos (OpenJarvis y dependencias).
