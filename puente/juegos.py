"""Indice de juegos INSTALADOS (Steam, Epic y lanzadores) para "juega X" / "abre X".

Solo lee los manifiestos de Steam/Epic: no hay rutas ni comandos libres. Cada juego se abre con la URL
oficial de su tienda (steam://rungameid/..., com.epicgames.launcher://apps/...) o su AppID de Windows.
Se relee cada 10 min, asi un juego nuevo aparece solo.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import time
import unicodedata
from pathlib import Path

STEAM = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
EPIC = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
# Lanzadores fuera de Steam/Epic (AppID de Get-StartApps; Roblox se busca porque su ruta cambia con cada version).
LANZADORES = {
    "Minecraft": ("appid", "Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"),
    "Lunar Client": ("appid", "com.moonsworth.client"),
}


def _roblox() -> dict[str, tuple[str, str]]:
    """RobloxPlayerBeta.exe de la version mas reciente (la carpeta cambia con cada actualizacion)."""
    exes = sorted((Path(os.environ["LOCALAPPDATA"]) / "Roblox" / "Versions").glob("*/RobloxPlayerBeta.exe"),
                  key=lambda p: p.stat().st_mtime)
    return {"Roblox": ("exe", str(exes[-1]))} if exes else {}
# Lo que Steam instala pero no es un juego.
NO_JUEGO = re.compile(r"redistributable|dedicated server|soundtrack|sdk|proton|^appid_", re.I)
APODOS = {"l4d2": "Left 4 Dead 2", "left for dead": "Left 4 Dead 2", "lego marvel": "LEGO® MARVEL Super Heroes 2",
          "repo": "R.E.P.O.", "schedule one": "Schedule I", "genshin": "Genshin Impact"}

_cache: dict = {"ts": 0.0, "juegos": {}, "huellas": {}}

# Como reconocer los procesos de cada juego para cerrarlo: ("ruta", carpeta) | ("exe", nombre) | ("cmd", texto)
HUELLAS_FIJAS = {
    "Minecraft": [("exe", "minecraft.exe"), ("cmd", ".minecraft")],   # lanzador + javaw del juego
    "Lunar Client": [("exe", "lunar client.exe"), ("cmd", "lunarclient")],
    "Roblox": [("exe", "robloxplayerbeta.exe")],
}


def normal(t: str) -> str:
    t = "".join(unicodedata.normalize("NFD", c)[0] for c in t.lower())
    t = re.sub(r"[®™]", "", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def _steam() -> dict[str, tuple[str, str]]:
    carpetas = [STEAM / "steamapps"]
    vdf = STEAM / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        for ruta in re.findall(r'"path"\s+"(.+?)"', vdf.read_text(encoding="utf-8", errors="replace")):
            carpetas.append(Path(ruta.replace("\\\\", "\\")) / "steamapps")
    juegos = {}
    for c in dict.fromkeys(carpetas):
        for m in c.glob("appmanifest_*.acf"):
            txt = m.read_text(encoding="utf-8", errors="replace")
            appid = re.search(r'"appid"\s+"(\d+)"', txt)
            nombre = re.search(r'"name"\s+"([^"]+)"', txt)
            carpeta = re.search(r'"installdir"\s+"([^"]+)"', txt)
            if appid and nombre and not NO_JUEGO.search(nombre.group(1)):
                juegos[nombre.group(1)] = ("url", f"steam://rungameid/{appid.group(1)}")
                if carpeta:
                    _cache["huellas"][nombre.group(1)] = [("ruta", str(c / "common" / carpeta.group(1)))]
    return juegos


def _epic() -> dict[str, tuple[str, str]]:
    juegos = {}
    for item in EPIC.glob("*.item"):
        try:
            j = json.loads(item.read_text(encoding="utf-8"))
            ident = f"{j['CatalogNamespace']}%3A{j['CatalogItemId']}%3A{j['AppName']}"
            juegos[j["DisplayName"]] = ("url", f"com.epicgames.launcher://apps/{ident}?action=launch&silent=true")
            if j.get("InstallLocation"):
                _cache["huellas"][j["DisplayName"]] = [("ruta", j["InstallLocation"])]
        except (OSError, ValueError, KeyError):
            continue
    return juegos


def juegos() -> dict[str, tuple[str, str]]:
    """{nombre visible: (tipo, destino)}; cache de 10 min."""
    if time.time() - _cache["ts"] > 600:
        todos = {}
        for fuente in (_steam, _epic, _roblox):
            try:
                todos.update(fuente())
            except OSError:
                pass
        todos.update(LANZADORES)
        _cache.update(ts=time.time(), juegos=todos)
    return _cache["juegos"]


def procesos(nombre: str | None = None) -> dict[str, list[int]]:
    """{juego: [PIDs]} de los juegos ABIERTOS ahora (o solo `nombre`). Solo lectura (lista de procesos)."""
    import subprocess

    juegos()  # rellena huellas
    huellas = {**_cache["huellas"], **HUELLAS_FIJAS}
    if nombre:
        huellas = {nombre: huellas.get(nombre, [])}
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Select-Object ProcessId,Name,ExecutablePath,CommandLine"
                        " | ConvertTo-Json -Compress"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    lista = json.loads(r.stdout or "[]")
    abiertos: dict[str, list[int]] = {}
    for p in lista:
        ruta = (p.get("ExecutablePath") or "").lower()
        exe = (p.get("Name") or "").lower()
        cmd = (p.get("CommandLine") or "").lower()
        for juego, marcas in huellas.items():
            for tipo, valor in marcas:
                v = valor.lower()
                if ((tipo == "ruta" and ruta.startswith(v.rstrip("\\") + "\\"))
                        or (tipo == "exe" and exe == v)
                        or (tipo == "cmd" and exe in ("javaw.exe", "java.exe") and v in cmd
                            and not (juego == "Minecraft" and "lunar" in cmd))):
                    abiertos.setdefault(juego, []).append(int(p["ProcessId"]))
                    break
    return abiertos


def buscar(pedido: str) -> str | None:
    """Nombre del juego instalado que mejor coincide con lo pedido (o None)."""
    lista = juegos()
    p = normal(pedido)
    p = re.sub(r"^(al |a |el |la |los |las |juego |el juego |videojuego )+", "", p).strip()
    if not p:
        return None
    if p in APODOS and APODOS[p] in lista:
        return APODOS[p]
    por_normal = {normal(n): n for n in lista}
    if p in por_normal:
        return por_normal[p]
    # "lego marvel super heroes" -> contenido; "pik" -> parecido (Whisper)
    contiene = [n for k, n in por_normal.items() if len(p) >= 4 and (p in k or k in p)]
    if len(contiene) == 1:
        return contiene[0]
    parecido = difflib.get_close_matches(p, list(por_normal), n=1, cutoff=0.75)
    return por_normal[parecido[0]] if parecido else None


if __name__ == "__main__":
    for nombre, (tipo, destino) in sorted(juegos().items()):
        print(f"{nombre:32} {destino[:70]}")
