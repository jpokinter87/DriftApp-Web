"""Pastille « Extérieur » du panneau Supervision (sonde de température, 6.35.0).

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
    m = re.search(rf"function {nom}\(\) \{{.*?\n\}}\n", SCRIPT, re.S)
    assert m, f"{nom} introuvable"
    return m.group(0)


def _pastille(temperature) -> list:
    cimier = {} if temperature is None else {"temperature": temperature}
    harnais = f"""
const window = {{}};
const store = {{ cimier: {json.dumps(cimier)} }};
const Alpine = {{ store: () => store }};
{_fonction("temperatureLabel")}
{_fonction("temperatureClass")}
console.log(JSON.stringify([temperatureLabel(), temperatureClass()]));
"""
    out = subprocess.run(["node", "-e", harnais], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize(
    "temperature, attendu",
    [
        ({"t_c": 8.0, "zone": "normal"}, ["Extérieur 8,0 °C", "level-ok"]),
        ({"t_c": 2.8, "zone": "vigilance"}, ["Extérieur 2,8 °C", "level-warn"]),
        ({"t_c": -2.5, "zone": "frost"}, ["❄ Extérieur −2,5 °C", "level-bad"]),
        ({"t_c": None, "zone": None}, ["Extérieur injoignable", "level-warn"]),
        (None, ["", ""]),
    ],
)
def test_pastille_selon_la_zone(temperature, attendu):
    assert _pastille(temperature) == attendu
