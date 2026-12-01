"""Luces LED por Bluetooth LE (controlador MELK/ELK-BLEDOM, el mismo que usa LotusLamp X).

* Conexion directa desde el PC (adaptador Bluetooth): no pasa por internet ni por el telefono.
* La conexion se mantiene abierta mientras se usa y se suelta tras 2 min sin ordenes, para que
  LotusLamp X pueda volver a conectarse (el controlador solo acepta una conexion a la vez).
* Solo escribe en la caracteristica de color/encendido (fff3). Protocolo ELK verificado a mano
  2026-11-30: encender, apagar, color RGB y brillo.
"""
from __future__ import annotations

import asyncio
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajustes  # noqa: E402  [luces] direccion / nombre en nebulous.toml

CARACTERISTICA = "0000fff3-0000-1000-8000-00805f9b34fb"
NOMBRES_CONTROLADOR = ("ELK-", "MELK", "BLEDOM", "LEDDMX", "DUOCO")  # familia ELK-BLEDOM (LotusLamp X, duoCo...)
SOLTAR_TRAS_S = 120

COLORES = {
    "rojo": (255, 0, 0), "verde": (0, 255, 0), "azul": (0, 0, 255), "blanco": (255, 255, 255),
    "amarillo": (255, 180, 0), "naranja": (255, 70, 0), "morado": (140, 0, 255), "violeta": (140, 0, 255),
    "lila": (180, 80, 255), "rosa": (255, 40, 120), "rosado": (255, 40, 120), "celeste": (0, 180, 255),
    "cian": (0, 255, 255), "turquesa": (0, 255, 160), "calido": (255, 120, 30), "fucsia": (255, 0, 160),
}


class LucesError(Exception):
    pass


def _cfg() -> dict:
    if not ajustes.LUCES.get("direccion"):
        raise LucesError("no hay controlador configurado: ejecuta 'python puente\\luces.py buscar' y pon la "
                         "direccion en [luces] de nebulous.toml")
    return ajustes.LUCES


async def _buscar(segundos: float = 12.0) -> list[tuple[str, str, int]]:
    """Escaneo pasivo (no se conecta a nada): (nombre, direccion, rssi) de posibles controladores."""
    from bleak import BleakScanner

    vistos = await BleakScanner.discover(timeout=segundos, return_adv=True)
    res = []
    for direccion, (disp, adv) in vistos.items():
        nombre = adv.local_name or disp.name or ""
        if nombre.upper().startswith(NOMBRES_CONTROLADOR) or "fff0" in " ".join(adv.service_uuids):
            res.append((nombre or "(sin nombre)", direccion, adv.rssi))
    return sorted(res, key=lambda r: -r[2])


# ---------------------------------------------------------------- comandos (protocolo ELK)
def cmd_encender() -> bytes:
    return bytes.fromhex("7e0004f00001ff00ef")


def cmd_apagar() -> bytes:
    return bytes.fromhex("7e0004000000ff00ef")


def cmd_color(r: int, g: int, b: int) -> bytes:
    return bytes([0x7E, 0x00, 0x05, 0x03, r, g, b, 0x00, 0xEF])


def cmd_brillo(pct: int) -> bytes:
    return bytes([0x7E, 0x00, 0x01, max(1, min(100, pct)), 0x00, 0x00, 0x00, 0x00, 0xEF])


# ---------------------------------------------------------------- conexion persistente
class _Conexion:
    """Un hilo con su propio bucle asyncio y un cliente BLE que se reutiliza entre ordenes."""

    def __init__(self) -> None:
        self.bucle = asyncio.new_event_loop()
        self.cliente = None
        self.ultimo = 0.0
        threading.Thread(target=self.bucle.run_forever, name="luces-ble", daemon=True).start()
        asyncio.run_coroutine_threadsafe(self._vigilar(), self.bucle)

    async def _asegurar(self):
        from bleak import BleakClient

        if self.cliente is None or not self.cliente.is_connected:
            self.cliente = BleakClient(_cfg()["direccion"], timeout=15.0)
            await self.cliente.connect()
        return self.cliente

    async def _enviar(self, tramas: list[bytes]) -> None:
        for intento in (1, 2):  # si la conexion se cayo, un reintento con conexion nueva
            try:
                c = await self._asegurar()
                for t in tramas:
                    await c.write_gatt_char(CARACTERISTICA, t, response=False)
                    await asyncio.sleep(0.05)
                self.ultimo = time.time()
                return
            except Exception as exc:  # noqa: BLE001
                self.cliente = None
                if intento == 2:
                    raise LucesError(str(exc) or exc.__class__.__name__) from None

    async def _vigilar(self) -> None:
        while True:
            await asyncio.sleep(15)
            if self.cliente and self.cliente.is_connected and time.time() - self.ultimo > SOLTAR_TRAS_S:
                await self.cliente.disconnect()  # libera el controlador para LotusLamp X
                self.cliente = None

    def enviar(self, tramas: list[bytes]) -> None:
        fut = asyncio.run_coroutine_threadsafe(self._enviar(tramas), self.bucle)
        fut.result(timeout=40)


_con: _Conexion | None = None
_lock = threading.Lock()
# Ultimo estado ENVIADO (el controlador no informa del suyo): lo muestra el panel. None = desconocido.
_estado = {"brillo": 100, "encendidas": None, "color": None}


def estado() -> dict:
    """Estado conocido de las luces para el panel (sin conectarse por Bluetooth)."""
    return {"configuradas": bool(ajustes.LUCES.get("direccion")), **_estado,
            "rgb": COLORES.get(_estado["color"]) if _estado["color"] else None}


def enviar(tramas: list[bytes]) -> None:
    global _con
    with _lock:
        if _con is None:
            _con = _Conexion()
        _con.enviar(tramas)


# ---------------------------------------------------------------- acciones de alto nivel
def encender() -> None:
    enviar([cmd_encender()])
    _estado["encendidas"] = True


def apagar() -> None:
    enviar([cmd_apagar()])
    _estado["encendidas"] = False


def color(nombre: str) -> None:
    enviar([cmd_encender(), cmd_color(*COLORES[nombre])])
    _estado.update(encendidas=True, color=nombre)


def brillo(pct: int) -> int:
    pct = max(1, min(100, pct))
    enviar([cmd_encender(), cmd_brillo(pct)])
    _estado.update(brillo=pct, encendidas=True)
    return pct


def brillo_relativo(delta: int) -> int:
    return brillo(_estado["brillo"] + delta)


if __name__ == "__main__":
    orden = sys.argv[1] if len(sys.argv) > 1 else "buscar"
    if orden == "buscar":
        print("Buscando controladores LED por Bluetooth (12 s)...")
        hallados = asyncio.run(_buscar())
        for nombre, direccion, rssi in hallados:
            print(f"  {nombre:24} {direccion}   señal {rssi} dBm")
        if hallados:
            print(f'\nPonlo en nebulous.toml:\n[luces]\ndireccion = "{hallados[0][1]}"\nnombre = "{hallados[0][0]}"')
        else:
            print("No encontré ninguno. ¿Está encendido y cerca? Cierra la app del móvil (solo admite una conexión).")
    else:
        t0 = time.time()
        {"encender": encender, "apagar": apagar}.get(orden, lambda: color(orden))()
        print(f"{orden}: {time.time() - t0:.1f} s")
