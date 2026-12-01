# Arquitectura

```mermaid
flowchart LR
    subgraph Clientes
        PC["Centro de mando<br/>http://127.0.0.1:8765"]
        MOV["Móvil / tablet (app)<br/>https://IP:8443"]
        TMX["Teléfono con Termux<br/>nodo_nebulous.py"]
    end
    subgraph Puente["puente.py (PC)"]
        AUTH["Autenticación<br/>subred + token + bloqueo"]
        STT["Whisper (GPU)<br/>/transcribir"]
        ACC["acciones.py<br/>lista cerrada"]
        LLM["Ollama directo<br/>+ personalidad"]
        TTS["Kokoro<br/>/hablar por frases"]
    end
    subgraph PCLocal["Servicios del PC"]
        OLL["Ollama<br/>qwen2.5:3b"]
        OJ["OpenJarvis<br/>(nube / modo gaming)"]
        APPS["Apps, juegos,<br/>teclas multimedia"]
        BLE["Luces LED<br/>Bluetooth LE"]
        SPO["Spotify<br/>API oficial"]
    end
    PC & MOV & TMX --> AUTH --> STT --> ACC
    ACC -- "orden reconocida" --> APPS & BLE & SPO
    ACC -- "no es una orden" --> LLM --> OLL
    LLM -. "nube o modo gaming" .-> OJ
    LLM --> TTS
```

## Flujo de una pregunta por voz

1. **Grabación.** El cliente graba mientras mantienes pulsada la nebulosa (PC o móvil) o durante un tiempo fijo (botón de Termux) y envía el audio a `POST /transcribir`.
2. **Transcripción.** Whisper `small` en la GPU (float16, ~0,6 s), con `vad_filter`, una "pista" que le ayuda con el nombre del asistente y de las apps, y un filtro para las frases que inventa sobre el silencio ("suscríbete…").
3. **Órdenes primero.** `POST /consulta` llama a `acciones.procesar()`:
   - normaliza el texto (sin tildes ni signos, quita el nombre del asistente y "por favor");
   - busca confirmaciones pendientes, música, luces, volumen, ventanas, web, Spotify, juegos, apps y WhatsApp;
   - si reconoce una orden, la ejecuta o pide «sí» y responde al instante, **sin pasar por el modelo**.
4. **Modelo.** Si no era una orden, llama directamente a Ollama (`/api/chat`) con el prompt de sistema de OpenJarvis: `default_system_prompt` + `SOUL.md`. Tarda ~1-2 s. Con la nube o el modo gaming activos usa `jarvis ask`.
5. **Voz.** El centro de mando pide `/hablar` frase a frase: suena la primera mientras se genera la siguiente, así que empieza a hablar en ~1 s.
6. **Teléfono (Termux).** Si la respuesta es larga, se resume para leerla en voz alta, y la completa se guarda en el agente "Nodo movil" de OpenJarvis.

## Arranque (`pc/nebulous-inicio.ps1`)

- Arranca Ollama (salvo en modo gaming), el puente y la consola web de OpenJarvis en una ventana con panel de estado.
- Todo va dentro de un **Job Object** de Windows: al cerrar la ventana se apaga todo lo que se arrancó desde ella.
- El navegador se abre a través de `explorer.exe`, para que quede fuera del job.
- El puente **precarga en orden**: Whisper con una transcripción de prueba, el modelo con una pregunta de 1 token y la voz. Mientras tanto, la página muestra "Preparándose".

## Modo gaming

- La skill `modo-gaming` descarga el modelo de la VRAM, cierra Ollama y la GUI de OpenJarvis, y enruta las consultas a la nube.
- El puente sobrevive: Whisper suelta la GPU en menos de 5 s y sigue en la CPU.
- "Juega X" lo activa solo; "cierra X" lo desactiva al terminar el juego.

## Rendimiento medido (RTX 3050 6 GB)

| Paso | Antes | Ahora |
|---|---|---|
| Respuesta del modelo | ~40 s (`jarvis ask` por consulta) | ~1-2 s (Ollama directo) |
| Transcripción | 2,8 s (CPU) | 0,6 s (GPU float16) |
| Hasta oír la voz | ~3,5 s | ~1 s (frase a frase) |
| Primera pregunta tras abrir | ~16 s | ~3 s (precarga ordenada) |
| Orden ("abre Discord") | — | ~1,3 s de voz a acción |
