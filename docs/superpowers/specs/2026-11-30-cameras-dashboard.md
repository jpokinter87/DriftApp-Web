# Spec — caméras Tapo sur le dashboard

## Demande (Serge, 30/11)

Serge surveille l'observatoire à distance avec deux caméras Tapo, dont il envoie déjà les
flux à ses NAS :

- **ciel** (192.168.1.53) : au sommet de la coupole ;
- **cimier** (192.168.1.54) : sur le tube, elle regarde le cimier de l'intérieur. Elle sert à
  vérifier que la coupole est bien en face du tube.

Il veut voir ces images sur le dashboard, dans l'espace libre en bas de la colonne gauche.

## Décisions (JP, 30/11)

- **Emplacement** : bas de la colonne gauche, sous le cartouche « Suivi actif ». Une seule
  vue à la fois.
- **Bascule Ciel / Cimier en un clic** (deux boutons, celui de la vue affichée est actif).
- **Plein écran** : une icône sur la vue. Le même bouton ramène à la vignette. Le plein
  écran est un calque CSS fixe sur toute la fenêtre, pas l'API Fullscreen du navigateur :
  le kiosque Firefox est déjà en plein écran, et le calque marche de la même façon en
  remote. Écran tactile : rien ne dépend du survol.
- **Images rafraîchies, pas de vidéo** pour commencer. Le Pi capture une image toutes les
  `refresh_s` secondes. Le cadre d'affichage doit pouvoir accueillir plus tard un vrai flux
  (go2rtc, WebRTC/MSE) sans être refait.

## Flux Tapo

- Le port 2020, celui qu'a cité Serge, c'est l'ONVIF (découverte, utilisé par le NAS). La
  vidéo sort en RTSP sur le port 554 :
  `rtsp://<user>:<password>@<host>:554/stream1` (HD) et `/stream2` (≈ 640×360).
- Identifiants : le « compte caméra » créé dans l'appli Tapo (Paramètres avancés → Compte
  caméra), pas le compte cloud. Le même compte sert pour le NAS.
- La vignette lit `stream2`. Le plein écran lit `stream1`, pour avoir une chance de voir les
  nuages, voire des étoiles, sur la caméra du ciel.

## Configuration (`data/config.json`, section `cameras`)

```json
"cameras": {
  "_comment": "Caméras Tapo (RTSP 554, compte caméra de l'appli Tapo). host vide = caméra absente. enabled=false = cadre masqué.",
  "enabled": false,
  "user": "",
  "password": "",
  "rtsp_port": 554,
  "refresh_s": 3,
  "timeout_s": 5,
  "ciel_host": "192.168.1.53",
  "cimier_host": "192.168.1.54"
}
```

- Ajoutée au gabarit, la section apparaît d'office sur la page Configuration (générée depuis
  le gabarit) : Serge saisit le compte caméra et coche `enabled` depuis l'interface, sans
  éditer le JSON. Le mot de passe n'est jamais versionné (gabarit vide).
- Aucune IP ni aucun chemin en dur dans le code.

## Capture (Django, à la demande)

- `GET /api/cameras/<ciel|cimier>/snapshot.jpg[?hd=1]` → `image/jpeg`.
- Capture **à la demande** : rien ne tourne tant que personne ne regarde, aucun nouveau
  service. Seule la vue affichée est demandée.
- Un verrou et un cache par caméra et par flux : si l'image a moins de `refresh_s`, elle est
  resservie sans ouvrir la caméra. Deux navigateurs (kiosque + remote) ne doublent donc pas
  la charge.
- Lecture par **PyAV** (`av`, wheels aarch64 sur PyPI, installé par `uv sync`, sans apt) :
  connexion RTSP en TCP, première image-clé décodée, encodage JPEG, fermeture. Le délai est
  borné par `timeout_s`.
- Erreurs : 404 pour une caméra inconnue, 503 avec un message court si la caméra est
  désactivée, injoignable ou sans identifiants. Le mot de passe n'apparaît jamais dans un
  message ni dans un log (l'URL RTSP est masquée).
- `GET /api/cameras/` → `{enabled, refresh_s, cameras: [{id, label, configured}]}` pour que
  le dashboard sache quoi afficher.

## Dashboard

- Cadre « Caméras » sous « Suivi actif », masqué si `enabled=false`. Le cadre lui-même porte
  les boutons Ciel / Cimier et l'icône plein écran.
- Image en 16/9, rafraîchie toutes les `refresh_s` s. L'image suivante n'est demandée
  qu'une fois la précédente chargée : pas d'accumulation si le Pi ou le réseau rame.
- Rafraîchissement suspendu quand l'onglet est caché (`visibilitychange`).
- Erreur : on garde la dernière image, avec un bandeau discret « Caméra injoignable » et
  l'heure de la dernière image.
- Le choix de la vue (ciel/cimier) est retenu dans `localStorage`.

## Développement

En mode simulation (pas de caméra en dev), la capture renvoie une image synthétique
générée par PyAV : nom de la caméra, heure, et un motif différent selon la caméra. Toute la
chaîne (API, cache, UI, plein écran) s'essaie sur la stack dev.

## Hors périmètre

- Vidéo fluide (go2rtc) : évolution possible après retour de Serge.
- Commandes PTZ, enregistrement, ONVIF.

## À valider sur le terrain

- La connexion RTSP aux deux Tapo avec le compte caméra de Serge.
- Le temps de capture sur le Pi (cible < 2 s en `stream2`) et la charge CPU pendant le
  suivi.
- La lisibilité du ciel la nuit, en vignette et en plein écran.

## Évolution 6.38.2 (02/12/2026, idée de JP)

Deux vues en permanence à droite de Cimier + Supervision : le ciel en haut (libellé et plein
écran posés sur l'image, sans barre), Cimier ou Accès en bas. Chaque vue a sa boucle
d'images et son plein écran ; deux captures par cycle au lieu d'une. Le choix Cimier/Accès
reste dans `localStorage` (`driftapp.camera`).
