# Seguridad

Principio general: **un modelo de 3B se equivoca y Whisper oye mal**. Nada de lo que diga el modelo puede tener efectos en el PC; los efectos salen solo de reglas revisables.

## Acciones

| Nivel | Qué | Ejemplos |
|---|---|---|
| 🟢 Verde | Se ejecuta al momento | Música, volumen, abrir apps o juegos, luces, búsquedas, ventanas, bloquear el PC, dejar escrito un WhatsApp |
| 🟡 Amarillo | Pide «sí» en 60 s | Cerrar apps o juegos, modo gaming. Forzar el cierre de un juego pide un **segundo** «sí» |
| 🔴 Rojo | No existe | Borrar, instalar, pagar, contraseñas, comandos libres, apps fuera de la lista |

- Cualquier mensaje consume la confirmación pendiente: un «sí» tardío o fuera de contexto no ejecuta nada.
- **WhatsApp:** solo abre el chat con el mensaje escrito (`whatsapp://send`), únicamente para contactos de una lista cifrada, y lo envía la persona.
- **Auditoría:** `~/.openjarvis/logs/acciones.jsonl` guarda hora, origen (dispositivo), acción, nivel y resultado. El texto de los mensajes no se guarda.

## Acceso al puente

- **Red:** solo responde a la subred local (la /24 de la IP del PC, configurable) y a 127.0.0.1.
- **Token:**
  - El token principal está en `~/.openjarvis/puente.token`; lo usan el PC y Termux.
  - Cada dispositivo vinculado tiene su propio token. En `dispositivos.json` solo se guarda su **huella SHA-256**, y se revoca con `dispositivos.py revocar <nombre>`, con efecto inmediato.
- **Vinculación:** código de 6 cifras que vale 2 minutos y una sola vez, y que solo se genera desde el propio PC. Tras 5 fallos, el código se anula.
- **Bloqueo:** 5 tokens o códigos incorrectos en 10 minutos bloquean esa IP durante 15. No contar una petición *sin* token es deliberado: así un dispositivo nuevo no se bloquea mientras escribe el código.
- **Cambio de token:** `puente.py --nuevo-token`.

## HTTPS en la red local

- `pc/crear_certificados.ps1` crea una CA propia con **Name Constraints**: solo puede certificar la /24 del PC, 127.0.0.0/8 y localhost. Aunque se filtrara, no serviría para suplantar webs de internet en tus dispositivos.
- La **clave privada de la CA se borra** al terminar, así que nadie, ni el propio PC, puede firmar más certificados. Para renovarlos, se vuelve a ejecutar el script y se reinstala `ca.crt`.
- La clave del servidor solo la puede leer el usuario de Windows (ACL).
- Probado con Android 15 (Chrome): acepta la CA con sus restricciones.

## Datos cifrados

- Los contactos de WhatsApp y el permiso de Spotify se cifran con **DPAPI**, ligado al usuario de Windows: copiados a otro PC u otra cuenta no sirven.
- Spotify usa OAuth **PKCE**, sin client secret, con permisos mínimos: controlar y leer la reproducción, y leer las playlists. La conexión solo se puede iniciar desde 127.0.0.1.

## Qué sale del PC

- **Nada**, salvo lo que pidas expresamente:
  - la nube ("en la nube, …" o el modo gaming, con tu clave de Anthropic);
  - las búsquedas de Spotify y la reproducción (a la API de Spotify);
  - las búsquedas web que abre el navegador.
- La voz se transcribe en local.

## Fuera de casa (Tailscale)

- **No se abren puertos en el router.** El puente solo es accesible dentro de tu *tailnet*, la red privada de tus dispositivos.
- **Cifrado de punta a punta:** el tráfico va cifrado con WireGuard, y las claves privadas se generan y se quedan en cada dispositivo. El servidor de coordinación de Tailscale presenta los dispositivos entre sí, pero no puede leer el tráfico. Con **Tailnet Lock** (opcional), ni siquiera puede añadir dispositivos sin que tus propios aparatos los firmen.
- **Doble llave:** estar en la tailnet y, además, tener el token de Nebulous del dispositivo. Se aplican el mismo bloqueo por IP y la misma auditoría.
- **Solo HTTPS:** por la IP de Tailscale (100.64.0.0/10) se sirve solo HTTPS, con un certificado real de `tailscale cert` cuya clave solo puede leer tu usuario. El puente lo renueva solo.
- **Firewall:** la regla abre el puerto únicamente en la interfaz "Tailscale" y para 100.64.0.0/10.
- **Si Tailscale no está conectado,** esa vía no se abre y todo sigue como en casa.
