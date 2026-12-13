# Typage statique mypy, jusqu'au strict par module

## Origine : question de JP sur une migration Rust (13/12/2026)

Le but recherché est la fiabilité. Une réécriture en Rust est écartée (coût, perte des
tests, astropy et Django sans équivalent) ; on prend le filet de sécurité du typage
statique, sans changer le comportement.

## Mesure de départ (13/12, `uv run --with mypy`, `core/` + `services/`, 62 fichiers)

- Sans `--explicit-package-bases`, mypy s'arrête tout de suite : `core/config/config_resilience.py`
  est vu sous deux noms de module (`config.` et `core.config.`).
- **Mode normal** : 129 erreurs dans 20 fichiers.
  - 93 `attr-defined` dans les mixins du tracking (corrections 49, goto 26, méridien 9,
    état 7) : attributs de `TrackingSession` utilisés via `self` sans déclaration.
  - 36 autres, presque toutes des `None` non déclarés : défauts `x: float = None`
    (`moteur_rp2040`, `daemon_encoder_reader`, `feedback_controller`, `config.py`,
    `tracker.py`, `tracking_logger`, `motor_ipc_writer`, `cimier_scheduler`), attributs
    `Optional` utilisés comme renseignés (`dome_flip_wait._fin`, `cimier_scheduler`
    ligne 479, `command_handlers._jnow`, `asiair_monitor` ligne 156), `weather_provider`
    et `hardware_fingerprint` (types d'attributs inférés à `None`).
  - Les cas suspects vérifiés à la main sont des invariants tenus par l'ordre des appels :
    **aucun bug actif trouvé**. Le gain attendu est contre les régressions futures.
- **Mode `--strict`** : 552 erreurs dans 38 fichiers (187 `no-untyped-def`,
  106 `attr-defined`, 95 `no-untyped-call`, 85 `type-arg`). Plus gros fichiers :
  `motor_service` 82, `tracking_corrections_mixin` 70, `cimier_simulator` 69,
  `tracker` 49, `tracking_state_mixin` 44, `moteur_rp2040` 31.

## Décisions

1. mypy entre dans l'extra `dev` ; configuration dans `pyproject.toml` (`[tool.mypy]`) :
   `files = core, services`, `explicit_package_bases`, imports sans stubs ignorés
   (astropy, astroquery, erfa, openpyxl, serial, rp2, machine…).
2. Paliers, chacun livré seul avec tests verts et sans changement de comportement :
   1. Configuration + intégration à `/pre-push`.
   2. Les 36 erreurs hors mixins : déclarer `Optional`, et là où un invariant est
      implicite, un garde explicite (pas de `# type: ignore` sans justification écrite).
   3. Mixins : attributs partagés déclarés une seule fois (annotations de classe dans
      une base commune), mode normal à 0.
   4. Strict par module via `[[tool.mypy.overrides]] strict = true`, ordre :
      `ipc_manager`, `motor_ipc_writer`, `moteur_rp2040`, `feedback_controller`,
      `command_handlers`, `motor_service`, puis `core/tracking/`. **Cliquet** : un module
      passé en strict ne revient pas en arrière.
3. Correction de code limitée à ce que mypy exige ; un vrai bug découvert en route est
   signalé et traité à part (test qui le reproduit d'abord).

## Hors périmètre

- `web/` (Django demanderait `django-stubs`) : à décider plus tard.
- `core/hardware/cimier_simulator.py` et `scripts/` : outils de dev, mode normal seulement.
- `firmware/` (MicroPython) : étude Rust notée dans `docs/chantiers.md`.

## Critères de succès

- `uv run --extra dev mypy` sans erreur à chaque palier livré ; pytest complet vert.
- Palier 3 atteint : mode normal à 0 sur `core/` + `services/`.
- Palier 4 : la liste des modules stricts ne fait que croître.
