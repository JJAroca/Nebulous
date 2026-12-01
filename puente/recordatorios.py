"""Recordatorios de Nebulous: 100 % locales (un archivo JSON en ~/.openjarvis).

  "recuérdame en 30 minutos sacar la pizza"      "recuérdame a las 8 de la noche llamar a mamá"
  "avísame mañana a las 9 que tengo dentista"     "recuérdame el viernes a las 18:30 comprar pan"
  "¿qué recordatorios tengo?"                     "borra el recordatorio de la pizza" / "borra todos los recordatorios"

El puente comprueba cada 15 s los que vencen y avisa con la voz del PC, una notificacion de Windows y en el
panel. Las frases llegan normalizadas por acciones._normal (misma longitud que el original), asi el texto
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

DISPARADOR = re.compile(r"\b(recuerdame|recuerdeme|recordarme|recordame|avisame|aviseme|pon(me)? un recordatorio|"
                        r"crea(me)? un recordatorio|anota un recordatorio)\b")
NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20, "treinta": 30, "cuarenta": 40,
           "cuarenta y cinco": 45, "media": 0.5}
_NUM = r"\d{1,3}|" + "|".join(sorted(NUMEROS, key=len, reverse=True))
RELATIVO = re.compile(rf"\ben\s+(?P<num>{_NUM})\s+(?P<uni>minutos?|mins?|horas?|segundos?)(?P<ymedia>\s+y\s+media)?\b")
HORA = re.compile(r"\ba\s+las?\s+(?P<h>\d{1,2}|una)(?:(?:\s+|:)(?P<m>\d{2})|\s+y\s+(?P<mm>\d{1,2}))?"
                  r"(?P<frac>\s+y\s+media|\s+y\s+cuarto|\s+menos\s+cuarto)?"
                  r"(?P<per>\s+de\s+la\s+(?:manana|tarde|noche|madrugada)|\s*(?:am|pm)\b|\s+(?:horas|hrs?)\b)?"
                  r"|\bal\s+mediodia\b|\ba\s+medianoche\b")
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
DIA = re.compile(r"\b(?:pasado\s+manana|manana|hoy|esta\s+noche|esta\s+tarde|(?:el\s+|este\s+|el\s+proximo\s+)?"
                 r"(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo))\b")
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
        dia = DIA.search(n[: h.start()] + " " * (h.end() - h.start()) + n[h.end():] if h else n)
        if not h and not dia:
            return None, "", "¿Para cuándo se lo recuerdo, señor? Por ejemplo: «en 30 minutos» o «mañana a las 9»."
        base = ahora.date()
        texto_dia = re.sub(r"\s+", " ", dia.group(0)) if dia else ""
        tarde = "noche" in texto_dia or "tarde" in texto_dia
        if "pasado manana" in texto_dia:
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
        return None, "", "¿Qué quiere que le recuerde, señor?"
    return cuando, mensaje[0].upper() + mensaje[1:], None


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
