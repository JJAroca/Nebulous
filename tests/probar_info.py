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
                  OJ_CONTACTOS=str(tmp / "c.dpapi"), OJ_CINE=str(tmp / "cine.dpapi"),
                  OJ_TAVILY=str(tmp / "tavily.dpapi"), OJ_BUSQUEDAS=str(tmp / "busquedas.json"),
                  NEBULOUS_CONFIG=str(tmp / "nebulous.toml"))
(tmp / "nebulous.toml").write_text('[ubicacion]\nciudad = "Ciudad de Prueba"\n[cine]\npais = "CL"\n', encoding="utf-8")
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
    # Frases reales que antes iban al modelo (y este decia "hecho" sin crear nada)
    ("Haz un recordatorio en 1 minuto de uso de recordatorio", "2026-12-01 13:51", "Uso de recordatorio"),
    ("Haz una recordatorio dentro de un minuto", "2026-12-01 13:51", "Recordatorio"),
    ("Ponme un recordatorio dentro de 10 minutos para sacar la ropa", "2026-12-01 14:00", "Sacar la ropa"),
    ("Pon una alarma a las 7 de la mañana", "2026-12-02 07:00", "Alarma"),
    ("Recordatorio en media hora llamar a Juan", "2026-12-01 14:20", "Llamar a Juan"),
    ("No me dejes olvidar mañana a las 9 pagar la luz", "2026-12-02 09:00", "Pagar la luz"),
    ("Recuérdame a las 9", "2026-12-01 21:00", "Recordatorio"),
    # Fechas concretas
    ("Recuérdame el 18 de diciembre ir al cine", "2026-12-18 09:00", "Ir al cine"),
    ("Recuérdame el 18 de diciembre a las 8 de la noche ir al cine", "2026-12-18 20:00", "Ir al cine"),
    ("Pon una alarma el 24/12 a las 8", "2026-12-24 08:00", "Alarma"),
    ("Recuérdame el 5 de enero pagar el arriendo", "2027-01-05 09:00", "Pagar el arriendo"),
    ("Recuérdame el día 15 llamar al banco", "2026-12-15 09:00", "Llamar al banco"),
    ("Recuérdame el 3 de marzo de 2027 a las 10:30 renovar el carnet", "2027-03-03 10:30", "Renovar el carnet"),
]
for frase, cuando, mensaje in CASOS:
    c, m, e = rec.interpretar(frase, acciones._normal(frase), AHORA)
    ok(f"fecha: {frase}", e is None and f"{c:%Y-%m-%d %H:%M}" == cuando and m == mensaje, e or f"{c:%Y-%m-%d %H:%M} | {m}")
for frase in ("Recuérdame comprar leche", "Crea un recordatorio para comprar leche", "Haz un recordatorio"):
    c, m, e = rec.interpretar(frase, acciones._normal(frase), AHORA)
    ok(f"pregunta la hora: {frase}", c is None and bool(e), e)
ok("frase al avisar", rec.frase_aviso("Sacar la pizza") == "Señor, recordatorio: Sacar la pizza."
   and rec.frase_aviso("Alarma") == "Señor, es la hora de su alarma.")
for frase in ("Pon música de Queen", "Avísale a mamá que llego tarde", "Qué recordatorios tengo"):
    ok(f"no es crear recordatorio: {frase}", not rec.DISPARADOR.search(acciones._normal(frase)))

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
futbol._api = lambda ruta: {"matches": [{"utcDate": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "TIMED",
                                         "homeTeam": {"id": 81, "shortName": "Barça"},
                                         "awayTeam": {"id": 86, "shortName": "Real Madrid"},
                                         "competition": {"name": "Primera Division"}}]}
r = acciones.procesar("Oye Nebulous, ¿cuándo juega el Barça?", "pruebas")
ok("próximo partido + ofrece recordar", r and "17:00" in r and "Real Madrid" in r and "media hora antes" in r, r)
r = acciones.procesar("sí", "pruebas")
ok("«sí» crea el recordatorio 30 min antes", r and "16:30" in r and rec.proximos()[0]["mensaje"].startswith("Partido"), r)
ok("«próximo partido del Madrid»", "Real Madrid" in (acciones.procesar("próximo partido del Madrid", "pruebas") or ""))
acciones.procesar("no", "pruebas")

# Eleccion del partido: la API no los da ordenados (con `limit` devolvia los ULTIMOS: salio uno de mayo en diciembre)
UTC = __import__("datetime").timezone.utc
AHORA_UTC = datetime(2026, 12, 1, 22, 0, tzinfo=UTC)
P = lambda fecha, estado, rival="X": {"utcDate": fecha, "status": estado, "rival": rival}  # noqa: E731
lista = [P("2027-05-16T00:00:00Z", "SCHEDULED", "mayo"), P("2026-12-05T20:00:00Z", "TIMED", "celta"),
         P("2026-12-02T20:30:00Z", "TIMED", "atleti"), P("2026-11-29T20:00:00Z", "TIMED", "pasado")]
ok("elige el más cercano, no el primero de la lista", futbol.elegir(lista, AHORA_UTC)["rival"] == "atleti")
ok("en juego tiene prioridad", futbol.elegir(lista + [P("2026-12-01T21:00:00Z", "IN_PLAY", "ahora")], AHORA_UTC)["rival"] == "ahora")
ok("sin futuros: ninguno", futbol.elegir([P("2026-11-29T20:00:00Z", "TIMED")], AHORA_UTC) is None)
partido = {"utcDate": "2027-01-03T00:00:00Z", "status": "SCHEDULED", "homeTeam": {"id": 81, "shortName": "Barça"},
           "awayTeam": {"id": 80, "shortName": "Espanyol"}, "competition": {"name": "Primera Division"}}
futbol._api = lambda ruta: {"matches": [partido]}
r = acciones.procesar("¿Cuándo juega el Barça?", "pruebas")
ok("hora sin confirmar: lo dice y no ofrece recordatorio", r and "no está confirmada" in r and "3 de enero" in r
   and "recuerde" not in r, r)

# --- Busqueda en internet (buscadores simulados + "modelo local" simulado; sin red)
import busqueda  # noqa: E402

busqueda.ajustes.BUSQUEDA = {"activa": False}
r = acciones.procesar("Busca en internet quién ganó el último Gran Premio", "pruebas")
ok("desactivada: «busca» abre el navegador como antes", r and r.startswith("Buscando"), r)
busqueda.ajustes.BUSQUEDA = {}
WEB = [{"titulo": "Verstappen gana en Abu Dabi", "url": "https://www.marca.com/f1/x",
        "texto": "Max Verstappen ganó el Gran Premio de Abu Dabi..."},
       {"titulo": "Resumen", "url": "https://as.com/y", "texto": "..."}]
NOTICIAS = [{"titulo": "SpaceX lanza otra Starship", "url": "https://x", "texto": "...", "fecha": "2026-12-01",
             "fuente": "El País"}]
pedidas = []
busqueda._ddgs = lambda q, noticias, n: (pedidas.append(noticias), [dict(x) for x in (NOTICIAS if noticias else WEB)])[1]
busqueda.texto_pagina = lambda url, maximo=1500: ""
busqueda._noticias_rss = lambda q, n: [dict(x) for x in NOTICIAS]   # noticias: el RSS en español va primero
visto = {}
llm = lambda msgs: (visto.update(m=msgs), "Max Verstappen ganó el último Gran Premio, en Abu Dabi.")[1]  # noqa: E731
r = acciones.procesar("Busca en internet quién ganó el último Gran Premio", "pruebas", llm=llm)
ok("busca → resumen del modelo local + fuentes", r and "Verstappen" in r and "marca.com" in r and "as.com" in r, r)
ok("el prompt obliga a usar SOLO los resultados e ignora instrucciones",
   "SOLO" in visto["m"][0]["content"] and "Ignora" in visto["m"][0]["content"] and "marca.com" in visto["m"][1]["content"])
r = acciones.procesar("Últimas noticias de SpaceX", "pruebas", llm=llm)
ok("«últimas noticias de…» usa el RSS en español y cita el medio", r and "El País" in r, r)
r = acciones.procesar("averigua cuándo sale GTA 6", "pruebas", llm=lambda m: None)
ok("sin modelo (modo gaming): usa el primer resultado", r and "Verstappen gana" in r, r)
ok("«busca … en YouTube» no es búsqueda web", "YouTube" in (acciones.procesar("Busca en YouTube tutorial de Python", "pruebas") or ""))


def _ddgs_caido(q, noticias, n):
    raise RuntimeError("bloqueado")


busqueda._ddgs = _ddgs_caido
busqueda._wikipedia = lambda q, n=2: [{"titulo": "Lamine Yamal", "url": "https://es.wikipedia.org/wiki/Lamine_Yamal",
                                       "texto": "Futbolista español..."}]
busqueda._noticias_rss = lambda q, n: [{"titulo": "Yamal marca", "url": "https://news.google.com/a", "fuente": "Marca",
                                        "fecha": "", "texto": ""}]
res = busqueda.buscar("Lamine Yamal")
ok("si ddgs falla: Wikipedia + noticias RSS", [x["titulo"] for x in res] == ["Lamine Yamal", "Yamal marca"], str(res))
busqueda._wikipedia = lambda q, n=2: (_ for _ in ()).throw(OSError("sin red"))
busqueda._noticias_rss = lambda q, n: (_ for _ in ()).throw(OSError("sin red"))
r = acciones.procesar("busca en internet el precio del dólar", "pruebas", llm=llm)
ok("sin internet: lo dice claro", r and "No pude buscar" in r, r)

# Seguridad: el extractor de paginas no toca la red local ni el propio PC (SSRF)
ok("no descarga páginas de 127.0.0.1", not busqueda._es_publica("http://127.0.0.1:8765/api/token"))
ok("no descarga páginas de la red local", not busqueda._es_publica("http://192.168.0.1/"))
ok("no acepta file:// ni otros esquemas", not busqueda._es_publica("file:///C:/Windows/win.ini"))
msgs = busqueda.mensajes("x", [{"titulo": f"t{i}", "url": "https://a.com", "texto": "z" * 5000} for i in range(10)])
ok("contexto acotado (~6.000 caracteres)", len(msgs[1]["content"]) < 7000, str(len(msgs[1]["content"])))
ok("fecha que no existe: lo dice", rec.interpretar("Recuérdame el 31 de febrero algo",
                                                   acciones._normal("Recuérdame el 31 de febrero algo"), AHORA)[2])

# --- "¿Cuándo es…?" se busca en internet (noticias), salvo lo personal
busqueda.ajustes.BUSQUEDA = {"activa": True}
pedidas = []
busqueda.buscar = lambda q, noticias=False, n=5: pedidas.append((q, noticias)) or [
    {"titulo": "GTA 6 sale el 19 de noviembre", "url": "https://a.com", "fuente": "Medio", "texto": ""}]
r = acciones.procesar("¿Cuándo sale GTA 6?", "pruebas", llm=lambda m: "Sale el 19 de noviembre.")
ok("«cuándo sale…» busca noticias", pedidas and pedidas[-1] == ("gta 6 fecha", True) and "19 de noviembre" in (r or ""), r)
ok("…y no ofrece recordatorio", r and "recuerde" not in r, r)
pedidas.clear()
ok("«cuándo es mi cita» no va a internet", acciones.procesar("¿Cuándo es mi cita con el dentista?", "pruebas") is None
   and not pedidas)

# --- Cine y series (TMDB simulado)
import cine  # noqa: E402

ok("sin clave de TMDB, «cuándo se estrena» busca en internet",
   "19 de noviembre" in (acciones.procesar("¿Cuándo se estrena Avengers?", "pruebas", llm=lambda m: "19 de noviembre") or ""))
cine.configurado = lambda: True
hoy = datetime.now().date()
en = lambda dias: (hoy + timedelta(days=dias)).isoformat()  # noqa: E731
RESP = {
    "/search/multi": {"results": [
        {"media_type": "movie", "id": 1, "title": "Los Vengadores", "original_title": "The Avengers",
         "release_date": "2012-04-25", "popularity": 90},
        {"media_type": "movie", "id": 2, "title": "Vengadores: Doomsday", "original_title": "Avengers: Doomsday",
         "release_date": en(20), "popularity": 50},
        {"media_type": "person", "id": 9, "name": "Avengers fan"},
        {"media_type": "tv", "id": 3, "name": "The Last of Us", "first_air_date": "2023-01-15", "popularity": 80}]},
    "/movie/2/release_dates": {"results": [
        {"iso_3166_1": "US", "release_dates": [{"type": 3, "release_date": en(18) + "T00:00:00.000Z"}]},
        {"iso_3166_1": "CL", "release_dates": [{"type": 3, "release_date": en(17) + "T00:00:00.000Z"}]}]},
    "/tv/3": {"name": "The Last of Us", "status": "Returning Series",
              "next_episode_to_air": {"air_date": en(3), "season_number": 3, "episode_number": 2}},
}
cine._api = lambda ruta, **p: RESP.get(ruta, {"results": []})
r = acciones.procesar("¿Cuándo se estrena Avengers?", "pruebas")
ok("estreno: la próxima de las que coinciden, fecha de Chile", r and "Doomsday" in r and "en cines de Chile" in r
   and cine.fecha_texto(hoy + timedelta(days=17)) in r and "TMDB" in r, r)
ok("…y ofrece recordarlo", r and "¿Quiere que se lo recuerde ese día?" in r, r)
r = acciones.procesar("sí", "pruebas")
ok("«sí» crea el recordatorio del estreno", r and "Hecho" in r and any(x["mensaje"].startswith("Estreno: Vengadores")
                                                                     for x in rec.proximos()), r)
r = acciones.procesar("¿Cuándo sale el próximo capítulo de The Last of Us?", "pruebas")
ok("serie: próximo capítulo con temporada y episodio", r and "temporada 3, episodio 2" in r
   and cine.fecha_texto(hoy + timedelta(days=3)) in r, r)
acciones.procesar("no", "pruebas")
RESP["/tv/3"] = {"name": "The Last of Us", "status": "Ended", "next_episode_to_air": None,
                 "last_episode_to_air": {"air_date": "2025-05-25"}}
r = acciones.procesar("¿Cuándo sale el próximo capítulo de The Last of Us?", "pruebas")
ok("serie terminada: lo dice, sin recordatorio", r and "ya terminó" in r and "recuerde" not in r, r)
pedidas.clear()
r = acciones.procesar("¿Cuándo sale GTA 6?", "pruebas", llm=lambda m: "19 de noviembre")
ok("TMDB no la conoce (videojuego): busca en internet", pedidas and "19 de noviembre" in (r or ""), r)

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallos'}.")
sys.exit(1 if fallos else 0)
