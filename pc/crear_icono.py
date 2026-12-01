"""Genera el icono de Nebulous: nebulosa de particulas ambar (original), PNG + ICO multi-tamano.

Solo numpy + biblioteca estandar (sin Pillow). Uso: python crear_icono.py <carpeta_salida>
"""
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

rng = np.random.default_rng(7)
S = 512  # se dibuja a 512 y se reduce para los tamanos pequenos


def particulas():
    pts = []
    # Capa exterior
    u = rng.uniform(-1, 1, 1400); t = rng.uniform(0, 2 * np.pi, 1400); s = np.sqrt(1 - u * u)
    r = rng.uniform(0.86, 1.06, 1400)
    pts.append(np.c_[s * np.cos(t) * r, u * r, s * np.sin(t) * r, rng.uniform(0.5, 1.1, 1400), np.zeros(1400)])
    # Anillos inclinados con huecos
    for inc, rot in [(0.35, 0.2), (-0.55, 1.3), (1.1, 2.4)]:
        a = rng.uniform(0, 2 * np.pi, 700); a = a[np.sin(a * 3 + rot) <= 0.55]
        rr = rng.uniform(0.62, 0.74, a.size)
        x, y, z = np.cos(a) * rr, np.zeros_like(a), np.sin(a) * rr
        y2, z2 = y * np.cos(inc) - z * np.sin(inc), y * np.sin(inc) + z * np.cos(inc)
        x3, z3 = x * np.cos(rot) - z2 * np.sin(rot), x * np.sin(rot) + z2 * np.cos(rot)
        pts.append(np.c_[x3, y2, z3, rng.uniform(0.7, 1.4, a.size), np.ones(a.size)])
    # Nucleo
    u = rng.uniform(-1, 1, 500); t = rng.uniform(0, 2 * np.pi, 500); s = np.sqrt(1 - u * u)
    k = 0.05 + rng.random(500) ** 1.8 * 0.3
    pts.append(np.c_[s * np.cos(t) * k, u * k, s * np.sin(t) * k, rng.uniform(0.9, 1.6, 500), np.full(500, 2)])
    return np.vstack(pts)


def renderizar():
    p = particulas()
    ang, inc = 0.6, 0.32
    x1 = p[:, 0] * np.cos(ang) - p[:, 2] * np.sin(ang); z1 = p[:, 0] * np.sin(ang) + p[:, 2] * np.cos(ang)
    y2 = p[:, 1] * np.cos(inc) - z1 * np.sin(inc); z2 = p[:, 1] * np.sin(inc) + z1 * np.cos(inc)
    persp = 1 / (1.9 - z2 * 0.55)
    R = S * 0.30
    px = S / 2 + x1 * R * persp * 1.9; py = S / 2 + y2 * R * persp * 1.9
    prof = 0.25 + (z2 + 1) * 0.45
    luz = np.zeros((S, S, 3), np.float32)
    yy, xx = np.mgrid[-6:7, -6:7]
    for X, Y, pr, tam, tipo in zip(px, py, prof, p[:, 3], p[:, 4]):
        sig = tam * (0.8 + pr * 0.9) * (1.25 if tipo == 2 else 1.0)
        g = np.exp(-(xx ** 2 + yy ** 2) / (2 * sig ** 2)) * pr * (1.0 if tipo == 2 else 0.8)
        col = (1.0, 0.78, 0.5) if tipo == 2 else ((1.0, 0.6, 0.18) if tipo == 1 else (1.0, 0.48, 0.1))
        xi, yi = int(X), int(Y)
        if 6 <= xi < S - 6 and 6 <= yi < S - 6:
            for c in range(3):
                luz[yi - 6:yi + 7, xi - 6:xi + 7, c] += g * col[c]
    # Halo del nucleo
    d = np.hypot(*np.mgrid[-S / 2:S / 2, -S / 2:S / 2]) / (S * 0.5)
    halo = np.exp(-(d / 0.22) ** 2)
    luz += halo[..., None] * np.array([1.0, 0.70, 0.35]) * 1.6
    # Mapeo de tonos (que los puntos muy brillantes tiendan a blanco calido)
    img = 1 - np.exp(-luz * 1.4)
    # Fondo: disco azul noche con aro de laton
    fondo = np.array([0.05, 0.08, 0.13]); laton = np.array([0.79, 0.64, 0.36])
    disco = d <= 0.97
    rgb = np.where(disco[..., None], fondo + img * (1 - fondo), 0)
    aro = (d > 0.935) & (d <= 0.97)
    rgb[aro] = laton * (0.85 + 0.25 * np.clip((0.97 - d[aro]) / 0.035, 0, 1))[:, None]
    alfa = np.clip((0.985 - d) / 0.015, 0, 1)  # borde suave
    return np.dstack([np.clip(rgb, 0, 1), alfa])


def reducir(img, n):
    f = img.shape[0] // n
    return img[: n * f, : n * f].reshape(n, f, n, f, 4).mean(axis=(1, 3))


def png(img):
    a = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    h, w = a.shape[:2]
    raw = b"".join(b"\x00" + a[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(pngs):
    cab = struct.pack("<HHH", 0, 1, len(pngs)); off = 6 + 16 * len(pngs); dirs = b""; datos = b""
    for n, d in pngs:
        dirs += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(d), off + len(datos)); datos += d
    return cab + dirs + datos


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    grande = renderizar()
    tam = [256, 64, 48, 32, 16]
    pngs = [(n, png(reducir(grande, n))) for n in tam]
    (out / "nebulous.ico").write_bytes(ico(pngs))
    (out / "icono.png").write_bytes(dict(pngs)[256])
    (out / "icono-512.png").write_bytes(png(grande))
    print({p.name: p.stat().st_size for p in out.iterdir() if p.suffix in (".ico", ".png")})
