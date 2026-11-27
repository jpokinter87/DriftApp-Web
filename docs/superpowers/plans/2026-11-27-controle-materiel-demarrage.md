# Plan — contrôle du matériel au démarrage

Spec : `docs/superpowers/specs/2026-11-27-controle-materiel-demarrage.md`.

1. `ems22d_calibrated.py` : `gpio_chip` dans le JSON publié (test dans
   `tests/test_ems22d_force_calibration.py`).
2. `core/hardware/hardware_fingerprint.py` (stdlib) : `relever`, `comparer`, `verifier`
   (lecture/écriture de la référence) ; tests `tests/test_hardware_fingerprint.py` d'abord.
3. Vue `hardware_check` + route `api/health/hardware_check/` ; tests dans
   `tests/test_health_views.py`.
4. Dashboard : bandeau `#hardware-banner` + `refreshHardwareBanner()` (recheck 30 s en panne).
   Page Système : section « Contrôle du matériel ». Contrôle visuel en dev
   (http://localhost:8080/) en forçant un verdict.
5. ruff, tests, suite complète ; registre « À valider », bump 6.33.0, CHANGELOG, commit, push.
