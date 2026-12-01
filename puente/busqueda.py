"""Busqueda en internet con la API web_search de Ollama (cuenta gratuita + clave) y resumen con el modelo LOCAL.

  "busca en internet quién ganó el último Gran Premio"   "averigua cuándo sale GTA 6"
  "últimas noticias de SpaceX"                             "¿qué pasó con el Barça ayer? búscalo"

* Solo la BUSQUEDA sale a internet (texto de la consulta -> ollama.com). Leer los resultados y redactar la
  respuesta lo hace tu modelo local.
* Regla del proyecto (100 % gratis): crea la cuenta de Ollama SIN tarjeta. Si el cupo gratuito se agota o no
  existe, la busqueda falla y se avisa; no puede generar cobros.
* La clave se guarda cifrada con DPAPI (como Spotify):   python busqueda.py configurar
"""
from __future__ import annotations

import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contactos import _dpapi  # noqa: E402

CLAVE = Path(os.environ.get("OJ_BUSQUEDA") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "busqueda.dpapi")
API = "https://ollama.com/api/web_search"

# "busca en internet X", "averigua X", "ultimas noticias de X", "investiga X", "X, buscalo en internet"
FRASE = re.compile(
    r"^(?:busca(?:me)?|buscar|averigua(?:me)?|investiga|consulta)\s+(?:en\s+(?:internet|google|la\s+web)\s+)?(?P<q>.+?)"
    r"(?:\s+en\s+(?:internet|google|la\s+web))?$"
    r"|^(?:cuales\s+son\s+las\s+)?(?:ultimas\s+)?noticias\s+(?:de|del|sobre|acerca\s+de)\s+(?P<q2>.+)$"
    r"|^(?P<q3>.+?)\s+(?:buscalo|averigualo|busca\s+en\s+internet)$")


class BusquedaError(Exception):
    pass


def configurado() -> bool:
    return CLAVE.exists()


def _clave() -> str:
    if not CLAVE.exists():
        raise BusquedaError("sin clave")
    return _dpapi(CLAVE.read_bytes(), cifrar=False).decode("utf-8")


def buscar(consulta: str, n: int = 5) -> list[dict]:
    """[{"title", "url", "content"}] desde la API web_search de Ollama."""
    cuerpo = json.dumps({"query": consulta[:300], "max_results": n}).encode()
    req = urllib.request.Request(API, data=cuerpo, method="POST",
                                 headers={"Authorization": f"Bearer {_clave()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read()).get("results", [])
    except urllib.error.HTTPError as e:
        motivo = {401: "la clave de Ollama no es válida", 402: "se acabó el cupo gratuito de búsquedas de Ollama",
                  403: "Ollama no permite la búsqueda con esta cuenta", 429: "demasiadas búsquedas seguidas; "
                  "espere un poco"}.get(e.code, f"Ollama respondió con el error {e.code}")
        raise BusquedaError(motivo) from None
    except (OSError, ValueError):
        raise BusquedaError("no pude conectar con el buscador de Ollama") from None


def dominio(url: str) -> str:
    return re.sub(r"^www\.", "", urllib.parse.urlparse(url).netloc) or url


def mensajes(pregunta: str, resultados: list[dict]) -> list[dict]:
    """Prompt para el modelo local: responder SOLO con los resultados (evita que invente)."""
    fuentes = "\n\n".join(f"[{i + 1}] {r.get('title', '')} ({dominio(r.get('url', ''))})\n{(r.get('content') or '')[:1200]}"
                          for i, r in enumerate(resultados))
    hoy = datetime.now().strftime("%d/%m/%Y")
    return [
        {"role": "system", "content": (
            f"Hoy es {hoy}. Responde en español, en 2 a 4 frases claras, usando SOLO la información de los resultados "
            "de búsqueda. Si los resultados no responden la pregunta, dilo con honestidad. No inventes datos ni fechas. "
            "Sin listas ni markdown: la respuesta se leerá en voz alta.")},
        {"role": "user", "content": f"Pregunta: {pregunta}\n\nResultados de búsqueda:\n{fuentes}"},
    ]


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "estado"
    if orden == "configurar":
        clave = getpass.getpass("Clave de Ollama (ollama.com -> Settings -> Keys; no se ve al pegarla): ").strip()
        if len(clave) < 20 or " " in clave:
            raise SystemExit("No parece una clave de Ollama.")
        CLAVE.parent.mkdir(parents=True, exist_ok=True)
        CLAVE.write_bytes(_dpapi(clave.encode("utf-8"), cifrar=True))
        print("Guardada (cifrada). Prueba:  python busqueda.py \"noticias de hoy\"")
    elif orden == "olvidar":
        CLAVE.unlink(missing_ok=True)
        print("Clave borrada. Revócala también en ollama.com -> Settings -> Keys.")
    elif orden == "estado":
        print("Configurado." if configurado() else "Sin clave. Usa: python busqueda.py configurar")
    else:
        for r in buscar(" ".join(sys.argv[1:])):
            print(f"- {r.get('title')} ({dominio(r.get('url', ''))})")


if __name__ == "__main__":
    main()
