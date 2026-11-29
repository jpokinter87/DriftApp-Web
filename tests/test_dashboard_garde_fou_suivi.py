"""Garde-fou NGC 3675 : commandes manuelles grisées pendant le suivi (audit C1).

Avant : `setManualControlsDisabled(true)` posait `btn.disabled` à la main, mais
le `:disabled` Alpine des mêmes boutons était réévalué à chaque poll (le store
`calibration` est réassigné toutes les secondes) et retirait l'attribut aussitôt.
Une seule source de vérité : l'expression Alpine, qui inclut le suivi actif.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
TEMPLATE = (ROOT / "web" / "templates" / "dashboard.html").read_text()
SCRIPT = (ROOT / "web" / "static" / "js" / "dashboard.js").read_text()

COMMANDES_MANUELLES = (
    "btn-cont-ccw",
    "btn-jog-ccw-10",
    "btn-jog-ccw-1",
    "btn-jog-cw-1",
    "btn-jog-cw-10",
    "btn-cont-cw",
    "btn-goto",
    "goto-angle",
)


def _balise(element_id: str) -> str:
    m = re.search(r'<(?:button|input)\b[^>]*\bid="' + re.escape(element_id) + r'"[^>]*>', TEMPLATE)
    assert m, f"#{element_id} introuvable dans dashboard.html"
    return m.group(0)


def test_chaque_commande_manuelle_est_grisee_pendant_le_suivi():
    for element_id in COMMANDES_MANUELLES:
        m = re.search(r':disabled="([^"]+)"', _balise(element_id))
        assert m, f"#{element_id} sans :disabled"
        assert "$store.dashboard.trackingVisible" in m.group(1), (
            f"#{element_id} reste cliquable pendant un suivi"
        )


def test_plus_de_manipulation_imperative_concurrente():
    # Deux sources qui écrivent le même attribut : la dernière gagne (Alpine).
    assert "setManualControlsDisabled" not in SCRIPT
