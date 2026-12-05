"""Onglet « Planification » (6.41.0) : vues Django, AstroPlan simulé."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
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

from rest_framework.test import APIClient  # noqa: E402

from core.astroplan_client import AstroPlanError, AstroPlanTropAncien  # noqa: E402
from planning import views  # noqa: E402

M31 = {"nom": "M31", "ra_deg": 10.6847, "dec_deg": 41.2688}


class FauxClient:
    def __init__(self, erreur=None):
        self.erreur = erreur
        self.appels = []

    def planifier(self, nom, ra_deg, dec_deg, nuit, nb_cibles):
        self.appels.append(("planifier", nom, ra_deg, dec_deg, nuit, nb_cibles))
        if self.erreur:
            raise self.erreur
        return {"plans": [{"slots": []}], "site": {"id": "s1"}, "rig": {"id": "r1"}}

    def enregistrer(self, nom, nuit, site_id, rig_id, plan):
        self.appels.append(("enregistrer", nom, nuit, site_id, rig_id, plan))
        if self.erreur:
            raise self.erreur
        return {"id": "sess1"}


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def selection_file(tmp_path, monkeypatch):
    fichier = tmp_path / "selection.json"
    monkeypatch.setattr(views, "SELECTION_FILE", fichier)
    return fichier


@pytest.fixture
def astroplan():
    client = FauxClient()
    with patch("planning.views._astroplan", return_value=client):
        yield client


def test_nuit_en_cours_avant_et_apres_midi() -> None:
    assert views.nuit_en_cours(datetime(2026, 12, 4, 2, 30)) == date(2026, 12, 3)
    assert views.nuit_en_cours(datetime(2026, 12, 3, 21, 0)) == date(2026, 12, 3)


def test_selection_memorisee(api_client) -> None:
    assert api_client.get("/api/planning/selection/").data["selection"] is None
    res = api_client.post("/api/planning/selection/", M31, format="json")
    assert res.status_code == 200
    selection = api_client.get("/api/planning/selection/").data["selection"]
    assert (selection["nom"], selection["ra_deg"], selection["dec_deg"]) == (
        "M31",
        10.6847,
        41.2688,
    )


@pytest.mark.parametrize(
    "corps",
    [
        {"nom": "", "ra_deg": 1, "dec_deg": 2},
        {"nom": "X", "ra_deg": "abc", "dec_deg": 2},
        {"nom": "X", "ra_deg": 1, "dec_deg": 95},
    ],
)
def test_selection_invalide(api_client, corps) -> None:
    assert api_client.post("/api/planning/selection/", corps, format="json").status_code == 400


def test_plan_impose_l_objet_selectionne(api_client, astroplan) -> None:
    api_client.post("/api/planning/selection/", M31, format="json")
    res = api_client.get("/api/planning/plan/?targets=3")
    assert res.status_code == 200
    _, nom, ra, dec, nuit, nb = astroplan.appels[0]
    assert (nom, ra, dec, nb) == ("M31", 10.6847, 41.2688, 3)
    assert nuit == views.nuit_en_cours()
    assert res.data["selection"]["nom"] == "M31"
    assert res.data["targets"] == 3
    assert res.data["nuit"] == nuit.isoformat()


def test_plan_nombre_de_cibles_borne(api_client, astroplan) -> None:
    api_client.post("/api/planning/selection/", M31, format="json")
    api_client.get("/api/planning/plan/?targets=9")
    api_client.get("/api/planning/plan/?targets=x")
    assert [a[5] for a in astroplan.appels] == [4, 1]


def test_plan_sans_selection(api_client, astroplan) -> None:
    assert api_client.get("/api/planning/plan/").status_code == 409


def test_plan_astroplan_non_configure(api_client) -> None:
    api_client.post("/api/planning/selection/", M31, format="json")
    with patch("planning.views._astroplan", return_value=None):
        res = api_client.get("/api/planning/plan/")
    assert res.status_code == 400
    assert "non configuré" in res.data["error"]


def test_plan_astroplan_injoignable(api_client) -> None:
    api_client.post("/api/planning/selection/", M31, format="json")
    client = FauxClient(erreur=AstroPlanError("AstroPlan injoignable (x) : refused"))
    with patch("planning.views._astroplan", return_value=client):
        res = api_client.get("/api/planning/plan/")
    assert res.status_code == 502
    assert "injoignable" in res.data["error"]


def test_enregistrer_nomme_la_soiree(api_client, astroplan) -> None:
    corps = {"plan": {"slots": []}, "site_id": "s1", "rig_id": "r1", "nuit": "2026-12-03"}
    res = api_client.post("/api/planning/save/", {**corps, "nom": "PN MWP 1"}, format="json")
    assert res.status_code == 200
    assert res.data["name"] == "DriftApp — PN MWP 1 — 03/12"
    assert astroplan.appels[-1] == (
        "enregistrer",
        "DriftApp — PN MWP 1 — 03/12",
        date(2026, 12, 3),
        "s1",
        "r1",
        {"slots": []},
    )


def test_enregistrer_incomplet(api_client, astroplan) -> None:
    res = api_client.post("/api/planning/save/", {"nom": "M31"}, format="json")
    assert res.status_code == 400
    assert astroplan.appels == []


def _config_astroplan(tmp_path, monkeypatch, url):
    from django.conf import settings

    config = json.loads(Path(settings.DRIFTAPP_CONFIG).read_text())
    config["astroplan"] = {"url": url, "timeout_s": 30.0}
    fichier = tmp_path / "config.json"
    fichier.write_text(json.dumps(config))
    monkeypatch.setattr(settings, "DRIFTAPP_CONFIG", str(fichier))


def test_onglet_toujours_present(api_client, tmp_path, monkeypatch) -> None:
    """Retour du 05/12 : sans adresse, l'onglet disparaissait et Serge ne le trouvait pas."""
    for url in ("", "http://127.0.0.1:8765"):
        _config_astroplan(tmp_path, monkeypatch, url)
        page = api_client.get("/").content.decode()
        assert 'href="/planification/"' in page
        assert 'id="planning-alerte"' in page


def test_etat_non_configure(api_client, tmp_path, monkeypatch) -> None:
    _config_astroplan(tmp_path, monkeypatch, "")
    res = api_client.get("/api/planning/etat/")
    assert res.status_code == 200
    assert res.data["etat"] == "non_configure"
    assert "Configuration" in res.data["solution"]


class _FauxVerif:
    def __init__(self, url, timeout_s, resultat):
        self.timeout_s = timeout_s
        self.resultat = resultat

    def verifier_version(self):
        if isinstance(self.resultat, Exception):
            raise self.resultat
        return self.resultat


@pytest.mark.parametrize(
    "resultat, etat, mot",
    [
        ("0.27.0", "ok", None),
        (AstroPlanTropAncien("AstroPlan 0.22.3 trop ancien"), "trop_ancien", "↻ MAJ"),
        (AstroPlanError("AstroPlan injoignable (x) : refused"), "injoignable", "lancé"),
    ],
)
def test_etat_d_astroplan(api_client, tmp_path, monkeypatch, resultat, etat, mot) -> None:
    _config_astroplan(tmp_path, monkeypatch, "http://127.0.0.1:8765")
    crees = []

    def fabrique(url, timeout_s):
        crees.append(_FauxVerif(url, timeout_s, resultat))
        return crees[-1]

    monkeypatch.setattr(views, "AstroPlanClient", fabrique)
    res = api_client.get("/api/planning/etat/")
    assert res.status_code == 200
    assert res.data["etat"] == etat
    assert crees[0].timeout_s <= 3.0  # ne fige jamais une page
    if mot:
        assert mot in res.data["solution"]
    else:
        assert res.data["version"] == "0.27.0"
