"""Zip de logs/ pour le bouton « 📦 Logs » du dashboard (6.37.0).

Remplace le zip fait à la main par Serge : le 02/12/2026, logs/ a été effacé
dans l'opération. Ici, on ne fait que lire : rien n'est supprimé ni déplacé.
Les chemins du zip commencent par ``logs/``, comme ceux lus par
``/analyse-nuit`` et ``scripts/diagnostics/chronologie_nuit.py``.
"""

from __future__ import annotations

import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, List

# Zips terrain rangés sur la machine de dev : jamais rezippés.
_EXCLUDED_TOP_DIRS = {"terrain"}


def build_logs_zip(root: Path, out: BinaryIO, version: str) -> List[str]:
    """Écrit dans ``out`` le zip de tout ``root`` et renvoie les fichiers sautés.

    Un fichier illisible (droits, disparu pendant la lecture) est sauté et
    signalé dans ``logs/zip_info.txt`` : il ne bloque jamais le zip.
    """
    skipped: List[str] = []
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirnames, filenames in os.walk(root):
            if Path(dirpath) == root:
                dirnames[:] = [d for d in dirnames if d not in _EXCLUDED_TOP_DIRS]
            dirnames.sort()
            for name in sorted(filenames):
                path = Path(dirpath) / name
                rel = path.relative_to(root).as_posix()
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    z.write(path, "logs/" + rel)
                except OSError:
                    skipped.append(rel)
        lines = [
            f"DriftApp {version}",
            f"Zip généré le {datetime.now().isoformat(timespec='seconds')}",
        ]
        if skipped:
            lines.append("Fichiers illisibles, non inclus :")
            lines.extend(f"  {rel}" for rel in skipped)
        z.writestr("logs/zip_info.txt", "\n".join(lines) + "\n")
    return skipped
