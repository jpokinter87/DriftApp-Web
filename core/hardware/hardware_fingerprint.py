"""Contrôle du matériel au démarrage : filet après une mise à jour du système (27/11).

Le 20/10, une mise à jour du Raspberry Pi OS (noyau 6.12.109) a renuméroté les
contrôleurs GPIO et l'encodeur a été perdu sans que rien ne s'affiche. On relève
une empreinte du matériel et on la compare à la dernière connue bonne, gardée dans
`data/hardware_reference.json` : un élément qui marchait et ne répond plus est une
panne ; un noyau ou un contrôleur GPIO différent, sans panne, est un changement à
signaler.

Spec : `docs/superpowers/specs/2026-11-27-controle-materiel-demarrage.md`.
"""

import json
import os
from pathlib import Path
from typing import Optional

# Éléments contrôlés, dans l'ordre d'affichage, avec leur nom pour l'utilisateur.
ELEMENTS = {
    "encodeur": "l'encodeur",
    "capteur_45": "le capteur 45°",
    "pico": "le Pico (moteur)",
}
ENCODEUR_MAX_AGE_S = 5.0
EVENEMENT_DUREE_S = 24 * 3600


def relever(ems22: Optional[dict], pico_port: Optional[str], noyau: str, now: float) -> dict:
    """Empreinte du matériel. Un élément vaut True, False ou None (inconnu)."""
    donnees = ems22 or {}
    frais = bool(donnees and now - float(donnees.get("ts", 0)) < ENCODEUR_MAX_AGE_S)
    encodeur = frais and str(donnees.get("status", "")).startswith("OK")
    # Un démon antérieur au 27/11 ne publie pas `gpio_chip` : on ne sait pas.
    # Fichier périmé (démon mort) : le capteur 45°, qu'il lit, est inconnu.
    if frais and "gpio_chip" in donnees:
        controleur = donnees["gpio_chip"]
        capteur = controleur is not None
    else:
        controleur = None
        capteur = None
    return {
        "noyau": noyau,
        "controleur_gpio": controleur,
        "encodeur": encodeur,
        "capteur_45": capteur,
        "pico": Path(pico_port).exists() if pico_port else None,
    }


def comparer(reference: Optional[dict], actuelle: dict) -> dict:
    """Verdict : `ok`, `changement` (système différent, tout répond) ou `panne`."""
    if not reference:
        return {"etat": "ok", "message": "", "pannes": []}

    changements = []
    if reference.get("noyau") and actuelle["noyau"] != reference["noyau"]:
        changements.append(f"noyau {reference['noyau']} → {actuelle['noyau']}")
    if (
        reference.get("controleur_gpio")
        and actuelle["controleur_gpio"]
        and actuelle["controleur_gpio"] != reference["controleur_gpio"]
    ):
        changements.append(
            f"contrôleur GPIO {reference['controleur_gpio']} → {actuelle['controleur_gpio']}"
        )
    contexte = f" ({' ; '.join(changements)})" if changements else ""

    pannes = [k for k in ELEMENTS if reference.get(k) is True and actuelle[k] is False]
    if pannes:
        liste = [ELEMENTS[k] for k in pannes]
        noms = " et ".join([", ".join(liste[:-1]), liste[-1]]) if len(liste) > 1 else liste[0]
        verbe = "ne répond plus" if len(pannes) == 1 else "ne répondent plus"
        depuis = " depuis la mise à jour du système" if changements else ""
        return {
            "etat": "panne",
            "message": (
                f"Contrôle du matériel : {noms} {verbe}{depuis}{contexte}. "
                "Ne pas lancer de session de nuit."
            ),
            "pannes": pannes,
        }
    if changements:
        return {
            "etat": "changement",
            "message": (
                f"Mise à jour du système détectée{contexte} : matériel contrôlé, tout répond."
            ),
            "pannes": [],
        }
    return {"etat": "ok", "message": "", "pannes": []}


def _lire(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire(path: Path, data: dict) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    tmp.replace(path)


def verifier(
    ems22: Optional[dict], pico_port: Optional[str], noyau: str, now: float, ref_path: Path
) -> dict:
    """Relève, compare à la référence, met la référence à jour sauf en panne.

    Un changement est gardé `EVENEMENT_DUREE_S` dans le fichier : un rechargement
    du kiosque le montre encore.
    """
    stocke = _lire(ref_path)
    actuelle = relever(ems22, pico_port, noyau, now)
    verdict = comparer(stocke.get("empreinte"), actuelle)
    if verdict["etat"] == "panne":
        return {**verdict, "empreinte": actuelle, "evenement_id": None}

    evenement = stocke.get("evenement")
    if verdict["etat"] == "changement":
        evenement = {"message": verdict["message"], "at": now}
    elif evenement and now - float(evenement.get("at", 0)) > EVENEMENT_DUREE_S:
        evenement = None

    # Un élément connu bon le reste tant qu'il n'est pas vu en panne : une
    # lecture inconnue (config illisible, démon mort) ne l'efface pas (audit M6).
    reference = dict(actuelle)
    for k in ELEMENTS:
        if (stocke.get("empreinte") or {}).get(k) is True and actuelle[k] is None:
            reference[k] = True
    nouveau = {"empreinte": reference, "evenement": evenement}
    if nouveau != stocke:
        _ecrire(ref_path, nouveau)

    if evenement:
        return {
            "etat": "changement",
            "message": evenement["message"],
            "pannes": [],
            "empreinte": actuelle,
            "evenement_id": str(evenement["at"]),
        }
    return {"etat": "ok", "message": "", "pannes": [], "empreinte": actuelle, "evenement_id": None}
