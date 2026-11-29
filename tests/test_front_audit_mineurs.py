"""Front-end : constats mineurs de l'audit croisé du 29/11 (m3, m4, m5, I3)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
WEB = ROOT / "web"


def _lire(chemin: str) -> str:
    return (WEB / chemin).read_text()


def test_journal_utilise_les_classes_de_couleur():
    # m3 : `:class="entry.type"` posait « error », les règles sont `.log-entry-error`.
    html = _lire("templates/dashboard.html")
    assert ":class=\"'log-entry-' + entry.type\"" in html
    css = _lire("static/css/tailwind-output.css")
    for niveau in ("error", "warning", "success"):
        assert f".log-entry-{niveau}" in css


def test_aplats_rouges_lisibles_en_mode_nuit():
    # m3 : texte blanc/ambre sur aplat rouge → rouge sur rouge sous le filtre.
    css = _lire("static/css/theme.css")
    bloc = re.search(
        r'html\[data-theme="night"\] \.cfg-modal-confirm,\s*'
        r'html\[data-theme="night"\] \.btn-primary\.flash-success \{([^}]*)\}',
        css,
    )
    assert bloc and "#000" in bloc.group(1)


def test_page_session_sans_boite_du_navigateur_ni_survol():
    # m3 : confirm()/alert() blancs hors filtre nuit, title= invisible au doigt.
    js = _lire("static/js/session.js")
    assert "confirm(" not in js and "alert(" not in js
    assert 'title="Supprimer"' not in js


# m4 : barre de progression du GOTO initial (fonction réelle exécutée sous Node).
def _progression(courant, depart, cible, delta=None):
    import json
    import shutil
    import subprocess

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node absent")
    js = _lire("static/js/dashboard.js")
    fonction = re.search(r"function updateGotoModalPosition\(.*?\n\}\n", js, re.S).group(0)
    harnais = f"""
const sortie = {{}};
const elements = {{
    gotoModalCurrentPos: {{}},
    gotoProgressFill: {{ style: {{}} }},
    gotoProgressText: {{ set textContent(v) {{ sortie.texte = v; }} }},
}};
{fonction}
updateGotoModalPosition({courant}, {depart}, {cible}, {json.dumps(delta)});
console.log(sortie.texte);
"""
    resultat = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return resultat.stdout.strip()


def test_goto_distance_nulle_pleine():
    assert _progression(10, 10, 10, 0) == "100%"


def test_goto_180_suit_le_sens_du_backend():
    assert _progression(315, 225, 45, 180) == "50%"


def test_goto_leger_depassement_reste_plein():
    assert _progression(180.1, 0, 179.5, 179.5) == "100%"


def test_goto_leger_recul_au_depart_reste_vide():
    assert _progression(99.5, 100, 200, 100) == "0%"
