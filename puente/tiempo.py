"""El tiempo con Open-Meteo (open-meteo.com): gratis, sin clave y sin cuenta.

  "¿qué tiempo hace?"  "¿qué tiempo hará mañana?"  "¿va a llover hoy?"  "¿qué temperatura hay en Valparaíso?"

Ciudad por defecto: [ubicacion] ciudad en nebulous.toml. Solo se envia a Open-Meteo el nombre de la ciudad
(o sus coordenadas): ningun dato tuyo.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajustes  # noqa: E402

GEO = "https://geocoding-api.open-meteo.com/v1/search"
PRONOSTICO = "https://api.open-meteo.com/v1/forecast"
_cache: dict = {}

# Codigos meteorologicos de la OMM (WMO) que usa Open-Meteo
WMO = {0: "despejado", 1: "casi despejado", 2: "parcialmente nublado", 3: "nublado", 45: "con niebla",
       48: "con niebla helada", 51: "con llovizna débil", 53: "con llovizna", 55: "con llovizna intensa",
       56: "con llovizna helada", 57: "con llovizna helada intensa", 61: "con lluvia débil", 63: "con lluvia",
       65: "con lluvia intensa", 66: "con lluvia helada", 67: "con lluvia helada intensa", 71: "con nieve débil",
       73: "con nieve", 75: "con nieve intensa", 77: "con granizo fino", 80: "con chubascos débiles",
       81: "con chubascos", 82: "con chubascos fuertes", 85: "con chubascos de nieve", 86: "con nevadas fuertes",
       95: "con tormenta", 96: "con tormenta y granizo", 99: "con tormenta y granizo fuerte"}


class TiempoError(Exception):
    pass


def _get(url: str, params: dict) -> dict:
    clave = url + "?" + urllib.parse.urlencode(params)
    if clave in _cache and time.time() - _cache[clave][0] < 600:  # 10 min: el pronostico no cambia tanto
        return _cache[clave][1]
    try:
        with urllib.request.urlopen(clave, timeout=10) as r:
            datos = json.loads(r.read())
    except (OSError, ValueError) as exc:
        raise TiempoError(f"no pude consultar Open-Meteo ({exc.__class__.__name__})") from None
    _cache[clave] = (time.time(), datos)
    return datos


def lugar(ciudad: str | None = None) -> dict:
    """{"nombre", "lat", "lon"} de la ciudad pedida o de [ubicacion] en nebulous.toml."""
    ub = ajustes.UBICACION
    if not ciudad and ub.get("lat") and ub.get("lon"):
        return {"nombre": ub.get("ciudad") or "su zona", "lat": ub["lat"], "lon": ub["lon"]}
    ciudad = ciudad or ub.get("ciudad")
    if not ciudad:
        raise TiempoError("sin ciudad")
    res = _get(GEO, {"name": ciudad, "count": 1, "language": "es", "format": "json"}).get("results")
    if not res:
        raise TiempoError(f"no encuentro la ciudad «{ciudad}»")
    r = res[0]
    return {"nombre": r["name"], "lat": r["latitude"], "lon": r["longitude"]}


def pronostico(ciudad: str | None = None) -> dict:
    lg = lugar(ciudad)
    d = _get(PRONOSTICO, {"latitude": lg["lat"], "longitude": lg["lon"], "timezone": "auto", "forecast_days": 3,
                          "current": "temperature_2m,weather_code,precipitation",
                          "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
    return {"lugar": lg["nombre"], **d}


def frase(ciudad: str | None = None, dia: int = 0, lluvia: bool = False) -> str:
    """Respuesta hablada. dia: 0 hoy, 1 mañana, 2 pasado mañana."""
    p = pronostico(ciudad)
    dd = p["daily"]
    cod, tmax, tmin, prob = (dd["weather_code"][dia], round(dd["temperature_2m_max"][dia]),
                             round(dd["temperature_2m_min"][dia]), dd["precipitation_probability_max"][dia])
    cuando = ["Hoy", "Mañana", "Pasado mañana"][dia]
    if lluvia:
        si = (prob or 0) >= 50 or cod in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99)
        return (f"{cuando} en {p['lugar']} {'probablemente llueva' if si else 'no se espera lluvia'}: "
                f"probabilidad del {prob or 0} por ciento, {WMO.get(cod, 'variable')}.")
    texto = f"{cuando} en {p['lugar']}, {WMO.get(cod, 'variable')}, entre {tmin} y {tmax} grados"
    if (prob or 0) >= 30:
        texto += f", y un {prob} por ciento de probabilidad de lluvia"
    if dia == 0 and p.get("current"):
        texto = (f"Ahora hay {round(p['current']['temperature_2m'])} grados en {p['lugar']}, "
                 f"{WMO.get(p['current']['weather_code'], 'variable')}. "
                 + texto.replace(f"Hoy en {p['lugar']}, ", "Para hoy, "))
    return texto + "."


def dia_de(texto: str) -> int:
    return 2 if "pasado manana" in texto else 1 if "manana" in texto else 0


def _probar() -> None:  # python tiempo.py [ciudad]
    print(frase(sys.argv[1] if len(sys.argv) > 1 else None))
    print(frase(sys.argv[1] if len(sys.argv) > 1 else None, 1, lluvia=True))


if __name__ == "__main__":
    _probar()
