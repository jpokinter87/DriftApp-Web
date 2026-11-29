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


# m5 : graduations de la frise de nuit aux changements d'heure (boucle réelle).
def _graduations(debut_iso: str, fin_iso: str) -> list:
    import json
    import os
    import shutil
    import subprocess

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node absent")
    js = _lire("static/js/night_frieze.js")
    boucle = re.search(r"    let derniere = null;\n.*?\n    \}\n", js, re.S).group(0)
    harnais = f"""
const etiquettes = [];
const startMs = Date.parse({json.dumps(debut_iso)}), endMs = Date.parse({json.dumps(fin_iso)});
const axisY = 0, FRIEZE = {{ colors: {{}} }};
const xOf = (t) => t;
const svgEl = (tag, attrs) => ({{ tag }});
const svg = {{ appendChild: (el) => {{ if (el.tag === 'text') etiquettes.push(el.textContent); }} }};
{boucle}
console.log(JSON.stringify(etiquettes));
"""
    env = {**os.environ, "TZ": "Europe/Paris"}
    sortie = subprocess.run(
        ["node", "-e", harnais], capture_output=True, text=True, check=True, env=env
    )
    return json.loads(sortie.stdout)


ATTENDUES = [f"{h:02d}h" for h in (12, 14, 16, 18, 20, 22, 0, 2, 4, 6, 8, 10, 12)]


def test_frise_nuit_de_25_h():
    assert _graduations("2026-10-24T12:00:00", "2026-10-25T12:00:00") == ATTENDUES


def test_frise_nuit_de_23_h():
    # 02h n'existe pas cette nuit-là (01:59 → 03:00).
    attendues = [e for e in ATTENDUES if e != "02h"]
    assert _graduations("2026-03-28T12:00:00", "2026-03-29T12:00:00") == attendues


# I3 : finitions front-end.
def test_onglet_controle_actif_sur_le_dashboard():
    urls = (WEB / "driftapp_web" / "urls.py").read_text()
    assert 'template_name="dashboard.html", extra_context={"active_tab": "control"}' in urls


def test_angle_zero_n_est_pas_traite_comme_absent():
    js = _lire("static/js/dashboard.js")
    assert "encoder.angle ||" not in js
    assert "state.target ?" not in js


def _format(fonction: str, valeur: float, precision: int) -> str:
    import shutil
    import subprocess

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node absent")
    js = _lire("static/js/session.js")
    code = "".join(
        re.search(rf"function {nom}\(.*?\n\}}\n", js, re.S).group(0)
        for nom in ("decouperSexagesimal", fonction)
    )
    harnais = f"{code}\nconsole.log({fonction}({valeur}, {precision}));"
    return subprocess.run(
        ["node", "-e", harnais], capture_output=True, text=True, check=True
    ).stdout.strip()


def test_dms_reporte_les_60_secondes():
    # 10,99999° = 10°59'59,96'' : l'arrondi donnait 10°59'60''.
    assert _format("formatDMS", 10.99999, 0) == "11°0'0''"


def test_hms_reporte_les_60_secondes():
    # 15° × (1 h − 0,02 s) : l'arrondi au dixième donne 1h00m00.0s, pas 0h59m60.0s.
    assert _format("formatHMS", 15 * (1 - 0.02 / 3600), 1) == "1h00m0.0s"


def test_nom_d_objet_echappe_dans_l_historique():
    js = _lire("static/js/session.js")
    assert "${echapperHtml(session.object_name || '--')}" in js


# m3 (point 4) : sortie Tailwind compilée en retard sur les gabarits (10 classes
# écrites mais sans effet, compilation du 25/10). Garde-fou local : le binaire
# tailwindcss n'est pas versionné, le test est sauté en CI.
def test_tailwind_compile_a_jour(tmp_path):
    import shutil
    import subprocess

    import pytest

    binaire = ROOT / "tailwindcss"
    if not binaire.exists() and shutil.which("tailwindcss") is None:
        pytest.skip("binaire tailwindcss absent")
    sortie = tmp_path / "frais.css"
    subprocess.run(
        [
            str(binaire if binaire.exists() else "tailwindcss"),
            "-i",
            str(WEB / "static" / "css" / "tailwind-input.css"),
            "-o",
            str(sortie),
            "--minify",
        ],
        check=True,
        capture_output=True,
    )

    def selecteurs(css: str) -> set:
        return set(re.findall(r"\.((?:\\.|[A-Za-z0-9_-])+)", css))

    manquants = selecteurs(sortie.read_text()) - selecteurs(_lire("static/css/tailwind-output.css"))
    assert not manquants, f"Recompiler (scripts/build_css.sh) : {sorted(manquants)}"
