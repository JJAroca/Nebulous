"""Pruebas de puente/satelites.py (registro de dispositivos que hablan con el puente). Usa un archivo temporal.

Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_satelites.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="nebulous-sat-"))
os.environ["OJ_SATELITES"] = str(tmp / "satelites.json")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))
import satelites  # noqa: E402

fallos = 0


def comprobar(nombre: str, ok: bool) -> None:
    global fallos
    fallos += not ok
    print(f"{'OK ' if ok else 'MAL'} {nombre}")


# Via: Tailscale (100.64.0.0/10) = fuera de casa; el resto, en casa
comprobar("via Tailscale", satelites.via("100.101.5.7") == "fuera")
comprobar("via LAN", satelites.via("192.168.1.40") == "casa")
comprobar("via IP invalida", satelites.via("no-es-ip") == "casa")

# Nombre por programa cuando se usa el token principal
comprobar("cliente Termux", satelites._cliente("Python-urllib/3.12") == "Nodo Termux")
comprobar("cliente curl", satelites._cliente("curl/8.5") == "Nodo Termux")
comprobar("cliente Android", satelites._cliente("Mozilla/5.0 (Linux; Android 14)") == "Navegador Android")

vinculados = {"A56": {"creado": "2026-11-01"}, "Tablet": {"creado": "2026-11-02"}}
satelites.registrar("A56", "100.101.5.7", "Mozilla/5.0 (Linux; Android 14)")
satelites.registrar(None, "192.168.1.40", "Python-urllib/3.12")
lista = satelites.lista(vinculados)
nombres = [s["nombre"] for s in lista]
comprobar("aparecen los que hablaron", "A56" in nombres and "Nodo Termux" in nombres)
comprobar("vinculado sin contacto aparece", "Tablet" in nombres)
a56 = next(s for s in lista if s["nombre"] == "A56")
comprobar("A56 en linea y fuera", a56["en_linea"] and a56["via"] == "fuera" and a56["hace_s"] == 0)
comprobar("los conectados van primero", lista[-1]["nombre"] == "Tablet" and lista[-1]["hace_s"] is None)

# Persistencia (una escritura por minuto y dispositivo)
guardado = json.loads((tmp / "satelites.json").read_text(encoding="utf-8"))
comprobar("se guarda en disco", "A56" in guardado)

# Desconectado tras EN_LINEA_S
satelites._contactos["A56"]["ts"] -= 600
a56 = next(s for s in satelites.lista(vinculados) if s["nombre"] == "A56")
comprobar("desconectado tras 10 min", not a56["en_linea"] and a56["hace_s"] >= 600)

# Revocado: deja de aparecer aunque haya hablado
comprobar("revocado no aparece", "A56" not in [s["nombre"] for s in satelites.lista({"Tablet": {}})])
satelites.olvidar("A56")
comprobar("olvidar lo borra", "A56" not in satelites._contactos)

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallo(s)'}")
sys.exit(1 if fallos else 0)
