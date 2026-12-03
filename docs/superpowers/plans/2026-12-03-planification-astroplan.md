# Plan — Planification AstroPlan dans DriftApp

Spec : [2026-12-03-planification-astroplan.md](../specs/2026-12-03-planification-astroplan.md)

## Partie A — AstroPlan (dépôt séparé, livrée en premier)

1. Modèle `FreeTargetSpec` + champ `pinned_free_targets` dans `ApiPlanRequest`
   (`src/astroplan/api/routes/planner.py`) ; fabrique de `Target` ad hoc.
   → vérifier : tests API plan (cible libre seule, libre + remplissage, coordonnées
   invalides → 422).
2. Enregistrement d'une soirée contenant une cible libre (`/planner/sessions`).
   → vérifier : test aller-retour sauvegarde / relecture.
3. Conventions AstroPlan : commit `feat(planner): …` (bump auto par le hook), README +
   manuel si l'API publique change, `npm run build`, push.

## Partie B — DriftApp

1. Config `astroplan` (`url`, `timeout_s`) : dataclass, template, aide
   (`config_resilience`). → `tests/test_config_loader.py`, test des aides.
2. Client `core/astroplan_client.py` (urllib, sans dépendance) : sites/rigs par défaut,
   recherche catalogue, plan, sessions (lister, supprimer, créer).
   → tests avec AstroPlan simulé.
3. Objet sélectionné mémorisé côté serveur (`POST /api/planning/selection/`, appelé par
   `searchObject`, `applyManualCoords`, `importAsiair`).
4. App Django `planning` : `GET plan/`, `POST save/`, page `/planification/`.
   → `tests/test_planning_views.py`.
5. Page : template + JS (créneaux, courbe Chart.js déjà embarqué, sélecteur 1–4,
   bouton Enregistrer), onglet dans la nav.
6. Vérification dev : AstroPlan local (`uv run astroplan`), DriftApp port 8080.
7. CHANGELOG, bump mineur, chantier « à valider », commit + push.

Risques : durée du calcul AstroPlan (plusieurs secondes → indicateur d'attente, timeout
30 s) ; deux dépôts à garder compatibles (DriftApp vérifie la version d'AstroPlan via
`/api/system/version` et prévient si `pinned_free_targets` n'est pas supporté) ; une
session Claude AstroPlan (`astroplan-d4`) peut travailler dans le même dépôt.
