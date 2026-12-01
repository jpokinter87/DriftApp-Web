"""Vues de l'app cameras (v6.34) : liste, image JPEG, erreurs 404/503."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")

import django  # noqa: E402

django.setup()

from django.test import Client  # noqa: E402

from core.config.config_loader import CamerasConfig  # noqa: E402
from core.hardware.camera_snapshot import CameraSnapshots  # noqa: E402


@pytest.fixture
def client():
    return Client()


def _patch(cfg, simulated):
    return patch("cameras.views._config", return_value=(cfg, simulated))


def test_liste_production(client):
    cfg = CamerasConfig(enabled=True, ciel_host="10.0.0.53", refresh_s=4.0)
    with _patch(cfg, simulated=False):
        data = client.get("/api/cameras/").json()
    assert data["enabled"] is True and data["refresh_s"] == 4.0
    assert [(c["id"], c["configured"]) for c in data["cameras"]] == [
        ("ciel", True),
        ("cimier", False),
        ("acces", False),
    ]


def test_liste_simulation_toujours_active(client):
    with _patch(CamerasConfig(), simulated=True):
        data = client.get("/api/cameras/").json()
    assert data["enabled"] is True and all(c["configured"] for c in data["cameras"])


def test_snapshot_simule_jpeg(client):
    with (
        _patch(CamerasConfig(), simulated=True),
        patch("cameras.views._snapshots", CameraSnapshots()),
    ):
        response = client.get("/api/cameras/cimier/snapshot.jpg")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["Cache-Control"] == "no-store"
    assert response.content.startswith(b"\xff\xd8\xff")


def test_snapshot_hd_demande_stream1(client):
    urls = []
    snaps = CameraSnapshots(capture=lambda url, t: urls.append(url) or b"\xff\xd8\xff")
    cfg = CamerasConfig(enabled=True, user="u", password="p", ciel_host="10.0.0.53")
    with _patch(cfg, simulated=False), patch("cameras.views._snapshots", snaps):
        assert client.get("/api/cameras/ciel/snapshot.jpg?hd=1").status_code == 200
    assert urls == ["rtsp://u:p@10.0.0.53:554/stream1"]


def test_snapshot_camera_inconnue_404(client):
    assert client.get("/api/cameras/garage/snapshot.jpg").status_code == 404


def test_snapshot_desactivee_503(client):
    with _patch(CamerasConfig(enabled=False), simulated=False):
        response = client.get("/api/cameras/ciel/snapshot.jpg")
    assert response.status_code == 503
    assert "désactivées" in response.json()["error"]
