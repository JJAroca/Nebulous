"""Contactos de WhatsApp permitidos para el asistente, cifrados con DPAPI (tu usuario de Windows).

Solo tu cuenta de Windows en este PC puede descifrar el archivo; copiado a otro equipo o a otra
cuenta no sirve. Solo biblioteca estandar.

Uso (en PowerShell):
    python contactos.py agregar      # pide alias y numero (no quedan en el historial de la consola)
    python contactos.py listar       # muestra alias y numero enmascarado
    python contactos.py quitar mama
"""
from __future__ import annotations

import ctypes
import getpass
import json
import os
import re
import sys
import unicodedata
from ctypes import wintypes
from pathlib import Path

ARCHIVO = Path(os.environ.get("OJ_CONTACTOS") or Path(os.environ["USERPROFILE"]) / ".openjarvis" / "contactos.dpapi")
_ENTROPIA = b"OpenJarvis-contactos-v1"  # NO cambiar: con ella estan cifrados contactos y Spotify


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(datos: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(datos, len(datos))
    return _Blob(len(datos), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _dpapi(datos: bytes, cifrar: bool) -> bytes:
    entrada, entropia, salida = _blob(datos), _blob(_ENTROPIA), _Blob()
    f = ctypes.windll.crypt32.CryptProtectData if cifrar else ctypes.windll.crypt32.CryptUnprotectData
    args = (ctypes.byref(entrada), "OpenJarvis contactos" if cifrar else None, ctypes.byref(entropia),
            None, None, 0x1, ctypes.byref(salida))  # 0x1 = CRYPTPROTECT_UI_FORBIDDEN
    if not f(*args):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(salida.pbData, salida.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(salida.pbData)


def _clave(alias: str) -> str:
    t = "".join(unicodedata.normalize("NFD", c)[0] for c in alias.lower().strip())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", "", t)).strip()


def cargar() -> dict[str, str]:
    if not ARCHIVO.exists():
        return {}
    return json.loads(_dpapi(ARCHIVO.read_bytes(), cifrar=False).decode("utf-8"))


def guardar(contactos: dict[str, str]) -> None:
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVO.write_bytes(_dpapi(json.dumps(contactos).encode("utf-8"), cifrar=True))


def buscar(alias: str) -> str | None:
    return cargar().get(_clave(alias))


def _mascara(numero: str) -> str:
    return f"+{numero[:-4][:3]}{'*' * max(len(numero) - 7, 0)}{numero[-4:]}"


def main() -> None:
    orden = sys.argv[1] if len(sys.argv) > 1 else "listar"
    contactos = cargar()
    if orden == "agregar":
        alias = _clave(input("Alias (como se lo dirás al asistente, ej. mama): "))
        if not alias or len(alias.split()) > 2:
            raise SystemExit("Alias vacío o de más de dos palabras.")
        numero = re.sub(r"\D", "", getpass.getpass("Número con código de país, ej. 56912345678 (no se ve al escribir): "))
        if not 8 <= len(numero) <= 15:
            raise SystemExit("Número no válido: deben ser de 8 a 15 dígitos con el código de país.")
        contactos[alias] = numero
        guardar(contactos)
        print(f"Guardado: {alias} -> {_mascara(numero)}  (cifrado en {ARCHIVO})")
    elif orden == "quitar" and len(sys.argv) > 2:
        alias = _clave(" ".join(sys.argv[2:]))
        print("Quitado." if contactos.pop(alias, None) else "No existe ese alias.")
        guardar(contactos)
    elif orden == "listar":
        if not contactos:
            print("Sin contactos. Agrega uno con: python contactos.py agregar")
        for alias, numero in sorted(contactos.items()):
            print(f"  {alias:<15} {_mascara(numero)}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
