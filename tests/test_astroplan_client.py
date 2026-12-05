"""Client AstroPlan de l'onglet « Planification » (6.41.0), AstroPlan simulé."""

from __future__ import annotations

import io
import json
import urllib.error
from datetime import date

import pytest

from core.astroplan_client import AstroPlanClient, AstroPlanError, AstroPlanTropAncien

SITES = [{"id": "s2", "name": "Autre"}, {"id": "s1", "name": "Ubik", "is_default": True}]
RIGS = [{"rig": {"id": "r1", "name": "Lunette", "is_default": True}, "optics": {}}]


class _Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FauxAstroPlan:
    """Répond comme AstroPlan et garde les requêtes reçues."""

    def __init__(self, sessions=None, version="0.26.0"):
        self.requetes = []
        self.sessions = list(sessions or [])
        self.version = version

    def __call__(self, requete, timeout):
        corps = json.loads(requete.data) if requete.data else None
        chemin = requete.full_url.split("/api", 1)[1]
        self.requetes.append((requete.get_method(), chemin, corps, timeout))
        if chemin == "/health":
            reponse = {"status": "ok", "version": self.version}
        elif chemin == "/sites":
            reponse = SITES
        elif chemin == "/rigs":
            reponse = RIGS
        elif chemin == "/planner/plan":
            reponse = {"plans": [{"slots": [{"target": {"id": "M31"}}]}], "night_bounds": {}}
        elif chemin == "/planner/sessions" and requete.get_method() == "GET":
            reponse = self.sessions
        elif chemin == "/planner/sessions":
            reponse = {"id": "nouvelle", **corps}
        else:
            reponse = None
        return _Reponse(b"" if reponse is None else json.dumps(reponse).encode())


def test_planifier_refuse_un_astroplan_trop_ancien() -> None:
    """Avant 0.26.0, AstroPlan ignore la cible libre sans rien dire : la soirée
    proposée ne contient pas l'objet (vu le 04/12 avec un AstroPlan 0.22.3)."""
    faux = FauxAstroPlan(version="0.22.3")
    client = AstroPlanClient("http://ap:8765", urlopen=faux)
    with pytest.raises(AstroPlanError, match=r"0\.22\.3.*0\.26\.0"):
        client.planifier("M33", 23.46, 30.66, date(2026, 12, 4), 2)
    assert all(chemin != "/planner/plan" for _, chemin, _, _ in faux.requetes)


def test_planifier_impose_l_objet_en_cible_libre() -> None:
    faux = FauxAstroPlan()
    client = AstroPlanClient("http://ap:8765/", timeout_s=12, urlopen=faux)
    resultat = client.planifier("PN MWP 1", 319.283, 46.717, date(2026, 12, 3), 2)
    methode, chemin, corps, timeout = faux.requetes[-1]
    assert (methode, chemin, timeout) == ("POST", "/planner/plan", 12)
    assert corps == {
        "site_id": "s1",
        "rig_id": "r1",
        "night_date": "2026-12-03",
        "target_count": 2,
        "pinned_free_targets": [{"name": "PN MWP 1", "ra_deg": 319.283, "dec_deg": 46.717}],
    }
    assert resultat["site"]["name"] == "Ubik"
    assert resultat["rig"]["name"] == "Lunette"


def test_requete_json_exigee_par_astroplan() -> None:
    faux = FauxAstroPlan()
    vues = []

    def urlopen(requete, timeout):
        vues.append(requete.get_header("Content-type"))
        return faux(requete, timeout)

    AstroPlanClient("http://ap:8765", urlopen=urlopen).planifier("M31", 10.7, 41.3, date.today(), 1)
    assert set(vues) == {"application/json"}


def test_enregistrer_remplace_la_soiree_de_meme_nom() -> None:
    faux = FauxAstroPlan(
        sessions=[{"id": "vieille", "name": "DriftApp — M31 — 03/12"}, {"id": "x", "name": "autre"}]
    )
    client = AstroPlanClient("http://ap:8765", urlopen=faux)
    plan = {"slots": [{}, {}]}
    client.enregistrer("DriftApp — M31 — 03/12", date(2026, 12, 3), "s1", "r1", plan)
    assert ("DELETE", "/planner/sessions/vieille", None, 30.0) in faux.requetes
    assert not any(r[1] == "/planner/sessions/x" for r in faux.requetes)
    methode, chemin, corps, _ = faux.requetes[-1]
    assert (methode, chemin) == ("POST", "/planner/sessions")
    assert corps["target_count"] == 2
    assert corps["plan"] == plan


def test_astroplan_injoignable() -> None:
    def urlopen(requete, timeout):
        raise urllib.error.URLError("Connection refused")

    with pytest.raises(AstroPlanError, match="injoignable.*Connection refused"):
        AstroPlanClient("http://ap:8765", urlopen=urlopen).site_et_materiel()


def test_astroplan_refuse_avec_detail() -> None:
    def urlopen(requete, timeout):
        corps = io.BytesIO(b'{"detail": "Site introuvable."}')
        raise urllib.error.HTTPError(requete.full_url, 404, "Not Found", {}, corps)

    with pytest.raises(AstroPlanError, match="404.*Site introuvable"):
        AstroPlanClient("http://ap:8765", urlopen=urlopen).site_et_materiel()


def test_astroplan_sans_site() -> None:
    def urlopen(requete, timeout):
        return _Reponse(b"[]")

    with pytest.raises(AstroPlanError, match="aucun site"):
        AstroPlanClient("http://ap:8765", urlopen=urlopen).site_et_materiel()


def test_verifier_version_rend_la_version() -> None:
    client = AstroPlanClient("http://ap:8765", urlopen=FauxAstroPlan(version="0.27.0"))
    assert client.verifier_version() == "0.27.0"


def test_verifier_version_distingue_trop_ancien() -> None:
    client = AstroPlanClient("http://ap:8765", urlopen=FauxAstroPlan(version="0.22.3"))
    with pytest.raises(AstroPlanTropAncien, match=r"0\.22\.3.*0\.26\.0"):
        client.verifier_version()
