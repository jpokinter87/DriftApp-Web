# Plan — Nommer la cible importée de l'ASIAIR

Spec : [2026-12-03-nom-cible-asiair.md](../specs/2026-12-03-nom-cible-asiair.md)

1. `scripts/build_openngc_catalogue.py` → `data/catalogues/openngc.csv`
   (`nom;type;ra_deg;dec_deg;taille_arcmin`). → vérifier : M31/M32/NGC 7000 présents.
2. `core/observatoire/identification.py` : `identifier(ra_deg, dec_deg)` — catalogue
   embarqué + cache, puis `interroger_simbad()` (TAP ADQL, urllib, délai 4 s).
   → vérifier : `tests/test_identification.py` (SIMBAD simulé).
3. `AsiairCoordsView` ajoute `nom`, `nom_source`, `nom_ecart_arcmin`.
   → vérifier : test de la vue.
4. `importAsiair()` (dashboard.js) utilise `result.nom`.
5. ruff, tests, CHANGELOG, bump, commit + push.

Risque : SIMBAD en panne le 03/12 (TAP en 404) → la branche SIMBAD n'est testée qu'en
simulation ; à revérifier en vrai quand il répond.
