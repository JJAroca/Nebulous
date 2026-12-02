"""Proximos partidos con football-data.org: gratis (plan Free, uso personal) con una clave que crea cada uno.

  "¿cuándo juega el Barça?"   "¿a qué hora juega el Real Madrid?"   "próximo partido del Liverpool"

El plan gratuito cubre las grandes ligas europeas y la Champions (unas 12 competiciones), 10 peticiones/min.
La clave se guarda cifrada con DPAPI (como Spotify):   python futbol.py configurar
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contactos import _dpapi  # noqa: E402

HOME = Path(os.environ["USERPROFILE"]) / ".openjarvis"
CLAVE = Path(os.environ.get("OJ_FUTBOL") or HOME / "futbol.dpapi")
EQUIPOS = HOME / "futbol-equipos.json"   # indice de equipos (publico), se renueva cada 7 dias
API = "https://api.football-data.org/v4"
COMPETICIONES = ("PD", "PL", "SA", "BL1", "FL1", "CL")   # LaLiga, Premier, Serie A, Bundesliga, Ligue 1, Champions
APODOS = {
    "barca": "barcelona", "barsa": "barcelona", "el barca": "barcelona", "madrid": "real madrid", "el madrid": "real madrid",
    "atleti": "atletico madrid", "atletico": "atletico madrid", "betis": "real betis", "sevilla": "sevilla",
    "city": "manchester city", "united": "manchester united", "el united": "manchester united", "psg": "paris saint germain",
    "paris": "paris saint germain", "bayern": "bayern munchen", "bayern munich": "bayern munchen", "juve": "juventus",
    "inter": "inter", "milan": "milan", "el milan": "milan", "dortmund": "borussia dortmund", "spurs": "tottenham",
}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


class FutbolError(Exception):
    pass


def _normal(t: str) -> str:
    t = "".join(unicodedata.normalize("NFD", c)[0] for c in t.lower())
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\b(fc|cf|cd|sc|ac|as|ssc|club|de|del|futbol|football|calcio|the)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def configurado() -> bool:
    return CLAVE.exists()


def _clave() -> str:
    if not CLAVE.exists():
        raise FutbolError("sin clave")
    return _dpapi(CLAVE.read_bytes(), cifrar=False).decode("utf-8")


def _api(ruta: str) -> dict:
    req = urllib.request.Request(API + ruta, headers={"X-Auth-Token": _clave()})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise FutbolError({403: "la clave no da acceso a esa competición", 429: "demasiadas consultas seguidas",
                           400: "consulta no válida"}.get(e.code, f"error {e.code}")) from None
    except (OSError, ValueError):
        raise FutbolError("no pude conectar con football-data.org") from None


def equipos() -> dict[str, dict]:
    """{nombre normalizado: {"id", "nombre"}} de las competiciones del plan gratuito (cache de 7 dias)."""
    try:
        datos = json.loads(EQUIPOS.read_text(encoding="utf-8"))
        if time.time() - datos["ts"] < 7 * 86400:
            return datos["equipos"]
    except (OSError, ValueError, KeyError):
        pass
    indice: dict[str, dict] = {}
    for comp in COMPETICIONES:
        try:
            for eq in _api(f"/competitions/{comp}/teams").get("teams", []):
                info = {"id": eq["id"], "nombre": eq.get("shortName") or eq["name"]}
                for nombre in {eq.get("name", ""), eq.get("shortName", ""), eq.get("tla", "")}:
                    if nombre:
                        indice[_normal(nombre)] = info
        except FutbolError:
            continue
        time.sleep(6.5)  # plan gratuito: 10 peticiones por minuto
    if indice:
        EQUIPOS.write_text(json.dumps({"ts": time.time(), "equipos": indice}, ensure_ascii=False), encoding="utf-8")
    return indice


def buscar(pedido: str) -> dict | None:
    p = _normal(pedido)
    p = _normal(APODOS.get(p, p))
    idx = equipos()
    if p in idx:
        return idx[p]
    candidatos = [v for k, v in idx.items() if p and (p in k.split() or k.startswith(p) or p in k)]
    unicos = {c["id"]: c for c in candidatos}
    return next(iter(unicos.values())) if len(unicos) == 1 else (candidatos[0] if candidatos else None)


def _fecha(m: dict) -> datetime:
    return datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))


def elegir(partidos: list[dict], ahora: datetime | None = None) -> dict | None:
    """El partido en juego, o si no el proximo. La API NO garantiza el orden (y con `limit` devuelve los
    ULTIMOS de la temporada: asi salio un partido de mayo en diciembre), por eso se ordena aqui por fecha."""
    ahora = ahora or datetime.now(timezone.utc)
    partidos = sorted(partidos, key=_fecha)
    en_juego = [m for m in partidos if m.get("status") in ("IN_PLAY", "PAUSED")]
    futuros = [m for m in partidos if m.get("status") in ("SCHEDULED", "TIMED") and _fecha(m) > ahora]
    return (en_juego or futuros or [None])[0]


def proximo(pedido: str) -> dict:
    """{"equipo", "rival", "local", "cuando" (datetime local), "hora_fija", "en_juego", "competicion"}."""
    eq = buscar(pedido)
    if not eq:
        raise FutbolError(f"no encuentro al equipo «{pedido}» en las ligas del plan gratuito")
    m = elegir(_api(f"/teams/{eq['id']}/matches?status=SCHEDULED,TIMED,IN_PLAY,PAUSED").get("matches", []))
    if not m:
        raise FutbolError(f"no hay partidos programados del {eq['nombre']}")
    local = m["homeTeam"]["id"] == eq["id"]
    rival = m["awayTeam" if local else "homeTeam"]
    # TIMED = fecha y hora fijadas. SCHEDULED = solo el dia (la API pone 00:00 UTC): no es una hora real, y
    # pasarla a la hora local cambiaria incluso el dia, asi que se usa el dia UTC tal cual.
    hora_fija = m["status"] != "SCHEDULED"
    cuando = _fecha(m).astimezone() if hora_fija else _fecha(m)
    return {"equipo": eq["nombre"], "rival": rival.get("shortName") or rival.get("name"), "local": local,
            "cuando": cuando.replace(tzinfo=None), "hora_fija": hora_fija,
            "en_juego": m["status"] in ("IN_PLAY", "PAUSED"), "competicion": m.get("competition", {}).get("name", "")}


def frase(p: dict) -> str:
    c, hoy = p["cuando"], datetime.now()
    donde = "en casa" if p["local"] else "fuera"
    comp = f", por {p['competicion']}" if p["competicion"] else ""
    if p.get("en_juego"):
        return f"El {p['equipo']} está jugando ahora mismo contra el {p['rival']}, {donde}{comp}."
    dias = (c.date() - hoy.date()).days
    dia = "hoy" if dias == 0 else "mañana" if dias == 1 else f"el {DIAS[c.weekday()]} {c.day} de {MESES[c.month - 1]}"
    hora = f"a las {c:%H:%M}" if p.get("hora_fija", True) else "(la hora aún no está confirmada)"
    return f"El {p['equipo']} juega {dia} {hora} contra el {p['rival']}, {donde}{comp}."


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "estado"
    if orden == "configurar":
        clave = input("Clave de football-data.org (te llega por correo al registrarte): ").strip()
        if not re.fullmatch(r"[0-9a-f]{32}", clave):
            raise SystemExit("No parece una clave de football-data.org (32 caracteres hexadecimales).")
        CLAVE.parent.mkdir(parents=True, exist_ok=True)
        CLAVE.write_bytes(_dpapi(clave.encode("utf-8"), cifrar=True))
        print("Guardada (cifrada). Prueba:  python futbol.py barca")
    elif orden == "olvidar":
        CLAVE.unlink(missing_ok=True)
        print("Clave borrada.")
    elif orden == "estado":
        print("Configurado." if configurado() else "Sin clave. Usa: python futbol.py configurar")
    else:
        print(frase(proximo(" ".join(sys.argv[1:]))))


if __name__ == "__main__":
    main()
