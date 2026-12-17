"""Puente HTTP de Nebulous: centro de mando, telefono (Termux) y movil/tablet (HTTPS) -> PC con OpenJarvis.

Bajo demanda: NO arranca con Windows. Lo arranca pc/nebulous-inicio.ps1, o a mano:

    <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe puente\\puente.py

Seguridad:
  * Token obligatorio (Authorization: Bearer <token>) leido de
    %USERPROFILE%\\.openjarvis\\puente.token (se crea con secrets.token_urlsafe), o token propio
    de cada dispositivo vinculado (dispositivos.py).
  * Solo escucha en la IP del PC en la red local y solo acepta clientes de esa subred (/24 por defecto).
  * Lista cerrada de acciones: no hay ejecucion de comandos arbitrarios.
  * El texto se pasa como argumento (lista), nunca a traves de un shell.

Endpoints:
  GET  /salud          -> {"ok": true}                      (sin token)
  GET  /estado         -> estado del modo gaming / Ollama
  POST /gaming/on      -> activa modo gaming
  POST /gaming/off     -> desactiva modo gaming
  POST /tarea          -> {"prompt": "...", "nube": false}  -> respuesta completa
  POST /consulta       -> {"texto": "...", "source": "mobile"|"pc", "nube": false}
        source=mobile -> {"voz": "<2-3 oraciones para termux-tts-speak>", "detalle_en_gui": true}
                         y la respuesta completa queda en el agente "Nodo movil" de la GUI.
        source=pc     -> {"respuesta": "<respuesta completa>"}
  POST /transcribir    -> cuerpo = audio crudo (m4a/aac/wav/ogg) grabado en el telefono
        ?formato=m4a  -> {"ok": true, "texto": "<lo que dijiste>"}   (Whisper local en el PC)
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajustes  # noqa: E402  nebulous.toml (nombre, red, luces, apps...)

NOMBRE = ajustes.NOMBRE
PUERTO = ajustes.PUERTO
SUBRED = None  # se fija al arrancar: ajustes.SUBRED o la /24 de la IP del PC
HOME = Path(os.environ["USERPROFILE"]) / ".openjarvis"
TOKEN_FILE = HOME / "puente.token"
AGENTS_DB = os.environ.get("OJ_AGENTS_DB") or str(HOME / "agents.db")  # el mismo que usa jarvis serve
OPENJARVIS = ajustes.OPENJARVIS
JARVIS = str(OPENJARVIS / ".venv" / "Scripts" / "jarvis.exe")  # CLI de OpenJarvis (para nube / modo gaming)
GAMING_PS1 = str(HOME / "skills" / "modo-gaming" / "scripts" / "modo-gaming.ps1")
MODELO_NUBE = "claude-sonnet-5-5"
AGENTE_MOVIL = ajustes.NODO_MOVIL
MAX_PROMPT = 8000
MAX_VOZ = 400  # caracteres maximos que lee termux-tts-speak
TIMEOUT_TAREA = 300
OLLAMA = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe"
OLLAMA_API = "http://127.0.0.1:11434"
GAMING_STATE = HOME / "modo-gaming.state.json"

MAX_AUDIO = 8 * 1024 * 1024  # 8 MB: varios minutos de audio AAC, de sobra para una frase
FORMATOS_AUDIO = {"m4a", "aac", "mp4", "wav", "ogg", "opus", "amr", "3gp", "webm"}  # webm: navegador
CENTRO_HTML = Path(__file__).resolve().parent / "centro" / "index.html"
# HTTPS en la LAN (microfono en movil/tablet): certificados de crear_certificados.ps1
HTTPS_DIR = Path(os.environ.get("OJ_HTTPS_DIR") or HOME / "https")
PUERTO_HTTPS = ajustes.PUERTO_HTTPS
PUBLICAS = ("/salud", "/", "/centro", "/panel", "/nebulosa.js", "/icono.png", "/icono-512.png",
            "/manifest.webmanifest", "/manifest-panel.webmanifest", "/ca.crt", "/sw-panel.js")
PANEL_HTML = CENTRO_HTML.with_name("panel.html")
NEBULOSA_JS = CENTRO_HTML.with_name("nebulosa.js")
_ICONOS = [{"src": "/icono.png", "sizes": "256x256", "type": "image/png"},
           {"src": "/icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}]
MANIFIESTO = {
    "name": NOMBRE, "short_name": NOMBRE, "start_url": "/", "scope": "/", "display": "standalone",
    "background_color": "#0b1220", "theme_color": "#0b1220", "lang": "es", "icons": _ICONOS,
    "shortcuts": [{"name": "Panel", "url": "/panel"}],
}
# El panel se instala como app aparte (abre directamente /panel, a pantalla completa).
MANIFIESTO_PANEL = {**MANIFIESTO, "name": f"{NOMBRE} · Panel", "short_name": "Panel", "start_url": "/panel",
                    "display": "fullscreen", "id": "/panel", "shortcuts": [{"name": "Conversación", "url": "/"}]}
MAX_HABLAR = 1200  # caracteres de entrada para /hablar (se recorta a 3 oraciones)
# Frases que Whisper inventa sobre silencio o ruido (subtitulos de YouTube en su entrenamiento).
ALUCINACIONES = ("suscribete", "suscríbete", "gracias por ver", "subtitulos", "subtítulos",
                 "amara.org", "gracias por su atencion", "gracias por su atención")

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acciones  # noqa: E402  lista cerrada de acciones sobre el PC (puente/acciones.py)
import dispositivos  # noqa: E402  tokens por dispositivo + vinculacion con codigo (puente/dispositivos.py)
import satelites  # noqa: E402  ultima conexion de cada dispositivo (puente/satelites.py)

# Proteccion del token: 5 fallos en 10 min desde una IP -> esa IP queda bloqueada 15 min.
FALLOS_MAX, FALLOS_VENTANA, BLOQUEO_S = 5, 600, 900
_fallos: dict[str, list[float]] = {}
_bloqueadas: dict[str, float] = {}
_lock_fallos = threading.Lock()

_lock_tarea = threading.Lock()  # una consulta pesada a la vez
_lock_whisper = threading.Lock()
_whisper = None
TOKEN = ""


def _activar_cuda() -> bool:
    """Hace visibles las DLL de cuBLAS/cuDNN instaladas con pip (paquetes nvidia-*) para ctranslate2."""
    import importlib.util

    raiz = importlib.util.find_spec("nvidia")
    if raiz is None or not raiz.submodule_search_locations:
        return False
    for base in raiz.submodule_search_locations:
        for bin_ in Path(base).glob("*/bin"):
            os.add_dll_directory(str(bin_))
            os.environ["PATH"] = f"{bin_}{os.pathsep}{os.environ['PATH']}"
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


CUDA = _activar_cuda()
# Pista para Whisper: escribe bien el nombre del asistente y los nombres de las apps (no cambia el idioma ni la velocidad).
PISTA_WHISPER = (f"Conversación en español con {NOMBRE}, el asistente personal. "
                 "Spotify, WhatsApp, Discord, Steam, Git, GitHub, Docker, Python.")
_whisper_por_disp: dict[str, tuple] = {}


def _dispositivo_whisper() -> str:
    """GPU salvo en modo gaming (la grafica es para el juego) o si no hay CUDA."""
    return "cuda" if CUDA and not GAMING_STATE.exists() else "cpu"


def _modelo_whisper(dispositivo: str | None = None):
    """Whisper de [speech] (small) en GPU (float16) o CPU (int8). Uno por dispositivo, cargado una vez."""
    global _whisper, CUDA
    disp = dispositivo or _dispositivo_whisper()
    with _lock_whisper:
        if disp not in _whisper_por_disp:
            from faster_whisper import WhisperModel
            from openjarvis.core.config import load_config

            sp = load_config().speech
            t0 = time.time()
            # float16 en la RTX 3050: 0,6 s por frase (~650 MB de VRAM); int8 en CPU: 2,8 s.
            tipo = "float16" if disp == "cuda" else (sp.compute_type or "int8")
            try:
                modelo = WhisperModel(sp.model or "small", device=disp, compute_type=tipo)
            except Exception as exc:  # p. ej. faltan las DLL de NVIDIA tras un `uv sync`: seguir en CPU
                if disp != "cuda":
                    raise
                _log(f"Aviso: Whisper no pudo usar la GPU ({str(exc)[:120]}); uso el procesador.")
                CUDA = False  # no reintentar en cada frase
                disp, tipo = "cpu", (sp.compute_type or "int8")
                modelo = WhisperModel(sp.model or "small", device="cpu", compute_type=tipo)
            _whisper_por_disp[disp] = (modelo, (sp.language or "es"))
            _log(f"Whisper '{sp.model}' cargado en {'la GPU' if disp == 'cuda' else 'el procesador'} "
                 f"en {time.time() - t0:.1f} s.")
        _whisper = _whisper_por_disp[disp]
        return _whisper


def _vigilar_gaming() -> None:
    """Con modo gaming activo, libera la VRAM de Whisper (el puente sigue abierto mientras juegas)."""
    import gc

    while True:
        time.sleep(5)
        if GAMING_STATE.exists() and "cuda" in _whisper_por_disp:
            with _lock_whisper:
                _whisper_por_disp.pop("cuda", None)
            gc.collect()
            _log("Modo gaming: Whisper libera la GPU (seguira en el procesador).")


def _transcribir(audio: bytes, formato: str) -> dict:
    import tempfile

    modelo, idioma = _modelo_whisper()
    tmp = tempfile.NamedTemporaryFile(suffix=f".{formato}", delete=False)
    try:
        with tmp:
            tmp.write(audio)
        t0 = time.time()
        # vad_filter: descarta silencios; evita que Whisper "invente" frases sobre ruido.
        segs, info = modelo.transcribe(tmp.name, language=idioma, vad_filter=True, beam_size=5,
                                       initial_prompt=PISTA_WHISPER)
        texto = "".join(s.text for s in segs).strip()
        if texto and texto.strip(" .") in PISTA_WHISPER:
            texto = ""  # sobre silencio Whisper a veces repite la pista: no es lo que dijiste
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    if any(a in texto.lower() for a in ALUCINACIONES) and len(texto) < 60:
        texto = ""
    _log(f"Transcrito en {time.time() - t0:.1f} s ({info.duration:.1f} s de audio): {texto!r}")
    return {"ok": bool(texto), "texto": texto, "duracion": round(info.duration, 1)}


import collections

_actividad: collections.deque = collections.deque(maxlen=200)  # para el centro de mando
_actividad_id = 0
_lock_actividad = threading.Lock()
IP_PC = ""                # se rellena al arrancar
_telefono = {"ip": "", "ts": 0.0}   # ultimo contacto de un dispositivo que no es el PC


def _log(msg: str) -> None:
    """Mensaje de progreso con hora: ventana del puente + feed de actividad del centro de mando."""
    global _actividad_id
    hora = f"{datetime.now():%H:%M:%S}"
    print(f"[{hora}] {msg}", flush=True)
    with _lock_actividad:
        _actividad_id += 1
        _actividad.append({"id": _actividad_id, "hora": hora, "texto": msg})


_cache_estado: dict = {"ts": 0.0, "datos": {}}
_cpu: dict = {"uso": None}


def _medir_cpu() -> None:
    """Uso de CPU medido en ventanas de 2 s en un hilo propio (medirlo entre peticiones daba 0)."""
    try:
        import psutil
    except ImportError:
        return
    while True:
        _cpu["uso"] = round(psutil.cpu_percent(interval=2))


threading.Thread(target=_medir_cpu, daemon=True, name="cpu").start()


def _estado_sistema() -> dict:
    """Estado para el centro de mando (cache de 2 s para no castigar a la GPU con consultas)."""
    if time.time() - _cache_estado["ts"] < 2:
        return _cache_estado["datos"]
    modelos, vivo = [], _ollama_vivo()
    if vivo:
        try:
            with urllib.request.urlopen(f"{OLLAMA_API}/api/ps", timeout=2) as r:
                modelos = [{"nombre": m["name"], "vram_gb": round(m.get("size_vram", 0) / 1e9, 1)}
                           for m in json.loads(r.read()).get("models", [])]
        except OSError:
            pass
    vram, gpu = None, None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=3, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        usada, total, uso, temp = (int(float(x)) for x in out.splitlines()[0].split(","))
        vram = {"usada_mb": usada, "total_mb": total}
        gpu = {"uso": uso, "temp": temp}
    except Exception:
        pass
    cpu, ram = None, None
    try:
        import psutil

        cpu = _cpu["uso"]
        vm = psutil.virtual_memory()
        ram = {"uso": round(vm.percent), "usada_gb": round(vm.used / 2**30, 1), "total_gb": round(vm.total / 2**30, 1)}
        # Lo que gasta Nebulous: este puente (Whisper, voz) + Ollama (el modelo va casi todo en la GPU)
        propio = psutil.Process().memory_info().rss
        for p in psutil.process_iter(["name", "memory_info"]):
            if (p.info["name"] or "").lower().startswith("ollama") and p.info["memory_info"]:
                propio += p.info["memory_info"].rss
        ram["nebulous_gb"] = round(propio / 2**30, 1)
    except Exception:
        pass
    busquedas = None
    try:
        import busqueda

        busquedas = busqueda.contador()
    except Exception:
        pass
    consola = False
    try:
        with urllib.request.urlopen(f"http://{IP_PC}:8000/health", timeout=1):
            consola = True
    except OSError:
        pass
    datos = {
        "ollama": vivo, "modelos": modelos, "vram": vram, "gpu": gpu, "cpu": cpu, "ram": ram, "busquedas": busquedas, "consola_web": consola,
        "gaming": GAMING_STATE.exists(), "whisper_listo": _whisper is not None,
        "fuera_de_casa": TAILSCALE["url"] if TAILSCALE else None,
        "preparando": list(_preparando), "oido": _dispositivo_whisper(),
        "ocupado": _lock_tarea.locked(), "ip": IP_PC, "puerto": PUERTO,
        "telefono": {"ip": _telefono["ip"], "hace_s": int(time.time() - _telefono["ts"]) if _telefono["ts"] else None},
    }
    _cache_estado.update(ts=time.time(), datos=datos)
    return datos


_lock_tts = threading.Lock()
_tts = None


def _frases_para_voz(texto: str) -> list[str]:
    """Trozos que se leen en voz alta por separado: las oraciones (max. 3), y las largas
    (>90 caracteres) partidas en comas para que el primer audio llegue antes."""
    trozos = []
    for o in re.split(r"(?<=[.!?])\s+", _texto_para_voz(texto)):
        while len(o) > 90:
            corte = o.find(", ", 35)
            if corte == -1 or corte > len(o) - 25:
                break
            trozos.append(o[:corte + 1])
            o = o[corte + 2:]
        if o.strip():
            trozos.append(o)
    return trozos


def _hablar(texto: str, frase: int | None = None) -> bytes | None:
    """Voz del asistente (Kokoro, config [speech]) en WAV. Se recorta a texto plano de 3 oraciones.

    Con `frase=n` genera solo la oracion n (None si no existe): el centro de mando reproduce
    una mientras se genera la siguiente, asi la voz empieza en ~0,5-1 s en vez de ~3-4 s.
    """
    global _tts
    with _lock_tts:
        from openjarvis.core.config import load_config
        from openjarvis.speech.kokoro_tts import KokoroTTSBackend

        sp = load_config().speech
        if _tts is None:
            t0 = time.time()
            _tts = KokoroTTSBackend(device="cpu")
            _log(f"Voz de {NOMBRE} ({sp.voice_id}) cargandose...")
        if frase is None:
            corto = _texto_para_voz(texto)
        else:
            frases = _frases_para_voz(texto)
            if not 0 <= frase < len(frases):
                return None
            corto = frases[frase]
        t0 = time.time()
        r = _tts.synthesize(corto, voice_id=sp.voice_id or "em_alex", speed=sp.voice_speed or 1.0)
        _log(f"Voz generada en {time.time() - t0:.1f} s ({r.duration_seconds:.1f} s de audio).")
        return r.audio


def _ollama_vivo() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_API}/api/version", timeout=2):
            return True
    except OSError:
        return False


def _asegurar_ollama(nube: bool) -> bool:
    """Arranca Ollama bajo demanda si hace falta el modelo local. Devuelve False si no lo logra.

    No hace nada con el modo gaming activo o si la consulta va a la nube: ahi no se usa la GPU.
    """
    if nube or GAMING_STATE.exists() or _ollama_vivo():
        return True
    _log("Ollama estaba apagado: arrancandolo...")
    import winreg

    env = dict(os.environ)
    # Variables del ambito Usuario (KEEP_ALIVE=2m, MAX_LOADED_MODELS=1), leidas del registro.
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        for var in ("OLLAMA_KEEP_ALIVE", "OLLAMA_MAX_LOADED_MODELS"):
            try:
                env[var] = str(winreg.QueryValueEx(key, var)[0])
            except FileNotFoundError:
                pass
    subprocess.Popen([str(OLLAMA), "serve"], env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)
    for _ in range(30):
        time.sleep(0.5)
        if _ollama_vivo():
            _log("Ollama listo.")
            return True
    _log("ERROR: Ollama no respondio en 15 s.")
    return False


def _token() -> str:
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        print(f"Token nuevo creado en {TOKEN_FILE}")
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def _ip_wifi() -> str:
    """IP del PC en la red local (la de la ruta por defecto) y fija SUBRED (nebulous.toml o su /24)."""
    global SUBRED
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("10.255.255.255", 1))  # UDP: no envia paquetes, solo elige la interfaz de salida
        ip = s.getsockname()[0]
    if not ipaddress.ip_address(ip).is_private:
        raise SystemExit(f"La IP {ip} no es de una red local privada; no arranco.")
    SUBRED = ipaddress.ip_network(ajustes.SUBRED or f"{ip}/24", strict=False)
    if ipaddress.ip_address(ip) not in SUBRED:
        raise SystemExit(f"La IP local {ip} no esta en la subred configurada {SUBRED}; no arranco.")
    return ip


def _gaming(accion: str) -> dict:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", GAMING_PS1, "-Accion", accion],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    return {"ok": r.returncode == 0, "salida": r.stdout.strip(), "error": r.stderr.strip()}


KEEP_ALIVE_LOCAL = "15m"   # con el puente abierto el modelo sigue en la GPU 15 min tras la ultima consulta
MODELO_LOCAL = "gemma3:4b"  # respaldo si config.toml apunta a la nube (modo gaming)
CONFIG_TOML = HOME / "config.toml"
_lock_prompt = threading.Lock()
_prompt_builder = None


def _modelo_local() -> str:
    """Modelo de [intelligence] leido en cada consulta (el modo gaming reescribe config.toml)."""
    import tomllib

    try:
        intel = tomllib.loads(CONFIG_TOML.read_text(encoding="utf-8")).get("intelligence", {})
        m = intel.get("default_model", "")
        return m if m and not m.startswith(("claude", "gpt", "gemini")) else MODELO_LOCAL
    except (OSError, ValueError):
        return MODELO_LOCAL


def _sistema_asistente() -> str:
    """Prompt de sistema igual que `jarvis ask`: [agent] default_system_prompt + SOUL.md/USER.md/MEMORY.md
    + fecha y hora. El builder se crea una vez (cambios en SOUL.md o config: reiniciar el puente)."""
    global _prompt_builder
    with _lock_prompt:
        if _prompt_builder is None:
            from openjarvis.core.config import load_config
            from openjarvis.prompt.builder import SystemPromptBuilder

            cfg = load_config()
            _prompt_builder = SystemPromptBuilder(agent_template=cfg.agent.default_system_prompt or "",
                                                  memory_files_config=cfg.memory_files,
                                                  system_prompt_config=cfg.system_prompt)
        return _prompt_builder.build()


def _ollama_chat(mensajes: list[dict], temperatura: float = 0.7, max_tokens: int = 1024) -> tuple[bool, str, str]:
    """Una llamada directa a Ollama (/api/chat). Sin arrancar jarvis.exe: ~1-2 s con el modelo cargado."""
    body = json.dumps({"model": _modelo_local(), "messages": mensajes, "stream": False,
                       "keep_alive": KEEP_ALIVE_LOCAL,
                       "options": {"temperature": temperatura, "num_predict": max_tokens}}).encode()
    req = urllib.request.Request(f"{OLLAMA_API}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_TAREA) as r:
            texto = json.loads(r.read()).get("message", {}).get("content", "").strip()
        return bool(texto), texto, "" if texto else "respuesta vacia"
    except (OSError, ValueError) as exc:
        return False, "", str(exc)[:500]


def _responder(texto: str, nube: bool) -> tuple[bool, str, str]:
    """Respuesta del asistente. Local -> Ollama directo con la personalidad; nube o modo gaming -> jarvis ask."""
    if nube or GAMING_STATE.exists():
        return _jarvis(texto, nube)
    return _ollama_chat([{"role": "system", "content": _sistema_asistente()},
                         {"role": "user", "content": texto}])


_preparando = ["oído", "modelo", "voz"]  # lo que aun se carga (el centro de mando muestra "Preparándose")


def _precalentar() -> None:
    """Al arrancar: oido (Whisper), modelo y voz, EN ORDEN, para que no compitan por el procesador.
    Cada paso es opcional: si falla, se carga en la primera consulta como antes."""
    t_ini = time.time()
    pasos = [("oído", _precalentar_oido), ("modelo", _precalentar_modelo), ("voz", lambda: _hablar("Listo."))]
    for nombre, paso in pasos:
        try:
            paso()
        except Exception as exc:
            _log(f"Aviso: no se precargo {nombre}: {exc}")
        finally:
            _preparando.remove(nombre)
    _log(f"{NOMBRE} listo en {time.time() - t_ini:.1f} s (oído en {'GPU' if _dispositivo_whisper() == 'cuda' else 'CPU'}).")


def _precalentar_modelo() -> None:
    _sistema_asistente()
    if GAMING_STATE.exists() or not _asegurar_ollama(False):
        return
    t0 = time.time()
    # Una pregunta real de 1 token (no solo cargar): deja preparado el prompt del asistente en la GPU.
    # Sin esto, la primera pregunta de verdad tardaba ~11 s en vez de ~1-2 s.
    ok, _, err = _ollama_chat([{"role": "system", "content": _sistema_asistente()},
                               {"role": "user", "content": "Hola"}], 0.7, 1)
    _log(f"Modelo local listo en la GPU en {time.time() - t0:.1f} s." if ok else f"Aviso: modelo no listo: {err}")


def _precalentar_oido() -> None:
    """Carga Whisper y transcribe 1 s de silencio sin VAD: la 1a frase real en GPU bajaba de 3 s a 0,6 s."""
    import numpy as np

    modelo, idioma = _modelo_whisper()
    segs, _ = modelo.transcribe(np.zeros(16000, dtype=np.float32), language=idioma, vad_filter=False, beam_size=1)
    list(segs)


def _jarvis(prompt: str, nube: bool, extra: list[str] | None = None) -> tuple[bool, str, str]:
    """Una llamada a `jarvis ask`. Respeta el modo gaming (si esta activo, va a la nube)."""
    args = [JARVIS, "--quiet", "ask", "--no-stream", *(extra or [])]
    if nube:
        args += ["-e", "cloud", "-m", MODELO_NUBE]
    args.append(prompt)
    # jarvis escribe UTF-8; sin encoding explicito Windows decodifica como cp1252 ("Â¡Hola").
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=TIMEOUT_TAREA, cwd=str(OPENJARVIS))
    return r.returncode == 0, r.stdout.strip(), r.stderr.strip()[-500:]


def _tarea(prompt: str, nube: bool) -> dict:
    if not _lock_tarea.acquire(blocking=False):
        return {"ok": False, "error": "Ya hay una tarea en curso."}
    try:
        if not _asegurar_ollama(nube):
            return {"ok": False, "error": "No pude arrancar Ollama en el PC."}
        _log(f"Tarea: generando respuesta ({'nube' if nube else 'local'})...")
        t0 = time.time()
        ok, out, err = _responder(prompt, nube)
        _log(f"Tarea {'lista' if ok else 'FALLO'} en {time.time() - t0:.0f} s." + ("" if ok else f" {err[-200:]}"))
        return {"ok": ok, "respuesta": out, "error": err}
    finally:
        _lock_tarea.release()


AVISO_GUI = "El detalle está en el centro de mando."


def _texto_para_voz(texto: str, hay_detalle: bool = False) -> str:
    """Texto plano corto: sin bloques de codigo ni markdown, maximo 3 oraciones."""
    t = re.sub(r"```.*?```", " ", texto, flags=re.S)          # bloques de codigo
    t = re.sub(r"`([^`]*)`", r"\1", t)                        # codigo en linea
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)            # enlaces markdown
    t = re.sub(r"https?://\S+", "", t)                        # URLs sueltas
    t = re.sub(r"^\s*(#+|[-*+]|\d+\.)\s+", "", t, flags=re.M)  # titulos y listas
    t = re.sub(r"(?<=\w)_(?=\w)", " ", t)                     # invertir_cadena -> invertir cadena
    t = re.sub(r"[*_>#|]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Quitar preambulos tipo "Aqui tienes un resumen...:" del modelo pequeno.
    t = re.sub(r"^(aqu[ií]|este es|claro|por supuesto|resumen)[^:.]{0,90}:\s*", "", t, flags=re.I)
    t = re.sub(r"\s*el detalle est[aá] en (la tableta|el centro de mando)\.?", "", t, flags=re.I)  # se anade abajo
    oraciones = [o for o in re.split(r"(?<=[.!?])\s+", t) if o]
    corto = " ".join(oraciones[:3]).strip()
    corto = corto[:1].upper() + corto[1:]
    limite = MAX_VOZ - (len(AVISO_GUI) + 1 if hay_detalle else 0)
    if len(corto) > limite:
        corto = corto[:limite].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return f"{corto} {AVISO_GUI}".strip() if hay_detalle else corto


def _guardar_en_gui(pregunta: str, respuesta: str) -> str:
    """Guarda pregunta y respuesta completa en el agente 'Nodo movil' (pagina Agentes de la GUI)."""
    from openjarvis.agents.manager import AgentManager

    am = AgentManager(db_path=AGENTS_DB)
    agente = next((a for a in am.list_agents() if a["name"] == AGENTE_MOVIL), None)
    if agente is None:
        # schedule manual: el planificador nunca lo ejecuta por su cuenta.
        agente = am.create_agent(AGENTE_MOVIL, config={
            "schedule_type": "manual",
            "instruction": "Historial de consultas por voz desde el telefono (solo lectura).",
        })
    msg = am.send_message(agente["id"], f"[voz movil] {pregunta}", mode="immediate")
    am.mark_message_delivered(msg["id"])  # ya respondida: que ningun tick la vuelva a procesar
    am.store_agent_response(agente["id"], respuesta)
    return agente["id"]


def _llm_resumen(mensajes: list[dict]) -> str | None:
    """Modelo LOCAL para resumir resultados de busqueda (None en modo gaming o si no responde)."""
    if GAMING_STATE.exists() or not _asegurar_ollama(False):
        return None
    ok, texto, _ = _ollama_chat(mensajes, 0.3, 350)
    return texto if ok else None


def _consulta(texto: str, source: str, nube: bool, ip: str = "") -> dict:
    if not _lock_tarea.acquire(blocking=False):
        return {"ok": False, "voz": "Estoy terminando otra consulta, intentalo en un momento."}
    try:
        _log(f"Consulta recibida ({source}): {texto[:70]!r}")
        # Ordenes de la lista cerrada (musica, apps, WhatsApp...): se resuelven por reglas, sin el modelo.
        try:
            orden = acciones.procesar(texto, origen=f"{source}@{ip}", gaming=_gaming, llm=_llm_resumen)
        except Exception as exc:
            _log(f"ERROR en accion: {exc}")
            orden = "No pude completar esa acción, señor."
        if orden is not None:
            _log(f"Accion: {orden[:90]}")
            return {"ok": True, "respuesta": orden, "voz": orden, "accion": True}
        if not _asegurar_ollama(nube):
            return {"ok": False, "voz": "No pude arrancar el modelo local en el PC."}
        paso = "1/2 " if source == "mobile" else ""  # solo el movil tiene el paso 2 (resumen)
        _log(f"{paso}Generando respuesta ({'nube' if nube or GAMING_STATE.exists() else 'local'})...")
        t0 = time.time()
        ok, completa, err = _responder(texto, nube)
        if not ok or not completa:
            _log(f"ERROR del modelo tras {time.time() - t0:.1f} s: {err[-300:] or 'respuesta vacia'}")
            return {"ok": False, "voz": "No pude obtener respuesta del PC.", "error": err}
        _log(f"{paso}Respuesta lista en {time.time() - t0:.1f} s ({len(completa)} caracteres).")
        if source != "mobile":
            return {"ok": True, "respuesta": completa}
        hay_detalle = "```" in completa or len(completa) > 600
        oraciones = len(re.findall(r"[.!?](\s|$)", completa))
        if not hay_detalle and oraciones <= 3 and len(completa) <= MAX_VOZ:
            voz = _texto_para_voz(completa)  # ya es corta: no hace falta resumir
            _log("2/2 Respuesta corta: se lee tal cual (sin resumen).")
        else:
            _log("2/2 Resumiendo para voz...")
            t1 = time.time()
            # Resumen para leer en voz alta (llamada corta: 160 tokens, temperatura baja).
            orden = ("Resume la siguiente respuesta en espanol en maximo 2 o 3 oraciones cortas, en texto "
                     "plano, sin codigo, sin listas ni simbolos, para leerla en voz alta. Empieza "
                     "directamente con el contenido, sin frases como 'aqui tienes'.\n\n"
                     f"PREGUNTA: {texto}\n\nRESPUESTA:\n{completa[:6000]}")
            if nube or GAMING_STATE.exists():
                ok_r, resumen, _ = _jarvis(orden, nube, extra=["--agent", "", "--no-context", "-t", "0.2",
                                                               "--max-tokens", "160"])
            else:
                ok_r, resumen, _ = _ollama_chat([{"role": "user", "content": orden}], 0.2, 160)
            voz = _texto_para_voz(resumen if ok_r and resumen else completa, hay_detalle)
            _log(f"2/2 Resumen listo en {time.time() - t1:.1f} s: {voz[:80]!r}")
        try:
            agente_id = _guardar_en_gui(texto, completa)
            en_gui = True
            _log("Detalle guardado en la GUI (Agentes -> Nodo movil). Enviando voz al telefono.")
        except Exception as exc:  # la voz debe llegar aunque falle el guardado
            agente_id, en_gui = "", False
            _log(f"Aviso: no se pudo guardar en la GUI: {exc}")
        return {"ok": True, "voz": voz, "detalle_en_gui": en_gui, "agente_id": agente_id}
    finally:
        _lock_tarea.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "NebulousPuente/1.1"

    def _responder(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._enviar(code, body, "application/json; charset=utf-8")

    def _enviar(self, code: int, body: bytes, tipo: str, extra: dict | None = None) -> None:
        self.send_response(code)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            pass  # el navegador cerro o recargo la pagina antes de recibir la respuesta

    def _es_local(self) -> bool:
        return ipaddress.ip_address(self.client_address[0]).is_loopback

    def _permitido(self) -> bool:
        ip = ipaddress.ip_address(self.client_address[0])
        en_tailscale = TAILSCALE is not None and ip in ipaddress.ip_network("100.64.0.0/10")
        if ip not in SUBRED and not ip.is_loopback and not en_tailscale:
            self._responder(403, {"error": "fuera de la red local"})
            return False
        ruta = self.path.partition("?")[0]
        self.dispositivo = str(ip)
        if self.path in PUBLICAS or (self.path == "/api/token" and ip.is_loopback):
            return True  # la pagina, su icono/manifiesto y la CA son publicos en la LAN; datos y acciones piden token
        if ruta in ("/spotify/conectar", "/spotify/callback"):
            if ip.is_loopback:
                return True  # conectar Spotify: solo desde este PC (el navegador vuelve aqui tras aceptar)
            self._responder(403, {"error": "Spotify solo se conecta desde el propio PC"})
            return False
        if self._bloqueada():
            return False
        if ruta == "/api/vincular" and self.command == "POST":
            return True  # canjear el codigo de 6 cifras (los fallos cuentan en el bloqueo)
        scheme, _, tok = self.headers.get("Authorization", "").partition(" ")
        nombre = None
        if scheme.lower() == "bearer" and tok:
            if secrets.compare_digest(tok.encode(), TOKEN.encode()):
                nombre = "principal"
            else:
                nombre = dispositivos.quien(tok)  # token propio de un dispositivo vinculado (revocable)
        if nombre is None:
            # Solo cuenta como intento fallido un token INCORRECTO. Sin token es un dispositivo aun no
            # vinculado (la pagina carga antes de escribir el codigo): no debe bloquearse por eso.
            if tok:
                self._fallo("tokens invalidos")
            self._responder(401, {"error": "token invalido"})
            return False
        self.dispositivo = str(ip) if nombre == "principal" else nombre
        if not ip.is_loopback and str(ip) != IP_PC:
            _telefono.update(ip=str(ip), ts=time.time())  # tablet/telefono: ultimo contacto
            satelites.registrar(None if nombre == "principal" else nombre, str(ip), self.headers.get("User-Agent", ""))
        return True

    def _bloqueada(self) -> bool:
        with _lock_fallos:
            if _bloqueadas.get(self.client_address[0], 0) > time.time():
                self._responder(429, {"error": "demasiados intentos fallidos; espera 15 minutos"})
                return True
        return False

    def _fallo(self, que: str) -> None:
        """Cuenta un intento fallido; 5 en 10 min bloquean la IP 15 min. El propio PC no se bloquea."""
        ip, ahora = self.client_address[0], time.time()
        if ipaddress.ip_address(ip).is_loopback:
            return
        with _lock_fallos:
            lista = [t for t in _fallos.get(ip, []) if ahora - t < FALLOS_VENTANA] + [ahora]
            _fallos[ip] = lista
            if len(lista) >= FALLOS_MAX:
                _bloqueadas[ip], _fallos[ip] = ahora + BLOQUEO_S, []
                _log(f"SEGURIDAD: {ip} bloqueada 15 min tras {FALLOS_MAX} {que}.")

    def _leer_json(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        if n > MAX_PROMPT * 4:
            raise ValueError("cuerpo demasiado grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self) -> None:  # noqa: N802
        if not self._permitido():
            return
        ruta, _, query = self.path.partition("?")
        if ruta == "/salud":
            self._responder(200, {"ok": True})
        elif ruta in ("/", "/centro", "/panel"):
            html = PANEL_HTML if ruta == "/panel" else CENTRO_HTML
            if html.exists():
                pagina = (html.read_text(encoding="utf-8").replace("__NOMBRE__", NOMBRE)
                          .replace("__PUERTO_HTTPS__", str(PUERTO_HTTPS)))
                self._enviar(200, pagina.encode("utf-8"), "text/html; charset=utf-8")
            else:
                self._responder(404, {"error": f"falta {html}"})
        elif ruta == "/nebulosa.js":
            self._enviar(200, NEBULOSA_JS.read_bytes(), "text/javascript; charset=utf-8")
        elif ruta == "/sw-panel.js":  # service worker: muestra los avisos (Web Push) con el panel cerrado
            self._enviar(200, CENTRO_HTML.with_name("sw-panel.js").read_bytes(), "text/javascript; charset=utf-8")
        elif ruta == "/api/push/clave":
            import avisos_movil

            ok = avisos_movil.disponible()
            self._responder(200, {"disponible": ok, "clave": avisos_movil.clave_publica() if ok else ""})
        elif ruta == "/manifest-panel.webmanifest":
            self._enviar(200, json.dumps(MANIFIESTO_PANEL, ensure_ascii=False).encode("utf-8"),
                         "application/manifest+json")
        elif ruta == "/api/panel":
            self._responder(200, _datos_panel())
        elif ruta in ("/icono.png", "/icono-512.png"):
            icono = CENTRO_HTML.with_name(ruta.lstrip("/"))
            if icono.exists():
                self._enviar(200, icono.read_bytes(), "image/png")
            else:
                self._responder(404, {"error": "sin icono"})
        elif ruta == "/manifest.webmanifest":  # para instalar el centro como app en el movil
            self._enviar(200, json.dumps(MANIFIESTO, ensure_ascii=False).encode("utf-8"), "application/manifest+json")
        elif ruta == "/ca.crt":  # la CA local (publica) para instalarla en el telefono/tablet
            ca = HTTPS_DIR / "ca.crt"
            if ca.exists():
                self._enviar(200, ca.read_bytes(), "application/x-x509-ca-cert",
                             {"Content-Disposition": 'attachment; filename="nebulous-ca.crt"'})
            else:
                self._responder(404, {"error": "aun no hay certificados: ejecuta crear_certificados.ps1"})
        elif ruta in ("/spotify/conectar", "/spotify/callback"):
            self._spotify_conexion(ruta, query)
        elif ruta == "/api/token":
            # Solo desde el propio PC (loopback): la pagina local no tiene que pedirte el token.
            self._responder(200, {"token": TOKEN})
        elif ruta == "/api/estado":
            self._responder(200, _estado_sistema())
        elif ruta == "/api/actividad":
            from urllib.parse import parse_qs

            desde = int((parse_qs(query).get("desde", ["0"])[0] or "0"))
            with _lock_actividad:
                eventos = [e for e in _actividad if e["id"] > desde]
            self._responder(200, {"eventos": eventos})
        elif ruta == "/estado":
            self._responder(200, _gaming("estado"))
        else:
            self._responder(404, {"error": "no existe"})

    def _spotify_conexion(self, ruta: str, query: str) -> None:
        """Conectar Spotify (OAuth PKCE): /conectar redirige a Spotify; /callback guarda el permiso cifrado."""
        import html
        from urllib.parse import parse_qs

        import spotify

        def pagina(titulo: str, texto: str, code: int = 200) -> None:
            cuerpo = (f"<!doctype html><meta charset=utf-8><title>{html.escape(titulo)}</title>"
                      f"<body style='font-family:Segoe UI;background:#0b1220;color:#e8dcc0;padding:3em'>"
                      f"<h1>{html.escape(titulo)}</h1><p>{html.escape(texto)}</p>"
                      f"<p><a style='color:#c9a35c' href='/'>Volver al centro de mando</a></p>").encode("utf-8")
            self._enviar(code, cuerpo, "text/html; charset=utf-8")

        try:
            if ruta == "/spotify/conectar":
                destino = spotify.url_conexion()  # antes de responder: si falla, se muestra la pagina de error
                self.send_response(302)
                self.send_header("Location", destino)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            q = parse_qs(query)
            if "error" in q:
                pagina("Spotify no conectado", f"Spotify respondió: {q['error'][0]}.", 400)
                return
            spotify.completar_conexion(q.get("code", [""])[0], q.get("state", [""])[0])
            _log("Spotify conectado (permiso guardado cifrado).")
            pagina("Spotify conectado", f"Listo. Ya puede pedirle a {NOMBRE} canciones, artistas o playlists.")
        except spotify.SpotifyError as exc:
            pagina("Spotify no conectado", str(exc), 400)

    def do_POST(self) -> None:  # noqa: N802
        if not self._permitido():
            return
        if self.path == "/api/vincular/codigo":
            # Solo desde el PC: genera el codigo de 6 cifras que se escribe en el telefono/tablet.
            if not ipaddress.ip_address(self.client_address[0]).is_loopback:
                self._responder(403, {"error": "los codigos solo se generan en el propio PC"})
                return
            try:
                nombre = dispositivos.nombre_valido(str(self._leer_json().get("nombre", "")))
            except (ValueError, json.JSONDecodeError) as exc:
                self._responder(400, {"error": str(exc)})
                return
            codigo = dispositivos.nuevo_codigo(nombre)
            _log(f"Codigo de vinculacion para «{nombre}» creado (valido 2 min).")
            self._responder(200, {"codigo": codigo, "nombre": nombre, "validez_s": dispositivos.CODIGO_VALIDEZ_S})
            return
        if self.path == "/api/vincular":
            try:
                codigo = str(self._leer_json().get("codigo", ""))[:12]
            except (ValueError, json.JSONDecodeError):
                codigo = ""
            r = dispositivos.canjear(codigo)
            if not r:
                self._fallo("codigos de vinculacion incorrectos")
                self._responder(401, {"error": "codigo incorrecto o caducado"})
                return
            nombre, tok = r
            _log(f"SEGURIDAD: dispositivo «{nombre}» vinculado desde {self.client_address[0]}.")
            self._responder(200, {"token": tok, "nombre": nombre})
            return
        if self.path in ("/gaming/on", "/gaming/off"):
            self._responder(200, _gaming(self.path.rsplit("/", 1)[1]))
            return
        ruta, _, query = self.path.partition("?")
        if ruta == "/hablar":
            try:
                datos = self._leer_json()
                texto = str(datos.get("texto", "")).strip()[:MAX_HABLAR]
                if not texto:
                    raise ValueError("texto vacio")
                frase = datos.get("frase")
                wav = _hablar(texto, None if frase is None else int(frase))
                if wav is None:
                    self._enviar(204, b"", "audio/wav")  # no quedan frases
                else:
                    # X-Voz-Frase: la pagina sabe que este puente entiende "frase" (si no, no pide mas).
                    self._enviar(200, wav, "audio/wav", {"X-Voz-Frase": str(frase)} if frase is not None else None)
            except (ValueError, json.JSONDecodeError) as exc:
                self._responder(400, {"error": str(exc)})
            except Exception as exc:
                _log(f"ERROR al generar la voz: {exc}")
                self._responder(500, {"error": str(exc)[:300]})
            return
        if ruta == "/transcribir":
            from urllib.parse import parse_qs

            formato = (parse_qs(query).get("formato", ["m4a"])[0] or "m4a").lower()
            n = int(self.headers.get("Content-Length", "0"))
            if formato not in FORMATOS_AUDIO or not 0 < n <= MAX_AUDIO:
                self._responder(400, {"error": f"audio vacio, mayor de 8 MB o formato no admitido ({formato})"})
                return
            audio = self.rfile.read(n)
            _log(f"Audio recibido de {self.client_address[0]}: {n / 1024:.0f} KB ({formato})")
            try:
                self._responder(200, _transcribir(audio, formato))
            except Exception as exc:
                _log(f"ERROR al transcribir: {exc}")
                self._responder(200, {"ok": False, "texto": "", "error": str(exc)[:300]})
            return
        if ruta in ("/api/push/suscribir", "/api/push/quitar", "/api/push/probar"):
            self._push(ruta)
            return
        if self.path in ("/tarea", "/consulta"):
            try:
                data = self._leer_json()
                texto = str(data.get("prompt" if self.path == "/tarea" else "texto", "")).strip()
                if not texto or len(texto) > MAX_PROMPT:
                    raise ValueError(f"texto vacio o mayor de {MAX_PROMPT} caracteres")
                source = str(data.get("source", "pc")).lower()
                if source not in ("pc", "mobile"):
                    raise ValueError("source debe ser 'pc' o 'mobile'")
            except (ValueError, json.JSONDecodeError) as exc:
                self._responder(400, {"error": str(exc)})
                return
            nube = bool(data.get("nube", False))
            if self.path == "/tarea":
                self._responder(200, _tarea(texto, nube))
            else:
                self._responder(200, _consulta(texto, source, nube, self.dispositivo))
            return
        self._responder(404, {"error": "no existe"})

    def _push(self, ruta: str) -> None:
        """Avisos al movil: suscribir/quitar este navegador, o mandarle un aviso de prueba."""
        import avisos_movil

        if not avisos_movil.disponible():
            self._responder(503, {"error": "falta pywebpush en el PC: avisos al movil desactivados"})
            return
        try:
            datos = self._leer_json()
            endpoint = str((datos.get("sub") or {}).get("endpoint") or datos.get("endpoint") or "")
            if ruta == "/api/push/suscribir":
                avisos_movil.suscribir(self.dispositivo, datos.get("sub") or {})
                _log(f"Avisos al movil activados en «{self.dispositivo}».")
                self._responder(200, {"ok": True})
            elif ruta == "/api/push/quitar":
                avisos_movil.quitar(endpoint)
                _log(f"Avisos al movil desactivados en «{self.dispositivo}».")
                self._responder(200, {"ok": True})
            else:
                n = avisos_movil.enviar(f"{NOMBRE} · Prueba", "Así le llegarán los recordatorios, señor.", solo=endpoint)
                self._responder(200 if n else 502, {"ok": bool(n)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._responder(400, {"error": str(exc)})

    def log_message(self, fmt: str, *args) -> None:  # registro breve, sin cuerpos
        ruta = self.path.partition("?")[0]
        if ruta in ("/api/estado", "/api/actividad", "/salud"):
            return  # el centro de mando consulta esto cada pocos segundos: no ensuciar la ventana
        print(f"{self.client_address[0]} {self.command} {ruta} -> {args[1] if len(args) > 1 else ''}")


def _iniciar_https(ip: str) -> None:
    """HTTPS en la red local (PUERTO_HTTPS) si existen los certificados. El HTTP (PUERTO) sigue para Termux."""
    import ssl

    crt, key = HTTPS_DIR / "servidor.crt", HTTPS_DIR / "servidor.key"
    if not (crt.exists() and key.exists()):
        print("HTTPS desactivado: no hay certificados (crear_certificados.ps1).")
        return
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(crt, key)
    srv = ThreadingHTTPServer((ip, PUERTO_HTTPS), Handler)
    # Handshake en el hilo de cada conexion (no en el que acepta): un cliente lento no bloquea a los demas.
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=srv.serve_forever, name="servidor-https", daemon=True).start()
    print(f"Centro de mando con HTTPS (micrófono en móvil/tablet): https://{ip}:{PUERTO_HTTPS}")


TAILSCALE: dict | None = None  # {"ip", "dns", "url"} si el acceso fuera de casa esta activo


# Apps que el panel muestra como botones (claves de acciones.APPS).
APPS_PANEL = ("spotify", "discord", "whatsapp", "youtube", "steam", "opera", "obs", "epic")


def _datos_panel() -> dict:
    """Lo que el panel muestra (solo lectura): luces, musica, juegos y apps. Las ORDENES siguen yendo por
    /consulta como texto, asi pasan por las mismas reglas, confirmaciones y auditoria que la voz."""
    import juegos
    import luces
    import spotify

    apps = [{"clave": k, "nombre": acciones.APPS[k]["nombre"]} for k in APPS_PANEL if k in acciones.APPS]
    try:
        lista_juegos = sorted(juegos.juegos(), key=str.lower)
    except OSError:
        lista_juegos = []
    import recordatorios

    return {"nombre": NOMBRE, "gaming": GAMING_STATE.exists(), "luces": luces.estado(),
            "musica": spotify.ahora(), "spotify_conectado": spotify.conectado(),
            "juegos": lista_juegos, "apps": apps,
            "recordatorios": recordatorios.proximos()[:3], "avisos": recordatorios.recientes(600),
            "satelites": satelites.lista(dispositivos._leer())}


def _notificar_windows(titulo: str, texto: str) -> None:
    """Notificacion nativa de Windows (via Windows PowerShell 5.1, que trae las APIs de notificaciones)."""
    import base64
    import html

    xml = (f"<toast scenario='reminder'><visual><binding template='ToastGeneric'><text>{html.escape(titulo)}</text>"
           f"<text>{html.escape(texto)}</text></binding></visual><actions><action content='Entendido' arguments='ok'/>"
           f"</actions></toast>")
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
          "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
          "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml([Text.Encoding]::UTF8.GetString("
          f"[Convert]::FromBase64String('{base64.b64encode(xml.encode('utf-8')).decode()}')));"
          "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show("
          "[Windows.UI.Notifications.ToastNotification]::new($x))")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=30,
                   creationflags=subprocess.CREATE_NO_WINDOW)


_CAMPANA: bytes | None = None


def _campana_wav() -> bytes:
    """Campanilla de tres notas (la misma que el panel), generada en memoria: sin archivos de audio."""
    global _CAMPANA
    if _CAMPANA is None:
        import io
        import math
        import struct
        import wave

        tasa, muestras = 22050, [0.0] * int(22050 * 1.05)
        for i, f in enumerate((880, 1175, 1568)):
            ini = int(i * 0.18 * tasa)
            for k in range(int(0.6 * tasa)):
                t = k / tasa
                env = min(1.0, t / 0.02) * math.exp(-t * 7)   # ataque corto y caida suave
                muestras[ini + k] += 0.3 * env * math.sin(2 * math.pi * f * t)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(tasa)
            w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in muestras))
        _CAMPANA = buf.getvalue()
    return _CAMPANA


def _avisar(r: dict) -> None:
    """Un recordatorio vencido: notificacion de Windows y del movil (en paralelo) y, en los altavoces del PC,
    campanilla + "Señor, recordatorio: ..."."""
    import winsound

    import recordatorios

    _log(f"RECORDATORIO: {r['mensaje']}")

    def notificar() -> None:
        try:
            import avisos_movil

            n = avisos_movil.enviar(f"{NOMBRE} · Recordatorio", r["mensaje"], vigentes=set(dispositivos._leer()))
            if n:
                _log(f"Recordatorio enviado a {n} dispositivo(s).")
        except Exception as exc:  # noqa: BLE001
            _log(f"Aviso: no pude avisar al movil: {exc}")
        try:
            _notificar_windows(f"{NOMBRE} · Recordatorio", r["mensaje"])
        except Exception as exc:  # noqa: BLE001
            _log(f"Aviso: notificacion de Windows fallida: {exc}")

    threading.Thread(target=notificar, name="aviso-notif", daemon=True).start()
    try:
        voz = _hablar(recordatorios.frase_aviso(r["mensaje"]))   # se genera antes: la voz sigue a la campanilla
        winsound.PlaySound(_campana_wav(), winsound.SND_MEMORY)
        if voz:
            winsound.PlaySound(voz, winsound.SND_MEMORY)
    except Exception as exc:  # noqa: BLE001
        _log(f"Aviso: no pude decir el recordatorio en voz alta: {exc}")


def _vigilar_recordatorios() -> None:
    """Cada 15 s: avisa de los recordatorios que vencieron (cada uno en su hilo para no retrasar a los demas)."""
    import recordatorios

    while True:
        try:
            for r in recordatorios.vencer():
                threading.Thread(target=_avisar, args=(r,), name="aviso", daemon=True).start()
        except Exception as exc:  # noqa: BLE001
            _log(f"Aviso: error al revisar recordatorios: {exc}")
        time.sleep(15)


def _iniciar_tailscale() -> None:
    """Fuera de casa: HTTPS en la IP de Tailscale con su certificado real. Solo HTTPS por esa via."""
    global TAILSCALE
    import ssl

    import tailscale

    if not ajustes.TAILSCALE:
        return
    est = tailscale.estado()
    if not est:
        print("Tailscale: no conectado (acceso fuera de casa desactivado).")
        return
    certs = tailscale.certificado(est["dns"], HTTPS_DIR)
    if not certs:
        _log(f"Aviso: Tailscale conectado ({est['ip']}) pero sin certificado HTTPS: {tailscale.error_cert()}.")
        return
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(*certs)
    srv = ThreadingHTTPServer((est["ip"], PUERTO_HTTPS), Handler)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=srv.serve_forever, name="servidor-tailscale", daemon=True).start()
    TAILSCALE = {**est, "url": f"https://{est['dns']}:{PUERTO_HTTPS}"}
    print(f"Fuera de casa (Tailscale): {TAILSCALE['url']}")


if __name__ == "__main__":
    if "--nuevo-token" in sys.argv:
        # Rotar el token: el anterior deja de valer al reiniciar el puente. Hay que copiar el nuevo
        # al telefono (~/.nebulous_token) y volver a vincular los demas dispositivos.
        TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        raise SystemExit(f"Token nuevo guardado en {TOKEN_FILE}. Reinicia Nebulous y actualiza el telefono y los dispositivos vinculados.")
    # La ventana/log del puente en UTF-8 (si no, "Aún" sale como "A�n" al redirigir a puente.log).
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    TOKEN = _token()
    ip = _ip_wifi()
    IP_PC = ip
    print(f"{NOMBRE}: puente en http://{ip}:{PUERTO}  (Ctrl+C para detener)")
    print(f"Centro de mando en este PC: http://127.0.0.1:{PUERTO}   (tablet: http://{ip}:{PUERTO})")
    # Precarga oido + modelo + voz en orden y en segundo plano: la primera pregunta no espera cargas.
    threading.Thread(target=_precalentar, name="precalentar", daemon=True).start()
    threading.Thread(target=_vigilar_gaming, name="vigilar-gaming", daemon=True).start()
    threading.Thread(target=_vigilar_recordatorios, name="recordatorios", daemon=True).start()
    # 127.0.0.1: el navegador solo permite el microfono en localhost (o HTTPS).
    local = ThreadingHTTPServer(("127.0.0.1", PUERTO), Handler)
    threading.Thread(target=local.serve_forever, name="servidor-local", daemon=True).start()
    _iniciar_https(ip)
    _iniciar_tailscale()
    ThreadingHTTPServer((ip, PUERTO), Handler).serve_forever()
