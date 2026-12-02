# Plan — bouton zip des logs et protections de logs/

Spec : `docs/superpowers/specs/2026-12-02-bouton-zip-logs.md`.

1. Django sans logs écrivables : test `manage.py check` avec `DRIFTAPP_LOGS_DIR`
   en lecture seule (rouge), puis repli console dans `settings.py`.
2. `logs_subdir()` : racine créée en root rendue au propriétaire du dépôt + test.
3. `shutdown_pi.sh` : `chown` de `logs/` après `mkdir -p` + test.
4. Vue `logs_zip` + route + tests (contenu, `zip_info.txt`, fichier illisible
   sauté, rien de supprimé).
5. Bouton « 📦 Logs » dans la barre du haut ; capture 720p nuit et jour.
6. ruff, pytest, CHANGELOG, bump 6.37.0, registre, push ; message à Serge.
