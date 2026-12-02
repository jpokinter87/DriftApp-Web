"""Pastilles « Ext. » et « Int. » du panneau Supervision (sondes de température,
6.35.0 et 6.36.0).

Les fonctions réelles sont extraites de dashboard.js et exécutées sous Node.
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


def _pastilles(temperature) -> list:
    cimier = {} if temperature is None else {"temperature": temperature}
    harnais = f"""
const window = {{}};
const store = {{ cimier: {json.dumps(cimier)} }};
const Alpine = {{ store: () => store }};
{_fonction("formatCelsius")}
{_fonction("temperatureLabel")}
{_fonction("temperatureClass")}
{_fonction("indoorTemperatureLabel")}
{_fonction("indoorTemperatureClass")}
console.log(JSON.stringify([temperatureLabel(), temperatureClass(),
                            indoorTemperatureLabel(), indoorTemperatureClass()]));
"""
    out = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize(
    "temperature, attendu",
    [
        ({"t_c": 8.0, "zone": "normal", "error": ""}, ["Ext. 8,0 °C", "level-ok"]),
        ({"t_c": 2.8, "zone": "vigilance", "error": ""}, ["Ext. 2,8 °C", "level-warn"]),
        ({"t_c": -2.5, "zone": "frost", "error": ""}, ["❄ Ext. −2,5 °C", "level-bad"]),
        ({"t_c": None, "zone": None, "error": "timed out"}, ["Ext. injoignable", "level-warn"]),
        # Sonde extérieure non configurée (seule l'intérieure l'est) : pas de pastille.
        ({"t_c": None, "zone": None, "error": ""}, ["", ""]),
        (None, ["", ""]),
    ],
)
def test_pastille_exterieure_selon_la_zone(temperature, attendu):
    assert _pastilles(temperature)[:2] == attendu


@pytest.mark.parametrize(
    "indoor, attendu",
    [
        ({"t_c": 6.4, "error": ""}, ["Int. 6,4 °C", "level-off"]),
        ({"t_c": -0.5, "error": ""}, ["Int. −0,5 °C", "level-off"]),
        # Uni+ des butées éteint avec la coupole : normal, pas une panne.
        ({"t_c": None, "error": "timed out"}, ["Int. hors tension", "level-off"]),
        (None, ["", ""]),
    ],
)
def test_pastille_interieure_neutre(indoor, attendu):
    temperature = {"t_c": 8.0, "zone": "normal", "error": ""}
    if indoor is not None:
        temperature["indoor"] = indoor
    assert _pastilles(temperature)[2:] == attendu
