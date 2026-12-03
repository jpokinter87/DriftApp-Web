# Spec — Nommer la cible importée de l'ASIAIR

Date : 03/12/2026. Demande de JP : le bouton ASIAIR importe l'AD/Déc de la monture mais pas
le nom de l'objet (le port 4700 de l'imager, qui connaît la cible du plan, est fermé aux
clients non signés). Le cartouche Suivi affiche donc « ASIAIR RA … DEC … ».

## Comportement

- À l'import, on cherche l'objet le plus proche de la position (J2000) :
  1. **catalogue embarqué** `data/catalogues/openngc.csv` (OpenNGC, Messier/NGC/IC +
     addendum, ~13 000 objets, sans étoiles ni doublons) **et** objets déjà cherchés par nom
     (`data/objets_cache.json`) ;
  2. rien de proche → **SIMBAD** (recherche dans un cercle, objets du ciel profond
     seulement, délai court), pour les cibles faibles (MWP 1, PK 080…) ;
  3. rien du tout ou SIMBAD injoignable → les coordonnées, comme aujourd'hui.
  La première source qui trouve l'emporte (OpenNGC avant le cache : noms homogènes « M31 »
  plutôt que « M  31 » de SIMBAD).
- « Proche » : séparation ≤ max(15′, demi-grand axe de l'objet) — le cadrage n'est pas
  toujours centré, et un grand objet (NGC 7000, 120′) se photographie par morceaux. Entre
  plusieurs candidats, le plus petit rapport séparation / rayon admis l'emporte (M32 plutôt
  que M31 quand la monture vise M32).
- Nom affiché : Messier s'il existe (`M31`), sinon `NGC 7000`, `IC 434`, ou l'identifiant
  SIMBAD (`PN MWP 1`, préfixe `NAME` retiré).
- Un nom tapé dans le champ objet (cible faible non trouvée) reste prioritaire, comme avant.
- Le journal du dashboard indique la source et l'écart : « M31 (OpenNGC, à 2′) ».

## Licence

OpenNGC — Mattia Verga, CC-BY-SA-4.0 : crédit en tête du fichier généré et dans le script
`scripts/build_openngc_catalogue.py` qui le fabrique depuis `NGC.csv` + `addendum.csv`.

## Critères de succès

Tests : M31 → `M31`, M32 → `M32`, bord de NGC 7000 → `NGC 7000`, position vide → SIMBAD
interrogé, SIMBAD en panne → aucun nom ; vue `/api/tracking/asiair/` renvoie `nom`.
