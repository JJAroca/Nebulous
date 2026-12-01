"""Satelites de Nebulous: que dispositivos hablan con el puente, cuando fue su ultima conexion y por que via.

Se registra cada peticion AUTENTICADA que no sea del propio PC. Un dispositivo vinculado aparece con su nombre
(dispositivos.py); los que usan el token principal (p. ej. el telefono con Termux) se nombran por su programa.
Se guarda en ~/.openjarvis/satelites.json (como mucho una escritura por dispositivo y minuto) para que tras
reiniciar el puente se siga viendo cuando hablo cada uno por ultima vez.
"""
from __future__ import annotations

import ipaddress
import json
import os
import threading
import time
from pathlib import Path

ARCHIVO = Path(os.environ.get("OJ_SATELITES") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "satelites.json")
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
EN_LINEA_S = 120      # "conectado" si hablo hace menos de 2 min (el panel consulta cada 5 s)
_lock = threading.Lock()


def _cargar() -> dict:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_contactos: dict[str, dict] = _cargar()
_guardado: dict[str, float] = {}


def via(ip: str) -> str:
    """'fuera' (Tailscale) o 'casa' (red local)."""
    try:
        return "fuera" if ipaddress.ip_address(ip) in TAILSCALE else "casa"
    except ValueError:
        return "casa"


def _cliente(agente: str) -> str:
    a = agente or ""
    if a.startswith("Python-urllib") or "curl" in a.lower():
        return "Nodo Termux"
    if "Android" in a:
        return "Navegador Android"
    if "iPhone" in a or "iPad" in a:
        return "Navegador iOS"
    if "Windows" in a or "Macintosh" in a or "Linux" in a:
        return "Navegador de escritorio"
    return "Dispositivo"


def registrar(nombre: str | None, ip: str, agente: str = "") -> None:
    """nombre = dispositivo vinculado, o None si uso el token principal."""
    clave = nombre or f"{_cliente(agente)} ({ip})"
    ahora = time.time()
    with _lock:
        _contactos[clave] = {"nombre": nombre or _cliente(agente), "ip": ip, "via": via(ip), "ts": ahora,
                             "vinculado": bool(nombre)}
        if ahora - _guardado.get(clave, 0) > 60:
            _guardado[clave] = ahora
            try:
                ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
                ARCHIVO.write_text(json.dumps(_contactos, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass


def lista(vinculados: dict | None = None) -> list[dict]:
    """Satelites para el panel, primero los conectados. Incluye los vinculados que aun no han hablado."""
    ahora = time.time()
    with _lock:
        datos = {k: dict(v) for k, v in _contactos.items()
                 # un dispositivo revocado (dispositivos.py revocar) deja de aparecer
                 if not (vinculados is not None and v.get("vinculado") and v["nombre"] not in vinculados)}
    for nombre, info in (vinculados or {}).items():
        datos.setdefault(nombre, {"nombre": nombre, "ip": "", "via": "", "ts": 0, "vinculado": True,
                                  "creado": info.get("creado", "")})
    res = []
    for d in datos.values():
        hace = int(ahora - d["ts"]) if d.get("ts") else None
        res.append({"nombre": d["nombre"], "via": d.get("via", ""), "hace_s": hace,
                    "en_linea": hace is not None and hace < EN_LINEA_S, "vinculado": d.get("vinculado", False)})
    return sorted(res, key=lambda d: (not d["en_linea"], d["hace_s"] if d["hace_s"] is not None else 10**9))


def olvidar(nombre: str) -> None:
    """Al revocar un dispositivo, deja de aparecer."""
    with _lock:
        for k in [k for k, v in _contactos.items() if v["nombre"] == nombre or k == nombre]:
            _contactos.pop(k)
