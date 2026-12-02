"""Pruebas de puente/avisos_movil.py (Web Push) SIN red: el envio HTTP se simula y el aviso se descifra
con la clave del "navegador" para comprobar el cifrado de extremo a extremo. Usa una carpeta temporal.

Requiere pywebpush.  Uso:  <carpeta de OpenJarvis>\\.venv\\Scripts\\python.exe tests\\probar_avisos_movil.py
"""
import base64
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="nebulous-push-"))
os.environ["OJ_PUSH_DIR"] = str(tmp)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "puente"))
import avisos_movil  # noqa: E402

fallos = 0


def comprobar(nombre: str, ok: bool) -> None:
    global fallos
    fallos += not ok
    print(f"{'OK ' if ok else 'MAL'} {nombre}")


if not avisos_movil.disponible():
    print("Falta pywebpush: no se puede probar.")
    sys.exit(1)

import http_ece  # noqa: E402
import pywebpush  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")  # noqa: E731

# Un "navegador" falso: su clave P-256 y su secreto de autenticacion
nav_priv = ec.generate_private_key(ec.SECP256R1())
nav_pub = nav_priv.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
auth = os.urandom(16)
FCM = "https://fcm.googleapis.com/fcm/send/abc123"
sub = {"endpoint": FCM, "keys": {"p256dh": b64(nav_pub), "auth": b64(auth)}}

# Clave VAPID: se crea una vez y es estable
c1 = avisos_movil.clave_publica()
comprobar("clave VAPID de 65 bytes", len(base64.urlsafe_b64decode(c1 + "=")) == 65)
comprobar("clave VAPID estable", avisos_movil.clave_publica() == c1)

# Validacion de suscripciones (anti-SSRF: solo servicios de push conocidos)
for nombre, mala in [("http sin TLS", {**sub, "endpoint": "http://fcm.googleapis.com/x"}),
                     ("host ajeno", {**sub, "endpoint": "https://192.168.1.1/x"}),
                     ("host parecido", {**sub, "endpoint": "https://fcm.googleapis.com.evil.net/x"}),
                     ("claves rotas", {**sub, "keys": {"p256dh": "x", "auth": "y"}})]:
    try:
        avisos_movil.suscribir("A56", mala)
        comprobar(f"rechaza {nombre}", False)
    except ValueError:
        comprobar(f"rechaza {nombre}", True)
avisos_movil.suscribir("A56", sub)
comprobar("acepta FCM", [s["dispositivo"] for s in avisos_movil.lista()] == ["A56"])

# Envio simulado: capturar la peticion y descifrarla como lo haria el navegador
enviadas = []


class Respuesta:
    def __init__(self, code):
        self.status_code, self.text, self.headers, self.reason = code, "", {}, "Gone" if code == 410 else "Created"


estado = {"code": 201}


def post_falso(url, data=None, headers=None, timeout=None, **_):
    enviadas.append((url, data, headers))
    return Respuesta(estado["code"])


pywebpush.requests.post = post_falso
n = avisos_movil.enviar("Nebulous · Recordatorio", "Sacar la pizza", vigentes={"A56"})
comprobar("se envia a 1 dispositivo", n == 1 and enviadas[0][0] == FCM)
url, cuerpo, cab = enviadas[0]
comprobar("cabecera VAPID", cab.get("Authorization", "").startswith("vapid t=") and "k=" in cab["Authorization"])
comprobar("cifrado aes128gcm", cab.get("Content-Encoding") == "aes128gcm")
comprobar("el texto no va en claro", b"pizza" not in cuerpo)
claro = json.loads(http_ece.decrypt(cuerpo, private_key=nav_priv, auth_secret=auth, version="aes128gcm"))
comprobar("el navegador lo descifra", claro["titulo"] == "Nebulous · Recordatorio" and claro["texto"] == "Sacar la pizza")

# Dispositivo revocado: no recibe y su suscripcion se borra
n = avisos_movil.enviar("t", "x", vigentes={"Tablet"})
comprobar("revocado no recibe y se borra", n == 0 and avisos_movil.lista() == [])

# Suscripcion caducada (410): se borra
avisos_movil.suscribir("A56", sub)
estado["code"] = 410
n = avisos_movil.enviar("t", "x", vigentes={"A56"})
comprobar("caducada (410) se borra", n == 0 and avisos_movil.lista() == [])

# Token principal (nombre = IP): no depende de los vinculados
estado["code"] = 201
avisos_movil.suscribir("192.168.1.40", sub)
comprobar("token principal recibe", avisos_movil.enviar("t", "x", vigentes=set()) == 1)
comprobar("olvidar dispositivo", avisos_movil.olvidar_dispositivo("192.168.1.40") == 1 and avisos_movil.lista() == [])

print(f"\n{'Todo bien' if not fallos else f'{fallos} fallo(s)'}")
sys.exit(1 if fallos else 0)
