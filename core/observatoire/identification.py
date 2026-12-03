"""Nommer un objet d'après sa position (cible importée de l'ASIAIR, 6.40.0).

L'ASIAIR ne donne que l'AD/Déc de la monture. On cherche l'objet le plus proche :
d'abord dans le catalogue embarqué (OpenNGC) et les objets déjà cherchés par nom,
puis dans SIMBAD pour les cibles faibles (MWP 1, PK 080…). Rien de proche, ou
SIMBAD injoignable : None, l'appelant garde les coordonnées. Ne lève jamais.

« Proche » : séparation ≤ max(TOLERANCE_ARCMIN, demi-grand axe) ; entre plusieurs
candidats, le plus petit rapport séparation / rayon admis l'emporte (M32 plutôt que
M31 quand la monture vise M32).
"""

from __future__ import annotations

import csv
import json
import logging
import math
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from core.config.config import CACHE_FILE

logger = logging.getLogger(__name__)

OPENNGC_FILE = Path(__file__).resolve().parents[2] / "data" / "catalogues" / "openngc.csv"
TOLERANCE_ARCMIN = 15.0
SIMBAD_TAP_URL = "https://simbad.cds.unistra.fr/simbad/sim-tap/sync"
SIMBAD_TIMEOUT_S = 4.0
# Types SIMBAD du ciel profond (nébuleuses, galaxies, amas) : sans ce filtre,
# le plus proche serait presque toujours une étoile du champ.
SIMBAD_OTYPES = (
    "PN", "PN?", "HII", "RNe", "GNe", "DNe", "SNR", "SNR?", "Cld", "MoC", "EmO",
    "G", "GiG", "GiC", "GiP", "IG", "PaG", "SBG", "Sy1", "Sy2", "SyG", "LSB",
    "AGN", "EmG", "H2G", "LIN", "bCG", "rG", "GrG", "CGG", "ClG",
    "OpC", "GlC", "Cl*", "As*",
)  # fmt: skip

# (nom, ra_deg, dec_deg, taille_arcmin ou None)
Candidat = Tuple[str, float, float, Optional[float]]


def separation_arcmin(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    """Distance angulaire (haversine), en minutes d'arc."""
    p1, p2 = math.radians(dec1), math.radians(dec2)
    dra = math.radians(ra2 - ra1)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dra / 2) ** 2
    return math.degrees(2 * math.asin(min(1.0, math.sqrt(h)))) * 60


@lru_cache(maxsize=1)
def charger_openngc(path: Path = OPENNGC_FILE) -> List[Candidat]:
    candidats: List[Candidat] = []
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            lignes = (ligne for ligne in fh if not ligne.startswith("#"))
            for ligne in csv.DictReader(lignes, delimiter=";"):
                taille = float(ligne["taille_arcmin"]) if ligne["taille_arcmin"] else None
                candidats.append(
                    (ligne["nom"], float(ligne["ra_deg"]), float(ligne["dec_deg"]), taille)
                )
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Catalogue OpenNGC illisible (%s) : %s", path, exc)
    return candidats


def charger_cache_objets(path: Path = CACHE_FILE) -> List[Candidat]:
    """Objets déjà cherchés par nom (relu à chaque appel : il grossit en cours de nuit)."""
    try:
        with open(path, encoding="utf-8") as fh:
            objets = json.load(fh)
        return [
            (_nom_simbad(str(o["nom"])), float(o["ra_deg"]), float(o["dec_deg"]), None)
            for o in objets.values()
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def plus_proche(
    ra_deg: float, dec_deg: float, candidats: Iterable[Candidat]
) -> Optional[Tuple[str, float]]:
    """(nom, séparation en ′) du meilleur candidat, ou None si aucun n'est assez près."""
    meilleur: Optional[Tuple[float, float, str]] = None
    for nom, ra, dec, taille in candidats:
        rayon = max(TOLERANCE_ARCMIN, (taille or 0.0) / 2)
        if abs(dec - dec_deg) * 60 > rayon:
            continue  # filtre rapide avant le calcul complet
        sep = separation_arcmin(ra_deg, dec_deg, ra, dec)
        if sep > rayon:
            continue
        cle = (sep / rayon, sep, nom)
        if meilleur is None or cle < meilleur:
            meilleur = cle
    return None if meilleur is None else (meilleur[2], meilleur[1])


def _nom_simbad(main_id: str) -> str:
    nom = " ".join(main_id.split())
    return nom[5:] if nom.startswith("NAME ") else nom


def interroger_simbad(
    ra_deg: float,
    dec_deg: float,
    urlopen: Callable[..., Any] = urllib.request.urlopen,
) -> Optional[Tuple[str, float]]:
    """Objet du ciel profond le plus proche selon SIMBAD (cercle de TOLERANCE_ARCMIN)."""
    types = ",".join(f"'{t}'" for t in SIMBAD_OTYPES)
    point = f"POINT('ICRS', {ra_deg:.6f}, {dec_deg:.6f})"
    requete = (
        "SELECT TOP 1 main_id, DISTANCE(POINT('ICRS', ra, dec), "
        f"{point}) AS d FROM basic WHERE CONTAINS(POINT('ICRS', ra, dec), "
        f"CIRCLE('ICRS', {ra_deg:.6f}, {dec_deg:.6f}, {TOLERANCE_ARCMIN / 60:.4f})) = 1 "
        f"AND otype IN ({types}) ORDER BY d"
    )
    params = urllib.parse.urlencode(
        {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": requete}
    )
    try:
        with urlopen(f"{SIMBAD_TAP_URL}?{params}", timeout=SIMBAD_TIMEOUT_S) as resp:
            texte = resp.read().decode("utf-8", errors="replace")
        lignes = list(csv.DictReader(texte.splitlines()))
        if not lignes:
            return None
        return _nom_simbad(lignes[0]["main_id"]), float(lignes[0]["d"]) * 60
    except Exception as exc:  # noqa: BLE001 — réseau, SIMBAD en panne, réponse inattendue
        logger.info("SIMBAD injoignable pour l'identification : %s", exc)
        return None


def identifier(
    ra_deg: float,
    dec_deg: float,
    *,
    catalogue: Optional[List[Candidat]] = None,
    cache_objets: Optional[List[Candidat]] = None,
    simbad: Callable[[float, float], Optional[Tuple[str, float]]] = interroger_simbad,
) -> Optional[Dict[str, Any]]:
    """Nom de l'objet à cette position J2000 : {nom, source, ecart_arcmin} ou None.

    Sources dans l'ordre : catalogue embarqué (noms homogènes, « M31 »), objets déjà
    cherchés par nom, SIMBAD. La première qui trouve un objet assez proche l'emporte.
    """
    sources: List[Tuple[str, Callable[[], Optional[Tuple[str, float]]]]] = [
        (
            "OpenNGC",
            lambda: plus_proche(
                ra_deg, dec_deg, catalogue if catalogue is not None else charger_openngc()
            ),
        ),
        (
            "cache",
            lambda: plus_proche(
                ra_deg,
                dec_deg,
                cache_objets if cache_objets is not None else charger_cache_objets(),
            ),
        ),
        ("SIMBAD", lambda: simbad(ra_deg, dec_deg)),
    ]
    for source, chercher in sources:
        resultat = chercher()
        if resultat is not None:
            return {"nom": resultat[0], "source": source, "ecart_arcmin": round(resultat[1], 1)}
    return None
