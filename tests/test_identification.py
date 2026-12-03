"""Nommer la cible importée de l'ASIAIR d'après sa position (6.40.0)."""

from __future__ import annotations

import io
import json
from urllib.parse import parse_qs, urlparse

from core.observatoire import identification as ident


def _pas_de_simbad(ra, dec):
    raise AssertionError("SIMBAD ne doit pas être interrogé")


def _identifier(ra, dec, **kw):
    kw.setdefault("cache_objets", [])
    kw.setdefault("simbad", _pas_de_simbad)
    return ident.identifier(ra, dec, **kw)


def test_separation_arcmin() -> None:
    assert round(ident.separation_arcmin(10.0, 40.0, 10.0, 40.5), 6) == 30.0
    assert round(ident.separation_arcmin(0.0, 0.0, 359.9, 0.0), 3) == 6.0  # passage par 0°


def test_catalogue_embarque_contient_les_objets_courants() -> None:
    noms = {c[0] for c in ident.charger_openngc()}
    assert {"M31", "M32", "M42", "NGC 7000", "IC 434", "B 33"} <= noms
    assert len(noms) > 10000


def test_m31_au_centre() -> None:
    assert _identifier(10.685, 41.269) == {"nom": "M31", "source": "OpenNGC", "ecart_arcmin": 0.0}


def test_m32_l_emporte_sur_m31_quand_la_monture_le_vise() -> None:
    assert _identifier(10.6743, 40.8653)["nom"] == "M32"


def test_cadrage_decale_sur_un_grand_objet() -> None:
    # 40′ au nord-est du centre de NGC 7000 (120′ de grand axe).
    resultat = _identifier(315.3, 45.0)
    assert resultat["nom"] == "NGC 7000"
    assert resultat["ecart_arcmin"] > 30


def test_rien_de_proche_interroge_simbad() -> None:
    appels = []

    def simbad(ra, dec):
        appels.append((ra, dec))
        return ("PN MWP 1", 2.4)

    # MWP 1 : 21h17m08s +46°43′, absent d'OpenNGC.
    resultat = _identifier(319.283, 46.717, simbad=simbad)
    assert resultat == {"nom": "PN MWP 1", "source": "SIMBAD", "ecart_arcmin": 2.4}
    assert appels == [(319.283, 46.717)]


def test_rien_nulle_part() -> None:
    assert _identifier(319.283, 46.717, simbad=lambda ra, dec: None) is None


def test_objet_deja_cherche_par_nom(tmp_path) -> None:
    cache = tmp_path / "objets_cache.json"
    cache.write_text(json.dumps({"MWP 1": {"nom": "PN MWP 1", "ra_deg": 319.28, "dec_deg": 46.72}}))
    resultat = _identifier(319.283, 46.717, cache_objets=ident.charger_cache_objets(cache))
    assert resultat["nom"] == "PN MWP 1"
    assert resultat["source"] == "cache"


def test_cache_illisible_ignore(tmp_path) -> None:
    cache = tmp_path / "objets_cache.json"
    cache.write_text("pas du json")
    assert ident.charger_cache_objets(cache) == []


class _Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_interroger_simbad_lit_la_reponse_tap() -> None:
    urls = []

    def urlopen(url, timeout):
        urls.append((url, timeout))
        return _Reponse(b'main_id,d\n"NAME North  America Nebula",0.05\n')

    assert ident.interroger_simbad(314.8, 44.5, urlopen=urlopen) == (
        "North America Nebula",
        3.0,
    )
    requete = parse_qs(urlparse(urls[0][0]).query)["QUERY"][0]
    assert "CIRCLE('ICRS', 314.800000, 44.500000, 0.2500)" in requete
    assert "'PN'" in requete
    assert urls[0][1] == ident.SIMBAD_TIMEOUT_S


def test_interroger_simbad_sans_resultat() -> None:
    assert (
        ident.interroger_simbad(1.0, 2.0, urlopen=lambda u, timeout: _Reponse(b"main_id,d\n"))
        is None
    )


def test_interroger_simbad_en_panne() -> None:
    def urlopen(url, timeout):
        raise OSError("HTTP Error 404: Not Found")

    assert ident.interroger_simbad(1.0, 2.0, urlopen=urlopen) is None
