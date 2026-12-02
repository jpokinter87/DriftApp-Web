# Bouton « Logs » (zip sécurisé) et logs/ recréé au mauvais propriétaire

**Date** : 02/12/2026, validée par JP.

## Incident

Le 02/12, `logs/` du Pi a été effacé entier entre le zip de 8 h 50 et 11 h 14 (aucun
code DriftApp ne le supprime : fausse manœuvre en fabriquant le zip à la main,
`zip -m` ou dossier vidé). À 11 h 14, l'extinction par l'interface
(`scripts/shutdown_pi.sh`, en root) a recréé `logs/` **au nom de root**. Au
redémarrage, les services en `slenk` (Django, `ems22d`, `asiair_monitor`) ne
pouvaient plus créer leur sous-dossier : Django plantait dans ses settings
(`logs_subdir("web")`, `PermissionError`), en boucle, dashboard inaccessible.

## Décisions (JP, 02/12)

- Bouton « 📦 Logs » dans la barre du haut du dashboard, à côté de « ↻ MAJ ».
- Le zip contient **tout `logs/`**, comme les zips faits à la main (format lu par
  `/analyse-nuit` et `chronologie_nuit.py` : chemins `logs/...`).
- Les deux protections dans la même version (6.37.0).

## Conception

- **Vue** `GET /api/health/logs/zip/` : parcourt `logs_root()` en **lecture seule**,
  écrit le zip dans un fichier temporaire (pas en mémoire), le renvoie en pièce
  jointe `driftapp_logs_AAAA-MM-JJ_HHMM.zip`. Un fichier illisible est sauté, pas
  bloquant. Le zip contient aussi `logs/zip_info.txt` : version de DriftApp, heure
  de génération, fichiers sautés. Aucune suppression, aucun déplacement.
- **Bouton** : simple lien `<a href=… download>` stylé comme « ↻ MAJ » (tactile,
  44 px) ; Firefox enregistre dans `~/Téléchargements`.
- **Extinction** : `shutdown_pi.sh` rend `logs/` au propriétaire du dépôt après le
  `mkdir -p` (comme il le fait déjà pour `shutdown.log`) ; ça répare aussi un
  `logs/` resté au nom de root.
- **Services root** : `logs_subdir()` qui crée lui-même la racine `logs/` en root la
  rend au propriétaire du dépôt ; ses sous-dossiers restent à root (inchangé).
- **Django** : si `logs/web/` ne peut être créé ou écrit, Django démarre quand même,
  logs vers la console seulement (journal systemd) : le dashboard reste joignable.
