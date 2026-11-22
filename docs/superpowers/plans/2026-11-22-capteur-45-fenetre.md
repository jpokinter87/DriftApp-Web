# Plan — capteur 45° : fenêtre de ±3°

Spec : `docs/superpowers/specs/2026-11-22-capteur-45-fenetre.md`.

1. Tests de la spec dans `tests/test_ems22d_force_calibration.py` → vérifier qu'ils échouent.
2. `ems22d_calibrated.py` : constante `SWITCH_WINDOW_DEG`, test de distance dans
   `process_switch` quand `self.calibrated`, log du front ignoré → tests verts.
3. ruff sur les fichiers touchés, pytest du démon puis suite complète.
4. Registre (entrée capteur 45°), bump 6.32.1, CHANGELOG, commit, push.
