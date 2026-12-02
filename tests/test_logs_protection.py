"""logs/ recréé au mauvais propriétaire (incident terrain du 02/12/2026).

`logs/` effacé puis recréé au nom de root : Django (utilisateur slenk) plantait
dans ses settings faute de pouvoir créer `logs/web/`, et le dashboard devenait
inaccessible. Django doit démarrer quand même, logs vers la console.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.resolve()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignore les droits du dossier")
def test_django_demarre_si_logs_non_inscriptible(tmp_path):
    verrouille = tmp_path / "verrouille"
    verrouille.mkdir()
    verrouille.chmod(0o555)  # comme logs/ au nom de root pour slenk
    env = dict(os.environ, DRIFTAPP_LOGS_DIR=str(verrouille / "logs"))
    try:
        result = subprocess.run(
            [sys.executable, "manage.py", "check"],
            cwd=PROJECT_ROOT / "web",
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
    finally:
        verrouille.chmod(0o755)
    assert result.returncode == 0, result.stderr[-2000:]


def test_racine_logs_creee_par_root_rendue_au_proprietaire(tmp_path, monkeypatch):
    # cimier_service / motor_service tournent en root sous systemd (sans
    # SUDO_UID) : s'ils recréent eux-mêmes logs/, la racine doit revenir au
    # propriétaire du dépôt, sinon Django et ems22d (slenk) n'y écrivent plus.
    from core.utils import log_paths

    depot = tmp_path / "DriftApp"
    depot.mkdir()
    monkeypatch.setenv("DRIFTAPP_LOGS_DIR", str(depot / "logs"))
    monkeypatch.delenv("SUDO_UID", raising=False)
    monkeypatch.setattr(log_paths.os, "geteuid", lambda: 0)
    appels = []
    monkeypatch.setattr(log_paths.os, "chown", lambda p, u, g: appels.append((Path(p), u, g)))

    log_paths.logs_subdir("cimier")

    st = depot.stat()
    assert appels == [(depot / "logs", st.st_uid, st.st_gid)]


def test_racine_logs_existante_non_touchee(tmp_path, monkeypatch):
    from core.utils import log_paths

    (tmp_path / "logs").mkdir()
    monkeypatch.setenv("DRIFTAPP_LOGS_DIR", str(tmp_path / "logs"))
    monkeypatch.delenv("SUDO_UID", raising=False)
    monkeypatch.setattr(log_paths.os, "geteuid", lambda: 0)
    appels = []
    monkeypatch.setattr(log_paths.os, "chown", lambda *a: appels.append(a))

    log_paths.logs_subdir("moteur")

    assert appels == []  # sous-dossier d'un service root : reste à root (inchangé)
