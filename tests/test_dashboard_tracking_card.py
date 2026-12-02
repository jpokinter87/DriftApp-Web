"""Cartouche Suivi sous la boussole, toujours présent (6.38.1).

La fonction réelle est extraite de dashboard.js et exécutée sous Node, avec de
faux éléments DOM.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).parent.parent / "web" / "static" / "js" / "dashboard.js").read_text()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")


def _fonction(nom: str) -> str:
    m = re.search(rf"function {nom}\([^)]*\) \{{.*?\n\}}\n", SCRIPT, re.S)
    assert m, f"{nom} introuvable"
    return m.group(0)


def _cartouche(selected, tracking) -> dict:
    harnais = f"""
const el = () => ({{ textContent: '', cls: new Set(),
    classList: {{ toggle(c, on) {{ on ? this.o.cls.add(c) : this.o.cls.delete(c); }} }} }});
const elements = {{}};
for (const k of ['trackingInfo', 'trackingState', 'trackingObject', 'trackingAz',
                 'trackingAlt', 'trackingRa', 'trackingDec']) {{
    elements[k] = el(); elements[k].classList.o = elements[k];
}}
const state = {{ selected: {json.dumps(selected)} }};
{_fonction("decouperSexagesimal")}
{_fonction("formatDMS")}
{_fonction("formatHMS")}
{_fonction("renderTrackingCard")}
renderTrackingCard({json.dumps(tracking)});
const e = elements;
console.log(JSON.stringify({{
    cls: [...e.trackingInfo.cls].sort(), etat: e.trackingState.textContent,
    objet: e.trackingObject.textContent, ra: e.trackingRa.textContent,
    dec: e.trackingDec.textContent, az: e.trackingAz.textContent }}));
"""
    out = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_repos_sans_objet_gris_et_vide():
    c = _cartouche(None, None)
    assert c["cls"] == ["tracking-idle"]
    assert c["etat"] == "Pas de suivi en cours"
    assert c["objet"] == "Aucun objet choisi"
    assert (c["ra"], c["dec"], c["az"]) == ("--", "--", "--°")


def test_repos_avec_objet_choisi_montre_nom_et_coordonnees():
    c = _cartouche({"name": "M 31", "ra": 10.6847, "dec": 41.2687}, None)
    assert c["cls"] == ["tracking-idle"]
    assert c["objet"] == "M 31"
    assert c["ra"].startswith("0h42m")
    assert c["dec"].startswith("41°16'")


def test_suivi_vert_avec_coordonnees_du_service():
    # Reconnexion (autre appareil) : rien de choisi ici, le service fournit le JNow.
    c = _cartouche(
        None,
        {"object": "Vega", "initializing": False, "info": {"ra_jnow": 279.4, "dec_jnow": 38.8}},
    )
    assert c["cls"] == ["tracking-active-glow"]
    assert c["etat"] == "Suivi en cours"
    assert c["objet"] == "Vega"
    assert c["ra"].startswith("18h37m")


def test_goto_initial_reprend_les_coordonnees_de_l_objet_choisi():
    sel = {"name": "ASIAIR RA 5h35m DEC 7°24'", "ra": 83.9, "dec": 7.4}
    c = _cartouche(sel, {"object": sel["name"], "initializing": True, "info": {}})
    assert c["objet"].endswith("(GOTO...)")
    assert c["ra"].startswith("5h35m")
