"""Fabrique data/catalogues/openngc.csv depuis la base OpenNGC.

OpenNGC — Mattia Verga, https://github.com/mattiaverga/OpenNGC, licence CC-BY-SA-4.0.
Usage : python scripts/build_openngc_catalogue.py <dossier contenant NGC.csv et addendum.csv>

Ne garde que ce qu'il faut pour nommer une cible d'après sa position : nom affiché
(Messier s'il existe), type, AD/Déc J2000 en degrés, grand axe en minutes d'arc.
Écarte les doublons, les objets inexistants et les étoiles.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

SORTIE = Path(__file__).resolve().parents[1] / "data" / "catalogues" / "openngc.csv"
TYPES_ECARTES = {"Dup", "NonEx", "*", "**", "Nova", "Other"}
ENTETE = (
    "# OpenNGC - Mattia Verga, https://github.com/mattiaverga/OpenNGC - CC-BY-SA-4.0\n"
    "# Extrait par scripts/build_openngc_catalogue.py (nom affiché, AD/Déc J2000 en degrés)\n"
)


def _sexa(valeur: str, facteur: float) -> float:
    signe = -1.0 if valeur.startswith("-") else 1.0
    h, m, s = (float(x) for x in valeur.lstrip("+-").split(":"))
    return signe * (h + m / 60 + s / 3600) * facteur


def _nom(ligne: dict) -> str:
    if ligne["M"]:
        return f"M{int(ligne['M'])}"
    match = re.fullmatch(r"([A-Za-z]+)0*(\d+)(.*)", ligne["Name"])
    if match:
        return f"{match.group(1)} {match.group(2)}{match.group(3)}"
    return ligne["Name"]


def main(dossier: Path) -> int:
    lignes = []
    for fichier in ("NGC.csv", "addendum.csv"):
        with open(dossier / fichier, newline="", encoding="utf-8") as fh:
            for ligne in csv.DictReader(fh, delimiter=";"):
                if ligne["Type"] in TYPES_ECARTES or not ligne["RA"] or not ligne["Dec"]:
                    continue
                lignes.append(
                    (
                        _nom(ligne),
                        ligne["Type"],
                        f"{_sexa(ligne['RA'], 15.0):.5f}",
                        f"{_sexa(ligne['Dec'], 1.0):.5f}",
                        ligne["MajAx"],
                    )
                )
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with open(SORTIE, "w", newline="", encoding="utf-8") as fh:
        fh.write(ENTETE)
        ecrivain = csv.writer(fh, delimiter=";")
        ecrivain.writerow(("nom", "type", "ra_deg", "dec_deg", "taille_arcmin"))
        ecrivain.writerows(lignes)
    print(f"{len(lignes)} objets → {SORTIE}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
