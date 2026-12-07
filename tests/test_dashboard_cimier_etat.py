"""État du cimier affiché au repos (retour terrain 07/12).

Au repos sans aucune butée enfoncée, alors que les butées sont bien lues
(`health.switches`), le cimier est entre les deux : « ENTROUVERT », pas
« INCONNU ». « INCONNU » reste pour les butées illisibles ou pas encore lues.
Les méthodes réelles sont extraites de dashboard.js et exécutées sous Node.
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


def _methode(nom: str) -> str:
    m = re.search(rf"\n        {nom}\(\) \{{.*?\n        \}},\n", SCRIPT, re.S)
    assert m, f"{nom} introuvable"
    return m.group(0)


def _affiche(cimier: dict) -> tuple:
    harnais = f"""
const store = {{
  cimier: {json.dumps(cimier)},
  {_methode("displayedCimierState")}
  {_methode("cimierStateLabel")}
}};
console.log(JSON.stringify([store.displayedCimierState(), store.cimierStateLabel()]));
"""
    sortie = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return tuple(json.loads(sortie.stdout))


def test_entre_les_butees_au_repos_est_entrouvert():
    cimier = {
        "state": "idle",
        "open_switch": False,
        "closed_switch": False,
        "health": {"switches": True},
    }
    assert _affiche(cimier) == ("ajar", "ENTROUVERT")


@pytest.mark.parametrize(
    "health",
    [{"switches": False}, None],
    ids=["butees_illisibles", "pas_encore_lues"],
)
def test_butees_non_lues_reste_inconnu(health):
    cimier = {"state": "idle", "open_switch": False, "closed_switch": False}
    if health is not None:
        cimier["health"] = health
    assert _affiche(cimier) == ("unknown", "INCONNU")


def test_sur_butee_haute_reste_ouvert():
    cimier = {
        "state": "idle",
        "open_switch": True,
        "closed_switch": False,
        "health": {"switches": True},
    }
    assert _affiche(cimier) == ("open", "OUVERT")
