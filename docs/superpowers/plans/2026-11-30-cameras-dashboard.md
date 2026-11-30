# Plan — caméras Tapo sur le dashboard

Spec : `docs/superpowers/specs/2026-11-30-cameras-dashboard.md`.

1. Dépendance `av` (PyAV) dans `pyproject.toml`, `uv lock`. Vérifier qu'un wheel aarch64
   existe pour la version de Python du Pi.
2. Section `cameras` dans `data/config.template.json`. Vérifier qu'elle remonte sur la page
   Configuration et que le merge structurel l'ajoute aux `config.json` existants.
3. `core/hardware/camera_snapshot.py` : construction de l'URL RTSP (masquée dans les
   messages), capture PyAV (TCP, timeout, première image-clé → JPEG), source simulée, cache
   et verrou par (caméra, flux). Tests `tests/test_camera_snapshot.py` d'abord : cache
   resservi sous `refresh_s`, timeout → erreur sans mot de passe, caméra non configurée,
   image simulée en JPEG valide.
4. App Django `web/cameras/` : `GET /api/cameras/` et
   `GET /api/cameras/<id>/snapshot.jpg[?hd=1]` (404/503). Tests des vues.
5. Dashboard : cadre sous « Suivi actif » (`dashboard.html`), boutons Ciel/Cimier, icône
   plein écran (calque CSS, même bouton pour revenir), boucle de rafraîchissement
   (`dashboard.js`), styles (`dashboard.css`, + Tailwind recompilé si de nouvelles classes).
   Contrôle visuel sur la stack dev (http://localhost:8080/) : bascule, plein écran,
   erreur, thèmes jour/crépuscule/nuit.
6. ruff, tests ciblés puis suite complète ; registre `docs/chantiers.md` (« À valider »
   terrain), bump 6.34.0, CHANGELOG, commit, push. Message à Serge : créer le compte caméra
   s'il ne l'a plus, puis le saisir dans Configuration → cameras.
