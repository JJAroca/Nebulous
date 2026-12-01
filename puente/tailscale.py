"""Acceso fuera de casa con Tailscale (red privada WireGuard entre tus dispositivos; plan Personal gratis).

* No abre nada a internet: solo los dispositivos de tu tailnet pueden llegar al PC.
* El puente escucha HTTPS en la IP de Tailscale con un certificado REAL de `tailscale cert`
  (nombre tipo pc.tu-red.ts.net): el microfono funciona en el movil sin instalar ninguna CA.
* Doble llave: estar en tu tailnet + el token de Nebulous del dispositivo.
* Si Tailscale no esta instalado o no hay sesion, no hace nada (el resto sigue igual).
"""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

RED = ipaddress.ip_network("100.64.0.0/10")  # rango CGNAT que usa Tailscale para tus dispositivos
RENOVAR_DIAS = 30  # los certificados de Tailscale (Let's Encrypt) duran 90 dias


def _exe() -> str | None:
    return shutil.which("tailscale") or next(
        (p for p in (r"C:\Program Files\Tailscale\tailscale.exe",) if Path(p).exists()), None)


def _correr(*args: str, timeout: int = 20) -> subprocess.CompletedProcess | None:
    exe = _exe()
    if not exe:
        return None
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None


def estado() -> dict | None:
    """{"ip": "100.x.y.z", "dns": "pc.tu-red.ts.net"} si Tailscale esta conectado; None si no."""
    r = _correr("status", "--json")
    if not r or r.returncode != 0:
        return None
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    if d.get("BackendState") != "Running":
        return None
    yo = d.get("Self") or {}
    ip = next((a for a in yo.get("TailscaleIPs", []) if ipaddress.ip_address(a).version == 4), None)
    if not ip or ipaddress.ip_address(ip) not in RED:
        return None
    return {"ip": ip, "dns": (yo.get("DNSName") or "").rstrip(".")}


def certificado(dns: str, carpeta: Path) -> tuple[Path, Path] | None:
    """Pide (o renueva) el certificado HTTPS de Tailscale para `dns`. Necesita MagicDNS + HTTPS Certificates
    activados en el panel de Tailscale. Devuelve (crt, key) o None si no se pudo."""
    if not dns:
        return None
    carpeta.mkdir(parents=True, exist_ok=True)
    crt, key = carpeta / "tailscale.crt", carpeta / "tailscale.key"
    vigente = crt.exists() and key.exists() and time.time() - crt.stat().st_mtime < RENOVAR_DIAS * 86400
    if not vigente:
        r = _correr("cert", "--cert-file", str(crt), "--key-file", str(key), dns, timeout=90)
        if not r or r.returncode != 0 or not crt.exists():
            return None
        _solo_mi_usuario(key)
    return crt, key


def _solo_mi_usuario(ruta: Path) -> None:
    """La clave privada solo la puede leer tu usuario de Windows (como servidor.key)."""
    if os.name == "nt":
        subprocess.run(["icacls", str(ruta), "/inheritance:r", "/grant:r", f"{os.environ['USERNAME']}:(R,W)"],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def error_cert() -> str:
    """Explica por que no hubo certificado (para el registro del puente)."""
    r = _correr("cert", "--help")
    if r is None:
        return "no encuentro tailscale.exe"
    return ("activa MagicDNS y 'HTTPS Certificates' en login.tailscale.com -> DNS "
            "(y comprueba que este PC tiene sesion en Tailscale)")
