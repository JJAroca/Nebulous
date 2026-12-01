"""Tokens por dispositivo para el puente de Nebulous (movil, tablet...), revocables uno a uno.

* Cada dispositivo vinculado tiene su propio token. En el PC solo se guarda su HUELLA (SHA-256):
  aunque alguien lea el archivo, no obtiene los tokens.
* Vincular sin teclear tokens largos: en el centro de mando del PC pulsas "Vincular dispositivo",
  aparece un codigo de 6 cifras valido 2 minutos y de un solo uso; lo escribes en el telefono.
* El token principal (puente.token) sigue valiendo para el S8 y el propio PC.

Uso (PowerShell):
    python dispositivos.py listar
    python dispositivos.py revocar Movil
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path

ARCHIVO = Path(os.environ.get("OJ_DISPOSITIVOS") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "dispositivos.json")
CODIGO_VALIDEZ_S = 120

_lock = threading.Lock()
_codigo: dict = {}  # {"codigo", "nombre", "expira"} - uno a la vez, de un solo uso


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _leer() -> dict:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar(d: dict) -> None:
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVO.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def nombre_valido(nombre: str) -> str:
    n = re.sub(r"[^\w .-]", "", nombre, flags=re.UNICODE).strip()[:30]
    if not n:
        raise ValueError("nombre de dispositivo vacio")
    return n


def quien(token: str) -> str | None:
    """Nombre del dispositivo dueño del token, o None. Se lee el archivo cada vez: revocar es inmediato."""
    h = _huella(token)
    for nombre, datos in _leer().items():
        if secrets.compare_digest(h, datos.get("huella", "")):
            return nombre
    return None


def nuevo_codigo(nombre: str) -> str:
    """Solo desde el PC (loopback): codigo de 6 cifras para vincular `nombre`."""
    nombre = nombre_valido(nombre)
    with _lock:
        _codigo.clear()
        _codigo.update(codigo=f"{secrets.randbelow(10**6):06d}", nombre=nombre, expira=time.time() + CODIGO_VALIDEZ_S)
        return _codigo["codigo"]


def canjear(codigo: str) -> tuple[str, str] | None:
    """Codigo correcto y vigente -> (nombre, token nuevo). Si no, None.
    Tras 5 intentos fallidos (desde cualquier IP) el codigo se anula: hay que generar otro en el PC.
    Ademas cada fallo cuenta en el bloqueo por IP del puente."""
    with _lock:
        ok = (_codigo and _codigo["expira"] > time.time()
              and secrets.compare_digest(str(codigo).strip(), _codigo["codigo"]))
        if not ok:
            if _codigo:
                _codigo["fallos"] = _codigo.get("fallos", 0) + 1
                if _codigo["fallos"] >= 5:
                    _codigo.clear()
            return None
        nombre = _codigo["nombre"]
        _codigo.clear()  # un solo uso
    token = secrets.token_urlsafe(32)
    d = _leer()
    d[nombre] = {"huella": _huella(token), "creado": time.strftime("%Y-%m-%d %H:%M")}
    _guardar(d)
    return nombre, token


def revocar(nombre: str) -> bool:
    d = _leer()
    if d.pop(nombre, None) is None:
        return False
    _guardar(d)
    return True


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "listar"
    if orden == "listar":
        d = _leer()
        if not d:
            print("Sin dispositivos vinculados (el S8 y el PC usan el token principal).")
        for nombre, datos in d.items():
            print(f"  {nombre:20} vinculado {datos.get('creado', '?')}")
    elif orden == "revocar" and len(sys.argv) > 2:
        nombre = " ".join(sys.argv[2:])
        print(f"{nombre}: acceso revocado (inmediato)." if revocar(nombre) else f"No existe «{nombre}».")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
