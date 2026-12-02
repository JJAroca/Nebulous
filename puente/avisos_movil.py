"""Avisos al telefono o la tablet con Web Push: llegan aunque el panel este cerrado. Gratis y sin cuenta.

- Cada navegador que activa "Avisos" en el panel se suscribe con la clave publica VAPID de este PC.
- El contenido va cifrado de extremo a extremo (RFC 8291, aes128gcm): el servicio de push del navegador
  (en Android, Google FCM) solo transporta bytes cifrados que no puede leer.
- Clave privada VAPID y suscripciones en ~/.openjarvis/push/ (nunca en el repo).
- Solo se envia a servicios de push conocidos (HOSTS_PUSH): una suscripcion no puede apuntar a otra URL.
- Requiere `pywebpush` (libre, MPL-2.0). Sin el, los avisos al movil quedan desactivados y el resto funciona.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

CARPETA = Path(os.environ.get("OJ_PUSH_DIR") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "push")
CLAVE = CARPETA / "vapid.pem"
SUSCRIPCIONES = CARPETA / "suscripciones.json"
# "sub" de VAPID (contacto de quien envia). Generico a proposito: no se mandan datos personales al servicio
# de push. py_vapid solo admite mailto: o un dominio https sin ruta.
CONTACTO = "https://github.com"
HOSTS_PUSH = ("fcm.googleapis.com", "updates.push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
MAX_SUSCRIPCIONES = 20
_lock = threading.Lock()


def disponible() -> bool:
    try:
        import pywebpush  # noqa: F401
        return True
    except ImportError:
        return False


def _vapid():
    from py_vapid import Vapid

    with _lock:
        if not CLAVE.exists():
            CARPETA.mkdir(parents=True, exist_ok=True)
            v = Vapid()
            v.generate_keys()
            v.save_key(str(CLAVE))
        return Vapid.from_file(str(CLAVE))


def clave_publica() -> str:
    """Clave publica VAPID (punto P-256 sin comprimir, base64url) para pushManager.subscribe()."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    crudo = _vapid().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(crudo).decode().rstrip("=")


def _leer() -> dict:
    try:
        return json.loads(SUSCRIPCIONES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar(datos: dict) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    SUSCRIPCIONES.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def _endpoint_valido(url: str) -> bool:
    p = urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and any(host == h or (h.startswith(".") and host.endswith(h)) for h in HOSTS_PUSH)


def _clave_valida(valor: object, minimo: int, maximo: int) -> bool:
    if not isinstance(valor, str) or not minimo <= len(valor) <= maximo:
        return False
    try:
        base64.urlsafe_b64decode(valor + "=" * (-len(valor) % 4))
        return True
    except ValueError:
        return False


def suscribir(dispositivo: str, sub: dict) -> None:
    """Guarda la suscripcion de un navegador. ValueError si no es valida."""
    endpoint = str(sub.get("endpoint", ""))
    claves = sub.get("keys") or {}
    if len(endpoint) > 1000 or not _endpoint_valido(endpoint):
        raise ValueError("servicio de push no admitido")
    if not (_clave_valida(claves.get("p256dh"), 80, 100) and _clave_valida(claves.get("auth"), 16, 30)):
        raise ValueError("claves de suscripcion no validas")
    with _lock:
        datos = _leer()
        if endpoint not in datos and len(datos) >= MAX_SUSCRIPCIONES:
            raise ValueError(f"demasiados dispositivos con avisos (maximo {MAX_SUSCRIPCIONES})")
        datos[endpoint] = {"dispositivo": dispositivo[:60], "p256dh": claves["p256dh"], "auth": claves["auth"],
                           "creado": time.strftime("%Y-%m-%d %H:%M")}
        _guardar(datos)


def quitar(endpoint: str) -> bool:
    with _lock:
        datos = _leer()
        if datos.pop(endpoint, None) is None:
            return False
        _guardar(datos)
        return True


def olvidar_dispositivo(nombre: str) -> int:
    """Al revocar un dispositivo, sus suscripciones dejan de recibir avisos."""
    with _lock:
        datos = _leer()
        fuera = [e for e, s in datos.items() if s["dispositivo"] == nombre]
        for e in fuera:
            datos.pop(e)
        if fuera:
            _guardar(datos)
        return len(fuera)


def _es_ip(texto: str) -> bool:
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


def lista() -> list[dict]:
    return [{"dispositivo": s["dispositivo"], "creado": s["creado"], "servicio": urlparse(e).hostname}
            for e, s in _leer().items()]


def enviar(titulo: str, texto: str, vigentes: set[str] | None = None, solo: str | None = None) -> int:
    """Envia el aviso a cada suscripcion (o solo a `solo`). Devuelve cuantas lo recibieron.

    vigentes: nombres de dispositivos vinculados; las suscripciones de un dispositivo revocado se descartan.
    Las que el servicio da por caducadas (404/410) se borran.
    """
    if not disponible():
        return 0
    from pywebpush import WebPushException, webpush

    vapid = _vapid()
    cuerpo = json.dumps({"titulo": titulo[:120], "texto": texto[:400], "url": "/panel"}, ensure_ascii=False)
    enviados, caducadas = 0, []
    for endpoint, s in _leer().items():
        if solo and endpoint != solo:
            continue
        nombre = s["dispositivo"]
        # un nombre que es una IP = token principal (no se revoca); el resto, dispositivos vinculados
        if vigentes is not None and not _es_ip(nombre) and nombre not in vigentes:
            caducadas.append(endpoint)  # dispositivo revocado
            continue
        if not _endpoint_valido(endpoint):
            caducadas.append(endpoint)
            continue
        try:
            webpush({"endpoint": endpoint, "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}}, data=cuerpo,
                    vapid_private_key=vapid, vapid_claims={"sub": CONTACTO}, ttl=6 * 3600, timeout=10,
                    headers={"Urgency": "high"})
            enviados += 1
        except WebPushException as exc:
            if exc.response is not None and getattr(exc.response, "status_code", 0) in (404, 410):
                caducadas.append(endpoint)
        except Exception:  # noqa: BLE001 (red caida, etc.: el aviso en el PC sigue funcionando)
            pass
    for e in caducadas:
        quitar(e)
    return enviados
