"""Acciones del asistente (Nebulous) sobre el PC: lista cerrada, por reglas (la IA nunca ejecuta nada).

Niveles:
  verde    -> se ejecuta al momento (musica, volumen, abrir apps, bloquear el PC, preparar WhatsApp)
  amarillo -> pide confirmacion: el siguiente mensaje debe ser "si" en menos de 60 s (cerrar apps, modo gaming)
  (rojo)   -> no existe: borrar, instalar, pagar, contrasenas o comandos libres no estan programados.

WhatsApp: solo abre el chat con el mensaje ya escrito; lo envia la persona pulsando Enviar.
Solo a contactos de la lista cifrada (contactos.py).

Cada accion queda en ~/.openjarvis/logs/acciones.jsonl (sin el texto de los mensajes).
Con OJ_ACCIONES_SIMULAR=1 no se ejecuta nada (pruebas).
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
import sys
import urllib.parse
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))  # juegos.py, spotify.py, contactos.py, ajustes.py
import ajustes  # noqa: E402

HOME = Path(os.environ["USERPROFILE"]) / ".openjarvis"
AUDITORIA = HOME / "logs" / "acciones.jsonl"
GAMING_STATE = HOME / "modo-gaming.state.json"  # lo crea modo-gaming.ps1 al activarse
SIMULAR = os.environ.get("OJ_ACCIONES_SIMULAR") == "1"
CONFIRMAR_S = 60

# ---------------------------------------------------------------- lista blanca de aplicaciones
# Se abren con explorer shell:AppsFolder\<AppID> (sin rutas ni argumentos libres). El AppID se busca en el
# menu Inicio (Get-StartApps) por el patron "inicio", asi vale en cualquier PC; "abrir" = AppID fijo.
# cerrar: ("proceso", nombre.exe) | ("url", "steam://exit") | None (no se puede cerrar desde el asistente)
APPS = {
    "discord":   {"nombre": "Discord", "inicio": r"^Discord$", "cerrar": ("proceso", "Discord.exe")},
    "steam":     {"nombre": "Steam", "inicio": r"^Steam$", "cerrar": ("url", "steam://exit")},
    "opera":     {"nombre": "Opera GX", "inicio": r"Opera GX", "cerrar": ("proceso", "opera.exe"),
                  "aviso": "Si el centro de mando está abierto en Opera, también se cerrará."},
    "obs":       {"nombre": "OBS Studio", "inicio": r"^OBS Studio", "cerrar": ("proceso", "obs64.exe"),
                  "suave": True},  # sin /F: si esta grabando, OBS pregunta antes de cerrar
    "whatsapp":  {"nombre": "WhatsApp", "inicio": r"^WhatsApp$", "cerrar": ("proceso", "WhatsApp.Root.exe")},
    "epic":      {"nombre": "Epic Games", "inicio": r"^Epic Games Launcher$", "cerrar": ("proceso", "EpicGamesLauncher.exe")},
    "ea":        {"nombre": "EA app", "inicio": r"^EA$", "cerrar": ("proceso", "EADesktop.exe")},
    "intellij":  {"nombre": "IntelliJ IDEA", "inicio": r"^IntelliJ IDEA", "cerrar": ("proceso", "idea64.exe"),
                  "suave": True},  # pregunta si hay cambios sin guardar
    "teams":     {"nombre": "Microsoft Teams", "inicio": r"^Microsoft Teams", "cerrar": ("proceso", "ms-teams.exe")},
    "spotify":   {"nombre": "Spotify", "inicio": r"^Spotify$", "cerrar": ("proceso", "Spotify.exe")},
    "youtube":   {"nombre": "YouTube", "url": "https://www.youtube.com", "cerrar": None},
    "proyectos": {"nombre": "la carpeta Proyectos", "carpeta": r"C:\Proyectos", "cerrar": None},
    "descargas": {"nombre": "Descargas", "carpeta": str(Path(os.environ["USERPROFILE"]) / "Downloads"), "cerrar": None},
    "explorador": {"nombre": "el Explorador", "carpeta": "", "cerrar": None},
    "calculadora": {"nombre": "la calculadora", "exe": "calc.exe", "cerrar": None},
}
SINONIMOS = {
    "opera gx": "opera", "navegador": "opera", "el navegador": "opera", "wsp": "whatsapp", "guasap": "whatsapp",
    "whats app": "whatsapp", "obs studio": "obs", "epic games": "epic", "epic games launcher": "epic",
    "ea app": "ea", "electronic arts": "ea", "intellij idea": "intellij", "idea": "intellij",
    "microsoft teams": "teams", "la musica": "spotify", "musica": "spotify", "spotify launcher": "spotify",
    "la app de spotify": "spotify", "app de spotify": "spotify", "spotify app": "spotify",
    "aplicacion de spotify": "spotify", "la aplicacion de spotify": "spotify",
    "carpeta proyectos": "proyectos", "la carpeta proyectos": "proyectos", "mis proyectos": "proyectos",
    "carpeta descargas": "descargas", "archivos": "explorador", "explorador de archivos": "explorador",
}

# Apps propias de este PC desde nebulous.toml ([apps.<clave>] nombre / inicio | abrir / cerrar = "proceso.exe")
for _clave, _a in ajustes.APPS.items():
    APPS[_clave.lower()] = {
        "nombre": _a.get("nombre", _clave),
        **({"abrir": _a["abrir"]} if _a.get("abrir") else {"inicio": _a.get("inicio", rf"^{re.escape(_a.get('nombre', _clave))}$")}),
        "cerrar": ("proceso", _a["cerrar"]) if _a.get("cerrar") else None,
        "suave": bool(_a.get("suave", False)),
    }

# Nombre del asistente y variantes (se borran del texto antes de buscar la orden).
_NOMBRES = re.compile(r"\b(" + "|".join(sorted({re.escape(v) for v in ajustes.VARIANTES + ajustes.VARIANTES_EXTRA},
                                                 key=len, reverse=True)) + r")\b")


class AppNoInstalada(Exception):
    pass

# ---------------------------------------------------------------- utilidades
_VK = {"play": 0xB3, "siguiente": 0xB0, "anterior": 0xB1, "mute": 0xAD, "vol_menos": 0xAE, "vol_mas": 0xAF}


def _tecla(vk: int, veces: int = 1, pausa: float = 0.03) -> None:
    for _ in range(veces):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP
        time.sleep(pausa)


def _combo(*vks: int) -> None:
    """Atajo de teclado de Windows (p. ej. Win+M): pulsa en orden y suelta al reves."""
    for vk in vks:
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _volumen_exacto(pct: int) -> None:
    """Cada tecla de volumen mueve 2 %: baja a 0 y sube pct/2 (sin librerias extra)."""
    _tecla(_VK["vol_menos"], 50, 0.004)
    _tecla(_VK["vol_mas"], round(pct / 2), 0.004)


NUMEROS = {"cero": 0, "cinco": 5, "diez": 10, "quince": 15, "veinte": 20, "veinticinco": 25, "treinta": 30,
           "cuarenta": 40, "cincuenta": 50, "la mitad": 50, "mitad": 50, "sesenta": 60, "setenta": 70,
           "setenta y cinco": 75, "ochenta": 80, "noventa": 90, "cien": 100, "maximo": 100, "minimo": 0, "tope": 100}
VK_WIN, VK_SHIFT, VK_M, VK_D, VK_IMPR = 0x5B, 0x10, 0x4D, 0x44, 0x2C


def _abrir_juego(nombre: str) -> None:
    import juegos

    tipo, destino = juegos.juegos()[nombre]
    if SIMULAR:
        return
    if tipo == "url":
        os.startfile(destino)
    elif tipo == "appid":
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + destino])
    elif tipo == "exe":
        subprocess.Popen([destino])


def _normal(t: str) -> str:
    """Minusculas, sin tildes ni signos, sin 'oye'/el nombre del asistente/'por favor'. Misma longitud que el original
    (para recortar el mensaje de WhatsApp del texto original, con sus tildes y mayusculas)."""
    t = "".join(unicodedata.normalize("NFD", c)[0].lower() if c.strip() else " " for c in t)
    t = "".join(c if c.isalnum() or c == " " else " " for c in t)
    blanco = lambda m: " " * len(m.group())  # noqa: E731
    # Nombre del asistente y como lo escribe Whisper ("Nebulus", "Nebulos"...): de nebulous.toml.
    t = _NOMBRES.sub(blanco, t)
    t = re.sub(r"\b(oye|por favor|porfavor|porfa|porfis|ahora mismo)\b", blanco, t)
    # Saludo inicial ("Hola, Nebulous. ...") solo si despues viene algo: "dile hola a mama" conserva su "hola".
    return re.sub(r"^\s*(hola|hey|ey|buenas|buenos dias|buenas tardes|buenas noches)\b(?=.*\S)", blanco, t)


_inicio_cache: dict = {"ts": 0.0, "apps": []}


def _appid(spec: dict) -> str | None:
    """AppID del menu Inicio para spec["inicio"] (regex sobre el nombre). Cache de 10 min (~1 s la consulta)."""
    if spec.get("abrir"):
        return spec["abrir"]
    if time.time() - _inicio_cache["ts"] > 600:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        datos = json.loads(r.stdout or "[]")
        _inicio_cache.update(ts=time.time(), apps=datos if isinstance(datos, list) else [datos])
    patron = re.compile(spec["inicio"], re.I)
    return next((a["AppID"] for a in _inicio_cache["apps"] if patron.search(a.get("Name", ""))), None)


def _app(nombre: str) -> str | None:
    n = re.sub(r"\s+", " ", nombre).strip()
    n = re.sub(r"^(el|la|los|las|a|mi)\s+", "", n)
    n = re.sub(r"\s+(por favor|ahora|ya)$", "", n)
    return n if n in APPS else SINONIMOS.get(n)


def _auditar(origen: str, accion: str, nivel: str, resultado: str, extra: dict | None = None) -> None:
    AUDITORIA.parent.mkdir(parents=True, exist_ok=True)
    fila = {"ts": datetime.now().isoformat(timespec="seconds"), "origen": origen, "accion": accion,
            "nivel": nivel, "resultado": resultado, "simulado": SIMULAR, **(extra or {})}
    with AUDITORIA.open("a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def _lanzar(spec: dict) -> None:
    if SIMULAR:
        return
    if "abrir" in spec or "inicio" in spec:
        appid = _appid(spec)
        if not appid:
            raise AppNoInstalada(spec["nombre"])
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + appid])
    elif "url" in spec:
        os.startfile(spec["url"])
    elif "carpeta" in spec:
        subprocess.Popen(["explorer.exe", spec["carpeta"]] if spec["carpeta"] else ["explorer.exe"])
    elif "exe" in spec:
        subprocess.Popen([spec["exe"]])


def _cerrar(spec: dict) -> str:
    tipo, valor = spec["cerrar"]
    if SIMULAR:
        return "simulado"
    if tipo == "url":
        os.startfile(valor)
        return "ok"
    args = ["taskkill", "/IM", valor, "/T"] + ([] if spec.get("suave") else ["/F"])
    r = subprocess.run(args, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return "ok" if r.returncode == 0 else "no estaba abierto" if r.returncode == 128 else f"error {r.returncode}"


# ---------------------------------------------------------------- confirmaciones pendientes
_pendiente: dict | None = None
_lock = threading.Lock()

SI = re.compile(r"^\s*(si|confirmo|confirmado|adelante|hazlo|dale|ok|okay|de acuerdo)(\s+(hazlo|confirmo|adelante|claro))?\s*$")
NO = re.compile(r"^\s*(no|cancela|cancelar|olvidalo|dejalo|mejor no)\b")


def _pedir_confirmacion(accion: str, pregunta: str, ejecutar, origen: str) -> str:
    global _pendiente
    with _lock:
        _pendiente = {"accion": accion, "ejecutar": ejecutar, "expira": time.time() + CONFIRMAR_S}
    _auditar(origen, accion, "amarillo", "pendiente de confirmacion")
    return f"{pregunta} Diga «sí» para confirmar o «no» para cancelar."


# ---------------------------------------------------------------- reglas
# WhatsApp: verbo al inicio + un contacto de la lista en cualquier parte de la frase.
VERBO_WSP = re.compile(r"^\s*(dile|mandale|manda|enviale|envia|escribele|escribe|avisale|avisa)"
                       r"(\s+un\s+(mensaje|wsp|whatsapp))?\b")
MENCION_WSP = re.compile(r"\b((en|por|de|al|a\s+su)\s+)?(whats\s*app|wsp|guasap)\b")


def procesar(texto: str, origen: str, gaming=None, llm=None) -> str | None:
    """Si el texto es una orden de la lista, la ejecuta (o pide confirmacion) y devuelve la frase del asistente.
    Si no es una orden, devuelve None y la pregunta va al modelo como siempre.
    `llm(mensajes) -> texto`: el modelo local, para resumir busquedas de internet (lo pasa el puente)."""
    global _pendiente
    n = _normal(texto)
    c = re.sub(r"\s+", " ", n).strip()

    # 1. Respuesta a una confirmacion pendiente
    with _lock:
        pend = _pendiente if _pendiente and _pendiente["expira"] > time.time() else None
        _pendiente = None  # cualquier mensaje la consume: un "si" tardio o fuera de contexto no ejecuta nada
    if pend:
        if SI.match(c):
            resultado = pend["ejecutar"]()
            _auditar(origen, pend["accion"], "amarillo", f"confirmado: {resultado}")
            return resultado
        if NO.match(c):
            _auditar(origen, pend["accion"], "amarillo", "cancelado")
            return "Cancelado, señor."
        _auditar(origen, pend["accion"], "amarillo", "descartado (otro mensaje)")

    # 2. Ayuda
    if re.fullmatch(r"(que (puedes|sabes) hacer|ayuda|lista de (acciones|comandos)|que acciones (tienes|hay))", c):
        apps = ", ".join(sorted({v["nombre"] for v in APPS.values()}))
        return ("Puedo encender, apagar o cambiar de color y brillo sus luces LED, "
                "poner canciones, artistas o playlists en Spotify, pausar o pasar de canción, poner el "
                "volumen a un nivel exacto, abrir sus juegos instalados, buscar en internet o en YouTube, "
                f"abrir o cerrar aplicaciones ({apps}), minimizar ventanas, hacer capturas, bloquear el PC, "
                "dejarle mensajes de WhatsApp listos para enviar, ponerle recordatorios, decirle el tiempo "
                "y cuándo juega su equipo de fútbol.")

    # 2b. Recordatorios, el tiempo y el futbol (consultas de informacion; verde)
    r = _info(texto, n, c, origen, llm)
    if r is not None:
        return r

    # 3. Musica y volumen (verde)
    media = [
        (r"(pausa|pausar|para|detener|deten|reanuda|reanudar|continua|continuar|play)( la)?( musica| cancion| reproduccion| spotify)?|pon( la)? musica",
         "play", "Hecho, señor."),
        (r"(siguiente|pasa|salta|cambia)( la| de)?( cancion| tema)?|(cancion|tema) siguiente|otra cancion", "siguiente", "Siguiente canción."),
        (r"(cancion|tema) anterior|anterior( cancion| tema)?|vuelve( a la)? (cancion|tema) anterior", "anterior", "Canción anterior."),
        (r"(sube|subir|aumenta)( el)? (volumen|sonido)|mas volumen", "vol_mas", "Volumen arriba."),
        (r"(baja|bajar|disminuye)( el)? (volumen|sonido)|menos volumen", "vol_menos", "Volumen abajo."),
        (r"(silencia|silenciar|mutea|mute|quita el sonido|activa el sonido|desmutea)( el)?( pc| sonido| audio)?", "mute", "Hecho."),
    ]
    for patron, tecla, frase in media:
        if re.fullmatch(patron, c):
            if not SIMULAR:
                _tecla(_VK[tecla], 5 if tecla.startswith("vol") else 1)  # 5 pulsaciones ~ 10 %
            _auditar(origen, f"media:{tecla}", "verde", "ok")
            return frase

    # 3a. Luces LED (verde): "enciende las luces", "luces rojas", "pon las luces en azul", "luces al 30"
    r = _luces(c, origen)
    if r is not None:
        return r

    # 3b. Volumen por PALABRAS CLAVE: "volumen al 30", "baja el audio a 20", "sube un poco el sonido del pc"
    r = _volumen(c, origen)
    if r is not None:
        return r

    # 3c. Ventanas y capturas
    ventanas = [
        (r"minimiza( todo| todas las ventanas| las ventanas)?|esconde las ventanas", (VK_WIN, VK_M), "Ventanas minimizadas."),
        (r"(restaura|recupera|vuelve a mostrar)( las| todas las)? ventanas", (VK_WIN, VK_SHIFT, VK_M), "Ventanas restauradas."),
        (r"(muestra|ver|ensename)( el)? escritorio", (VK_WIN, VK_D), "Escritorio."),
        (r"(haz|toma|saca)( una)? captura( de pantalla)?|captura( la)?( de)? pantalla|screenshot|pantallazo",
         (VK_WIN, VK_IMPR), "Captura guardada en Imágenes, carpeta Capturas de pantalla."),
    ]
    for patron, teclas, frase in ventanas:
        if re.fullmatch(patron, c):
            if not SIMULAR:
                _combo(*teclas)
            _auditar(origen, "ventanas:" + frase.split()[0].lower(), "verde", "ok")
            return frase

    # 3d. YouTube y busquedas web (abren el navegador con la busqueda; nada se envia en tu nombre)
    m = (re.fullmatch(r"(pon|ponme|busca|buscame|reproduce|abre|quiero ver) (?P<q>.+?) en youtube", c)
         or re.fullmatch(r"(busca|buscame|pon|ponme) en youtube (?P<q>.+)", c))
    if m:
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": m.group("q")})
        if not SIMULAR:
            os.startfile(url)
        _auditar(origen, "youtube", "verde", "busqueda abierta")
        return f"Buscando «{m.group('q')}» en YouTube."
    # Con la busqueda de Ollama configurada, "busca/averigua/ultimas noticias de X" se RESPONDE (resumen local).
    r = _buscar_y_resumir(texto, n, c, origen, llm)
    if r is not None:
        return r
    m = (re.fullmatch(r"(busca|buscame|googlea|investiga)( en (internet|google|la web))? (?P<q>.+?)( en (internet|google|la web))?", c))
    if m and not m.group("q").endswith(("en spotify", "en youtube")):
        url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": m.group("q")})
        if not SIMULAR:
            os.startfile(url)
        _auditar(origen, "busqueda_web", "verde", "busqueda abierta")
        return f"Buscando «{m.group('q')}» en internet."

    # 3e. Spotify (API oficial, Premium): "pon bohemian rhapsody", "pon musica de queen", "que suena"
    if re.fullmatch(r"que (cancion )?(esta sonando|suena)( ahora)?|como se llama (esta|la) cancion|que es(ta)? cancion es", c):
        return _spotify(lambda s: s.que_suena(), origen, "spotify:que_suena")
    m = (re.fullmatch(r"(pon|ponme|reproduce|toca|busca) (?P<q>.+?) en spotify", c)
         or re.fullmatch(r"(reproduce|toca|quiero escuchar|ponme|pon) (la cancion |el tema )?(?P<q>.+)", c))
    if m and not re.match(r"(el |la |las |los |un |una )?(volumen|sonido|audio|luces|luz|leds?|modo|temporizador|"
                          r"alarma|recordatorio|pantalla|brillo|captura)", m.group("q")):
        q = m.group("q")
        return _spotify(lambda s: s.reproducir(q), origen, "spotify:reproducir", simulado=f"Reproduciendo «{q}».")

    # 4. Bloquear el PC (verde: no pierde nada)
    if re.fullmatch(r"bloquea( el)? (pc|equipo|computador|computadora|ordenador|pantalla)", c):
        if not SIMULAR:
            ctypes.windll.user32.LockWorkStation()
        _auditar(origen, "bloquear_pc", "verde", "ok")
        return "Bloqueando el equipo, señor."

    # 5. Modo gaming (amarillo)
    if gaming and "modo gaming" in c:
        on = bool(re.search(r"\b(activa|enciende|pon|inicia|entra)", c))
        off = bool(re.search(r"\b(desactiva|apaga|quita|sal|salir|termina)", c))
        if on != off:
            acc = "on" if on else "off"

            def _g(acc=acc):
                if SIMULAR:
                    return "Modo gaming (simulado)."
                r = gaming(acc)
                return ("Modo gaming activado: libero la gráfica y uso solo la nube." if acc == "on"
                        else "Modo gaming desactivado: vuelvo al modelo local.") if r.get("ok") else "No pude cambiar el modo gaming."
            q = ("¿Activo el modo gaming? Apagaré el modelo local." if on else "¿Desactivo el modo gaming?")
            return _pedir_confirmacion(f"gaming:{acc}", q, _g, origen)

    # 6. Juegos instalados (verde): "juega PEAK", "quiero jugar a Fortnite", "abre Minecraft"
    m = re.fullmatch(r"(juega|jugar|quiero jugar|vamos a jugar|abre el juego|inicia el juego|lanza el juego)"
                     r"( a| al)? (?P<j>.+)", c)
    if m:
        return _juego(m.group("j"), origen, gaming)

    # 6b. Abrir (verde) / cerrar (amarillo) aplicaciones
    m = re.fullmatch(r"(abre|abrir|abreme|inicia|iniciar|lanza|ejecuta|arranca) (?P<app>.+)", c)
    if m:
        clave = _app(m.group("app"))
        if not clave:
            import juegos

            if juegos.buscar(m.group("app")):
                return _juego(m.group("app"), origen, gaming)
            _auditar(origen, "abrir", "rojo", "fuera de la lista", {"app": m.group("app")[:40]})
            return f"«{m.group('app')}» no está en mi lista de aplicaciones permitidas, señor."
        try:
            _lanzar(APPS[clave])
        except AppNoInstalada:
            _auditar(origen, f"abrir:{clave}", "verde", "no instalada")
            return f"No encuentro {APPS[clave]['nombre']} en el menú Inicio de este PC, señor."
        _auditar(origen, f"abrir:{clave}", "verde", "ok")
        return f"Abriendo {APPS[clave]['nombre']}."
    m = re.fullmatch(r"(cierra|cerrar|cierrame|termina|sal de|salte de|mata) (?P<app>.+)", c)
    if m:
        clave = _app(m.group("app"))
        if not clave:
            # ¿Es un juego? ("cierra Minecraft", "cierra el juego")
            return _cerrar_juego(m.group("app"), origen, gaming)
        if not APPS[clave]["cerrar"]:
            _auditar(origen, "cerrar", "rojo", "fuera de la lista", {"app": m.group("app")[:40]})
            return f"No tengo permiso para cerrar «{m.group('app')}», señor."
        spec = APPS[clave]

        def _c(spec=spec):
            r = _cerrar(spec)
            return f"{spec['nombre']} cerrado." if r in ("ok", "simulado") else f"{spec['nombre']}: {r}."
        avisos = [spec.get("aviso", "")]
        if spec.get("suave"):
            avisos.append("Si tiene algo sin guardar, la aplicación le preguntará antes de cerrarse.")
        pregunta = " ".join([f"¿Cierro {spec['nombre']}?"] + [a for a in avisos if a])
        return _pedir_confirmacion(f"cerrar:{clave}", pregunta, _c, origen)

    # 7. WhatsApp (verde: solo deja el mensaje escrito; se envia pulsando Enviar)
    return _whatsapp(texto, n, origen)


def _juego(pedido: str, origen: str, gaming=None) -> str:
    """Abre el juego y, si no estaba ya, activa el modo gaming en segundo plano (libera la GPU para el juego).
    Abrir un juego ES la confirmacion: no se pregunta «sí»."""
    import juegos

    nombre = juegos.buscar(pedido)
    if not nombre:
        _auditar(origen, "juego", "rojo", "no instalado", {"juego": pedido[:40]})
        return f"No encuentro «{pedido}» entre sus juegos instalados, señor."
    _abrir_juego(nombre)
    con_gaming = bool(gaming) and not GAMING_STATE.exists()
    if con_gaming and not SIMULAR:
        # En un hilo: el juego arranca ya y la respuesta no espera los ~5-10 s del script de modo gaming.
        threading.Thread(target=gaming, args=("on",), name="gaming-auto", daemon=True).start()
    _auditar(origen, "juego", "verde", "ok" + (" + modo gaming" if con_gaming else ""), {"juego": nombre})
    if con_gaming:
        return f"Abriendo {nombre.rstrip('.')} y activando el modo gaming: libero la gráfica para el juego. Que lo disfrute, señor."
    return f"Abriendo {nombre.rstrip('.')}. Que lo disfrute, señor."


LUZ = r"(las |la |los |mis )?(luces|luz|leds?|tira( led)?|lampara)"


def _volumen(c: str, origen: str) -> str | None:
    """Volumen del PC por palabras clave (volumen/sonido/audio + numero o subir/bajar/silenciar)."""
    if not re.search(r"\b(volumen|sonido|audio)\b", c) or PREGUNTA.match(c) or len(c.split()) > 12:
        return None
    numeros = "|".join(sorted(NUMEROS, key=len, reverse=True))
    num = re.search(rf"\b(?P<n>\d{{1,3}}|{numeros})( ?%| por ciento| porciento)?\b", c)
    if num:
        pct = min(100, int(num.group("n")) if num.group("n").isdigit() else NUMEROS[num.group("n")])
        if not SIMULAR:
            _volumen_exacto(pct)
        _auditar(origen, "volumen", "verde", f"{pct}%")
        return f"Volumen al {pct} por ciento."
    pasos = 2 if re.search(r"\bun (poco|poquito|pelin)\b", c) else 5  # 2 % por pulsacion
    if re.search(r"\b(silencia|silenciar|mutea|mute|quita|quitale|desmutea|activa)\b", c):
        tecla, frase = "mute", "Hecho."
    elif re.search(r"\b(sube|subele|subir|aumenta|mas|alto|fuerte)\b", c):
        tecla, frase = "vol_mas", "Volumen arriba."
    elif re.search(r"\b(baja|bajale|bajar|disminuye|menos|bajo|despacio)\b", c):
        tecla, frase = "vol_menos", "Volumen abajo."
    else:
        return None
    if not SIMULAR:
        _tecla(_VK[tecla], 1 if tecla == "mute" else pasos)
    _auditar(origen, f"media:{tecla}", "verde", "ok")
    return frase


PREGUNTA = re.compile(r"^(como|que|cual|cuales|por que|porque|explica|explicame|dime|sabes|cuanto|cuando|donde)\b")


def _luces(c: str, origen: str) -> str | None:
    """Ordenes de luces por PALABRAS CLAVE (no frase exacta): basta con nombrar las luces y lo que se quiere,
    p. ej. "enciende las luces de la habitacion", "cambia las luces led a rojo", "las luces no se han encendido".
    Las preguntas ("como funcionan las luces led") y las frases largas van al modelo."""
    import luces

    if not re.search(r"\b(luces|luz|leds?|tira|lampara|lamparas|focos?|brillo)\b", c):
        return None  # "brillo" solo: el asistente no controla el brillo de la pantalla, asi que son las luces
    if PREGUNTA.match(c) or len(c.split()) > 12:
        return None
    # "luces rojas" / "luz roja": los colores en -o aceptan tambien -a ("rojo"/"roja", "morado"/"morada")
    colores = "|".join(n[:-1] + "[oa]" if n.endswith("o") else n
                       for n in sorted(luces.COLORES, key=len, reverse=True))
    numeros = "|".join(sorted(NUMEROS, key=len, reverse=True))
    col = re.search(rf"\b(?P<col>{colores})(s|es)?\b", c)
    num = re.search(rf"\b(?P<n>\d{{1,3}}|{numeros})( ?%| por ciento| porciento)?\b", c)
    apagar = re.search(r"\b(apaga|apagame|apagar|apagues|desactiva|quita)\b", c)
    encender = re.search(r"\b(enciende|enciendeme|encender|encienda|prende|prendeme|prender|activa|abre|"
                         r"no (se )?(han|ha|estan|esta) (encendido|prendido|encendidas|prendidas))\b", c)
    plan = None  # (accion para auditoria, funcion, frase)
    if col:
        nombre = col.group("col")
        nombre = nombre if nombre in luces.COLORES else nombre[:-1] + "o"
        plan = (f"luces:{nombre}", lambda: luces.color(nombre),
                f"Luces en {'cálido' if nombre == 'calido' else nombre}.")
    elif apagar:
        plan = ("luces:off", luces.apagar, "Luces apagadas.")
    elif num and re.search(r"\b(brillo|al|a|en|pon|baja|sube|deja)\b", c):
        pct = int(num.group("n")) if num.group("n").isdigit() else NUMEROS[num.group("n")]
        plan = ("luces:brillo", lambda: luces.brillo(pct), f"Luces al {max(1, min(100, pct))} por ciento.")
    elif re.search(r"\b(baja|bajale|atenua|tenues?|menos brillo|mas bajas)\b", c):
        plan = ("luces:menos", lambda: luces.brillo_relativo(-25), "Luces más tenues.")
    elif re.search(r"\b(sube|subele|aumenta|mas brillo|mas fuertes|mas brillantes|mas altas)\b", c):
        plan = ("luces:mas", lambda: luces.brillo_relativo(25), "Luces más brillantes.")
    elif encender:
        plan = ("luces:on", luces.encender, "Luces encendidas.")
    elif re.search(r"\b(cambia|cambias|cambiale|color)\b", c):
        return "¿De qué color las pongo, señor? Por ejemplo: rojo, azul, verde, morado, blanco o cálido."
    elif len(c.split()) <= 4:  # "las luces led": se nombran sin pedir nada concreto
        return "¿Qué hago con las luces, señor? Puedo encenderlas, apagarlas, cambiarlas de color o de brillo."
    if not plan:
        return None
    accion, funcion, frase = plan
    if SIMULAR:
        _auditar(origen, accion, "verde", "ok")
        return frase
    try:
        funcion()
    except Exception as exc:  # noqa: BLE001  (Bluetooth: fuera de alcance, LotusLamp conectada...)
        _auditar(origen, accion, "verde", f"error: {exc}"[:120])
        return ("No consigo conectar con las luces, señor. Si LotusLamp X está abierta en el teléfono, "
                "ciérrela: el controlador solo acepta una conexión a la vez.")
    _auditar(origen, accion, "verde", "ok")
    return frase


# "¿cuántas búsquedas me quedan / llevo?", "contador de búsquedas", "¿cuántas búsquedas he hecho este mes?"
CONTADOR_BUSQUEDAS = re.compile(r"\bcuantas\s+busquedas\b|\bcontador\s+de\s+busquedas\b|"
                                r"\bbusquedas\s+(?:me\s+)?(?:quedan|restantes|llevo|disponibles)\b")


def _buscar_y_resumir(texto: str, n: str, c: str, origen: str, llm) -> str | None:
    """Busqueda en internet (Tavily, ddgs, o RSS + Wikipedia) + resumen con el modelo LOCAL. None si no aplica."""
    import busqueda

    if CONTADOR_BUSQUEDAS.search(c):
        return busqueda.frase_contador()
    m = busqueda.FRASE.fullmatch(c)
    if not m or not busqueda.configurado():
        return None
    q = (m.group("q") or m.group("q2") or m.group("q3") or "").strip()
    if not q or q.endswith(("en spotify", "en youtube")) or re.search(r"\ben (spotify|youtube)\b", c):
        return None
    noticias = bool(m.group("q2")) or bool(re.search(r"\b(noticias|ultima hora)\b", c))
    return _resumir_busqueda(texto, q, noticias, origen, llm)


def _resumir_busqueda(texto: str, q: str, noticias: bool, origen: str, llm) -> str:
    """Busca `q` y el modelo local responde a `texto` usando solo los resultados (con la fuente al final)."""
    import busqueda

    if SIMULAR:
        _auditar(origen, "busqueda", "verde", "ok")
        return f"Resultado de buscar «{q}» (simulado)."
    try:
        resultados = busqueda.buscar(q, noticias=noticias)
    except busqueda.BusquedaError as exc:
        _auditar(origen, "busqueda", "verde", f"error: {exc}"[:120])
        return f"No pude buscar en internet: {exc}."
    if not resultados:
        return f"No encontré nada en internet sobre «{q}», señor."
    fuentes = busqueda.fuentes(resultados)
    respuesta = None
    if llm:
        try:
            respuesta = llm(busqueda.mensajes(texto, resultados))
            # Coherencia con hoy, revisada por el codigo: si cuenta en futuro algo que ya paso, una correccion
            pasadas = busqueda.fechas_pasadas_en_futuro(respuesta or "")
            if pasadas:
                corregida = llm(busqueda.correccion(respuesta, pasadas))
                if corregida and not busqueda.fechas_pasadas_en_futuro(corregida):
                    respuesta = corregida
                else:   # sigue mal: se avisa con una frase fija en vez de dar por buena una fecha vieja
                    respuesta = (f"{(corregida or respuesta).strip().rstrip('.')}. Ojo, señor: según la fecha de hoy, "
                                 f"el {' y el '.join(pasadas)} ya pasó.")
        except Exception:  # noqa: BLE001  (modelo local apagado, p. ej. en modo gaming)
            respuesta = None
    if not respuesta:   # sin modelo: el primer resultado tal cual (no el resumen de Tavily, que suele venir en ingles)
        primero = next((r for r in resultados if not r.get("resumen")), resultados[0])
        respuesta = f"{primero.get('titulo', '')}. {(primero.get('texto') or '')[:300]}".strip(" .") + "."
    _auditar(origen, "busqueda", "verde", "ok", {"resultados": len(resultados)})
    return f"{respuesta.strip()} (Fuente: {fuentes}.)"


TIEMPO = re.compile(r"\b(que tiempo|el tiempo|el clima|que clima|la temperatura|que temperatura|cuantos grados|"
                    r"va a llover|llovera|llueve|esta lloviendo|hace frio|hace calor)\b")
CUANDO = re.compile(r"^(?:cuando|que dia|en que fecha|que fecha|para cuando|a que hora)\s+(?:se\s+)?"
                    r"(?:es|son|sera|seran|sale|salen|estrena|estrenan|lanza|lanzan|empieza|empiezan|comienza|"
                    r"comienzan|abre|abren|llega|llegan|vuelve|vuelven|regresa|toca|tocan|celebra|juega|juegan|hay)\b")
PERSONAL = re.compile(r"\b(mi|mis|tu|tus|nuestro|nuestra|nuestros|nuestras|me|te)\b")   # "cuándo es mi cita": no
FUTBOL = re.compile(r"\b(?:cuando|a que hora|que dia)\s+(?:juega|tiene partido|es el (?:proximo )?partido d(?:el|e la|e))\s+"
                    r"(?P<eq>.+)$|\bproximo partido d(?:el|e la|e los|e)\s+(?P<eq2>.+)$")


def _info(texto: str, n: str, c: str, origen: str, llm=None) -> str | None:
    """Recordatorios (locales), el tiempo (Open-Meteo), partidos de futbol (football-data.org), estrenos de cine y
    series (TMDB) y, para el resto de "¿cuándo es…?", una busqueda en internet."""
    import recordatorios as rec

    # --- Recordatorios
    if rec.LISTAR.search(c):
        lista = rec.proximos()
        if not lista:
            return "No tiene recordatorios pendientes, señor."
        partes = [f"«{r['mensaje']}» {rec.cuando_texto(datetime.fromisoformat(r['cuando']))}" for r in lista[:5]]
        extra = f" y {len(lista) - 5} más" if len(lista) > 5 else ""
        return f"Tiene {len(lista)} recordatorio{'s' if len(lista) > 1 else ''}: " + "; ".join(partes) + extra + "."
    m = rec.BORRAR.search(c)
    if m:
        if "todos" in c:
            total = len(rec.proximos())
            if not total:
                return "No tiene recordatorios pendientes, señor."
            return _pedir_confirmacion("recordatorios:borrar_todos", f"¿Borro sus {total} recordatorios pendientes?",
                                       lambda: f"Borrados {rec.borrar(None)} recordatorios.", origen)
        filtro = re.sub(r"^\s*(de|del|para|que|sobre)\s+", "", c[m.end():]).strip()
        if not filtro:
            return "¿Qué recordatorio borro, señor? Dígame una palabra de él."
        borrados = rec.borrar(filtro)
        _auditar(origen, "recordatorios:borrar", "verde", f"{borrados} borrados")
        return "Borrado, señor." if borrados == 1 else (f"Borrados {borrados} recordatorios." if borrados
                                                        else f"No encuentro ningún recordatorio con «{filtro}».")
    if rec.DISPARADOR.search(c):
        cuando, mensaje, error = rec.interpretar(texto, n)
        if error:
            return error
        rec.agregar(cuando, mensaje, origen)
        _auditar(origen, "recordatorio", "verde", "creado", {"para": cuando.isoformat(timespec="minutes")})
        if mensaje in rec.SIN_TEXTO:
            return f"Hecho, señor. {mensaje} para {rec.cuando_texto(cuando)}."
        return f"Hecho, señor. Le recordaré «{mensaje}» {rec.cuando_texto(cuando)}."

    # --- El tiempo
    if TIEMPO.search(c) and "cuanto tiempo" not in c:
        import tiempo

        # Sobre `n` tal cual (misma longitud que el original): las posiciones sirven para recortar del original.
        mc = re.search(r"\ben\s+(?P<ciudad>[a-z][a-z ]*?)(?:\s+(?:hoy|manana|pasado manana|ahora|esta semana))?\s*$", n)
        ciudad = None
        if mc:   # del texto ORIGINAL, con tildes y mayusculas
            ciudad = texto[mc.start("ciudad"):mc.end("ciudad")].strip(" ?¿!¡.,") or None
        if SIMULAR:
            _auditar(origen, "tiempo", "verde", "ok")
            return f"El tiempo en {ciudad or 'su ciudad'} (simulado)."
        try:
            frase = tiempo.frase(ciudad, tiempo.dia_de(c), lluvia=bool(re.search(r"llov|llueve|lluvia", c)))
        except tiempo.TiempoError as exc:
            if str(exc) == "sin ciudad":
                return ("¿De qué ciudad, señor? Dígame, por ejemplo, «el tiempo en Santiago», o ponga su ciudad "
                        "en nebulous.toml ([ubicacion] ciudad).")
            return f"No pude consultar el tiempo: {exc}."
        _auditar(origen, "tiempo", "verde", "ok")
        return frase

    # --- Futbol
    m = FUTBOL.search(c)
    if m:
        import futbol

        equipo = (m.group("eq") or m.group("eq2") or "").strip()
        if not futbol.configurado():
            return ("Para consultar partidos necesito una clave gratuita de football-data.org, señor. Regístrese en "
                    "football-data.org y guárdela con: python puente\\futbol.py configurar.")
        if SIMULAR:
            _auditar(origen, "futbol", "verde", "ok")
            return f"Próximo partido de {equipo} (simulado)."
        try:
            p = futbol.proximo(equipo)
        except futbol.FutbolError as exc:
            return f"No pude consultar el partido: {exc}."
        _auditar(origen, "futbol", "verde", "ok", {"equipo": p["equipo"]})
        aviso = p["cuando"] - timedelta(minutes=30)
        # Sin hora confirmada (o ya en juego) no se ofrece recordatorio: avisaria a una hora inventada
        if not p.get("hora_fija", True) or p.get("en_juego") or aviso <= datetime.now():
            return futbol.frase(p)

        def _recordar(p=p, aviso=aviso):
            rec.agregar(aviso, f"Partido: {p['equipo']} contra el {p['rival']} a las {p['cuando']:%H:%M}", origen)
            return f"Hecho, señor. Se lo recordaré {rec.cuando_texto(aviso)}, media hora antes."
        return _pedir_confirmacion("futbol:recordar", futbol.frase(p) + " ¿Quiere que se lo recuerde media hora antes?",
                                   _recordar, origen)

    # --- Estrenos de cine y proximos capitulos de series (TMDB, fecha de su pais)
    import cine

    if cine.FRASE.fullmatch(c) and cine.configurado():
        if SIMULAR:
            _auditar(origen, "cine", "verde", "ok")
            return "Fecha de estreno (simulado)."
        try:
            r = cine.consultar(c)
        except cine.CineError as exc:
            return f"No pude consultar TMDB: {exc}."
        if r:   # si TMDB no la conoce (p. ej. un videojuego), sigue abajo: busqueda en internet
            _auditar(origen, "cine", "verde", "ok", {"obra": r["titulo"]})
            aviso = datetime.combine(r["fecha"], datetime.min.time()).replace(hour=10) if r["futura"] else None
            if not aviso or aviso <= datetime.now():
                return cine.frase(r)

            def _recordar_estreno(r=r, aviso=aviso):
                que = "Estreno" if r["tipo"] == "pelicula" else "Nuevo capítulo"
                rec.agregar(aviso, f"{que}: {r['titulo']}", origen)
                return f"Hecho, señor. Se lo recordaré {rec.cuando_texto(aviso)}."
            return _pedir_confirmacion("cine:recordar", cine.frase(r) + " ¿Quiere que se lo recuerde ese día?",
                                       _recordar_estreno, origen)

    # --- Cualquier otro "¿cuándo es / sale / se estrena…?": se busca en internet (el modelo no sabe lo reciente).
    # Sin recordatorio automatico: las fechas de la web pueden ser viejas o de otro pais; si convence, se pide aparte.
    mc = CUANDO.match(c)
    if mc and not PERSONAL.search(c):
        import busqueda

        que = c[mc.end():].strip()
        # "cuando sale gta 6" -> noticias de "gta 6 fecha": recientes y con fecha de publicacion (la web general
        # daba Wikipedia primero, cuya introduccion no trae la fecha)
        if que and busqueda.configurado():
            return _resumir_busqueda(texto, f"{que} fecha", True, origen, llm)
    return None


ESPERA_CIERRE_S = 10  # tiempo que se da al juego para cerrarse solo (guardar, preguntar...)


def _cerrar_juego(pedido: str, origen: str, gaming=None) -> str:
    """Cierre seguro de un juego, en dos pasos:
      1. Con «sí»: se cierra como al pulsar la X (sin forzar), y se espera a que el juego termine.
      2. Si sigue abierto (p. ej. pregunta «¿guardar?» en pantalla): pide OTRO «sí» para forzar el cierre.
    Al cerrarse, si el modo gaming estaba activo, se desactiva (vuelve el modelo local)."""
    import juegos

    generico = re.fullmatch(r"(el |este |mi )?(juego|videojuego|partida)", pedido.strip())
    if generico:
        abiertos = juegos.procesos()
        if not abiertos:
            return "No veo ningún juego abierto, señor."
        if len(abiertos) > 1:
            return f"Hay varios juegos abiertos ({', '.join(abiertos)}). ¿Cuál cierro, señor?"
        nombre = next(iter(abiertos))
    else:
        nombre = juegos.buscar(pedido)
        if not nombre:
            _auditar(origen, "cerrar", "rojo", "fuera de la lista", {"app": pedido[:40]})
            return f"No tengo permiso para cerrar «{pedido}», señor."
    pids = juegos.procesos(nombre).get(nombre, [])
    if not pids and not SIMULAR:
        return f"{nombre.rstrip('.')} no está abierto, señor."
    visible = nombre.rstrip(".")
    tras = " Después desactivaré el modo gaming." if gaming and GAMING_STATE.exists() else ""

    def _desactivar_gaming() -> str:
        if gaming and GAMING_STATE.exists() and not juegos.procesos():  # solo si no queda otro juego abierto
            if not SIMULAR:
                threading.Thread(target=gaming, args=("off",), name="gaming-auto-off", daemon=True).start()
            return " Desactivando el modo gaming: vuelvo al modelo local."
        return ""

    def _forzar(nombre=nombre) -> str:
        if not SIMULAR:
            for pid in juegos.procesos(nombre).get(nombre, []):
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        return f"{visible} cerrado a la fuerza." + _desactivar_gaming()

    def _suave(nombre=nombre) -> str:
        if SIMULAR:
            return f"{visible} cerrado." + _desactivar_gaming()
        for pid in pids:  # sin /F: como pulsar la X; el juego puede guardar o preguntar
            subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        limite = time.time() + ESPERA_CIERRE_S  # por tiempo: cada consulta de procesos tarda ~1 s
        while time.time() < limite:
            time.sleep(1)
            if not juegos.procesos(nombre).get(nombre):
                return f"{visible} cerrado." + _desactivar_gaming()
        return _pedir_confirmacion(f"forzar:{nombre}", f"{visible} sigue abierto; quizá le esté preguntando algo "
                                   "en pantalla. ¿Lo cierro a la fuerza? Se perderá lo que no esté guardado.",
                                   _forzar, origen)

    return _pedir_confirmacion(f"cerrar_juego:{nombre}", f"¿Cierro {visible}? Asegúrese de haber guardado la "
                               f"partida: lo cerraré como si pulsara la X.{tras}", _suave, origen)


def _spotify(llamada, origen: str, accion: str, simulado: str = "Spotify (simulado).") -> str:
    import spotify

    if SIMULAR:
        _auditar(origen, accion, "verde", "ok")
        return simulado
    if not spotify.conectado():
        _auditar(origen, accion, "verde", "spotify no conectado")
        return (f"Spotify aún no está conectado, señor. Abra http://127.0.0.1:{ajustes.PUERTO}/spotify/conectar en este PC "
                "y acepte el permiso.")
    try:
        frase = llamada(spotify)
        _auditar(origen, accion, "verde", "ok")
        return frase
    except spotify.SpotifyError as exc:
        _auditar(origen, accion, "verde", f"error: {exc}"[:120])
        motivos = {"PREMIUM_REQUIRED": "Spotify dice que hace falta Premium.",
                   "NO_ACTIVE_DEVICE": "No hay ningún Spotify abierto donde reproducir."}
        return next((v for k, v in motivos.items() if k in str(exc)), f"Spotify no lo permitió: {exc}.")


def _whatsapp(texto: str, n: str, origen: str) -> str | None:
    """'Dile hola a mamá en WhatsApp', 'dile a mamá que llego tarde', 'mándale un mensaje a mamá diciendo...'.

    `n` es `texto` normalizado con la MISMA longitud: las posiciones sirven para recortar el mensaje del
    texto original (con tildes y mayusculas)."""
    v = VERBO_WSP.match(n)
    if not v:
        return None
    w = MENCION_WSP.search(n, v.end())
    import contactos  # junto a este archivo

    lista = contactos.cargar()
    hallado = None  # (posicion, alias, inicio, fin): el contacto que aparece primero tras el verbo
    for alias in lista:
        m = re.search(r"\b(a\s+)?((mi|mis|su)\s+)?" + r"\s+".join(map(re.escape, alias.split())) + r"\b", n[v.end():])
        # Gana el que aparece antes; a igual posicion, el mas largo ("juan pablo" antes que "juan").
        if m and (hallado is None or (m.start(), -len(alias)) < (hallado[0], -len(hallado[1]))):
            hallado = (m.start(), alias, v.end() + m.start(), v.end() + m.end())
    if not hallado:
        if not w:
            return None  # "dile a docker que..." sin contacto ni WhatsApp: no era un mensaje
        _auditar(origen, "whatsapp", "rojo", "contacto no permitido")
        if not lista:
            return "Aún no tengo contactos de WhatsApp, señor. Agréguelos con contactos.py agregar."
        return f"No encuentro ese contacto en su lista, señor. Tengo a: {', '.join(sorted(lista))}."
    _, alias, a0, a1 = hallado
    quitar = [(0, v.end()), (a0, a1)] + ([(w.start(), w.end())] if w else [])
    msg = "".join(ch for i, ch in enumerate(texto) if not any(s <= i < e for s, e in quitar))
    msg = re.sub(r"^[\s,.:;¡!¿?-]*((que|diciendo|diciendole|diciéndole)\b)?[\s,:;-]*", "", msg, flags=re.I)
    msg = re.sub(r"\s+", " ", re.sub(r"[\s,;:.-]+$", "", msg)).strip()
    if not msg:
        return f"¿Qué le escribo a {alias}, señor? Dígamelo en una sola frase."
    msg = msg[0].upper() + msg[1:]
    if not SIMULAR:
        os.startfile(f"whatsapp://send?phone={lista[alias]}&text={quote(msg)}")
    _auditar(origen, "whatsapp", "verde", "chat abierto con mensaje", {"contacto": alias, "caracteres": len(msg)})
    return f"Le dejé el mensaje para {alias} escrito en WhatsApp: «{msg}». Pulse Enviar cuando quiera, señor."
