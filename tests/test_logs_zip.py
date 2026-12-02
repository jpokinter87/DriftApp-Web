"""Bouton « 📦 Logs » : zip de logs/ fabriqué par DriftApp, en lecture seule (6.37.0).

Le 02/12/2026, logs/ a été effacé en fabriquant le zip à la main ; le bouton
remplace cette manipulation. Rien ne doit jamais être supprimé ni déplacé.
"""

from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")

import django  # noqa: E402

django.setup()

from django.test import Client  # noqa: E402

from health.logs_zip import build_logs_zip  # noqa: E402


@pytest.fixture
def logs(tmp_path, monkeypatch):
    root = tmp_path / "logs"
    (root / "cimier").mkdir(parents=True)
    (root / "nuits").mkdir()
    (root / "cimier" / "cimier_service.log").write_text("cycle_end ok\n")
    (root / "nuits" / "2026-12-01.jsonl").write_text('{"event": "temperature"}\n')
    (root / "update.log").write_text("MAJ\n")
    (root / "terrain").mkdir()  # zips rangés en dev : jamais rezippés
    (root / "terrain" / "2026-12-01.zip").write_bytes(b"PK")
    monkeypatch.setenv("DRIFTAPP_LOGS_DIR", str(root))
    return root


def _noms(data: bytes) -> list:
    return sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())


def test_zip_contient_tout_logs_sous_le_prefixe_logs(logs, tmp_path):
    out = io.BytesIO()
    skipped = build_logs_zip(logs, out, version="6.37.0")
    assert skipped == []
    assert _noms(out.getvalue()) == [
        "logs/cimier/cimier_service.log",
        "logs/nuits/2026-12-01.jsonl",
        "logs/update.log",
        "logs/zip_info.txt",
    ]
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        assert z.read("logs/cimier/cimier_service.log") == b"cycle_end ok\n"
        info = z.read("logs/zip_info.txt").decode()
    assert "6.37.0" in info


def test_rien_n_est_supprime(logs):
    avant = sorted(p for p in logs.rglob("*"))
    build_logs_zip(logs, io.BytesIO(), version="x")
    assert sorted(p for p in logs.rglob("*")) == avant


@pytest.mark.skipif(os.geteuid() == 0, reason="root lit tout")
def test_fichier_illisible_saute_et_signale(logs):
    secret = logs / "cimier" / "illisible.log"
    secret.write_text("x")
    secret.chmod(0)
    try:
        out = io.BytesIO()
        skipped = build_logs_zip(logs, out, version="x")
    finally:
        secret.chmod(0o644)
    assert skipped == ["cimier/illisible.log"]
    assert "logs/cimier/illisible.log" not in _noms(out.getvalue())
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        assert "cimier/illisible.log" in z.read("logs/zip_info.txt").decode()


def test_vue_telecharge_le_zip(logs):
    response = Client().get("/api/health/logs/zip/")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    disposition = response["Content-Disposition"]
    assert "attachment" in disposition and "driftapp_logs_" in disposition
    data = b"".join(response.streaming_content)
    assert "logs/update.log" in _noms(data)
