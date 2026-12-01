"""Pruebas de recordatorios (fechas en español), tiempo y fútbol, SIN red (APIs simuladas) y sin tocar datos reales.

Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_info.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="nebulous-info-"))
os.environ.update(OJ_RECORDATORIOS=str(tmp / "rec.json"), OJ_FUTBOL=str(tmp / "futbol.dpapi"),
                  OJ_CONTACTOS=str(tmp / "c.dpapi"), NEBULOUS_CONFIG=str(tmp / "nebulous.toml"))
(tmp / "nebulous.toml").write_text('[ubicacion]\nciudad = "Ciudad de Prueba"\n', encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))
import acciones  # noqa: E402
import futbol  # noqa: E402
import recordatorios as rec  # noqa: E402
import tiempo  # noqa: E402

acciones.AUDITORIA = tmp / "aud.jsonl"
acciones.SIMULAR = False   # se simulan las APIs, no las acciones
fallos = 0


def ok(nombre: str, cond: bool, detalle: str = "") -> None:
    global fallos
    fallos += not cond
    print(f"{'OK ' if cond else 'MAL'} {nombre}" + (f"  -> {detalle}" if detalle else ""))


# --- Fechas en español (hora fija: martes 1-12-2026 13:50)
AHORA = datetime(2026, 12, 1, 13, 50)
CASOS = [
    ("Recuérdame en 30 minutos sacar la pizza del horno", "2026-12-01 14:20", "Sacar la pizza del horno"),
    ("Recuérdame a las 8 de la noche llamar a mamá", "2026-12-01 20:00", "Llamar a mamá"),
    ("Avísame mañana a las 9 que tengo dentista", "2026-12-02 09:00", "Tengo dentista"),
    ("Recuérdame el viernes a las 18:30 comprar pan", "2026-12-04 18:30", "Comprar pan"),
    ("Recuérdame a las 8 regar las plantas", "2026-12-01 20:00", "Regar las plantas"),
    ("recuérdame a las 10 de la mañana pagar la luz", "2026-12-02 10:00", "Pagar la luz"),
    ("Recuérdame en una hora y media salir a correr", "2026-12-01 15:20", "Salir a correr"),
    ("Recuérdame esta noche a las 11 cerrar la puerta", "2026-12-01 23:00", "Cerrar la puerta"),
    ("Recuérdame pasado mañana el cumpleaños de Juan", "2026-12-03 09:00", "Cumpleaños de Juan"),
    ("Recuérdame a las 7 y media despertar a Pedro", "2026-12-01 19:30", "Despertar a Pedro"),
    ("Recuérdame el lunes sacar la basura", "2026-12-07 09:00", "Sacar la basura"),
]
for frase, cuando, mensaje in CASOS:
    c, m, e = rec.interpretar(frase, acciones._normal(frase), AHORA)
    ok(f"fecha: {frase}", e is None and f"{c:%Y-%m-%d %H:%M}" == cuando and m == mensaje, e or f"{c:%Y-%m-%d %H:%M} | {m}")
for frase in ("Recuérdame comprar leche", "Recuérdame a las 9"):
    c, m, e = rec.interpretar(frase, acciones._normal(frase), AHORA)
    ok(f"pregunta lo que falta: {frase}", c is None and bool(e), e)

# --- Recordatorios de punta a punta (por acciones.procesar)
r = acciones.procesar("Nebulous, recuérdame en 2 horas estirar las piernas", "pruebas")
ok("crear por voz", r and "estirar las piernas" in r.lower(), r)
r = acciones.procesar("¿Qué recordatorios tengo?", "pruebas")
ok("listar", "estirar las piernas" in (r or "").lower(), r)
venc = rec.vencer(datetime.now() + timedelta(hours=3))
ok("vence a su hora y se marca avisado", len(venc) == 1 and not rec.proximos())
acciones.procesar("recuérdame mañana a las 10 llamar al banco", "pruebas")
ok("borrar uno", "Borrado" in (acciones.procesar("borra el recordatorio del banco", "pruebas") or ""))
acciones.procesar("recuérdame mañana a las 11 algo", "pruebas")
acciones.procesar("recuérdame mañana a las 12 otra cosa", "pruebas")
ok("borrar todos pide «sí»", "¿Borro sus 2" in (acciones.procesar("borra todos los recordatorios", "pruebas") or ""))
ok("…y con «sí» los borra", "Borrados 2" in (acciones.procesar("sí", "pruebas") or "") and not rec.proximos())

# --- El tiempo (Open-Meteo simulado)
FALSO = {"current": {"temperature_2m": 21.4, "weather_code": 1},
         "daily": {"weather_code": [3, 61, 0], "temperature_2m_max": [24.2, 18.0, 25.0],
                   "temperature_2m_min": [11.1, 9.0, 12.0], "precipitation_probability_max": [10, 80, 0]}}
tiempo.lugar = lambda ciudad=None: {"nombre": ciudad or "Ciudad de Prueba", "lat": 0, "lon": 0}
tiempo._get = lambda url, params: FALSO
r = acciones.procesar("¿Qué tiempo hace?", "pruebas")
ok("tiempo de hoy", r and "21 grados" in r and "entre 11 y 24" in r, r)
r = acciones.procesar("¿Va a llover mañana?", "pruebas")
ok("lluvia mañana", r and "probablemente llueva" in r and "80" in r, r)
r = acciones.procesar("¿Qué tiempo hará pasado mañana en Valparaíso?", "pruebas")
ok("ciudad de la frase (con tildes)", r and "Valparaíso" in r and "Pasado mañana" in r, r)
ok("«cuánto tiempo» no es el clima", acciones.procesar("¿Cuánto tiempo falta para Navidad?", "pruebas") is None)

# --- Futbol (football-data.org simulado)
ok("sin clave: explica cómo conseguirla", "football-data.org" in (acciones.procesar("¿Cuándo juega el Barça?", "pruebas") or ""))
futbol.configurado = lambda: True
futbol.equipos = lambda: {"barcelona": {"id": 81, "nombre": "Barça"}, "real madrid": {"id": 86, "nombre": "Real Madrid"}}
inicio = (datetime.now() + timedelta(days=3)).replace(hour=17, minute=0, second=0, microsecond=0)
utc = inicio.astimezone().astimezone(tz=None).astimezone(__import__("datetime").timezone.utc)
futbol._api = lambda ruta: {"matches": [{"utcDate": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "homeTeam": {"id": 81, "shortName": "Barça"},
                                         "awayTeam": {"id": 86, "shortName": "Real Madrid"},
                                         "competition": {"name": "Primera Division"}}]}
r = acciones.procesar("Oye Nebulous, ¿cuándo juega el Barça?", "pruebas")
ok("próximo partido + ofrece recordar", r and "17:00" in r and "Real Madrid" in r and "media hora antes" in r, r)
r = acciones.procesar("sí", "pruebas")
ok("«sí» crea el recordatorio 30 min antes", r and "16:30" in r and rec.proximos()[0]["mensaje"].startswith("Partido"), r)
ok("«próximo partido del Madrid»", "Real Madrid" in (acciones.procesar("próximo partido del Madrid", "pruebas") or ""))
acciones.procesar("no", "pruebas")

# --- Busqueda en internet (Ollama web_search simulado + "modelo local" simulado)
import busqueda  # noqa: E402

os.environ["OJ_BUSQUEDA"] = str(tmp / "busqueda.dpapi")
busqueda.CLAVE = tmp / "busqueda.dpapi"
r = acciones.procesar("Busca en internet quién ganó el último Gran Premio", "pruebas")
ok("sin clave: «busca» sigue abriendo el navegador", r and r.startswith("Buscando"), r)
busqueda.configurado = lambda: True
busqueda.buscar = lambda q, n=5: [{"title": "Verstappen gana en Abu Dabi", "url": "https://www.marca.com/f1/x",
                                    "content": "Max Verstappen ganó el Gran Premio de Abu Dabi..."},
                                   {"title": "Resumen", "url": "https://as.com/y", "content": "..."}]
visto = {}
llm = lambda msgs: (visto.update(m=msgs), "Max Verstappen ganó el último Gran Premio, en Abu Dabi.")[1]  # noqa: E731
r = acciones.procesar("Busca en internet quién ganó el último Gran Premio", "pruebas", llm=llm)
ok("busca → resumen del modelo local + fuentes", r and "Verstappen" in r and "marca.com" in r and "as.com" in r, r)
ok("el prompt obliga a usar SOLO los resultados", "SOLO" in visto["m"][0]["content"] and "marca.com" in visto["m"][1]["content"])
r = acciones.procesar("Últimas noticias de SpaceX", "pruebas", llm=llm)
ok("«últimas noticias de…»", r and "Fuente" in r, r)
r = acciones.procesar("averigua cuándo sale GTA 6", "pruebas", llm=lambda m: None)
ok("sin modelo (modo gaming): usa el primer resultado", r and "Verstappen gana" in r, r)
ok("«busca … en YouTube» no es búsqueda web", "YouTube" in (acciones.procesar("Busca en YouTube tutorial de Python", "pruebas") or ""))
def _falla(q, n=5):
    raise busqueda.BusquedaError("se acabó el cupo gratuito de búsquedas de Ollama")
busqueda.buscar = _falla
r = acciones.procesar("busca en internet el precio del dólar", "pruebas", llm=llm)
ok("cupo agotado: lo dice claro, sin cobrar", r and "cupo gratuito" in r, r)

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallos'}.")
sys.exit(1 if fallos else 0)
