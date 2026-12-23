---
name: pre-push
description: >-
  Conditions à remplir avant un commit/push sur le dépôt DriftApp Web (contrôle de
  coupole astronomique). Déroule en une passe : tests pytest ciblés sur le périmètre
  touché, ruff format + check, détection de valeurs terrain codées en dur (IP/host/
  device/IPC) dans le diff, bump de pyproject.toml (systématique), rédaction d'un message de commit
  conventionnel, puis commit + push. À utiliser quand
  l'utilisateur s'apprête à pousser : « je vais pousser », « commit + push »,
  « prépare le push », « pousse les changements », ou avant toute écriture vers
  origin/main.
---

# pre-push — conditions de sortie avant un push DriftApp

Objectif : pousser sur `main` une version que l'OTA peut installer sur le Pi sans risque. JP a
autorisé commit + push d'office en fin de tâche, une fois les conditions ci-dessous remplies,
sauf s'il demande d'attendre. Jamais de push forcé.

L'ordre est libre. Une condition rouge se corrige, puis se revérifie. Rendre la main à JP
seulement si la correction sort du périmètre ou change une valeur terrain.

## Point de départ

```bash
python3 .claude/skills/pre-push/scripts/check_push_readiness.py --repo .
```

En lecture seule : fichiers concernés, valeurs en dur ajoutées, tests à lancer, version.

## Conditions

1. **Tests verts** : `uv run --extra dev pytest <tests du périmètre> -q`. Suite complète si le
   script signale du code partagé (`config.py`, `config_loader.py`, `ipc_manager.py`,
   `tracker.py`).
2. **Format et lint propres sur tout le dépôt**, comme en CI :
   `uv run --extra dev ruff format --check .` et `uv run --extra dev ruff check .`.
   Le dépôt est propre : toute erreur vient du changement en cours.
3. **Typage** : `uv run --extra dev mypy` sans erreur. Un module de l'override strict de
   `pyproject.toml` n'en sort jamais. Les attributs partagés par les mixins du tracking se
   déclarent dans `core/tracking/tracking_base.py`.
4. **Aucune valeur terrain en dur** (IP, `/dev/tty`, `/dev/shm`, localhost) ajoutée dans
   `core/`, `services/` ou `web/` : elle va en configuration, avec un défaut neutre (`""`, `0`,
   `False`). Les valeurs existantes de `data/config.json` sont calibrées sur le terrain : ne pas
   les changer sans accord de JP.
5. **Version** : bump de `pyproject.toml` à chaque push (patch par défaut, mineur pour un
   milestone), sinon l'OTA ne propose rien. Ajouter la ligne en tête du tableau de
   `CHANGELOG.md`, lancer `uv lock` et inclure `uv.lock` : la CI le vérifie.
6. **Commit** : `type(scope): description`, dans le style de l'historique. N'ajouter que les
   fichiers du changement.

## Compte rendu

Version, résultats réels des contrôles, fichiers inclus, message de commit.
