"""Spotify con la API oficial (Premium): "pon Bohemian Rhapsody", "pon música de Queen", "qué suena".

Seguridad:
  * OAuth con PKCE: no hay contraseña ni "client secret"; solo un Client ID de tu app de developer.spotify.com.
  * Permisos minimos: controlar/leer la reproduccion y leer tus playlists. No puede borrar, seguir ni comprar.
  * Client ID y tokens cifrados con DPAPI en ~/.openjarvis/spotify.dpapi (solo tu usuario de Windows).
  * La conexion solo se puede iniciar desde este PC (127.0.0.1).

Configuracion (una vez):
    python spotify.py configurar     # pega el Client ID
    Abre http://127.0.0.1:<puerto>/spotify/conectar en este PC (8765 por defecto) y acepta en Spotify.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contactos import _dpapi  # noqa: E402  (mismo cifrado DPAPI que los contactos)

ARCHIVO = Path(os.environ.get("OJ_SPOTIFY") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "spotify.dpapi")
import ajustes  # noqa: E402
PUERTO = ajustes.PUERTO
REDIRECT = f"http://127.0.0.1:{PUERTO}/spotify/callback"  # registrar EXACTAMENTE esta en el dashboard
PERMISOS = "user-modify-playback-state user-read-playback-state user-read-currently-playing playlist-read-private"
APP_ESCRITORIO = "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"
API = "https://api.spotify.com/v1"

_lock = threading.Lock()
_pendiente: dict = {}  # state -> verifier (conexion en curso)


class SpotifyError(Exception):
    pass


# ---------------------------------------------------------------- almacenamiento cifrado
def _leer() -> dict:
    if not ARCHIVO.exists():
        return {}
    return json.loads(_dpapi(ARCHIVO.read_bytes(), cifrar=False).decode("utf-8"))


def _guardar(datos: dict) -> None:
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVO.write_bytes(_dpapi(json.dumps(datos).encode("utf-8"), cifrar=True))


def conectado() -> bool:
    d = _leer()
    return bool(d.get("client_id") and d.get("refresh_token"))


# ---------------------------------------------------------------- OAuth PKCE
def url_conexion() -> str:
    d = _leer()
    if not d.get("client_id"):
        raise SpotifyError("Falta el Client ID: ejecuta 'python spotify.py configurar'.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    with _lock:
        _pendiente.clear()
        _pendiente[state] = verifier
    return "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": d["client_id"], "response_type": "code", "redirect_uri": REDIRECT, "scope": PERMISOS,
        "state": state, "code_challenge_method": "S256", "code_challenge": challenge})


def completar_conexion(code: str, state: str) -> None:
    with _lock:
        verifier = _pendiente.pop(state, None)
    if not verifier:
        raise SpotifyError("La conexion caduco o no la inicio este PC. Vuelve a abrir /spotify/conectar.")
    d = _leer()
    tok = _pedir_token({"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                        "client_id": d["client_id"], "code_verifier": verifier})
    d.update(refresh_token=tok["refresh_token"], access_token=tok["access_token"],
             expira=time.time() + tok["expires_in"] - 60)
    _guardar(d)


def _pedir_token(campos: dict) -> dict:
    req = urllib.request.Request("https://accounts.spotify.com/api/token", data=urllib.parse.urlencode(campos).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SpotifyError(f"Spotify rechazo el token ({e.code}): {e.read()[:200]!r}") from None


def _token() -> str:
    with _lock:
        d = _leer()
        if not d.get("refresh_token"):
            raise SpotifyError("no conectado")
        if d.get("expira", 0) > time.time():
            return d["access_token"]
        tok = _pedir_token({"grant_type": "refresh_token", "refresh_token": d["refresh_token"],
                            "client_id": d["client_id"]})
        d.update(access_token=tok["access_token"], expira=time.time() + tok["expires_in"] - 60,
                 refresh_token=tok.get("refresh_token", d["refresh_token"]))
        _guardar(d)
        return d["access_token"]


def _api(metodo: str, ruta: str, params: dict | None = None, cuerpo: dict | None = None):
    url = API + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, method=metodo, data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
                                 headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            datos = r.read()
            return json.loads(datos) if datos else None
    except urllib.error.HTTPError as e:
        cuerpo_err = e.read().decode("utf-8", "replace")
        try:
            razon = json.loads(cuerpo_err).get("error", {}).get("reason", "")
        except ValueError:
            razon = ""
        raise SpotifyError(f"{e.code} {razon}".strip()) from None


# ---------------------------------------------------------------- reproduccion
def _dispositivo() -> str | None:
    """Dispositivo para reproducir: el activo, o este PC (abre la app de escritorio si hace falta)."""
    disp = (_api("GET", "/me/player/devices") or {}).get("devices", [])
    activo = next((d for d in disp if d.get("is_active")), None)
    if activo:
        return activo["id"]
    pc = next((d for d in disp if d.get("type") == "Computer"), None)
    if pc:
        return pc["id"]
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + APP_ESCRITORIO])
    for _ in range(20):  # la app tarda unos segundos en registrarse como dispositivo
        time.sleep(1)
        disp = (_api("GET", "/me/player/devices") or {}).get("devices", [])
        pc = next((d for d in disp if d.get("type") == "Computer"), None) or (disp[0] if disp else None)
        if pc:
            return pc["id"]
    return None


def _elegir(pedido: str) -> tuple[str, dict, str]:
    """(frase, cuerpo para /me/player/play, nombre) segun lo pedido."""
    p = pedido.strip()
    for prefijo, tipo in (("mi playlist ", "mia"), ("la playlist ", "playlist"), ("playlist ", "playlist"),
                          ("la musica de ", "artista"), ("musica de ", "artista"), ("canciones de ", "artista"), ("algo de ", "artista"),
                          ("el artista ", "artista"), ("al artista ", "artista")):
        if p.startswith(prefijo):
            p, forzado = p[len(prefijo):], tipo
            break
    else:
        forzado = None

    if forzado in ("mia", "playlist"):
        mias = (_api("GET", "/me/playlists", {"limit": 50}) or {}).get("items", [])
        nombres = {pl["name"].lower(): pl for pl in mias if pl}
        cerca = difflib.get_close_matches(p.lower(), list(nombres), n=1, cutoff=0.6)
        if cerca:
            pl = nombres[cerca[0]]
            return "playlist", {"context_uri": pl["uri"]}, pl["name"]
        if forzado == "mia":
            raise SpotifyError(f"No encuentro la playlist «{p}» entre las suyas")
        res = _api("GET", "/search", {"q": p, "type": "playlist", "limit": 5})
        pl = next((x for x in res["playlists"]["items"] if x), None)
        if pl:
            return "playlist", {"context_uri": pl["uri"]}, pl["name"]
    if forzado == "artista":
        res = _api("GET", "/search", {"q": p, "type": "artist", "limit": 5})
        if res["artists"]["items"]:
            a = res["artists"]["items"][0]
            return "artista", {"context_uri": a["uri"]}, a["name"]
    # Cancion: "X de Y" -> primero con filtro de artista, luego busqueda libre.
    consultas = []
    if " de " in p:
        cancion, _, artista = p.rpartition(" de ")
        consultas.append(f"track:{cancion} artist:{artista}")
    consultas.append(p)
    for q in consultas:
        res = _api("GET", "/search", {"q": q, "type": "track", "limit": 5})
        if res["tracks"]["items"]:
            t = res["tracks"]["items"][0]
            return "cancion", {"uris": [t["uri"]]}, f"{t['name']} de {t['artists'][0]['name']}"
    raise SpotifyError(f"No encontré «{p}» en Spotify")


def reproducir(pedido: str) -> str:
    _, cuerpo, nombre = _elegir(pedido)
    disp = _dispositivo()
    if not disp:
        return "Spotify no tiene ningún dispositivo listo, señor. Abra la aplicación e inténtelo de nuevo."
    _api("PUT", "/me/player/play", {"device_id": disp}, cuerpo)
    return f"Reproduciendo {nombre}."


def que_suena() -> str:
    d = _api("GET", "/me/player/currently-playing")
    if not d or not d.get("item"):
        return "Ahora mismo no suena nada en Spotify, señor."
    it = d["item"]
    return f"Está sonando {it['name']} de {', '.join(a['name'] for a in it.get('artists', []))}."


_ahora_cache: dict = {"ts": 0.0, "datos": None}


def ahora() -> dict | None:
    """Lo que suena, para el panel: titulo, artista, portada (URL de Spotify) y si esta en pausa.
    Cache de 5 s para no gastar cuota de la API. None si no esta conectado o no suena nada."""
    if time.time() - _ahora_cache["ts"] < 5:
        return _ahora_cache["datos"]
    datos = None
    if conectado():
        try:
            d = _api("GET", "/me/player/currently-playing")
            if d and d.get("item"):
                it = d["item"]
                imagenes = sorted((it.get("album") or {}).get("images", []), key=lambda i: i.get("width") or 0)
                portada = next((i["url"] for i in imagenes if (i.get("width") or 0) >= 200),
                               imagenes[-1]["url"] if imagenes else None)
                datos = {"titulo": it.get("name", ""), "artista": ", ".join(a["name"] for a in it.get("artists", [])),
                         "portada": portada, "sonando": bool(d.get("is_playing"))}
        except (SpotifyError, OSError):
            datos = None
    _ahora_cache.update(ts=time.time(), datos=datos)
    return datos


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "estado"
    if orden == "configurar":
        cid = input("Client ID de tu app de developer.spotify.com: ").strip()
        if len(cid) != 32 or not cid.isalnum():
            raise SystemExit("Ese no parece un Client ID (32 caracteres alfanuméricos).")
        d = _leer()
        d["client_id"] = cid
        _guardar(d)
        print(f"Guardado (cifrado). En el dashboard, Redirect URI: {REDIRECT}")
        print(f"Después abre en este PC: http://127.0.0.1:{PUERTO}/spotify/conectar")
    elif orden == "olvidar":
        ARCHIVO.unlink(missing_ok=True)
        print("Conexión con Spotify borrada. Puedes revocarla también en spotify.com/account/apps.")
    else:
        print("Conectado." if conectado() else "No conectado. Usa: python spotify.py configurar")


if __name__ == "__main__":
    main()
