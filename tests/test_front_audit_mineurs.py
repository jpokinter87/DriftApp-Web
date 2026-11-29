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
