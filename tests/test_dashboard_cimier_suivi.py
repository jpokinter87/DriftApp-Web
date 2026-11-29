"""Ouverture du cimier au départ du suivi (audit croisé 29/11, constat M9).

`ensureCimierOpenForTracking()` testait 'cycle' / 'cooldown' sur
`displayedCimierState()`, qui ne renvoie jamais ces valeurs ('opening',
'closing', ou l'état des butées) : un ordre d'ouverture partait pendant un
cycle ou un cooldown. La fonction réelle est extraite de dashboard.js et
exécutée sous Node avec des doublures.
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


def _fonction() -> str:
    m = re.search(r"async function ensureCimierOpenForTracking\(\) \{.*?\n\}\n", SCRIPT, re.S)
    assert m, "ensureCimierOpenForTracking introuvable"
    return m.group(0)


def _posts(cimier: dict, affiche: str) -> list:
    harnais = f"""
const posts = [];
const CIMIER_SILENT_MS = 1e12;
function log() {{}}
function pushCimierTimeline() {{}}
function apiCall(url, method) {{ posts.push(url); return Promise.resolve({{}}); }}
const store = {{ cimier: {json.dumps(cimier)}, displayedCimierState: () => {json.dumps(affiche)} }};
const Alpine = {{ store: () => store }};
{_fonction()}
ensureCimierOpenForTracking().then(() => console.log(JSON.stringify(posts)));
"""
    sortie = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


@pytest.mark.parametrize(
    ("cimier", "affiche"),
    [
        ({"state": "cycle", "last_action": "open"}, "opening"),
        ({"state": "cycle", "last_action": "close"}, "closing"),
        ({"state": "cooldown", "open_switch": False, "closed_switch": True}, "closed"),
    ],
    ids=["ouverture_en_cours", "fermeture_en_cours", "cooldown"],
)
def test_pas_d_ordre_pendant_un_cycle_ou_un_cooldown(cimier, affiche):
    assert _posts(cimier, affiche) == []


def test_cimier_ferme_au_repos_est_ouvert():
    posts = _posts({"state": "idle", "open_switch": False, "closed_switch": True}, "closed")
    assert posts == ["/api/cimier/open/"]
