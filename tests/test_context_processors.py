"""Tests des context processors Django (version, coordonnées du site pour le mode nuit)."""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")

import django

django.setup()

from django.test import Client

from core.config.config import SITE_LATITUDE, SITE_LONGITUDE
from driftapp_web.context_processors import site_coords


def test_site_coords_viennent_de_la_config():
    assert site_coords(None) == {"SITE_LAT": SITE_LATITUDE, "SITE_LON": SITE_LONGITUDE}


def test_base_html_porte_les_coordonnees_du_site():
    html = Client().get("/").content.decode()
    assert f'data-site-lat="{SITE_LATITUDE}"' in html
    assert f'data-site-lon="{SITE_LONGITUDE}"' in html


# --- Date de la dernière mise à jour du logiciel (pied de page du dashboard) ---
# Lue dans le reflog git (.git/logs/HEAD) : juste après une MAJ OTA comme après
# un git pull à la main (le statut OTA, lui, restait figé à la dernière OTA).

from datetime import datetime

from driftapp_web import context_processors

_SHA1 = "a" * 40
_SHA2 = "b" * 40


def _reflog(tmp_path, monkeypatch, lignes):
    f = tmp_path / "HEAD"
    if lignes is not None:
        f.write_text("".join(lignes))
    monkeypatch.setattr(context_processors, "GIT_REFLOG_FILE", f)
    return context_processors.last_software_update(None)["LAST_SOFTWARE_UPDATE"]


def _ligne(ts, message):
    return f"{_SHA1} {_SHA2} Jpok <jp@example.org> {ts} +0100\t{message}\n"


def _attendu(ts):
    quand = datetime.fromtimestamp(ts).strftime("%d/%m/%Y à %H:%M")
    return f"{quand} ({context_processors._get_version()})"


def test_derniere_entree_du_reflog_affichee_avec_la_version(tmp_path, monkeypatch):
    lignes = [_ligne(1761118034, "pull: Fast-forward"), _ligne(1796467692, "pull: Fast-forward")]
    assert _reflog(tmp_path, monkeypatch, lignes) == _attendu(1796467692)


def test_git_pull_manuel_apres_une_ota_est_pris_en_compte(tmp_path, monkeypatch):
    # Cas du bug : OTA le 22/10, puis le code a avancé par git ; la date doit suivre.
    lignes = [_ligne(1761118034, "pull: Fast-forward"), _ligne(1796467692, "commit: fix")]
    assert _reflog(tmp_path, monkeypatch, lignes) == _attendu(1796467692)


def test_pas_de_reflog_rien_affiche(tmp_path, monkeypatch):
    assert _reflog(tmp_path, monkeypatch, None) is None


def test_reflog_vide_rien_affiche(tmp_path, monkeypatch):
    assert _reflog(tmp_path, monkeypatch, []) is None


def test_reflog_illisible_rien_affiche(tmp_path, monkeypatch):
    assert _reflog(tmp_path, monkeypatch, ["n'importe quoi\n"]) is None


def test_dashboard_affiche_la_date_de_maj(tmp_path, monkeypatch):
    f = tmp_path / "HEAD"
    f.write_text(_ligne(1796467692, "pull: Fast-forward"))
    monkeypatch.setattr(context_processors, "GIT_REFLOG_FILE", f)
    html = Client().get("/").content.decode()
    assert f"Dernière mise à jour : {_attendu(1796467692)}" in html
