# Nodo móvil de voz (Android + Termux)

Opcional. Le hablas al teléfono y te responde en voz alta con un resumen corto. La respuesta completa, con el código si lo hay, queda en la GUI de OpenJarvis del PC, en **Agentes → Nodo movil**.

> Para un móvil de uso diario es más cómodo el **centro de mando como app**, con HTTPS y vinculación por código: ver [docs/instalacion.md](../docs/instalacion.md). Este nodo de Termux sirve para un teléfono dedicado, como un móvil viejo, y además permite poner botones en la pantalla de inicio.

```
Teléfono: termux-microphone-record → POST /transcribir → POST /consulta (source=mobile) → termux-tts-speak
PC:       puente.py (:8765) → Whisper (voz→texto) → órdenes / modelo local → resumen + detalle en agents.db
```

## 1. En el teléfono (una sola vez)

1. Instala **Termux** y **Termux:API** desde F-Droid (las dos de la misma fuente) y da a Termux:API permiso de micrófono.
2. En Termux:
   ```bash
   pkg update && pkg install python termux-api
   ```
3. Escribe a mano la dirección del PC y el token, por un medio privado. El token está en `%USERPROFILE%\.openjarvis\puente.token`:
   ```bash
   echo 'http://IP-DEL-PC:8765' > ~/.nebulous_pc
   echo 'PEGA_AQUI_EL_TOKEN' > ~/.nebulous_token && chmod 600 ~/.nebulous_token
   ```

## 2. Copiar el script y crear los botones (Termux:Widget)

1. Instala **Termux:Widget** desde F-Droid.
2. En el PC, abre un servidor temporal para esta carpeta. Usa el puerto 8000, así que cierra antes la consola web si está abierta:
   ```powershell
   <carpeta de OpenJarvis>\.venv\Scripts\python.exe -m http.server 8000 --directory movil
   ```
3. En Termux:
   ```bash
   export PC_ARCHIVOS=http://IP-DEL-PC:8000
   curl -o ~/instalar_botones.sh $PC_ARCHIVOS/instalar_botones.sh && bash ~/instalar_botones.sh
   ```
   Después cierra el servidor del PC con Ctrl+C.
4. Mantén pulsada la pantalla de inicio → **Widgets** → **Termux:Widget** → colócalo.

| Botón | Qué hace |
|---|---|
| Nebulous pregunta | Dice "Te escucho" y vibra, graba 7 s, vibra al terminar y lee la respuesta, sin abrir la terminal |
| Nebulous gaming ON / OFF | Activa o desactiva el modo gaming del PC |
| Nebulous estado | Dice si el modo gaming está activo |
| Nebulous conversacion | Abre la terminal con la conversación completa |

Para actualizar el script, repite el paso 2.

## Uso

```bash
python ~/nodo_nebulous.py            # bucle: Enter = grabar, Enter otra vez = enviar; o escribe; "salir" para terminar
python ~/nodo_nebulous.py "pregunta" # una sola consulta
python ~/nodo_nebulous.py --boton 7  # sin teclado: vibra, graba 7 s, responde y termina
```
- Todas las órdenes del PC funcionan por voz: luces, música, apps, juegos, WhatsApp, etc.
- Empieza con "en la nube, …" para forzar Claude. Necesita `ANTHROPIC_API_KEY` en el PC.

## Notas

- Usa solo la biblioteca estándar de Python, sin `pip`. El teléfono solo envía peticiones.
- La voz se graba en el teléfono (máximo 20 s) y la transcribe Whisper en el PC: no pasa por Google y solo viaja por tu WiFi.
- Si prefieres el reconocimiento de Android (Google): `export NEBULOUS_STT=google`.
- Para cambiar la IP del PC sin editar archivos: `export NEBULOUS_PC=http://IP:8765`.
- Si el puente no está abierto, el teléfono dice "No encuentro el PC".
- El cliente también lee `~/.jarvis_token` y la variable `JARVIS_PC`, los nombres de la versión anterior.
