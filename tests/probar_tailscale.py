"""Pruebas de puente/tailscale.py SIN Tailscale instalado: se simula la salida de `tailscale.exe`.

Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_tailscale.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))
import tailscale  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="nebulous-ts-"))
fallos = 0


def comprobar(nombre: str, ok: bool) -> None:
    global fallos
    fallos += not ok
    print(f"{'OK ' if ok else 'MAL'} {nombre}")


def simular(status: dict | None, cert_ok: bool = True):
    llamadas = []

    def falso(*args, timeout=20):
        llamadas.append(args)
        if args[0] == "status":
            if status is None:
                return subprocess.CompletedProcess(args, 1, "", "not running")
            return subprocess.CompletedProcess(args, 0, json.dumps(status), "")
        if args[0] == "cert" and "--cert-file" in args:
            if cert_ok:
                Path(args[args.index("--cert-file") + 1]).write_text("CERT")
                Path(args[args.index("--key-file") + 1]).write_text("KEY")
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, 1, "", "HTTPS disabled")
        return subprocess.CompletedProcess(args, 0, "", "")

    tailscale._correr = falso
    tailscale._solo_mi_usuario = lambda ruta: None
    return llamadas


CONECTADO = {"BackendState": "Running",
             "Self": {"TailscaleIPs": ["100.101.102.103", "fd7a:115c:a1e0::1"], "DNSName": "mi-pc.ejemplo.ts.net."}}

simular(CONECTADO)
comprobar("conectado -> IP 100.x y nombre sin punto final",
          tailscale.estado() == {"ip": "100.101.102.103", "dns": "mi-pc.ejemplo.ts.net"})
simular(None)
comprobar("sin servicio -> None", tailscale.estado() is None)
simular({"BackendState": "NeedsLogin", "Self": {}})
comprobar("sin sesion -> None", tailscale.estado() is None)
simular({"BackendState": "Running", "Self": {"TailscaleIPs": ["192.168.0.50"], "DNSName": "x."}})
comprobar("IP fuera de 100.64.0.0/10 -> None", tailscale.estado() is None)

llamadas = simular(CONECTADO)
certs = tailscale.certificado("mi-pc.ejemplo.ts.net", tmp)
comprobar("certificado nuevo -> pide 'tailscale cert' y devuelve archivos",
          certs is not None and certs[0].exists() and any(a[0] == "cert" for a in llamadas))
llamadas = simular(CONECTADO)
tailscale.certificado("mi-pc.ejemplo.ts.net", tmp)
comprobar("certificado vigente -> NO lo vuelve a pedir", not any(a[0] == "cert" for a in llamadas))
simular(CONECTADO, cert_ok=False)
comprobar("HTTPS desactivado en el panel -> None", tailscale.certificado("otro.ejemplo.ts.net", tmp / "b") is None)
comprobar("sin nombre DNS -> None", tailscale.certificado("", tmp) is None)

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallos'}.")
sys.exit(1 if fallos else 0)
