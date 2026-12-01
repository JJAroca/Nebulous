"""Consulta sobre el codigo de un proyecto indexado (RAG local, sin herramientas).

El script hace la busqueda (no depende de que un modelo pequeno sepa usar herramientas):
  1) el modelo traduce la pregunta a palabras clave de codigo en ingles,
  2) se buscan fragmentos en ~/.openjarvis/knowledge.db (SQLite FTS5, local),
  3) se anaden `git status` / `git log` y el modelo responde solo con ese contexto.

Uso (lo llama jarvis-code.ps1):
    python consulta-codigo.py --proyecto C:\\ruta --pregunta "..." [--nube]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path

from openjarvis.connectors.store import KnowledgeStore

JARVIS = os.path.join(os.environ.get("NEBULOUS_OPENJARVIS", r"C:\Proyectos\OpenJarvis"), ".venv", "Scripts", "jarvis.exe")
LOCAL = ["-e", "ollama", "-m", "qwen2.5:3b"]
NUBE = ["-e", "cloud", "-m", "claude-sonnet-5-5"]
TOP_K = 8
MAX_CONTEXTO = 7000  # caracteres; el modelo local tiene 16k tokens de contexto

REGLAS = (
    "Eres el asistente de desarrollo local. Responde en espanol, breve y concreto.\n"
    "Usa SOLO el contexto de abajo; si no basta, dilo y sugiere que archivo revisar.\n"
    "Cita rutas de archivo concretas. Para errores: causa probable, donde esta y el cambio minimo "
    "en un bloque de codigo. No inventes archivos ni funciones."
)


def preguntar(motor: list[str], prompt: str, timeout: int = 300, max_tokens: int = 700) -> str:
    # Temperatura baja + tope de tokens: evita que el modelo de 3B entre en bucles de repeticion.
    r = subprocess.run(
        [JARVIS, "--quiet", "ask", "--no-stream", "--agent", "", "--no-context",
         "-t", "0.2", "--max-tokens", str(max_tokens), *motor, prompt],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )
    if r.returncode != 0:
        raise SystemExit(f"Error de OpenJarvis: {r.stderr.strip()[-400:] or r.stdout.strip()[-400:]}")
    return r.stdout.strip()


def git_info(root: Path) -> str:
    if not (root / ".git").exists():
        return ""
    out = []
    for args in (["status", "--short"], ["log", "-5", "--oneline"]):
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20)
        out.append(f"$ git {' '.join(args)}\n{r.stdout.strip() or '(vacio)'}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", required=True)
    ap.add_argument("--pregunta", required=True)
    ap.add_argument("--nube", action="store_true")
    a = ap.parse_args()

    root = Path(a.proyecto).resolve()
    motor = NUBE if a.nube else LOCAL
    source = f"code:{root.name}"

    with KnowledgeStore() as store:
        if source not in store.distinct_sources():
            print(f"El proyecto no esta indexado. Ejecuta: .\\jarvis-code.ps1 -Indexar -Proyecto {root}")
            return 1

        claves = preguntar(motor, (
            "Devuelve SOLO entre 6 y 10 palabras clave en ingles, separadas por espacios, que "
            "probablemente aparezcan como identificadores en el codigo fuente relacionado con esta "
            f"pregunta (sin explicaciones): {a.pregunta}"
        ), timeout=120, max_tokens=60)
        palabras = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", claves)[:12]
        # FTS5 no hace stemming: anadir variantes singular/plural (enemy -> enemies, items -> item)
        variantes = set()
        for w in palabras:
            wl = w.lower()
            variantes.add(wl)
            if wl.endswith("ies"):
                variantes.add(wl[:-3] + "y")
            elif wl.endswith("s"):
                variantes.add(wl[:-1])
            elif wl.endswith("y"):
                variantes.add(wl[:-1] + "ies")
            else:
                variantes.add(wl + "s")
        consulta = " ".join(sorted(variantes) + [a.pregunta])
        candidatos = store.retrieve(consulta, top_k=40, source=source)

    # Refuerzo por nombre de archivo: enemies.js va primero si "enemies" es palabra clave.
    def _coincide(res) -> bool:
        stem = Path((res.metadata or {}).get("path", "")).stem.lower()
        return any(v == stem or (len(v) > 3 and v in stem) for v in variantes)

    resultados = [r for r in candidatos if _coincide(r)][:4]
    resultados += [r for r in candidatos if r not in resultados][: TOP_K - len(resultados)]

    contexto, usados, total = [], [], 0
    for res in resultados:
        bloque = res.content.strip()
        if total + len(bloque) > MAX_CONTEXTO:
            break
        contexto.append(bloque)
        total += len(bloque)
        ruta = (res.metadata or {}).get("path", "")
        if ruta and ruta not in usados:
            usados.append(ruta)

    prompt = (
        f"{REGLAS}\n\nPROYECTO: {root}\n\n"
        f"GIT:\n{git_info(root) or '(sin repositorio git)'}\n\n"
        "FRAGMENTOS DE CODIGO:\n" + ("\n\n---\n\n".join(contexto) or "(ninguno encontrado)") +
        f"\n\nPREGUNTA: {a.pregunta}"
    )
    print(preguntar(motor, prompt))
    print("\nFuentes: " + (", ".join(Path(u).name for u in usados) or "ninguna"))
    print(f"[motor: {'nube (Claude)' if a.nube else 'local (Ollama)'} | claves: {claves.strip()[:120]}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
