"""Ajustes de Nebulous: lee `nebulous.toml` (raiz del repo, NO se sube a git) con valores por defecto.

Todo lo que depende de cada PC o persona vive ahi (nombre del asistente, red, luces, apps extra).
Ver `nebulous.example.toml`. Si el archivo no existe, se usan los valores por defecto.
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ARCHIVO = Path(os.environ.get("NEBULOUS_CONFIG") or RAIZ / "nebulous.toml")


def _leer() -> dict:
    try:
        return tomllib.loads(ARCHIVO.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


_cfg = _leer()
_asis = _cfg.get("asistente", {})
_red = _cfg.get("red", {})

# --- Asistente --------------------------------------------------------------------------------
NOMBRE: str = _asis.get("nombre", "Nebulous")
# Formas en que Whisper puede escribir el nombre (se ignoran al reconocer ordenes). En minusculas y sin tildes.
VARIANTES: list[str] = [v.lower() for v in _asis.get("variantes", [
    "nebulous", "nebulus", "nebulos", "nebuloso", "nebula", "nevulous", "nebulous",
])]
# Nombres anteriores que se siguen aceptando (por ejemplo, durante una transicion).
VARIANTES_EXTRA: list[str] = [v.lower() for v in _asis.get("variantes_extra", [])]
NODO_MOVIL: str = _asis.get("nodo_movil", "Nodo movil")  # nombre del agente con el historial del telefono

# --- Red --------------------------------------------------------------------------------------
SUBRED: str = _red.get("subred", "")  # vacio = la /24 de la IP del PC (p. ej. 192.168.1.0/24)
PUERTO: int = int(os.environ.get("OJ_PUENTE_PUERTO") or _red.get("puerto", 8765))
PUERTO_HTTPS: int = int(os.environ.get("OJ_PUENTE_PUERTO_HTTPS") or _red.get("puerto_https", 8443))

# --- Fuera de casa con Tailscale (si esta instalado y conectado; activo = false para desactivarlo) ---
TAILSCALE: bool = bool(_cfg.get("tailscale", {}).get("activo", True))

# --- OpenJarvis (motor sobre el que corre Nebulous) -------------------------------------------
OPENJARVIS: Path = Path(_cfg.get("openjarvis", {}).get("carpeta", r"C:\Proyectos\OpenJarvis"))

# --- Luces LED (Bluetooth LE, protocolo ELK-BLEDOM/MELK) ----------------------------------------
LUCES: dict = {"direccion": "", "nombre": "", **_cfg.get("luces", {})}

# --- Ubicacion para el tiempo (Open-Meteo): ciudad, o lat/lon para mas precision -----------------
UBICACION: dict = _cfg.get("ubicacion", {})

# --- Busqueda en internet (ddgs + RSS/Wikipedia; gratis, sin cuenta) -------------------------------
# activa = false la desactiva ("busca..." abre el navegador); region de ddgs; pais del RSS de noticias
BUSQUEDA: dict = _cfg.get("busqueda", {})

# --- Estrenos de cine y series (TMDB): pais = "CL" para las fechas de tu pais (si no, la region de Windows) ---
CINE: dict = _cfg.get("cine", {})

# --- Apps extra o con otro identificador en este PC (se suman/sobrescriben a las de acciones.py) --
APPS: dict = _cfg.get("apps", {})
