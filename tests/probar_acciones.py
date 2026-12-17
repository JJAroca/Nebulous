"""Pruebas de acciones.py en MODO SIMULADO: no pulsa teclas, no abre apps ni toca luces o Spotify.

Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_acciones.py
Sale con codigo 1 si algun caso falla. No escribe en el registro real (auditoria temporal).
"""
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="nebulous-pruebas-"))
os.environ["OJ_ACCIONES_SIMULAR"] = "1"
os.environ["OJ_CONTACTOS"] = str(tmp / "contactos.dpapi")
os.environ["OJ_SPOTIFY"] = str(tmp / "spotify.dpapi")
os.environ["OJ_TAVILY"] = str(tmp / "tavily.dpapi")
os.environ["OJ_BUSQUEDAS"] = str(tmp / "busquedas.json")
(tmp / "nebulous.toml").write_text('[asistente]\nnombre = "Nebulous"\nvariantes_extra = ["jarvis"]\n'
                                   '[luces]\ndireccion = "00:00:00:00:00:00"\n', encoding="utf-8")
os.environ["NEBULOUS_CONFIG"] = str(tmp / "nebulous.toml")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))

import acciones  # noqa: E402
import contactos  # noqa: E402

acciones.AUDITORIA = tmp / "auditoria.jsonl"
contactos.guardar({"mama": "56900000001", "juan pablo": "56900000002", "juan": "56900000003"})
GAMING = lambda accion: {"ok": True}  # noqa: E731
MODELO = None  # la frase debe ir al modelo (no es una orden)

# (frase, texto que debe aparecer en la respuesta | MODELO)
CASOS = [
    # nombre del asistente y saludo
    ("Hola Nebulous, pausa la música.", "Hecho"), ("Nebulus, abre Discord", "Abriendo Discord"),
    ("Jarvis, siguiente canción", "Siguiente"),  # nombre anterior (variantes_extra)
    ("Hola Nebulous", MODELO),
    # multimedia y volumen
    ("Volumen al 30", "30 por ciento"), ("Pon el volumen en cincuenta", "50 por ciento"),
    ("Volumen al máximo", "100 por ciento"), ("Configura el audio al 40", "40 por ciento"),
    ("Baja el audio", "Volumen abajo"), ("Sube un poco el sonido del PC", "Volumen arriba"),
    ("Silencia el audio", "Hecho"), ("¿Qué es el volumen de un cubo?", MODELO),
    # luces
    ("Enciende las luces de la habitación porfavor", "Luces encendidas"), ("Apaga los leds", "Luces apagadas"),
    ("Luces rojas", "rojo"), ("Pon las luces de la habitación en azul", "azul"), ("Luces en cálido", "cálido"),
    ("Brillo al 50", "50 por ciento"), ("Baja un poco las luces", "tenues"), ("Cambia las luces de color", "De qué color"),
    ("las luces led", "Qué hago con las luces"), ("¿Cómo funcionan las luces LED?", MODELO),
    # Spotify (simulado)
    ("Pon Bohemian Rhapsody", "bohemian rhapsody"), ("Pon música de Queen", "musica de queen"),
    ("Pon Despacito en Spotify", "despacito"), ("¿Qué canción está sonando?", "Spotify"),
    ("Pon rojo de Taylor Swift", "rojo de taylor swift"),
    # web y ventanas
    ("Pon lofi para estudiar en YouTube", "YouTube"), ("Busca recetas de pizza", "recetas de pizza"),
    ("Minimiza todo", "minimizadas"), ("Haz una captura de pantalla", "Captura"),
    # apps y confirmaciones
    ("Abre regedit", "no está en mi lista"), ("Cierra Steam", "¿Cierro Steam?"), ("sí", "Steam cerrado"),
    ("Cierra OBS", "le preguntará"), ("no", "Cancelado"),
    ("cierra discord", "¿Cierro Discord?"), ("¿Qué hora es?", MODELO), ("sí", MODELO),  # el «sí» ya no vale
    ("Activa el modo gaming", "¿Activo el modo gaming?"), ("confirmo", "simulado"),
    # juegos (sin depender de lo instalado en cada PC)
    ("Juega a unjuegoqueno existe", "No encuentro"), ("cierra el juego", "No veo ningún juego abierto"),
    # WhatsApp (contactos de prueba)
    ("Hola Nebulous. Dile hola mamá en WhatsApp.", "«Hola»"),
    ("Dile a mamá que llego en 10 minutos, ¡no te preocupes!", "«Llego en 10 minutos, ¡no te preocupes!»"),
    ("Mándale un mensaje a Juan Pablo diciendo nos vemos a las 8.", "juan pablo"),
    ("Dile a juan que mamá llega mañana", "«Mamá llega mañana»"),
    ("Escríbele a mi mamá en wsp: te quiero mucho", "«Te quiero mucho»"),
    ("Envía un mensaje por WhatsApp a Pedro que hola", "No encuentro ese contacto"),
    ("dile a docker que es un contenedor", MODELO),
    # preguntas normales
    ("¿Qué es Docker?", MODELO), ("Explícame cómo poner un temporizador", MODELO), ("¿Por qué el cielo es azul?", MODELO),
]

fallos = 0
for frase, esperado in CASOS:
    r = acciones.procesar(frase, "pruebas", gaming=GAMING)
    ok = (r is None) if esperado is MODELO else (r is not None and esperado.lower() in r.lower())
    fallos += not ok
    print(f"{'OK ' if ok else 'MAL'} {frase!r:58} -> {r if r is not None else '(modelo)'}")

print(f"\n{len(CASOS) - fallos}/{len(CASOS)} casos correctos.")
sys.exit(1 if fallos else 0)
