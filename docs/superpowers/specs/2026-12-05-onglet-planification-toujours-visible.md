# Onglet Planification toujours visible, avec diagnostic (6.42.0)

## Besoin (JP, 05/12)
Serge n'a pas trouvé l'onglet Planification. L'onglet n'existait que si
`astroplan.url` était renseigné (vide dans le modèle de config) ; la version
d'AstroPlan n'était contrôlée qu'au calcul d'une soirée. JP veut l'onglet
**toujours** présent, marqué ⚠️ quand AstroPlan n'est pas utilisable, et, à
l'ouverture, le problème et sa solution en clair.

## Trois problèmes reconnus
| état | cause | solution affichée |
|---|---|---|
| `non_configure` | `astroplan.url` vide | renseigner l'adresse (ex. `http://127.0.0.1:8765`) dans l'onglet Configuration, section astroplan |
| `injoignable` | AstroPlan ne répond pas (pas lancé, mauvaise adresse) | vérifier qu'AstroPlan est lancé en ouvrant sa page ; sinon corriger l'adresse dans Configuration |
| `trop_ancien` | version < `VERSION_MINIMALE` (0.26.0) | ouvrir AstroPlan, bouton « ↻ MAJ » en haut à droite, puis « ↻ Recalculer » ici |

## Conception
- `GET /api/planning/etat/` → `{etat, version?, probleme?, solution?}`, toujours en 200.
  Interroge `/api/health` d'AstroPlan avec un délai court (3 s au plus) : la vérification
  ne doit jamais figer une page.
- Client : `verifier_version()` public, rend la version ; `AstroPlanTropAncien`
  (sous-classe d'`AstroPlanError`) distingue la version de l'injoignabilité.
- `base.html` : onglet toujours rendu ; un petit script interroge l'état en tâche de fond et
  affiche ⚠️ dans l'onglet si l'état n'est pas `ok` (visible, sans survol : écran tactile).
  Le context processor `astroplan_enabled` disparaît.
- `planning.js` : chaque calcul (ouverture, « ↻ Recalculer », nombre de cibles) vérifie
  d'abord l'état ; s'il n'est pas `ok`, un panneau « ⚠️ » montre problème et solution et
  le calcul n'est pas lancé.

## Hors périmètre
Lien cliquable vers AstroPlan, mise à jour d'AstroPlan depuis DriftApp.
