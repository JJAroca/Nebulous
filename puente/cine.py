"""Estrenos de peliculas y proximos capitulos de series con TMDB (The Movie Database).

  "¿cuándo se estrena Avengers?"   "¿qué día sale la nueva película de Pixar?"
  "¿cuándo sale el próximo capítulo de The Last of Us?"   "fecha de estreno de Dune"

Gratis para uso personal (no comercial) citando la fuente. Cada uno crea su clave en themoviedb.org y la guarda
cifrada con DPAPI:   python cine.py configurar
La fecha es la del estreno en cines de TU pais ([cine] pais en nebulous.toml, o la region de Windows).
"""
from __future__ import annotations

import getpass
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajustes  # noqa: E402
from contactos import _dpapi  # noqa: E402

HOME = Path(os.environ["USERPROFILE"]) / ".openjarvis"
CLAVE = Path(os.environ.get("OJ_CINE") or HOME / "cine.dpapi")
API = "https://api.themoviedb.org/3"
FUENTE = "Datos de TMDB"   # atribucion que piden sus condiciones de uso

_OBRA = r"(?:(?:la|el|los|las)\s+)?(?:nueva\s+|nuevo\s+|proxima\s+|siguiente\s+)?" \
        r"(?:(?P<tipo>pelicula|peli|serie|temporada)(?:\s+\d+)?|estreno)?\s*(?:de\s+(?:la\s+|el\s+)?)?"
FRASE = re.compile(
    r"^(?:cuando|que dia|en que fecha|para cuando|que fecha)\s+(?:se\s+)?"
    r"(?:estrena|estrenan|sale|salen|llega|llegan|lanzan|se\s+lanza|vuelve|regresa)\s+"
    r"(?:(?:el|la)\s+)?(?:proximo|nuevo|siguiente)\s+(?:capitulo|episodio)\s+de\s+(?P<serie>.+)$"
    r"|^(?:cuando|que dia|en que fecha|para cuando|que fecha)\s+(?:se\s+)?"
    rf"(?:estrena|estrenan|sale|salen|llega|llegan|lanzan|se\s+lanza|vuelve|regresa)\s+{_OBRA}(?P<t>.+)$"
    r"|^(?:cual\s+es\s+la\s+)?fecha\s+de\s+estreno\s+de\s+(?:la\s+|el\s+)?(?P<t2>.+)$")
PAISES = {"CL": "Chile", "ES": "España", "AR": "Argentina", "MX": "México", "CO": "Colombia", "PE": "Perú",
          "UY": "Uruguay", "VE": "Venezuela", "EC": "Ecuador", "US": "Estados Unidos", "GB": "Reino Unido"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


class CineError(Exception):
    pass


def _normal(t: str) -> str:
    t = "".join(unicodedata.normalize("NFD", c)[0] for c in (t or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def configurado() -> bool:
    return CLAVE.exists()


def _pais_windows() -> str:
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(16)
        if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, 16) and len(buf.value) == 2:
            return buf.value.upper()
    except (AttributeError, OSError):
        pass
    return ""


def pais() -> str:
    return (ajustes.CINE.get("pais") or ajustes.BUSQUEDA.get("pais") or _pais_windows() or "US").upper()


def _api(ruta: str, **params) -> dict:
    """La clave puede ser la "API Key" (v3, 32 hex) o el "Read Access Token" (empieza por eyJ)."""
    if not CLAVE.exists():
        raise CineError("sin clave")
    clave = _dpapi(CLAVE.read_bytes(), cifrar=False).decode("utf-8")
    cab = {"Accept": "application/json"}
    if clave.startswith("eyJ"):
        cab["Authorization"] = f"Bearer {clave}"
    else:
        params["api_key"] = clave
    req = urllib.request.Request(f"{API}{ruta}?{urllib.parse.urlencode(params)}", headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise CineError({401: "la clave de TMDB no es válida", 429: "demasiadas consultas seguidas"}
                        .get(e.code, f"error {e.code} de TMDB")) from None
    except (OSError, ValueError):
        raise CineError("no pude conectar con TMDB") from None


def _d(texto: str | None) -> date | None:
    try:
        return date.fromisoformat((texto or "")[:10])
    except ValueError:
        return None


def _titulo(x: dict) -> str:
    return x.get("title") or x.get("name") or ""


def _fecha_pais(peli_id: int, codigo: str) -> tuple[date | None, str]:
    """(fecha de estreno, donde) en cines del pais; si no hay, digital; si no, la de EE. UU."""
    datos = _api(f"/movie/{peli_id}/release_dates").get("results", [])
    por_pais = {r["iso_3166_1"]: r.get("release_dates", []) for r in datos}
    for cod in (codigo, "US"):
        fechas = por_pais.get(cod, [])
        for tipos, donde in (((3, 2), "en cines"), ((4,), "en digital"), ((1, 5, 6), "")):
            candidatas = sorted(d for f in fechas if f.get("type") in tipos and (d := _d(f.get("release_date"))))
            if candidatas:
                lugar = f"de {PAISES.get(cod, cod)}" if cod == codigo else "de Estados Unidos (aún no hay fecha para su país)"
                return candidatas[0], f"{donde} {lugar}".strip()
    return None, ""


def consultar(texto_normalizado: str, hoy: date | None = None) -> dict | None:
    """Datos del estreno o del proximo capitulo, o None si TMDB no conoce esa obra (entonces se busca en la web)."""
    m = FRASE.fullmatch(texto_normalizado)
    if not m:
        return None
    hoy = hoy or date.today()
    serie = (m.group("serie") or "").strip()
    pedido = (serie or m.group("t") or m.group("t2") or "").strip()
    q = _normal(pedido)
    if not q:
        return None
    codigo = pais()
    tipo = m.group("tipo") or ""
    solo = "tv" if serie or tipo in ("serie", "temporada") else "movie" if tipo in ("pelicula", "peli") else None
    res = [x for x in _api("/search/multi", query=pedido, language="es-ES", region=codigo).get("results", [])
           if x.get("media_type") in ("movie", "tv") and (not solo or x["media_type"] == solo)]
    nombres = lambda x: (_normal(_titulo(x)), _normal(x.get("original_title") or x.get("original_name")))  # noqa: E731
    coinciden = [x for x in res if any(q in nom for nom in nombres(x))]
    if not coinciden:
        return None
    # Una serie con el titulo EXACTO manda ("Stranger Things", no su spin-off). Entre peliculas que coinciden
    # ("Avengers" son varias): la proxima en estrenarse; si no hay, la mas popular.
    exactas = [x for x in coinciden if x["media_type"] == "tv" and q in nombres(x)]
    futuras = sorted((x for x in coinciden if x["media_type"] == "movie"
                      and (d := _d(x.get("release_date"))) and d >= hoy), key=lambda x: x["release_date"])
    if exactas:
        obra = max(exactas, key=lambda x: x.get("popularity", 0))
    elif futuras and not serie:
        obra = futuras[0]
    else:
        obra = max(coinciden[:8], key=lambda x: x.get("popularity", 0))
    titulo = _titulo(obra)
    if obra["media_type"] == "movie":
        fecha, donde = _fecha_pais(obra["id"], codigo)
        fecha = fecha or _d(obra.get("release_date"))
        return {"tipo": "pelicula", "titulo": titulo, "fecha": fecha, "donde": donde, "futura": bool(fecha and fecha >= hoy)}
    tv = _api(f"/tv/{obra['id']}", language="es-ES")
    prox, ultimo = tv.get("next_episode_to_air") or {}, tv.get("last_episode_to_air") or {}
    fecha = _d(prox.get("air_date"))
    return {"tipo": "serie", "titulo": tv.get("name") or titulo, "fecha": fecha, "futura": bool(fecha and fecha >= hoy),
            "episodio": (prox.get("season_number"), prox.get("episode_number")) if prox else None,
            "terminada": tv.get("status") in ("Ended", "Canceled"), "ultimo": _d(ultimo.get("air_date"))}


def fecha_texto(d: date, hoy: date | None = None) -> str:
    hoy = hoy or date.today()
    dias = (d - hoy).days
    if dias == 0:
        return "hoy"
    if dias == 1:
        return "mañana"
    anio = f" de {d.year}" if d.year != hoy.year else ""
    return f"el {DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}{anio}"


def frase(r: dict, hoy: date | None = None) -> str:
    t = f"«{r['titulo']}»"
    if r["tipo"] == "pelicula":
        if not r["fecha"]:
            return f"{t} aún no tiene fecha de estreno. ({FUENTE}.)"
        donde = f" {r['donde']}" if r.get("donde") else ""
        verbo = "se estrena" if r["futura"] else "se estrenó"
        return f"{t} {verbo}{donde} {fecha_texto(r['fecha'], hoy)}. ({FUENTE}.)"
    if r["futura"]:
        temp, ep = r["episodio"] or (None, None)
        cual = f" (temporada {temp}, episodio {ep})" if temp and ep else ""
        return f"El próximo capítulo de {t}{cual} sale {fecha_texto(r['fecha'], hoy)}. ({FUENTE}.)"
    if r.get("terminada"):
        fin = f"; su último capítulo salió {fecha_texto(r['ultimo'], hoy)}" if r.get("ultimo") else ""
        return f"{t} ya terminó{fin}. ({FUENTE}.)"
    return f"{t} aún no tiene fecha para su próximo capítulo. ({FUENTE}.)"


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "estado"
    if orden == "configurar":
        print("Pega la «API Key» o el «API Read Access Token» de themoviedb.org (Ajustes > API). No se mostrará.")
        clave = getpass.getpass("Clave: ").strip()
        if not (re.fullmatch(r"[0-9a-f]{32}", clave) or (clave.startswith("eyJ") and len(clave) > 100)):
            raise SystemExit("No parece una clave de TMDB (32 caracteres hexadecimales, o un token que empieza por eyJ).")
        CLAVE.parent.mkdir(parents=True, exist_ok=True)
        CLAVE.write_bytes(_dpapi(clave.encode("utf-8"), cifrar=True))
        print(f"Guardada (cifrada). País para las fechas: {pais()}. Prueba:  python cine.py avengers")
    elif orden == "olvidar":
        CLAVE.unlink(missing_ok=True)
        print("Clave borrada.")
    elif orden == "estado":
        print(f"Configurado (país {pais()})." if configurado() else "Sin clave. Usa: python cine.py configurar")
    else:
        r = consultar(f"cuando se estrena {_normal(' '.join(sys.argv[1:]))}")
        print(frase(r) if r else "TMDB no conoce esa película o serie.")


if __name__ == "__main__":
    main()
