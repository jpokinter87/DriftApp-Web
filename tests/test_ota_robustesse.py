"""Robustesse de `scripts/update_driftapp.sh` (audit croisé 29/11, constat M7).

Une MAJ lancée depuis l'UI tourne sans personne devant le Pi : un échec à
mi-parcours ne doit ni laisser les services arrêtés (protection pluie
comprise), ni casser `sudo`, ni s'annoncer réussi.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
UPDATE_SCRIPT = PROJECT_ROOT / "scripts" / "update_driftapp.sh"


def _contenu() -> str:
    return UPDATE_SCRIPT.read_text()


def _branche_echec_pull() -> str:
    content = _contenu()
    debut = content.find('log "ERREUR : pull échoué"')
    return content[debut : content.find("exit 1", debut)]


def test_echec_du_pull_relance_les_services_arretes():
    branche = _branche_echec_pull()
    assert "relancer_services" in branche, (
        "un git pull raté laisse motor_service, ems22d, cimier_service (pluie) "
        "et asiair_monitor arrêtés"
    )


def test_relancer_services_couvre_les_services_arretes_a_l_etape_1():
    content = _contenu()
    fonction = content[content.find("relancer_services() {") :]
    fonction = fonction[: fonction.find("\n}\n")]
    for unit in (
        "ems22d.service",
        "motor_service.service",
        "cimier_service.service",
        "asiair_monitor.service",
    ):
        assert unit in fonction, f"{unit} n'est pas relancé"


def test_sudoers_verifie_avant_d_etre_installe():
    content = _contenu()
    assert 'visudo -cf "$SUDOERS_SRC"' in content, "le sudoers doit être vérifié à la source"
    assert content.find('visudo -cf "$SUDOERS_SRC"') < content.find('cp "$SUDOERS_SRC"'), (
        "un sudoers invalide copié avant vérification casse sudo sur tout le Pi"
    )


def test_conflit_de_stash_extrait_la_version_upstream():
    # Dans un `git stash pop`, :2: est HEAD (le code tiré), :1: l'ancêtre commun.
    content = _contenu()
    assert 'git show ":2:$f"' in content
    assert 'git show ":1:$f"' not in content


def test_un_service_inactif_n_est_pas_annonce_comme_succes():
    content = _contenu()
    assert 'AVERTISSEMENTS+=("$svc non actif")' in content
    assert 'AVERTISSEMENTS+=("uv sync' in content
    fin = content[content.find("ÉTAPE 5/5") :]
    assert "${#AVERTISSEMENTS[@]}" in fin, "le bilan final doit tenir compte des avertissements"


def test_deux_mises_a_jour_ne_tournent_pas_en_meme_temps():
    content = _contenu()
    assert "flock -n" in content


def test_script_syntaxiquement_valide():
    subprocess.run(["bash", "-n", str(UPDATE_SCRIPT)], check=True)


def test_double_clic_ne_vide_pas_le_journal_de_la_maj_en_cours():
    # Contre-vérification Gemini (round 3, note sur M7) : `: > update.log` était
    # exécuté avant le verrou, donc par le second clic aussi.
    content = _contenu()
    lancement = content[content.find('if [ "$RUN_MODE" != "--detached" ]') :]
    lancement = lancement[: lancement.find("\nfi\n")]
    assert "flock -n" in lancement
    assert lancement.find("flock -n") < lancement.find(': > "$LOG_FILE"')
