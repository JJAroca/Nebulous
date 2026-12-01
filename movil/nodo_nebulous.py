#!/data/data/com.termux/files/usr/bin/env python
"""Nodo de voz de Nebulous para un telefono Android con Termux.

Hablas al telefono -> se graba con termux-microphone-record -> el PC lo transcribe con Whisper
(puente, puerto 8765) -> resumen corto leido con termux-tts-speak. La respuesta completa (y el
codigo) queda en la GUI de OpenJarvis del PC, en la pagina Agentes -> "Nodo movil".
Tu voz no pasa por Google: solo viaja por tu WiFi hasta el PC.
Si prefieres el reconocimiento de Android: export NEBULOUS_STT=google

Solo biblioteca estandar: no necesita Flask ni pip (el telefono solo envia peticiones;
no hace falta un servidor en el movil).

Requisitos en el telefono (una vez):
    pkg install python termux-api        # y la app "Termux:API" de F-Droid
    echo 'http://IP-DEL-PC:8765' > ~/.nebulous_pc
    echo 'TOKEN_DEL_PC' > ~/.nebulous_token && chmod 600 ~/.nebulous_token

Uso:
    python nodo_nebulous.py                 # bucle: Enter = grabar, Enter otra vez = enviar
    python nodo_nebulous.py "que hora es en Tokio"   # una sola consulta
    python nodo_nebulous.py --boton [7]     # para el widget: vibra, graba 7 s, responde y termina
Comandos por voz: "activa el modo gaming", "desactiva el modo gaming", "estado", "salir".
Di "en la nube" al principio para forzar Claude (ej.: "en la nube, revisa este error...").
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request

def _leer(*archivos: str) -> str:
    """Contenido del primer archivo que exista (los ~/.jarvis_* son los nombres anteriores)."""
    for a in archivos:
        ruta = os.path.expanduser(a)
        if os.path.exists(ruta):
            with open(ruta, encoding="utf-8") as f:
                return f.read().strip()
    return ""


# URL del puente en el PC: variable NEBULOUS_PC o archivo ~/.nebulous_pc (p. ej. http://192.168.1.20:8765)
PC = (os.environ.get("NEBULOUS_PC") or os.environ.get("JARVIS_PC") or _leer("~/.nebulous_pc")).rstrip("/")
TOKEN_FILE = os.path.expanduser("~/.nebulous_token")
TIMEOUT = 300  # la respuesta local puede tardar; el PC hace 2 llamadas al modelo
STT = os.environ.get("NEBULOUS_STT", os.environ.get("JARVIS_STT", "whisper")).lower()  # "whisper" (PC) o "google"
GRABACION = os.path.expanduser("~/.nebulous_grabacion.m4a")
MAX_GRABACION = 20  # segundos: se corta sola aunque no pulses Enter
MIN_GRABACION = 1.5  # segundos: no se puede parar antes (evita el crash "stop failed")


def _token() -> str:
    if not PC:
        sys.exit("Falta la direccion del PC: echo 'http://IP-DEL-PC:8765' > ~/.nebulous_pc")
    tok = os.environ.get("NEBULOUS_TOKEN", "") or _leer("~/.nebulous_token", "~/.jarvis_token")
    if not tok:
        sys.exit(f"Falta el token. Copialo del PC (%USERPROFILE%\\.openjarvis\\puente.token) a {TOKEN_FILE}")
    return tok


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").strip(" .,!?¡¿")


def _vaciar_teclado() -> None:
    """Descarta teclas pulsadas mientras el script estaba ocupado (Enters colados).

    Sin esto, un Enter pulsado durante la espera inicia una grabacion y otro la para al
    instante, y Android 9 (MediaRecorder) se cae con "stop failed".
    """
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass


def hablar(texto: str) -> None:
    print(f"Nebulous: {texto}")
    if shutil.which("termux-tts-speak"):
        subprocess.run(["termux-tts-speak", "-l", "es", texto], check=False)


def escuchar_google() -> str:
    """Reconocimiento de voz de Android (alternativa). Devuelve la ultima frase reconocida."""
    print("Escuchando (Google)...")
    r = subprocess.run(["termux-speech-to-text"], capture_output=True, text=True, timeout=60)
    lineas = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    return lineas[-1] if lineas else ""


def _vibrar(ms: int = 120) -> None:
    if shutil.which("termux-vibrate"):
        subprocess.run(["termux-vibrate", "-d", str(ms), "-f"], capture_output=True, timeout=5)


def escuchar_whisper(fijo: int | None = None) -> str:
    """Graba y el PC lo transcribe con Whisper.

    fijo=None: graba hasta que pulses Enter (max. MAX_GRABACION s), para el modo terminal.
    fijo=N:    graba N segundos exactos y se para sola (modo boton: no hay teclado).
    """
    if os.path.exists(GRABACION):
        os.remove(GRABACION)  # termux-microphone-record no sobrescribe
    limite = fijo or MAX_GRABACION
    r = subprocess.run(["termux-microphone-record", "-f", GRABACION, "-e", "aac",
                        "-l", str(limite)], capture_output=True, text=True, timeout=15)
    if r.returncode != 0 or "error" in (r.stdout + r.stderr).lower():
        print(f"No pude grabar: {(r.stdout + r.stderr).strip()}")
        return ""
    if fijo:
        _vibrar()  # vibra = empieza a hablar
        print(f"Grabando {fijo} s...")
        time.sleep(fijo + 0.7)  # la grabacion se para sola al llegar al limite (sin -q)
        _vibrar(60)
    else:
        time.sleep(MIN_GRABACION)  # minimo de grabacion: Android falla si se para antes
        _vaciar_teclado()
        try:
            input(f"Grabando... habla y pulsa Enter al terminar (max. {MAX_GRABACION} s). ")
        except (EOFError, KeyboardInterrupt):
            pass
        subprocess.run(["termux-microphone-record", "-q"], capture_output=True, timeout=15)
    tam = -1
    for _ in range(20):  # espera a que Android termine de escribir el archivo (tamano estable)
        time.sleep(0.25)
        nuevo = os.path.getsize(GRABACION) if os.path.exists(GRABACION) else -1
        if nuevo > 0 and nuevo == tam:
            break
        tam = nuevo
    if not os.path.exists(GRABACION) or os.path.getsize(GRABACION) < 2048:
        hablar("La grabacion fallo, intentalo de nuevo.")
        return ""
    with open(GRABACION, "rb") as f:
        audio = f.read()
    os.remove(GRABACION)
    print(f"Enviando {len(audio) // 1024} KB al PC para transcribir...")
    req = urllib.request.Request(
        PC + "/transcribir?formato=m4a", method="POST", data=audio,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/octet-stream"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            res = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"El PC rechazo el audio (codigo {e.code}).")
        return ""
    except (urllib.error.URLError, TimeoutError, OSError):
        hablar("No encuentro el PC. Revisa que el puente este abierto.")
        return ""
    texto = (res.get("texto") or "").strip()
    print(f"Entendi: {texto or '(nada)'}")
    return texto


def escuchar() -> str:
    if not shutil.which("termux-microphone-record"):
        sys.exit("Falta termux-api: pkg install termux-api (y la app Termux:API).")
    return escuchar_google() if STT == "google" else escuchar_whisper()


def _pedir(metodo: str, ruta: str, datos: dict | None = None) -> dict:
    req = urllib.request.Request(
        PC + ruta, method=metodo,
        data=json.dumps(datos, ensure_ascii=False).encode("utf-8") if datos is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "voz": f"El PC rechazo la peticion, codigo {e.code}."}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"ok": False, "voz": "No encuentro el PC. Revisa que el puente este abierto."}


def procesar(texto: str) -> bool:
    """Atiende una frase. Devuelve False si hay que salir."""
    n = _normal(texto)
    if not n:
        hablar("No te he entendido.")
        return True
    if n in ("salir", "adios", "terminar"):
        hablar("Hasta luego.")
        return False
    if "modo gaming" in n and any(p in n for p in ("desactiva", "apaga", "quita", "sal del")):
        r = _pedir("POST", "/gaming/off")
        hablar("Modo gaming desactivado." if r.get("ok") else r.get("voz", "No pude desactivarlo."))
        return True
    if "modo gaming" in n and any(p in n for p in ("activa", "enciende", "pon", "inicia")):
        r = _pedir("POST", "/gaming/on")
        hablar("Modo gaming activado. Solo usare la nube." if r.get("ok") else r.get("voz", "No pude activarlo."))
        return True
    if n in ("estado", "estado del sistema"):
        r = _pedir("GET", "/estado")
        primera = (r.get("salida") or "").splitlines()[:1]
        hablar(primera[0] if primera else r.get("voz", "Sin datos."))
        return True

    nube = n.startswith("en la nube")
    if nube:
        texto = texto.split(",", 1)[-1] if "," in texto else texto[len("en la nube"):]
    print(f"Tu: {texto.strip()}")
    print("Procesando en el PC... (no hace falta pulsar nada)")
    r = _pedir("POST", "/consulta", {"texto": texto.strip(), "source": "mobile", "nube": nube})
    hablar(r.get("voz") or "Sin respuesta.")
    return True


def modo_boton(segundos: int) -> None:
    """Una pregunta por voz sin teclado (para el widget): vibra, graba N s, responde y termina."""
    if not shutil.which("termux-microphone-record"):
        sys.exit("Falta termux-api: pkg install termux-api (y la app Termux:API).")
    hablar("Te escucho.")  # se dice ANTES de grabar, para que no quede en la grabacion
    texto = escuchar_whisper(fijo=segundos)
    if not texto:
        hablar("No te escuche. Vuelve a pulsar el boton.")
        return
    procesar(texto)


def main() -> None:
    global TOKEN
    TOKEN = _token()
    if len(sys.argv) > 1 and sys.argv[1] == "--boton":
        modo_boton(int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 7)
        return
    if len(sys.argv) > 1:
        procesar(" ".join(sys.argv[1:]))
        return
    print(f"Nodo Nebulous -> {PC} (voz: {STT}). Enter = grabar | escribe una pregunta | 'salir' para terminar.")
    while True:
        _vaciar_teclado()  # ignora lo pulsado mientras se esperaba la respuesta
        try:
            linea = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not procesar(linea or escuchar()):
            break


TOKEN = ""
if __name__ == "__main__":
    main()
