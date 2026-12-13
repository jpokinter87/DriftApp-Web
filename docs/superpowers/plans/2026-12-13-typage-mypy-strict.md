# Plan : typage statique mypy, jusqu'au strict par module

Spec : `docs/superpowers/specs/2026-12-13-typage-mypy-strict.md`.

1. **Configuration** : `mypy` dans `[project.optional-dependencies] dev`, section
   `[tool.mypy]` (`files`, `explicit_package_bases`, `ignore_missing_imports` ciblé par
   `[[tool.mypy.overrides]]` sur les modules sans stubs). Étape mypy ajoutée au skill
   `/pre-push`. → vérifier : `uv run --extra dev mypy` s'exécute et retrouve les
   129 erreurs de la mesure.
2. **Défauts `= None`** : annoter `X | None` sur les paramètres concernés (`moteur_rp2040`,
   `daemon_encoder_reader`, `feedback_controller`, `config.py`, `tracker.py`,
   `tracking_logger`, `motor_ipc_writer`, `cimier_scheduler`). → vérifier : ces
   erreurs disparaissent, pytest ciblé vert.
3. **`Optional` utilisés comme renseignés** (`dome_flip_wait`, `cimier_scheduler`,
   `command_handlers`, `asiair_monitor`, `config.py`/`config_loader` `utcoffset()`,
   `hardware_detector`, `hardware_fingerprint`, `weather_provider`, `cimier_service`) :
   garde explicite ou annotation d'attribut, au cas par cas. → vérifier : 0 erreur hors
   mixins, pytest complet vert.
4. **Mixins du tracking** : annotations des attributs partagés dans une base commune
   héritée par les mixins et `TrackingSession`. → vérifier : mode normal à 0, pytest
   complet vert. Livraison (bump patch).
5. **Strict par module**, un ou deux modules par livraison, dans l'ordre de la spec ;
   chaque module ajouté à l'override `strict = true`. → vérifier : mypy à 0, pytest
   ciblé vert.

Risques : changer une signature publique en l'annotant (on n'en change que le type,
jamais le défaut ni le comportement) ; garde ajouté qui modifierait un chemin d'exécution
(chaque garde reproduit le comportement actuel, ou lève là où l'ancien code aurait levé
`TypeError`).

## État au 13/12/2026

Étapes 1 à 5 faites : zéro erreur mypy (CI), et en strict `ipc_manager`,
`motor_ipc_writer`, `moteur_rp2040`, `feedback_controller` (poussés en 6.43.15–16),
`command_handlers`, `motor_service`, `core.tracking.*` (**commits locaux non poussés**,
choix de JP : pas de mise à jour OTA sans changement visible). À livrer avec le
prochain changement fonctionnel : bump, ligne de CHANGELOG pour le typage strict de
ces trois lots, push.

Suites possibles, non planifiées : le reste de `core/hardware/` et de `services/`
(cimier), `web/` (avec `django-stubs`), et une interface commune déclarée pour
`MoteurRP2040`/`MoteurSimule` (`moteur: Any` dans `tracking_base.py`).
