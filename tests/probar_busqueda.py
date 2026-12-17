"""Pruebas de la busqueda con Tavily + contador mensual, SIN red (Tavily, ddgs y RSS simulados).

Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_busqueda.py
"""
import io
import json
import os
import sys
import tempfile
import urllib.error
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="nebulous-busq-"))
os.environ.update(OJ_TAVILY=str(tmp / "tavily.dpapi"), OJ_BUSQUEDAS=str(tmp / "busquedas.json"),
                  OJ_CONTACTOS=str(tmp / "c.dpapi"), NEBULOUS_CONFIG=str(tmp / "nebulous.toml"))
(tmp / "nebulous.toml").write_text('[busqueda]\ntavily_limite = 3\n', encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))
import acciones  # noqa: E402
import busqueda  # noqa: E402

fallos = 0


def ok(nombre: str, cond: bool, detalle: str = "") -> None:
    global fallos
    fallos += not cond
    print(f"{'OK ' if cond else 'MAL'} {nombre}" + (f"  -> {detalle}" if detalle else ""))


# --- Simulaciones: nada sale a internet
llamadas = []


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def falso_urlopen(req, timeout=0):
    llamadas.append((req.full_url, json.loads(req.data) if req.data else None, req.get_header("Authorization")))
    if modo["tavily"] == "432":
        raise urllib.error.HTTPError(req.full_url, 432, "limite", {}, None)
    if modo["tavily"] == "caido":
        raise urllib.error.URLError("sin red")
    if req.full_url.endswith("/usage"):
        return Resp(json.dumps({"key": {"usage": modo["uso_remoto"], "limit": None},
                                "account": {"plan_usage": modo["uso_remoto"], "plan_limit": 1000}}).encode())
    return Resp(json.dumps({"answer": "Se estrena el 16 de diciembre.", "usage": {"credits": 1}, "results": [
        {"title": "Avengers Doomsday: fecha", "url": "https://ejemplo.cl/a", "content": "Llega a cines el 16/12.",
         "published_date": "Mon, 01 Dec 2026 10:00:00 GMT"},
        {"title": "Otra nota", "url": "https://otro.com/b", "content": "Detalles."}]}).encode())


modo = {"tavily": "ok", "uso_remoto": 0}
busqueda.urllib.request.urlopen = falso_urlopen
busqueda._clave_tavily = lambda: "tvly-PRUEBA"
busqueda.texto_pagina = lambda url, maximo=1500: ""
busqueda._ddgs = lambda q, noticias, n: [{"titulo": "Resultado ddgs", "url": "https://libre.org/x", "texto": "t"}]
busqueda._noticias_rss = lambda q, n: [{"titulo": "Noticia RSS", "url": "https://n.cl/y", "texto": "", "fuente": "Medio"}]

# --- Sin clave: buscadores libres, y se cuentan
r = busqueda.buscar("quien gano el gran premio")
c = busqueda.contador()
ok("sin clave usa ddgs", r[0]["titulo"] == "Resultado ddgs" and not llamadas)
ok("sin clave cuenta como libre", c["gratis"] == 1 and not c["tavily"], str(c))
busqueda.buscar("gta 6 fecha", noticias=True)
ok("noticias sin clave -> RSS", busqueda.contador()["gratis"] == 2)
ok("frase sin Tavily", "no está configurado" in busqueda.frase_contador(), busqueda.frase_contador())

# --- Con clave: Tavily primero
(tmp / "tavily.dpapi").write_bytes(b"x")
modo["uso_remoto"] = 0
d = busqueda._leer()
d["sincronizado"] = 9e12   # que no lance la sincronizacion en segundo plano durante la prueba
busqueda._guardar(d)
r = busqueda.buscar("cuando se estrena avengers")
url, cuerpo, auth = llamadas[-1]
ok("Tavily: endpoint y clave", url.endswith("/search") and auth == "Bearer tvly-PRUEBA")
ok("Tavily: busqueda basica (1 credito)", cuerpo["search_depth"] == "basic" and cuerpo["topic"] == "general")
ok("Tavily: resumen primero y marcado", r[0].get("resumen") and r[1]["titulo"].startswith("Avengers"))
ok("Tavily: fuentes sin el resumen", busqueda.fuentes(r) == "ejemplo.cl, otro.com", busqueda.fuentes(r))
c = busqueda.contador()
ok("contador sube a 1", c["usadas"] == 1 and c["quedan"] == 2 and c["limite"] == 3, str(c))
busqueda.buscar("gta 6 fecha", noticias=True)
ok("noticias con Tavily -> topic news", llamadas[-1][1]["topic"] == "news")
ok("prompt incluye el resumen", "Resumen del buscador" in busqueda.mensajes("p", r)[1]["content"])

# --- Al llegar al limite local deja de usar Tavily y sigue gratis
busqueda.buscar("tercera")
n = len(llamadas)
r = busqueda.buscar("cuarta")
ok("limite local: no llama a Tavily", len(llamadas) == n and r[0]["titulo"] == "Resultado ddgs")
ok("frase con limite", "Se acabaron" in busqueda.frase_contador(), busqueda.frase_contador())

# --- Mes nuevo: se reinicia
d = json.loads((tmp / "busquedas.json").read_text())
d["mes"] = "2000-01"
(tmp / "busquedas.json").write_text(json.dumps(d))
c = busqueda.contador()
ok("mes nuevo reinicia", c["usadas"] == 0 and c["gratis"] == 0 and not c["agotado"], str(c))

# --- 432 (plan agotado en Tavily): marca agotado y sigue con ddgs
modo["tavily"] = "432"
r = busqueda.buscar("algo")
ok("432 -> sigue con ddgs", r[0]["titulo"] == "Resultado ddgs")
ok("432 -> agotado este mes", busqueda.contador()["agotado"] and busqueda.contador()["quedan"] == 0)
n = len(llamadas)
busqueda.buscar("otra")
ok("agotado: no vuelve a llamar", len(llamadas) == n)

# --- Caido: no se cuenta, sigue con ddgs
(tmp / "busquedas.json").unlink()
modo["tavily"] = "caido"
r = busqueda.buscar("algo")
ok("Tavily caido -> ddgs sin gastar", r[0]["titulo"] == "Resultado ddgs" and busqueda.contador()["usadas"] == 0)

# --- Sincronizar con el gasto real de Tavily
modo.update(tavily="ok", uso_remoto=2)
busqueda.sincronizar()
c = busqueda.contador()
ok("sincroniza el gasto real", c["usadas"] == 2 and llamadas[-1][0].endswith("/usage"), str(c))

# --- Por voz
for frase in ("cuantas busquedas me quedan", "cuantas busquedas llevo este mes", "contador de busquedas"):
    resp = acciones.procesar(frase, origen="prueba") if hasattr(acciones, "procesar") else None
    ok(f"voz: «{frase}»", bool(resp) and "búsquedas" in str(resp), str(resp)[:90])

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallo(s)'}")
sys.exit(1 if fallos else 0)
