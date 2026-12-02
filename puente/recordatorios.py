"""Recordatorios de Nebulous: 100 % locales (un archivo JSON en ~/.openjarvis).

  "recuérdame en 30 minutos sacar la pizza"      "recuérdame a las 8 de la noche llamar a mamá"
  "avísame mañana a las 9 que tengo dentista"     "recuérdame el viernes a las 18:30 comprar pan"
  "¿qué recordatorios tengo?"                     "borra el recordatorio de la pizza" / "borra todos los recordatorios"

El puente comprueba cada 15 s los que vencen y avisa con una campanilla y la voz del PC ("Señor, recordatorio:
..."), una notificacion de Windows, en el panel (campanilla + voz) y en el movil (Web Push). Las frases llegan normalizadas por acciones._normal (misma longitud que el original), asi el texto
del recordatorio se recorta del ORIGINAL y conserva tildes y mayusculas.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

ARCHIVO = Path(os.environ.get("OJ_RECORDATORIOS") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "recordatorios.json")
_lock = threading.Lock()

# Formas de pedirlo. Whisper escribe lo que oye ("haz una recordatorio"), asi que se aceptan variantes amplias:
# si aparece la orden pero falta la hora, se PREGUNTA (antes iba al modelo, que decia "hecho" sin crearlo).
_VERBO = (r"(?:pon|ponme|ponga|haz|hazme|haga|crea|creame|cree|programa|programame|anota|anotame|agenda|agendame|"
          r"configura|configurame|establece|guarda|guardame)")
DISPARADOR = re.compile(r"\b(?:recuerdame|recuerdeme|recordarme|recordame|avisame|aviseme|no me dejes olvidar|"
                        rf"{_VERBO}\s+(?:(?:un|una|el|la|otro|otra)\s+)?(?:nuevo\s+|nueva\s+)?(?:recordatorio|alarma|aviso))\b"
                        r"|^\s*(?:un\s+|una\s+)?(?:recordatorio|alarma)\b")
# "dentro de", "de aqui a", "en": "en 5 minutos", "dentro de un minuto", "en media hora"
_ANTES = r"(?:en|dentro\s+de|de\s+aqui\s+a)"
NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20, "treinta": 30, "cuarenta": 40,
           "cuarenta y cinco": 45, "media": 0.5}
_NUM = r"\d{1,3}|" + "|".join(sorted(NUMEROS, key=len, reverse=True))
RELATIVO = re.compile(rf"\b{_ANTES}\s+(?P<num>{_NUM})\s+(?P<uni>minutos?|mins?|horas?|segundos?)(?P<ymedia>\s+y\s+media)?\b")
HORA = re.compile(r"\ba\s+las?\s+(?P<h>\d{1,2}|una)(?:(?:\s+|:)(?P<m>\d{2})|\s+y\s+(?P<mm>\d{1,2}))?"
                  r"(?P<frac>\s+y\s+media|\s+y\s+cuarto|\s+menos\s+cuarto)?"
                  r"(?P<per>\s+de\s+la\s+(?:manana|tarde|noche|madrugada)|\s*(?:am|pm)\b|\s+(?:horas|hrs?)\b)?"
                  r"|\bal\s+mediodia\b|\ba\s+medianoche\b")
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
DIA = re.compile(r"\b(?:pasado\s+manana|manana|hoy|esta\s+noche|esta\s+tarde|(?:el\s+|este\s+|el\s+proximo\s+)?"
                 r"(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo))\b")
MESES_N = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
           "noviembre", "diciembre"]
# "el 18 de diciembre", "18 de diciembre de 2027", "el 18/12", "el dia 18" (de este mes, o del siguiente si ya paso)
FECHA = re.compile(rf"\b(?:el\s+)?(?:dia\s+)?(?P<d>\d{{1,2}})\s+de\s+(?P<mes>{'|'.join(MESES_N)})"
                   r"(?:\s+(?:de|del)\s+(?P<a>\d{4}))?\b"
                   # "el 24/12": acciones._normal cambia "/" por un espacio (misma longitud)
                   r"|\bel\s+(?P<d2>\d{1,2})[/\s](?P<m2>\d{1,2})(?:[/\s](?P<a2>\d{4}))?\b"
                   r"|\bel\s+dia\s+(?P<d3>\d{1,2})\b")
LISTAR = re.compile(r"\b(que|cuales|mis)\s+recordatorios\b|\brecordatorios\s+(tengo|pendientes)\b|\blista\s+de\s+recordatorios\b")
BORRAR = re.compile(r"^\s*(borra|borrar|elimina|eliminar|cancela|cancelar|quita|quitar)(me)?\s+(el\s+|los\s+|todos\s+los\s+)?recordatorios?\b")


# ---------------------------------------------------------------- almacenamiento
def _leer() -> list[dict]:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _guardar(lista: list[dict]) -> None:
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVO.with_suffix(".tmp")
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ARCHIVO)


def agregar(cuando: datetime, mensaje: str, origen: str) -> dict:
    with _lock:
        lista = _leer()
        r = {"id": int(time.time() * 1000), "cuando": cuando.isoformat(timespec="minutes"), "mensaje": mensaje,
             "origen": origen, "avisado": None}
        lista.append(r)
        _guardar(lista)
        return r


def proximos() -> list[dict]:
    with _lock:
        return sorted((r for r in _leer() if not r["avisado"]), key=lambda r: r["cuando"])


def vencer(ahora: datetime | None = None) -> list[dict]:
    """Marca como avisados los que ya vencieron y los devuelve. Borra los avisados hace mas de 1 dia."""
    ahora = ahora or datetime.now()
    with _lock:
        lista, vencidos = _leer(), []
        for r in lista:
            if not r["avisado"] and datetime.fromisoformat(r["cuando"]) <= ahora:
                r["avisado"] = ahora.isoformat(timespec="seconds")
                vencidos.append(r)
        lista = [r for r in lista if not r["avisado"] or datetime.fromisoformat(r["avisado"]) > ahora - timedelta(days=1)]
        if vencidos:
            _guardar(lista)
        return vencidos


def recientes(segundos: int = 600) -> list[dict]:
    """Avisados en los ultimos `segundos` (para que el panel los muestre aunque se abra un poco despues)."""
    limite = datetime.now() - timedelta(seconds=segundos)
    with _lock:
        return [r for r in _leer() if r["avisado"] and datetime.fromisoformat(r["avisado"]) >= limite]


def borrar(filtro: str | None) -> int:
    """Borra los pendientes cuyo mensaje contiene `filtro` (normalizado), o todos si filtro es None."""
    from acciones import _normal

    with _lock:
        lista = _leer()
        quedan = [r for r in lista if r["avisado"] or (filtro is not None and filtro not in
                                                        re.sub(r"\s+", " ", _normal(r["mensaje"])).strip())]
        _guardar(quedan)
        return len(lista) - len(quedan)


# ---------------------------------------------------------------- interpretar la frase
def _num(v: str) -> float:
    return float(v) if v.isdigit() else NUMEROS[v]


def _hora(m: re.Match) -> tuple[int, int, str]:
    """(hora 0-23 o -1 si ambigua, minutos, periodo) de una coincidencia de HORA."""
    txt = m.group(0)
    if "mediodia" in txt:
        return 12, 0, "fijo"
    if "medianoche" in txt:
        return 0, 0, "fijo"
    h = 1 if m.group("h") == "una" else int(m.group("h"))
    mi = int(m.group("m") or m.group("mm") or 0)
    frac = (m.group("frac") or "").strip()
    if frac == "y media":
        mi = 30
    elif frac == "y cuarto":
        mi = 15
    elif frac == "menos cuarto":
        h, mi = h - 1, 45
    per = re.sub(r"\s+", " ", (m.group("per") or "")).strip()
    if any(p in per for p in ("tarde", "noche", "pm")) and h < 12:
        return h + 12, mi, "fijo"
    if any(p in per for p in ("manana", "madrugada", "am")):
        return h % 12, mi, "fijo"
    if h > 12 or h == 0 or "hora" in per or "hr" in per:
        return h % 24, mi, "fijo"
    return h, mi, "ambigua"   # "a las 8": la proxima 8:00 o 20:00


def _fecha(f: re.Match, ahora: datetime):
    """date de una coincidencia de FECHA; sin año, la proxima vez que llegue ese dia. None si no existe."""
    from datetime import date

    try:
        if f.group("d3"):
            d = date(ahora.year, ahora.month, int(f.group("d3")))
            if d < ahora.date():   # "el dia 5" ya paso este mes: el del mes siguiente
                d = date(ahora.year + (ahora.month == 12), ahora.month % 12 + 1, d.day)
            return d
        dd = int(f.group("d") or f.group("d2"))
        mm = MESES_N.index(f.group("mes")) + 1 if f.group("mes") else int(f.group("m2"))
        anio = f.group("a") or f.group("a2")
        if anio:
            a = int(anio)
            return date(a + 2000 if a < 100 else a, mm, dd)
        d = date(ahora.year, mm, dd)
        return d if d >= ahora.date() else date(ahora.year + 1, mm, dd)
    except ValueError:   # 31 de febrero, mes 13...
        return None


def interpretar(original: str, n: str, ahora: datetime | None = None) -> tuple[datetime | None, str, str | None]:
    """(cuando, mensaje, error). `n` = original normalizado con la MISMA longitud (acciones._normal)."""
    ahora = (ahora or datetime.now()).replace(second=0, microsecond=0)
    d = DISPARADOR.search(n)
    quitar = [(0, d.end())] if d else []
    cuando = None
    rel = RELATIVO.search(n)
    if rel:
        cant = _num(rel.group("num")) + (0.5 if rel.group("ymedia") else 0)
        uni = rel.group("uni")
        delta = timedelta(hours=cant) if uni.startswith("hora") else timedelta(seconds=cant) if uni.startswith("seg") \
            else timedelta(minutes=cant)
        cuando = ahora + delta
        quitar.append(rel.span())
    else:
        h = HORA.search(n)
        sin_hora = n[: h.start()] + " " * (h.end() - h.start()) + n[h.end():] if h else n
        f = FECHA.search(sin_hora)
        dia = None if f else DIA.search(sin_hora)
        if not h and not dia and not f:
            return None, "", "¿Para cuándo se lo recuerdo, señor? Por ejemplo: «en 30 minutos» o «mañana a las 9»."
        base = ahora.date()
        texto_dia = re.sub(r"\s+", " ", dia.group(0)) if dia else ""
        tarde = "noche" in texto_dia or "tarde" in texto_dia
        if f:
            base = _fecha(f, ahora)
            if base is None:
                return None, "", "No entiendo esa fecha, señor. Dígamela así: «el 18 de diciembre»."
            dia = f   # fecha fija: cuenta como dia elegido (para quitarla del mensaje y no saltar al dia siguiente)
        elif "pasado manana" in texto_dia:
            base += timedelta(days=2)
        elif "manana" in texto_dia:
            base += timedelta(days=1)
        else:
            nombre = next((x for x in DIAS if x in texto_dia), None)
            if nombre:
                adelante = (DIAS.index(nombre) - ahora.weekday()) % 7
                base += timedelta(days=adelante or 7) if "proximo" in texto_dia or not h else timedelta(days=adelante)
        if h:
            hh, mi, modo = _hora(h)
            quitar.append(h.span())
            if modo == "ambigua":
                opciones = [hh, hh + 12] if hh < 12 else [hh]
                if tarde:
                    opciones = [o for o in opciones if o >= 12] or opciones
                cand = [datetime.combine(base, datetime.min.time()).replace(hour=o % 24, minute=mi) for o in opciones]
                futuros = [c for c in cand if c > ahora]
                cuando = futuros[0] if futuros else cand[0] + timedelta(days=1)
            else:
                cuando = datetime.combine(base, datetime.min.time()).replace(hour=hh, minute=mi)
                if cuando <= ahora and not dia:
                    cuando += timedelta(days=1)
        else:
            cuando = datetime.combine(base, datetime.min.time()).replace(hour=20 if tarde else 9)
        if dia:
            quitar.append(dia.span())
        if cuando <= ahora:
            return None, "", "Esa hora ya pasó, señor. Dígame otra."
    mensaje = "".join(ch for i, ch in enumerate(original) if not any(a <= i < b for a, b in quitar))
    mensaje = re.sub(r"^[\s,.:;¡!¿?-]*((que|de|del|para|a|el)\s+)*", "", mensaje, flags=re.I)
    mensaje = re.sub(r"[\s,;:.¡!¿?-]+$", "", re.sub(r"\s+", " ", mensaje)).strip()
    if not mensaje:
        # "pon una alarma a las 7", "haz un recordatorio dentro de un minuto": se crea igual, sin texto propio
        mensaje = "Alarma" if d and "alarma" in d.group(0) else "Recordatorio"
    return cuando, mensaje[0].upper() + mensaje[1:], None


SIN_TEXTO = ("Recordatorio", "Alarma")


def frase_aviso(mensaje: str) -> str:
    """Lo que se dice en voz alta cuando vence."""
    if mensaje in SIN_TEXTO:
        return f"Señor, es la hora de su {mensaje.lower()}."
    return f"Señor, recordatorio: {mensaje}."


# ---------------------------------------------------------------- texto para el usuario
DIAS_TXT = ["el lunes", "el martes", "el miércoles", "el jueves", "el viernes", "el sábado", "el domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def cuando_texto(c: datetime, ahora: datetime | None = None) -> str:
    ahora = ahora or datetime.now()
    dias = (c.date() - ahora.date()).days
    dia = "hoy" if dias == 0 else "mañana" if dias == 1 else "pasado mañana" if dias == 2 else \
        f"{DIAS_TXT[c.weekday()]} {c.day}" if dias < 7 else f"el {c.day} de {MESES[c.month - 1]}"
    return f"{dia} a las {c:%H:%M}"
