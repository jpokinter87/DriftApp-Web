# Plan — vérification des mises à jour robuste

Spec : `docs/superpowers/specs/2026-11-22-maj-verification-robuste.md`.

1. Tests `tests/test_update_checker.py` (réparation sur dépôt réel, enchaînement dans
   `check_for_updates`) → échouent.
2. `repair_git_objects()` + second fetch + `error` → verts.
3. `dashboard.js` `checkForUpdates` : `log(..., 'warning')` sur chaque échec ; `node --check`.
4. ruff, tests ciblés puis suite complète ; registre (entrée MAJ → « À valider »), bump
   6.32.2, CHANGELOG, commit, push.
