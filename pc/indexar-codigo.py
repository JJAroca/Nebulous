"""Indexa el codigo de un proyecto en el KnowledgeStore local de OpenJarvis.

Todo en local (SQLite FTS5 en ~/.openjarvis/knowledge.db); no usa red ni la extension Rust.
Reindexar un proyecto borra primero sus fragmentos anteriores.

Uso:
    C:\\Proyectos\\OpenJarvis\\.venv\\Scripts\\python.exe indexar-codigo.py C:\\ruta\\al\\proyecto
"""

from __future__ import annotations

import sys
from pathlib import Path

from openjarvis.connectors.store import KnowledgeStore
from openjarvis.tools.storage.chunking import ChunkConfig
from openjarvis.tools.storage.ingest import ingest_path


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1]).resolve()
    if not root.is_dir():
        print(f"No es una carpeta: {root}")
        return 2

    source = f"code:{root.name}"
    chunks = ingest_path(root, config=ChunkConfig(chunk_size=400, chunk_overlap=50))

    with KnowledgeStore() as store:
        removed = store.delete_by_source(source)
        files = set()
        for ch in chunks:
            path = Path(ch.source)
            rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
            files.add(rel)
            store.store(
                f"// Archivo: {path}\n{ch.content}",
                source=source,
                doc_type="code",
                doc_id=f"{root.name}:{rel}",
                title=rel,
                chunk_index=ch.index,
                metadata={"project": str(root), "path": str(path)},
            )
    print(f"{root.name}: {len(chunks)} fragmentos de {len(files)} archivos indexados "
          f"(fuente '{source}', {removed} fragmentos antiguos reemplazados).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
