# Chantiers DriftApp

Registre unique des chantiers ouverts, tenu par le skill `/chantiers`. Un chantier fini
sort du registre : son histoire est dans `CHANGELOG.md`, les specs et plans
(`docs/superpowers/`) et git. Dates au format JJ/MM/AAAA, versions = `pyproject.toml`.

## À valider sur le terrain

Code livré et poussé, jamais vu fonctionner sur le Pi (ou une partie seulement).

### Antigel sans butées et parking sur le capteur 45° (6.43.8)
- **Ouvert le** 08/12/2026, livré en 6.43.8 (antigel suspendu quand les butées sont
  injoignables, retour abandonné si la case est décochée ; commande moteur `park` = GOTO
  puis balayage du capteur 45°).
- **État** : nuit du 07/12 (Pi en 6.43.5). 05:50:00 retour antigel, 05:50:03 l'Uni+
  s'éteint (chute de tension au démarrage du moteur, batteries 11,22 V au repos, −2,8 °C) ;
  `poll_switches_lost blind_s=3.0` → 24 V coupé, moteur 3 s seulement (le « 26 s » craint
  par Serge n'a pas eu lieu). Puis 56 retours refusés au contrôle préalable jusqu'à 08:25,
  y compris après la case décochée à 07:03:22. Parking 07:03:28 : GOTO 45° arrêté à
  44,5° encodeur ; capteur déclenché à 46,59° encodeur à 07:40:54 → 1,6° de dérive
  depuis 16:50, coupole à ~43° réels, pas de charge. Uni+ toujours absent à 08:28.
  Fronts parasites récurrents vers 326–339° (`front ignoré`), bien filtrés.
- **Prochaine étape** : nuit en 6.43.8. Parking → `ipc_command | type=park` puis
  `parking_calibration | status=ok` (ou `park | capteur 45° franchi pendant le GOTO`),
  coupole en charge sans jog. Perte de l'Uni+ → un seul `antifreeze_suspended`, plus de
  `antifreeze_return` ensuite ; case décochée pendant le décollement →
  `antifreeze_return_abandoned`. Une dérive > 3° ferait échouer le balayage (front ignoré
  par le démon) → `parking_calibration | status=degraded`, à surveiller.
- **11/12 (Serge, WhatsApp, sans zip)** : « le parking marche bien et m'a amené la
  coupole à 45° exactement » → parking sur capteur **validé à l'œil** ; lignes de log non
  vues (zip à demander). Reste à valider : la partie antigel (perte d'Uni+, case décochée).
  Remarque de Serge : le dépassement `switch_overshoot_deg` (0,5°, v6.16, prévu pour ne pas
  laisser la lamelle du microswitch appuyée) n'a plus de sens avec le capteur optique ;
  la coupole s'arrête vers 45,3° au lieu de 45°. « Vraiment secondaire » selon lui.
  **Retiré en 6.43.9** : à valider, plus de `step=switch_overshoot` dans les logs et
  coupole arrêtée au capteur (≈ 45,0°) au parking.
- **Nuit du 11 au 12/12 (zip `logs/terrain/2026-12-11.zip`, Pi en 6.43.8, +6 → 0 °C)** :
  ✅ parking validé dans les logs, par ses deux chemins. 20:23:39 `type=park` (fermeture
  manuelle), capteur franchi pendant le GOTO → `park | capteur 45° franchi pendant le
  GOTO` ; 08:44:43 fermeture automatique (mode passé de manuel à semi à 08:44:41) → GOTO,
  balayage, `parking_calibration | status=ok` (écart 0,25° après 9 h). Un seul retournement
  de monture (05:45:28 `pier_east`) suivi par la coupole en 51 s (+76°, 05:46:01 → 05:46:52).
  Antigel : 12 impulsions, 11 retours, 0 `fell_back`, 0 `cimier_stalled`. L'Uni+ est resté
  joignable toute la nuit (batteries 11,70 V au plus bas), donc `antifreeze_suspended` et
  `return_abandoned` n'ont pas pu être exercés. Cimier resté ouvert de 06:45 (arrêt manuel du
  suivi) à 08:46, en mode manuel. À 08:45:30, une ouverture puis une fermeture 8 s plus
  tard, venues du dashboard (aucun `automation_close_sent`). Au parking de 20:25, le capteur
  a été vu deux fois : en descendant à 46,95° encodeur, puis en remontant à 43,67°. Les deux
  sens de passage donnent donc 1,3° d'écart. Le balayage passe toujours en montant : la
  « dérive » mesurée en descendant (1,95° ici, 1,6° le 07/12) est sans doute surestimée
  d'environ 1,3°.
- **Terrain** : batteries trop justes par grand froid (12,24 → 11,22 V en 13 h, recharge
  diurne insuffisante) ; Serge envisage `interval_s` 3 → 15 min (conseillé : 6). Le 04/12,
  même pente avec et sans antigel : la consommation de fond domine probablement.
- **Réf.** : `docs/superpowers/{specs,plans}/2026-12-08-antigel-butees-perdues-et-parking-capteur.md`.

### Onglet « Planification » relié à AstroPlan (6.41.0)
- **Ouvert le** 03/12/2026. Soirée AstroPlan autour de l'objet choisi, bouton
  « Enregistrer dans AstroPlan ». AstroPlan 0.26.0 (cibles libres par AD/Déc) poussé le
  même jour. Spec/plan : `docs/superpowers/{specs,plans}/2026-12-03-planification-astroplan.md`.
- **À décider** : où tourne AstroPlan pendant les nuits (Pi ou PC de l'observatoire),
  puis renseigner `astroplan.url` sur le Pi (vide aujourd'hui = onglet masqué).
- **05/12** : Serge ne trouve pas l'onglet (adresse vide sur le Pi, et AstroPlan pas à
  jour). **6.42.0** : onglet toujours visible, ⚠️ et panneau « problème + solution »
  quand AstroPlan n'est pas utilisable (adresse vide, injoignable, trop ancien), API
  `/api/planning/etat/`. Spec/plan : `docs/superpowers/{specs,plans}/2026-12-05-onglet-planification-toujours-visible.md`.
- **05/12, décidé** : AstroPlan tourne à demeure sur le Pi (Serge l'ouvrira aussi depuis son PC
  et sa tablette). **6.43.0** : `scripts/install_astroplan.sh` (service `astroplan`, port
  8765 ouvert au réseau local, reprise des données du PC) ; AstroPlan **0.28.0** se relance
  seul après « ↻ MAJ » sous le service.
- **À valider (installation)** : Node.js 20+ présent ou installé ; script terminé avec
  « AstroPlan x.y.z répond » ; données du PC reprises (sites, matériel, journal) ; AstroPlan
  revenu après un redémarrage du Pi ; ouvert depuis le PC ; « ↻ MAJ » → page rechargée seule ;
  tenue du Pi pendant un calcul de soirée en plein suivi.
- **À valider** : onglet présent avec ⚠️ tant que l'adresse est vide, panneau lisible
  au doigt sur le kiosque ; ⚠️ disparu une fois l'adresse saisie et AstroPlan à jour ; soirée affichée pour une
  cible Messier et pour une cible ASIAIR faible ; soirée enregistrée visible dans
  AstroPlan (Planifier → Sessions sauvegardées) ; tenue du Pi si AstroPlan y tourne.

### Nom de la cible importée de l'ASIAIR (6.40.0)
- **Ouvert le** 03/12/2026. Objet le plus proche de la position de la monture : OpenNGC
  embarqué, puis cache des recherches, puis SIMBAD. Spec/plan :
  `docs/superpowers/{specs,plans}/2026-12-03-nom-cible-asiair.md`.
- **À valider** : bouton ASIAIR sur une cible Messier/NGC → son nom dans le cartouche
  Suivi ; sur une cible faible (MWP 1…) → nom SIMBAD (branche jamais vue en vrai : SIMBAD
  était en panne le 03/12) ; le Pi atteint bien `simbad.cds.unistra.fr`.

### Protection antigel du cimier (6.39.0)
- **Ouvert le** 03/12/2026. Case « Protection antigel » (décochée par défaut) ; cimier
  ouvert et ≤ 3 °C : impulsion 1,5 s vers la fermeture, 3 min plus tard retour en butée
  haute, etc. Spec/plan : `docs/superpowers/{specs,plans}/2026-12-03-protection-antigel-cimier.md`.
- **À valider** : la section `cimier.antifreeze` arrive dans le `config.json` du Pi ;
  case décochée, `antifreeze … would_pulse` une fois par nuit froide dans le journal ;
  cochée, le cimier quitte bien la butée haute en 1,5 s (sinon `cimier_stalled` →
  allonger `pulse_s`) et y revient au créneau suivant ; régler `threshold_c`,
  `pulse_s`, `interval_s` ; consommation des batteries sur une nuit froide.
- **Nuit du 04 au 05/12 (zip `logs/terrain/2026-12-04.zip`, −1,5 °C)** : ✅ section
  présente, `would_pulse` case décochée (17:04), case cochée à chaud (17:35), 130
  impulsions sans un seul `cimier_stalled`, fermeture du matin normale (22,0 s à 06:49,
  contre 9 calages le 01/12 à −4 °C). Serge a réduit `pulse_s` à 0,8 s (redémarrage à
  17:40) : le cimier retombe en butée haute sous son poids, 85 retours sur 129 en `noop
  already_open` → un mouvement toutes les 6 min. Batteries 12,50 → 11,45 V, même pente
  que le 01/12 sans antigel. **6.41.5** : `pulse_s`/`interval_s` relus à chaud,
  impulsion immédiate si le cimier est retombé (`antifreeze_fell_back`).
- **Reste à valider** : nuit à `pulse_s` 1,5 s (le cimier ne retombe plus ?), une
  impulsion toutes les 3 min en cas de retombée (`antifreeze_fell_back` suivi d'un
  `antifreeze_pulse` à la même seconde), réglage changé en séance
  (`antifreeze_setting_changed`) ; moteur entraîné hors tension par le poids : sans
  gravité à cette vitesse a priori, à surveiller.
- **Nuit du 06 au 07/12 (zip `logs/terrain/2026-12-07.zip`, −0,4 à −2,2 °C)** : ✅ case
  cochée toute la nuit, `pulse_s` 1,5 s : 176 impulsions, 122 retours, 0
  `cimier_stalled` ; fermeture du matin normale (24,4 s à 07:15:49, −2,2 °C). Le cimier
  retombe encore seul en butée haute environ une fois sur trois (51
  `antifreeze_fell_back`). Batteries 12,34 → 11,35 V, même pente que le 04/12.
  Impulsions 50 s et 63 s après les ouvertures de début de suivi (17:53:56, 01:22:10)
  → corrigé en 6.43.6. Impulsion à 07:13:35 pendant l'attente du parking avant la
  fermeture du matin → **6.43.7** : rien tant que `close_pending`. Un `fell_back` noté
  `t_c=None` (07:13:23), sonde revenue à 07:13:35.
- **07/12, 16:59 → 17:06 (zip `logs/terrain/2026-12-07.zip`, +0,2 °C)** : l'impulsion
  partait 2 s puis 7 s après l'arrivée en butée haute d'une ouverture manuelle
  (16:59:30 → 16:59:32, 17:02:30 → 17:02:37). Serge avait l'impression que le cimier
  repartait avant d'arriver en haut, et il a décoché la case. Cause : une commande
  normale remettait le décollement à zéro sans repousser le créneau. **6.43.6** :
  `start_delay_s` (600 s) après toute commande normale ; état « ENTROUVERT » au repos
  entre les butées.
- **À valider (6.43.6 / 6.43.7)** : ouverture manuelle sous 3 °C, case cochée → premier
  `antifreeze_pulse` au moins 10 min après le `cycle_end action=open` ; le badge affiche
  ENTROUVERT pendant le décollement ; aucun `antifreeze_*` entre
  `automation_close_triggered` et `automation_close_confirmed`.
- **Nuit du 07 au 08/12 (zip `logs/terrain/2026-12-07_nuit.zip`, −3,5 °C)** : Pi resté en
  **6.43.5** (6.43.6/6.43.7 poussées pendant la session, pas installées : leurs points
  restent à valider). Case cochée : 133 impulsions, 0 `cimier_stalled` jusqu'à la perte
  de l'Uni+ à 05:50:03 (voir « Antigel sans butées… » ci-dessous).

### Dashboard réorganisé, croquis de Serge (6.38.0) et colonne gauche fixe (6.38.1)
- **Ouvert le** 02/12/2026. Caméras à droite de Cimier + Supervision ; Supervision en
  trois blocs avec icône (batteries, températures, pluie). 6.38.1 : cartouche Suivi
  toujours présent (gris / vert) avec nom, Az/Alt et AD/Déc JNow ; Méridien toujours affiché.
- **À valider** : sur l'écran 720p du kiosque, tout tient sans défiler ; la ligne
  « Mode auto » du Cimier reste sur une ligne ; plein écran des caméras OK ; AD/Déc du
  cartouche Suivi identiques à celles de l'ASIAIR pendant un suivi.

### Bouton « ⤓ Logs » et logs/ au mauvais propriétaire (6.37.0)
- **Ouvert le** 02/12/2026. `logs/` du Pi effacé entre 8 h 50 et 11 h 14 (zip fait à la
  main), recréé en root par l'extinction de 11 h 14 → Django en boucle d'échec
  (`status=1/FAILURE`), dashboard « Unable to connect ». Réparation envoyée à Serge :
  `sudo chown -R slenk:slenk ~/DriftApp/logs` puis redémarrage de `driftapp_web`,
  `ems22d`, `asiair_monitor`. Question posée : comment il fabrique le zip.
- **02/12** : ✅ droits réparés, dashboard revenu, mises à jour de nouveau possibles (JP).
- **À valider** : MAJ ≥ 6.37.0 appliquée ;
  bouton « ⤓ Logs » → fichier dans `~/Téléchargements`, que Serge envoie à la place
  de son zip ; `/analyse-nuit` le lit sans retouche.

### Sonde de température extérieure et indicateur de gel (6.35.0)
- **Ouvert le** 02/12/2026. Sonde câblée par Serge sur le Plus Uni .87
  (`Temperature.GetStatus?id=100` → `{"tC": 2.8}` le 02/12 à 11:03). Pastille
  « Extérieur » du panneau Supervision, zones vigilance ≤ 3 °C / gel ≤ 0 °C, journal
  de nuit, ligne « Température » de la frise Session.
- **À valider** : après la MAJ, la section `cimier.temperature` arrive dans le
  `config.json` du Pi par le merge structurel (clé nouvelle) ; pastille affichée avec
  une valeur proche de celle de Serge ; dans le zip suivant,
  `cimier_event=temperature … reason=start` puis des relevés `periodic` toutes les
  5 min, et `reason=change` au passage de 3 °C et de 0 °C.
- **6.36.0** : sonde intérieure sur le Uni+ .84 (`id=100` supposé, à confirmer par
  Serge : `http://192.168.1.84/rpc/Temperature.GetStatus?id=100`), information seule.
  À valider : pastille « Int. » avec une valeur plausible coupole sous tension, « Int.
  hors tension » coupole coupée ; `indoor_t_c` dans les relevés `temperature` du zip.
- **Suite** : anti-gel du cimier → chantier « Protection antigel du cimier (6.39.0) ».

### Bascule de la coupole sur le côté du pied ASIAIR
- **Ouvert le** 21/10/2026. Livré en 6.24.0 (monture en retard : la coupole attend le
  feu vert de l'ASIAIR) et en 6.26.0 (monture retournée en avance : cible = abaque au
  méridien DriftApp + 30 s, tenue jusqu'au transit).
- **État** : la règle 6.24 a fonctionné le 23/10 à 23:17 (attente de 72 s, arrivée en
  même temps que la monture). Le chemin 6.26 « monture en avance » n'a jamais été
  exercé (aucune ligne `dome_flip_early_*`).
- **Prochaine étape** : à chaque nuit avec retournement, chercher `dome_flip_*` dans la
  chronologie (`/analyse-nuit`). Le méridien DriftApp tombe environ 55 s avant celui de
  l'ASIAIR.
- **En cours** : à partir du 26/10/2026, Serge profite de la pleine lune (pas de photo
  possible) pour enchaîner des passages au méridien. Les zips de ces nuits serviront à
  juger l'algorithme de bascule : retard entre la coupole et la monture à chaque passage,
  cas `dome_flip_early_*` éventuels, décalage DriftApp/ASIAIR (55 s, à rapprocher de
  l'angle horaire décalé de +82 s noté dans « Plus tard »).
- **Nuit du 26/10** : un seul passage (cible ASIAIR à 80° de hauteur). La règle 6.24 a
  encore fonctionné (`dome_flip_wait_end reason=pierside waited_s=66` à 19:36:33). Mais
  la bascule s'est faite en deux temps, −97,3° puis −38,4° : l'abaque interpolait entre
  les colonnes 180° et 182°, de part et d'autre du saut. Corrigé en 6.28.5 : passé 180°,
  la branche d'après est prise.
- **Nuit du 27/10** (NGC 7354, Déc +61°, 72,6° de hauteur) : 6.28.5 **validé**, une seule
  ligne `meridian_transit delta=+83.2` (313,4° → 36,6°). Règle 6.24 OK une 3e fois :
  `dome_flip_wait_start` 20:54:51, retournement ASIAIR 21:07:51, côté du pied changé
  21:08:04 (`dome_flip_wait_end reason=pierside waited_s=793`), coupole arrivée 21:09:00
  (`resync` écart +0,4°), monture de nouveau en suivi 21:09:09. Attente longue due au
  site faux de la monture (voir « Alerte méridien de l'ASIAIR décalé »).
- **Nuits du 31/10 et du 2/11** (zip `logs/terrain/2026-11-02.zip`) : règle 6.24 OK deux
  fois de plus, attentes revenues à la normale : `dome_flip_wait_end reason=pierside
  waited_s=56` le 31/10 à 22:19:30, `waited_s=36` le 3/11 à 02:50:40, puis
  `meridian_transit delta=+62.8` (336,0° → 38,8°) en un seul mouvement et `resync` écart
  +0,1°. Toujours aucun `dome_flip_early_*`.
- **Réf.** : specs `2026-10-21-bascule-coupole-signal-asiair.md`, `2026-10-23-monture-retournee-en-avance.md`.

### Cimier bloqué : arrêt anticipé du moteur (6.31.4)
- **Ouvert le** 07/11/2026. Nuit du 06/11 (zip `logs/terrain/2026-11-06.zip`), 4 °C,
  humide : 9 fermetures manuelles (05:54 → 06:05) puis 27 relances auto (06:41 →
  08:51) en `cycle_timeout`. `open_switch=true` sur tout le cycle : le cimier n'a jamais
  quitté la butée haute, moteur 26 s « à vide » (Serge : aucun claquement des rouages).
  Relance n° 27 réussie à 08:56:35 (butée libérée en < 1 s, course de 22 s) une fois
  réchauffé. Hypothèse mécanique : transmission qui patine (accouplement humide/gelé),
  pas un blocage dur. La relance de fermeture (6.21.0 → 6.24.1) est **validée** par
  cette nuit (`automation_close_confirmed retries=27`) ; limite connue : la relance est
  oubliée si `cimier_service` redémarre.
- **6.31.4** : butée de départ encore enfoncée après `cimier.departure_timeout_s` (5 s ;
  terrain : libérée en 0,05 à 0,61 s sur tous les cycles normaux d'oct.–nov.) → moteur et
  24 V coupés, `poll_stalled`, `cycle_end result=stalled error=cimier_stalled`, dashboard
  « Bloqué : le moteur tourne mais le cimier n'a pas quitté sa butée ». Rythme des
  relances inchangé (choix JP). Dev : `curl "http://127.0.0.1:8001/dev/stall?on=1"`.
- **Prochaine étape** : à la prochaine nuit froide, chercher `poll_stalled` et
  `result=stalled` ; vérifier qu'aucun cycle normal n'est coupé à tort (aucun
  `poll_stalled` suivi d'une course réussie à la relance suivante en < 1 s).
  Inspection de la transmission (pignon, accouplement, vis sur l'axe) demandée à Serge le
  07/11 avec l'annonce de la 6.31.5 : photo attendue.
- **27/11, 17:31 (gel, zip `logs/terrain/2026-11-27.zip`)** : 1er vrai `poll_stalled`.
  À l'ouverture, butée « fermé » encore enfoncée 5 s après `motor_on` → moteur et 24 V
  coupés, message « Bloqué » affiché (capture `logs/terrain/2026-11-27/`). Relance de
  Serge à 17:34 : butée libérée en 0,24 s, course **24,6 s** (normale : 24,6–25,5 s),
  donc le cimier n'avait pas bougé au 1er essai : vrai blocage, pas une coupure à tort.
  L'arrêt anticipé est **validé** (5 s au lieu de 26 s à vide). Même tableau que le
  06/11 : transmission qui patine ou collée par le gel. Demandé à Serge : moteur entendu
  au 1er essai ? photo de la transmission ?
- **01/12, 03:21–03:25 (−2 °C, zip `logs/terrain/2026-11-30.zip`)** : 3 fermetures
  manuelles, chacune `poll_stalled switch=open_switch waited_s=5.1` puis
  `result=stalled` (butée haute jamais libérée, moteur et 24 V coupés à 7,5 s). Fermeture
  réussie à 08:05 (+1 °C) : course de 22,1 s, normale. 2e nuit de gel confirmée ; aucune
  coupure à tort. Toujours sans retour de Serge sur le bruit du moteur ni photo de la
  transmission.
- **Nuit du 01 au 02/12 (−4 °C, zip `logs/terrain/2026-12-01.zip`)** : ouvert à 17:25
  (course normale de 22,4 s), suivi jusqu'à 01:18, puis 9 fermetures toutes
  `result=stalled` (6 entre 01:18 et 01:25, à intervalles irréguliers donc manuelles ;
  Serge passe en mode manuel à 01:26 ; 3 de plus entre 07:57 et 07:59). Cimier resté
  ouvert, bloqué en butée haute. **Vidéo de Serge (02/12)** : bourdonnement à 247 Hz,
  accouplement à griffes, engrenages et crémaillère immobiles → le moteur cale, pas de
  patinage : c'est la trappe qui est retenue (garniture fibreuse le long de la trappe,
  suspectée gelée). Batterie : 12,40 V stable avant l'ouverture, puis baisse continue
  jusqu'à 11,31 V à 08:43, sans mouvement du cimier → une charge s'allume avec la
  séance ? Idée de JP à l'étude : aller-retour périodique anti-gel (garde batterie
  obligatoire). Questions à Serge (capacité batteries, courant DM556T, chargeur, ce
  qui est branché sur cette batterie) en attente.

### Revue critique du 15/10 (6.21.3 → 6.21.7)
- **État** : tout est livré : suivi en UTC (changement d'heure du 25/10), STOP pendant un
  GOTO, offset encodeur borné à 5°, GOTO raté visible, resynchronisation série et
  accélération bornée (firmware flashé sur le Pico le 16/10, confirmé par JP).
- **Changement d'heure du 25/10** : pas vérifié sur le terrain, il pleuvait (JP, 27/10 ;
  aucun suivi dans les logs de la nuit du 24 au 25). Les deux sens sont couverts par
  `tests/test_tracking_dst.py` (horloge fictive) : recul du 25/10/2026 sur M31, avance
  du 28/03/2027 sur M13 (une heure d'erreur y décalerait l'azimut de 14,6°).
- **Prochaine étape** : nuit du 27 au 28/03/2027 (2 h → 3 h), si Serge suit un objet à
  ce moment-là, selon la météo : vérifier dans la chronologie que les corrections
  continuent sans trou et que l'azimut reste cohérent.

### Automatisation du cimier (modes semi et full)
- **État** : code complet depuis la 6.3 (scheduler astropy, modes `manual` / `semi` /
  `full`). Serge tourne en `semi` : la fermeture de fin de nuit a déjà fonctionné. Le mode
  `full` (ouverture au crépuscule) n'a jamais été validé.
- **Prochaine étape** : une nuit en `full` quand Serge le voudra.

### Interface 6.27.0 : mode nuit rouge, STOP dans la fenêtre GOTO
- **Ouvert le** 25/10/2026, livré en 6.27.0 (sélecteur Auto/Nuit/Jour par écran, nuit
  sous −6° de hauteur solaire ; tout en rouge pur la nuit, filtre `feColorMatrix` sur
  `<html>` ; bouton STOP dans la modale GOTO ; cibles tactiles 44 px ; dépendances
  locales dans `web/static/vendor/`).
- **État** : vérifié seulement en dev, dans Chrome headless 1280×720 (aucun pixel
  vert ou bleu en nuit sur les 4 pages, calcul solaire JS à 0,007° d'astropy, Échap et
  Tab dans les modales). Jamais vu dans Firefox ni sur le Pi. Annonce envoyée à Serge
  le 25/10.
- **Prochaine étape** : retour de Serge ou zip de nuit. À vérifier : bascule en rouge le
  soir (heure), rien de blanc, vert ou bleu dans Firefox kiosque, fluidité (le filtre
  plein écran coûte au GPU du Pi : s'il y a des saccades, appliquer le filtre aux seuls
  canvas et SVG), STOP visible et efficace pendant un vrai GOTO initial, boutons au doigt.
- **Réf.** : spec `docs/superpowers/specs/2026-10-25-mode-nuit-rouge.md`, `DESIGN.md`,
  `PRODUCT.md`, commits c929bcf → 4ccec06.

### Thème de jour « carnet d'observation » (6.28.x)
- **Ouvert le** 25/10/2026, livré en 6.28.0 (sélecteur Auto · Nuit · Crép. · Jour ; Jour =
  thème clair papier/graphite, Crép. = l'ancien bois sombre) ; seuils Auto en 6.28.1 :
  Jour au-dessus de +6°, Crépuscule jusqu'à −6°, Nuit en dessous.
- **État** : vérifié seulement en dev, Chrome headless 1280×720 : Crépuscule identique à
  6.27.0 (styles calculés des 4 pages, boussole au pixel), Nuit sans pixel vert ni bleu,
  textes du Jour ≥ 4,5:1, bascule à chaud de la boussole et des graphiques Session.
  Jamais vu dans Firefox ni sur le Pi. Annonce WhatsApp à Serge prête le 25/10.
- **Prochaine étape** : retour de Serge. À vérifier : écran clair lisible en plein jour
  dans la coupole (rien de pâle) ; en Auto, Jour → Crépuscule vers 17 h 00 et
  Crépuscule → Nuit vers 18 h 10, le matin Nuit → Crépuscule vers 6 h 40 et
  Crépuscule → Jour vers 7 h 50 (calcul pour le 26/10 à Ubik) ; thème clair sur le
  portable ; aucune zone restée sombre en Jour (couleur écrite en dur oubliée → la
  surcharger dans `theme.css`).
- **Réf.** : spec `docs/superpowers/specs/2026-10-25-theme-jour-carnet.md`, plan du même
  nom, prévisualisation https://claude.ai/artifact/GAVfYwm3wRuTDZpGgh7Az8, commits
  0847dd4 → 7c52387, puis 6.28.1.

### Services démarrés à l'heure juste (`time-sync.target`)
- **Ouvert le** 27/10/2026, livré en 6.28.6 (les 5 services attendent la mise à l'heure
  NTP, au plus 90 s, via `systemd-time-wait-sync` et le délai
  `setup/time-wait-sync-timeout.conf`).
- **État** : nuit du 26/10, Pi éteint en coupant le courant (octets nuls en fin de logs),
  redémarré à l'heure du dernier enregistrement puis recalé par NTP environ 25 s après le
  démarrage des services (saut de +89,6 min le soir, d'où `encoder_stale
  age_ms=5376579` à 18:15:55 ; de 08:34 à 11:57 le matin). L'ancien script installe la
  6.28.6 : les unités sont copiées, mais le délai et l'activation n'arrivent qu'à la mise
  à jour suivante (sans eux, `time-sync.target` passe tout de suite, comportement
  inchangé). Vérifié en dev : `sysinit.target` a `DefaultDependencies=no`, l'attente ne
  retarde donc que nos services ; sans le délai, `TimeoutStartSec=infinity`.
- **27/10** : mise à jour 6.28.4 → 6.29.0 à 14:31 par l'ancien script, donc pas de ligne
  « Attente de l'heure » dans `update.log` (attendu). Saut d'heure encore vu au
  redémarrage : services lancés à 14:38 (horloge restaurée), `encoder_stale
  age_ms=16464186` à 19:12:54 (+4 h 34 min). Le délai arrivera à la prochaine mise à jour.
- **29/10** : mise à jour en 6.30.0, `update.log` montre « Attente de l'heure : délai
  installé » à 20:07:49. Possible effet de bord : voir « Navigateur au démarrage du Pi ».
- **Prochaine étape** : vérifier sur un zip qu'il n'y a plus de saut d'heure dans les logs
  des services au démarrage, et aucun WARN timesyncd. Au démarrage
  suivant, plus de saut d'heure dans les logs des services. Modèle du Pi demandé à Serge
  le 27/10 : si c'est un Pi 5, une pile sur le connecteur BAT garde l'heure même sans
  internet. **13/11** : c'est un Pi 5, et Serge a posé la pile RTC officielle (charge à
  activer par `dtparam=rtc_bbat_vchg=3000000`). Le saut d'heure au démarrage devrait
  disparaître ; à confirmer sur un zip.

### Bouton « Éteindre » du dashboard
- **Ouvert le** 27/10/2026, livré en 6.29.0 (extinction propre du Pi depuis l'en-tête du
  dashboard, refusée tant que le suivi tourne ou que le cimier est ouvert).
- **État** : vérifié en dev seulement. Les fenêtres de confirmation, de refus et
  d'« Arrêt en cours » s'affichent en Crépuscule, Jour et Nuit, et Échap ferme la fenêtre.
  En dev, la confirmation échoue proprement : pas de sudoers, et le script refuse hors
  Raspberry Pi. L'OTA copie le sudoers depuis le dépôt tiré : le bouton marche dès la
  mise à jour en 6.29.0.
- **27/10, extinction validée** : deux essais (14:31:58 et 14:37:40 dans `shutdown.log`),
  services arrêtés par signal 15 proprement, logs Django terminés sans octets nuls.
- **Prochaine étape** : essayer pendant un suivi ou cimier ouvert : la fenêtre doit
  refuser. Puis clore.
- **Réf.** : spec et plan `2026-10-27-bouton-eteindre-le-pi.md`.

### Alerte site ASIAIR sur le dashboard
- **Ouvert le** 27/10/2026, livré en 6.30.0 (pendant le suivi, temps sidéral de la monture
  comparé à celui du site de `config.json` ; au-delà de 2 min, ligne rouge dans « Suivi
  actif » avec la longitude que croit avoir la monture).
- **État** : vérifié en dev seulement, faux ASIAIR à la longitude du 27/10 : alerte
  « −12,2 min, ≈ 2,17° E » en Nuit, Crépuscule et Jour, `asiair_site_mismatch` écrit une
  fois. Ne marche qu'avec `asiair.dome_flip_on_pierside` (le watcher du pied). Latitude
  fausse seule invisible (l'ASIAIR ne donne pas son site).
- **Nuit du 2/11 (site correct)** : aucun `asiair_site_mismatch` sur quatre suivis, la
  moitié « pas de fausse alerte » est validée.
- **Prochaine étape** : reste le cas site faux. Si le site du téléphone revient dans
  l'ASIAIR → ligne rouge dès le début du suivi, puis clore.
- **Réf.** : spec et plan `2026-10-27-alerte-site-asiair.md`.

### Corrections 6.30.1 (nuits du 31/10 et du 2/11)
- **Ouvert le** 03/11/2026, livré en 6.30.1 (commit `1b31a2a`).
- **Import ASIAIR refusé pendant un GOTO** : le 2/11 à 19:39:04, lecture en plein GOTO
  (début 19:38:28, `ScopeGoto complete` 19:39:21) → RA 17h44 au lieu de 21h03, DEC déjà
  arrivée, coupole au mauvais azimut. `lire_coordonnees` demande aussi
  `scope_get_track_state` (False pendant tout le GOTO) et refuse.
- **Nom d'objet périmé** : le 2/11 à 23:03, IC 391 importé avec les bonnes coordonnées
  mais le nom de la cible précédente (« ASIAIR RA 4h09m23.6s… »). L'ancien nom resté dans
  le champ après l'arrêt passait pour un nom tapé (`state.lastObjectName`, `dashboard.js`).
- **Parking pluie unique** : le 31/10 de 08:03 à 08:37, pluie armée et Shelly Uni+
  injoignable (répéteur tombé) → cimier « unknown », 221 GOTO 45° (un toutes les 5 s)
  qui écrasaient les GOTO manuels de Serge, jusqu'au désarmement. Désormais un seul
  parking par épisode (clos au retour au sec, pas par un trou de lecture du capteur),
  ensuite seule la fermeture du cimier est relancée.
- **Prochaine étape** : import ASIAIR cliqué pendant un GOTO → message « la monture ne
  suit pas l'objet » dans les logs du dashboard ; deux objets ASIAIR enchaînés → noms
  distincts dans `ipc_command | type=tracking_start` ; à la prochaine pluie armée avec
  Uni+ injoignable, un seul `session_close reason=rain` par épisode. Puis clore.

### Navigateur au démarrage du Pi : « Try Again » systématique
- **Ouvert le** 03/11/2026, livré en 6.30.2 (`scripts/kiosk.sh` attend Django 5 min au
  plus avant d'ouvrir Firefox ; `scripts/install_kiosk.sh` le branche au démarrage).
- **État** : Serge (3/11) doit cliquer « Try Again » à chaque démarrage. Cause : depuis la
  6.30.0 (29/10), les services attendent l'heure NTP jusqu'à 90 s ; le lanceur de juin
  (`~/kiosk.sh` d'après `rasp_kiosk.txt`, relu le 17/10) n'attendait Django que 60 s. JP
  (4/11) : `~/kiosk.sh` n'existe plus sur le Pi, ni de copie sur la machine de dev ; le
  plein écran marche pourtant, par un lanceur inconnu. `install_kiosk.sh` le cherche dans
  `~/.config/autostart/*.desktop`, `~/.config/labwc/autostart`, `~/.config/wayfire.ini` et
  `~/.config/lxsession/LXDE-pi/autostart` et y remplace la commande firefox/chromium.
- **Prochaine étape** : Serge met à jour en 6.30.2, tape `cd ~/DriftApp` puis
  `./scripts/install_kiosk.sh`, photographie la sortie, redémarre : la page doit s'ouvrir
  seule. Si le script dit « Aucun ancien lancement trouvé » et que deux fenêtres s'ouvrent
  ou que l'erreur revient, le lanceur est ailleurs (service utilisateur systemd,
  `/etc/xdg/…`) : lui demander `grep -rl firefox ~/.config /etc/xdg 2>/dev/null`.

### Lot de fiabilité de l'audit du 21/11 (6.32.0)
- **Ouvert le** 21/11/2026, livré en 6.32.0 : arrêt du Pico quand `motor_service`
  s'arrête, fermeture de fin de nuit gardée après un redémarrage de `cimier_service`,
  Lune/planètes recalculées pendant le suivi, erreur SPI de l'encodeur plus prise pour 0°,
  option `legacy` de `switch_reader.api` retirée, suivi non bloqué par la calibration,
  Django en `--noreload`, prochains horaires cimier recalculés au quart d'heure.
- **État** : 1860 tests verts, bandeau vu en dev (Chrome headless).
  **Validé 26–27/11** : lectures pluie toutes les 5 s (2264 écarts de 5 s, 122 de 6 s
  sur 20:45 → 00:10 ; seuls trous de 30 s pendant les cycles cimier), plus de trou de
  9-10 s par minute.
- **Prochaine étape** : après la MàJ, dans le zip de nuit : `driftapp_web` en un seul
  processus (`ps`), lectures pluie toutes les 5 s sans trou de 9-10 s chaque minute
  (`rain_read` dans `logs/cimier/`), compte à rebours ouverture/fermeture toujours juste.
  À l'occasion d'un « Redémarrer les services » pendant un GOTO : la coupole s'arrête.
- **Réf.** : spec `docs/superpowers/specs/2026-11-21-lot-fiabilite-audit.md`, plan
  `docs/superpowers/plans/2026-11-21-lot-fiabilite-audit.md`.

### Vérification des mises à jour robuste (6.32.2)
- **Ouvert le** 22/11/2026, livré en 6.32.2 : si le `git fetch` échoue, la vérification
  efface les objets git vides et ramène `origin/main` sur `HEAD` s'il est illisible, puis
  réessaie ; tout échec restant s'écrit dans le journal du dashboard (avant : bouton ↻ MAJ
  muet). Pas de revérification périodique (décision JP).
- **État** : cause de l'incident = objet vide `a9bd37b…` (6.31.8) sous `origin/main` après
  une coupure, Pi bloqué en 6.31.3 du 05/11 au 22/11. Réparé à la main par Serge le 22/11
  (`find .git/objects -type f -empty -delete`, `update-ref`, `fetch`) : OK. Échec visible
  vérifié en dev (fetch rendu impossible, message dans le journal).
- **Prochaine étape** : rien à provoquer. Lors de la prochaine coupure suivie d'un blocage,
  `logs/web/django_*.log` doit montrer « Dépôt git réparé » et la MAJ être proposée.
- **Réf.** : `docs/superpowers/specs/2026-11-22-maj-verification-robuste.md`.

### Contrôle du matériel au démarrage (6.33.0)
- **Ouvert le** 27/11/2026, livré en 6.33.0 : filet après une mise à jour du Raspberry Pi
  OS (Serge n'ose plus les lancer depuis la panne GPIO du 20/10). Empreinte (noyau,
  contrôleur GPIO publié par `ems22d`, encodeur, capteur 45°, Pico) comparée à la dernière
  connue bonne (`data/hardware_reference.json`) : bandeau rouge non fermable si un élément
  qui marchait ne répond plus (revérifié toutes les 30 s), orange fermable 24 h si le
  système a changé et que tout répond. Section « Contrôle du matériel » sur la page Système.
- **État** : vérifié en dev avec un faux Pi (panne : encodeur et Pico ; changement de noyau).
  Message à Serge (deux sortes de mises à jour, consigne « de jour, puis redémarrer »).
- **Prochaine étape** : après la MAJ 6.33.0, la page Système doit montrer noyau,
  `gpiochip15` (Pi 5) et trois ✓ ; au premier redémarrage après une mise à jour système,
  bandeau orange attendu. Un faux rouge au démarrage (démon pas encore prêt) doit
  disparaître seul en 30 s.
- **Réf.** : `docs/superpowers/specs/2026-11-27-controle-materiel-demarrage.md`.

### Position réelle dans la fenêtre « GOTO initial » (6.33.2)
- **Ouvert le** 27/11/2026. Serge : l'affichage du déplacement est toujours très en
  retard (GOTO vers 172°, fenêtre à 114° quand c'était fini). Cause : la fenêtre
  estimait la position à 51°/min fixes, constante d'avant la haute vitesse des grands
  déplacements (6.18.0, `fast_delay_us=120`) ; réel du 27/11 : +127° en 86 s.
  6.33.2 : position lue par l'encodeur, progression bornée (un recul de l'encodeur
  au départ ne fait plus sauter la barre à 100 %).
- **Prochaine étape** : au prochain démarrage de suivi avec un grand GOTO, la fenêtre
  doit suivre l'angle ENC du cartouche et finir près de la cible. Puis clore.

### Tailwind recompilé (6.33.29)

Audit croisé du 29/11 (m3, point 4) : `tailwind-output.css` datait du 25/10, 10 classes
écrites dans les gabarits étaient sans effet. Recompilé avec captures avant/après
(`docs/audits/2026-11-29-preuves/tailwind/`) ; seuls changements visibles, tous voulus par les
gabarits : bouton cimier sans objet atténué (« Fermer » quand c'est fermé, « Ouvrir » quand
c'est ouvert), page Configuration centrée, bannière de calibration bordée (ambre/rouge) avec
boutons non étirés, frise « Activité cimier » bornée à 96 px avec défilement.
`tests/test_front_audit_mineurs.py::test_tailwind_compile_a_jour` signale désormais une sortie
en retard (en local, binaire non versionné).
- **Reste à valider** : rendu sur le kiosque 720p (jour et nuit rouge), en particulier la
  lisibilité de « Fermer » atténué en mode nuit, puis clore.

### Angle horaire juste : méridien 82 s plus tard (6.33.30)

Audit croisé du 29/11 (M2), décision JP du 29/11 : `convertir_j2000_vers_jnow` passe de
CIRS à TETE (équinoxe vraie, comme le temps sidéral). Le méridien de DriftApp tombait
~82 s trop tôt ; l'azimut visé était décalé de 0,25° en médiane, jusqu'à 1,27° près du
zénith. Rejeu `preuve_01` §2 : ΔHA −0,4 s, |ΔAz| max 0,007°.
- **Reste à valider** : au prochain passage au méridien, `meridian_transit delta` du log
  doit être proche de 0 (+83 s le 27/10) et la règle 6.24 (attente du côté du pied
  ASIAIR) toujours respectée, avec une attente un peu plus courte. Puis clore.

### Corrections de suivi : tolérance sous le seuil (6.33.31)

Audit croisé du 29/11 (m1, point 1), décision JP du 29/11 (option A) : la tolérance
d'arrivée des corrections de suivi passe de 0,5° à 0,25°
(`SINGLE_SPEED_CORRECTION_TOLERANCE_DEG`), sous le seuil de 0,3°. Avant, un écart de
0,3 à 0,5° lançait une correction « réussie » sans aucun pas (52/106 la nuit du 27/10)
et la coupole traînait de 0,3 à 0,8°. Le GOTO initial garde 0,5°.
- **Reste à valider** : sur une nuit de suivi, plus de corrections en `0 iter`, écart
  ENC/cible sous 0,3°, et pas d'aller-retour du moteur autour de la cible. Puis clore.

### Caméras Tapo sur le dashboard (6.34.0)

Demande de Serge du 30/11, décisions de JP du 30/11 : spec
`docs/superpowers/specs/2026-11-30-cameras-dashboard.md`. Sous « Suivi actif », une image
(RTSP `stream2`, `stream1` en plein écran) rafraîchie toutes les 3 s, bascule Ciel/Cimier,
plein écran par calque. Capture à la demande dans Django (PyAV), sans nouveau service.
Section `cameras` de la page Configuration, `enabled=false` par défaut.
- **01/12** : les deux caméras affichent une image (caméra cimier : 401 jusqu'à ce que son
  « Compte de la caméra » Tapo soit activé avec les mêmes identifiants). Serge trouve le
  plein écran pixellisé (carrés du H.264 dans le ciel bleu) ; JPEG de Django mesuré à
  qualité ≈ q3, réglage au max sans gain visible → piste : qualité vidéo de la caméra
  (appli Tapo) ; demandé à Serge les dimensions de `snapshot.jpg?hd=1`.
- **6.34.3** : 3e caméra « Accès » (entrée, `cameras.acces_host` .58), même compte caméra
  Tapo à activer avec les mêmes identifiants.
- **6.38.2** : deux vues en permanence (ciel en haut, Cimier/Accès en bas) → deux
  captures par cycle au lieu d'une.
- **Reste à valider** : temps de capture sur le Pi (< 2 s en
  vignette), charge CPU pendant un suivi avec les deux vues, lisibilité du ciel la nuit. Ensuite, décider si
  on passe à la vidéo fluide (go2rtc), puis clore.

## En attente d'un événement

### Énergie du cimier : batteries Li-ion 3S inadaptées à l'hiver, Uni+ hors plage
- **Ouvert le** 08/12/2026 (aucun code : diagnostic matériel).
- **Matériel (photo de Serge, 08/12)** : 2 packs Li-ion 3S « KEDANONE 12V 30000mAh »
  (AliExpress) + chargeur d'origine **12,6 V 1 A**. 3S Li-ion = 9 V vide, 12,6 V plein :
  le chargeur 12,6 V est **le bon** pour cette chimie (lecture « plomb » du 08/12
  corrigée, message de correction envoyé à Serge). Capacité réelle sûrement très
  inférieure à l'étiquette (quelques Ah). Lien chargeur 10 A envisagé par Serge :
  **déconseillé** sur ces packs (courant de charge admissible inconnu, protection douteuse).
- **État** : voltmètre « chargeur » (id 101) 12,5–12,6 V jour et nuit (zip
  `logs/terrain/2026-12-07_nuit.zip`). Batterie 12,32 V au parking à 17:55, 11,92 V
  à 18:16 hors parking (≈ 70 % en Li-ion 3S), 11,22 V à 05:45 (≈ 35 %). Écart
  chargeur/batterie au parking ≈ 0,24 V à ≤ 1 A → contacts ou câblage résistants
  probables. Recharge limitée par le 1 A (moins la conso des Shellys). **Charge sous
  0 °C** (coupole à −2,6 °C à 5 h, charge le matin au parking) : interdite pour le Li-ion
  (plaquage de lithium), packs a priori sans protection en température.
  Shelly Plus Uni spécifié 12–36 V DC : un pack 3S passe l'essentiel de sa décharge sous
  12 V. Perte de l'Uni+ à 05:50:03 au démarrage du moteur — **marge, pas certitude** :
  nuit du 06/12 creux à 11,13 V (05:16, 2 s après une impulsion) sans perte, contre
  11,07 V (04:39) le 07/12 ; repos vers 5 h 11,45 V contre 11,24 V, −2,3 °C contre
  −3,4 °C ; ~25 démarrages tenus à ≤ 11,3 V avant la perte. Autres Shellys restés
  joignables (pas une panne Wi-Fi). Antigel ≈ 250 cycles × 4 s ≈ 1 Ah/nuit ; même pente
  avec et sans antigel (04/12) → consommation permanente (Shellys Wi-Fi) dominante.
- **Recommandé** : remplacer les packs par une batterie fiable en hiver, soit **AGM 12 V
  20–40 Ah** + chargeur AGM compensé en température (charge sous 0 °C sans risque ;
  lourd), soit **LiFePO4 12,8 V auto-chauffante / coupure de charge sous 0 °C**,
  20–30 Ah réels + chargeur LiFePO4 5–10 A (léger, ≈ 13 V presque jusqu'au bout → Uni+
  dans sa plage). Le chargeur 10 A redevient pertinent avec l'une ou l'autre.
  Dans tous les cas : élévateur 12 → 24 V dédié à l'Uni+, tension batterie mesurée aux
  bornes pendant la charge (état des contacts). Plus tard : moins de modules Wi-Fi
  permanents ; solaire en appoint ; rail conducteur circulaire 24 V DC (ou induction au
  parking). Logiciel possible : mesurer la tension au démarrage du moteur.
- **08/12 après-midi (capture de Serge)** : « en rebootant, la charge a fini par
  reprendre » ; Batt. 12,14 V, Charg. 12,53 V (écart 0,39 V en charge à ≤ 1 A), **Int.
  −0,8 °C** : le pack Li-ion se charge sous 0 °C. À préciser : ce qui a été redémarré
  (Uni+, chargeur, Pi ?). **Réponse de Serge** : coupure de toute l'alimentation de la
  coupole + redémarrage du Pi ; l'Uni+, toujours alimenté par les rails 12 V, **ne se
  reconnectait plus au Wi-Fi** → Shelly bloqué après la chute de tension, pas éteint ;
  il ne revient qu'après une coupure d'alim. Pistes : élévateur 12 → 24 V (prévention) ;
  relance automatique en coupant l'alim de l'Uni+ par un relais pilotable après N min
  injoignable (selon le câblage : que commute le Shelly « 12V » .82 ?).
- **08/12, écarté : retarder le parking ou couper la charge selon la température**
  (prise Shelly sur le chargeur, ou attendre > 5 °C avant de revenir à 45°). En hiver la
  coupole peut rester sous 3–5 °C toute la journée → plus aucune charge, cimier à plat en
  quelques jours ; le parking sert aussi au recalage 45° et à la pluie. Avec ces packs le
  choix est « charger au froid ou ne pas charger » : seul le changement de batterie règle
  le problème. En attendant : charge à 1 A comme aujourd'hui, antigel espacé.
- **Sélection proposée à Serge (08/12)** : AGM **Victron AGM Super Cycle 12 V 38 Ah**
  (≈ 9,5 kg, 267 × 77 × 175 mm, charge ≤ 0,2C ≈ 7 A, compensation −24 mV/°C) — choix
  conseillé si le poids passe ; sinon LiFePO4 **auto-chauffante** (LiTime 12 V 100 Ah
  Self-Heating ≈ 11 kg, ou une 50 Ah « heated », ex. Reimo Li50BT-H ; la chauffe prend
  son énergie au chargeur). Chargeur commun : **Victron Blue Smart IP65 12/10** (profils
  AGM avec compensation par sa sonde interne, LiFePO4 ; à ne pas brancher sur les packs
  actuels). Questions posées : 10 kg de plus côté cimier acceptables ? place pour
  27 × 8 × 18 cm ?
- **Contrainte (JP, 08/12)** : le poids n'est pas un problème, l'encombrement si :
  **profondeur max 100 mm** (ne pas percuter les éléments fixes de la couronne). Les AGM
  au format « plat » tiennent couchées sur la tranche de 77 mm : Victron Super Cycle
  25 Ah = 181 × 77 × 175 mm (≈ 6,5 kg), 38 Ah = 267 × 77 × 175 mm ; format 18 Ah
  cyclique 181 × 77 × 167 mm (ex. AmpTech AT12180D, Leoch LP12-18 : vérifier « cyclique »,
  pas « standby »). Plusieurs en parallèle le long de la couronne si besoin. Les LiFePO4
  auto-chauffantes repérées sont trop épaisses (100 Ah ≈ 33 × 17 × 22 cm).
  Ni longueur ni hauteur limitées (Serge, 08/12) → proposé : **Victron Super Cycle 38 Ah**
  (la plus grosse à 77 mm ; la 60 Ah fait 135 mm), une seule + Blue Smart IP65 **12/7**
  (0,2C), ou deux en parallèle bout à bout + Blue Smart **12/10**.
  **Choix de JP (08/12) : Victron Super Cycle 25 Ah** (181 × 77 × 175 mm) + Blue Smart
  IP65 **12/5** (5 A = 0,2C, le maximum conseillé). Blue Smart 1,1 A écarté : chargeur
  d'entretien, ne compense pas la conso nocturne (≈ 0,4 A estimés, non mesurés).
  **Caméra de surveillance** solidaire de la coupole, sur la batterie via un abaisseur DC-DC :
  pas de souci avec le chargeur (vérifier entrée max de l'abaisseur ≥ 15 V), mais elle
  n'était pas comptée dans la réserve : à 3–4 W (≈ 0,3 A, ≈ 5 Ah/nuit d'hiver) la 25 Ah
  devient juste → deux 25 Ah ou la 38 Ah. Consommation demandée à Serge avant commande.
  **Caméra = 2 W en moyenne (Serge, 08/12)** → ≈ 3 Ah/nuit ; bilan nuit d'hiver ≈ 10 Ah
  (caméra 3 + Shellys ≈ 6 estimés + antigel ≈ 1). **Conseil final : Victron 38 Ah + Blue
  Smart 12/7** (≈ 13–14 Ah utilisables par grand froid à 50 %) ; repli : 2 × 25 Ah + 12/10.
- **Prochaine étape** : choix de Serge (AGM ou LiFePO4 chauffante, poids et place), puis
  réglages du Blue Smart ; en attendant, réponses encore ouvertes : câblage du « 12V » .82,
  inventaire des appareils permanents sur la batterie, courant au repos.
- **Réf.** : entrée « Antigel sans butées et parking sur le capteur 45° (6.43.8) ».

### Capteur 45° : remplacement du microswitch par un capteur optique ou inductif
- **Ouvert le** 04/11/2026. Serge veut remplacer le microswitch SS-5GL (GPIO27, pull-up,
  1 au repos, front 1→0 = 45°, `ems22d_calibrated.py`) par un Omron E3Z-D61 NPN
  (réflexion directe, 12-24 V). Aucun changement de code si sortie NPN en mode L-ON.
- **Conseillé (message du 04/11)** : alim 12/24 V permanente, 0 V commun avec le Pi,
  sortie vers GPIO27 via diode 1N5819 (cathode côté capteur) + 10 kΩ vers 3,3 V ; viser
  hors passage, cible étroite, sensibilité réduite (risque : fausse détection = faux
  recalage à 45°). Alternative proposée : inductif LJ12A3-4-Z/BX.
- **05/11, question 1N4148** : déconseillée (Vf ≈ 0,6 V, niveau bas lu à la limite du
  seuil 0,8 V du Pi) ; 1N5819 à commander, ou pas de diode si E3Z-D61 NPN + 10 kΩ vers
  3,3 V. Serge doit renvoyer GPIO27 au multimètre (< 0,6 V cible devant, ≈ 3,3 V sans)
  ou `pinctrl get 27` (lo / hi). 1N5819 commandée par Serge ; on attend la réception,
  le montage et les premiers tests. Schéma de montage remis :
  `docs/schema_capteur_45_E3Z-D61.pdf` (généré par `scripts/diagnostics/gen_schema_capteur_45_pdf.py`).
- **11/11, questions de Serge (réponses données)** : le pull-up interne du Pi est déjà
  activé par le logiciel (GPIO27 ≈ 3,3 V au repos, microswitch actuel compris). La 10 kΩ
  externe n'est pas indispensable : elle durcit la ligne contre le pull-up interne faible
  (≈ 50 kΩ), car câble long près du moteur = parasites (faux recalage), courant de fuite
  de la sortie NPN et de la diode, ligne tenue dès le boot avant `ems22d`. Courant cible
  devant ≈ 0,33 mA. **Compatibilité** : résistance + diode posées, le microswitch se
  branche entre la cathode de la 1N5819 (côté fil noir) et la masse du Pi, sans 12 V ;
  attendu broche 13 / broche 14 : relâché ≈ 3,3 V, appuyé ≈ 0,2-0,3 V. Puis passage au
  capteur : noir à la place du microswitch, marron +12 V, bleu 0 V **relié à la masse du
  Pi** (sinon GPIO27 ne descend jamais), sélecteur sur L (L-ON).
- **16/11, premier essai sur table (Serge)** : modèle livré **E3Z-S10N3** (pas la
  référence Omron E3Z-D61). Le doigt devant la cellule allume la LED : c'est bien la
  réflexion directe, et le potentiomètre règle la portée. Noir ↔ bleu au multimètre en
  ohmmètre : infini dans les deux états (mesure sans valeur sur une sortie à transistor
  alimentée). Noir ↔ +12 V en voltmètre : 0,3 V au repos, 11 V en détection, donc le fil
  noir est tiré à la masse en détection : **sortie NPN à collecteur ouvert, active en
  détection**, ce qu'attend `ems22d` (front 1→0). Mesure demandée pour lever le doute
  sur un pull-up interne vers 12 V : noir ↔ bleu en voltmètre, au repos, rien de branché
  (≈ 0 V ou flottant : branchement direct possible ; ≈ 12 V : diode obligatoire). Diode
  1N5819 toujours pas reçue (11 jours), Serge en recommande une. Convertisseur retiré, le
  Pi redémarre normalement.
- **16/11, mesure noir ↔ bleu** : 0 V au repos, 0,5 V en détection. Pas de pull-up interne
  vers 12 V : le fil noir ne peut jamais porter de tension par lui-même. Conseillé :
  **branchement direct sans diode** (avec la diode, niveau bas ≈ 0,5 + 0,3 V, à la limite
  du seuil 0,8 V du Pi). Serge pas rassuré : essai sans le Pi proposé d'abord (10 kΩ entre
  noir et +12 V, noir ↔ bleu ≈ 12 V au repos, < 0,8 V en détection), puis câblage Pi
  éteint et contrôle broche 13 (≈ 3,3 V / < 0,6 V).
- **17/11, essai sans le Pi (10 kΩ noir ↔ +12 V)** : 1,28 V noir ↔ bleu en détection, au
  lieu des < 0,8 V annoncés. Pas grave, aucun risque matériel : les 0,8 V étaient une
  estimation (Omron donne jusqu'à 2 V résiduels), et le E3Z-S10N3 est probablement un
  modèle compatible à sortie double transistor (≈ 1,1-1,3 V normaux). Sur le Pi, avec
  10 kΩ vers 3,3 V (≈ 0,33 mA au lieu de 1,1 mA), le niveau bas sera un peu plus faible.
  Zone non garantie du Pi entre 0,8 V et ≈ 1,3 V : lu 0 le plus souvent, parasites
  possibles ; `SWITCH_DEBOUNCE_SEC = 2 s` limite l'effet à des recalages répétés vers 45°
  quand la cible est devant. **Plus de diode** : elle pousserait le niveau bas au-delà de
  1,5 V. À vérifier : la résistance fait bien 10 kΩ.
- **17/11, 2 kΩ marron ↔ broche 13 avant le 12 V** : pas un court-circuit (ohmmètre sur
  électronique hors tension : capteur marron→bleu, masse du Pi, diode de protection de
  GPIO27). Envoyé : d'abord le noir débranché du Pi, 12 V posé, noir ↔ broche 14 (≈ 0 V
  repos, < 1 V détection, jamais > 3,3 V sinon stop), puis noir sur la broche 13 et Pi
  allumé. On attend les 4 valeurs.
- **17/11, résultats** : noir en l'air ↔ broche 14 = 0 V dans les deux états (normal, sortie
  à collecteur ouvert sans rappel : aucun 12 V possible vers le Pi). Branché au Pi (10 kΩ
  vers la broche 17, câblage vérifié), broche 13 et noir restent à 3,3 V même cible devant.
  Sur table (10 kΩ vers +12 V) le capteur commute bien : 12 V / 1,28 V ; 3 fils
  marron/bleu/noir. Cause probable : masse du 12 V pas réellement commune avec le Pi (un
  0 V au voltmètre ne prouve pas la liaison). **Retenu : optocoupleur PC817** (+12 V →
  2,2 kΩ → anode 1, noir → cathode 2 ; collecteur 4 → broche 13, émetteur 3 → broche 14,
  10 kΩ broches 13-17 conservée) : masses séparées, niveau bas ≈ 0,2 V, ≈ 4 mA dans la
  LED. Aucun changement de code. Schéma mis à jour : `docs/schema_capteur_45_E3Z-D61.pdf`.
- **22/11, faux positifs** : idée de Serge, ne plus écouter le capteur hors calibration et
  parking. Livré en 6.32.1 sous forme de fenêtre : une fois calibré, un front à plus de ±3°
  de 45° est ignoré et journalisé (`front ignoré | angle=… ecart=…`). À vérifier dans le
  zip : pas de `front ignoré` pendant les passages réels sur la cible ; les éventuels
  `front ignoré` ailleurs disent où le capteur voit de faux positifs.
- **Prochaine étape** : Serge se procure un PC817 et une 2,2 kΩ, monte selon le schéma,
  vérifie l'isolement (aucune continuité entre les fils du capteur et les broches
  13/14/17), puis broche 13 ↔ 14 : ≈ 3,3 V sans cible, < 0,4 V cible devant (ou
  `pinctrl get 27` lo/hi). Puis zip des logs avec des franchissements dans les deux
  sens ; lire `recalage | source=switch avant=… ecart=…`. Si l'écart dépend du sens
  au-delà de 0,3°, recaler au milieu de la cible (démon encodeur). Mettre à jour le PDF de
  description technique de la coupole.

### Pi bloqué LED rouge au démarrage (13/11)
- **Ouvert le** 13/11/2026. Serge vient de poser une batterie de sauvegarde pour le Pi et un
  convertisseur 12 V pour la cellule E3Z-D61 (la diode 1N5819 n'est pas encore arrivée).
  À 16h27 puis à 17h37, après extinction et rallumage : LED rouge, le Pi ne démarre pas. Il
  repart après débranchement de tous les fils. Aucun log, le Pi n'ayant pas démarré.
- **Réponses de Serge (13/11)** : c'est un **Pi 5**. La « batterie » est la pile RTC
  officielle (rechargeable) sur le connecteur BAT : elle ne garde que l'heure. Elle ne
  peut pas maintenir le Pi en veille, donc la piste batterie est écartée. Le convertisseur
  12 V est alimenté par le 36 V, il est donc hors de cause. LED rouge fixe au démarrage
  raté comme après extinction ; elle reste rouge « des plombes » après extinction (veille
  normale du Pi 5 tant que son alimentation est branchée). Peu probable : le fil moteur
  arraché (DM860T sur 36 V séparé). Conseillé : pas de fil noir de la cellule sur GPIO27
  avant la diode. Charge de la pile conseillée : `dtparam=rtc_bbat_vchg=3000000` dans
  `/boot/firmware/config.txt` (sans rapport avec la panne).
- **Suspect n°1 (13/11, 3e échange)** : alimentation officielle 27 W. Seules nouveautés :
  la pile RTC et un **convertisseur DC-DC buck-boost** ajouté sur l'alimentation 3,3 V de
  l'encodeur EMS22A, avec une 2e sortie prévue pour le pull-up de GPIO27 (en l'air pour
  l'instant). Son entrée est inconnue. Si elle est prise sur le Pi : appel de courant à la
  mise sous tension, le PMIC du Pi 5 reste en veille. Si elle vient d'une autre
  alimentation : l'encodeur reste alimenté Pi éteint et renvoie du courant dans le Pi par
  ses broches. Le convertisseur est inutile : encodeur sur le 3,3 V du Pi comme avant, et
  10 kΩ sur la broche 1 (schéma `docs/schema_capteur_45_E3Z-D61.pdf`).
- **Prochaine étape** : Serge retire le convertisseur, remet l'encodeur comme avant, et
  fait 4-5 cycles extinction/allumage : tous doivent démarrer. **14/11** : Serge retire le
  convertisseur. Montage conseillé : encodeur sur la broche 1 (3,3 V Pi), 10 kΩ entre la
  broche 17 (3,3 V Pi) et la broche 13 ; jamais de 3,3 V extérieur sur ce qui touche une
  broche du Pi.

### Alerte « méridien de l'ASIAIR décalé » (site ou heure de la monture faux)
- **Ouvert le** 27/10/2026. Nuit du 27/10, NGC 7354 (Céphée, Déc +61°, culmine au nord
  vers 73°) : l'ASIAIR annonce le retournement à 21h07, DriftApp le méridien à 20h54
  (astropy : 20h55m40s au site). Réglage ASIAIR « Flip Timing after Meridian » = 0 (JP).
  Les nuits précédentes, l'écart n'était que d'environ 55 s (voir « Bascule de la
  coupole ») : le décalage est nouveau.
- **Cause confirmée** (capture ASIAIR de Serge, 27/10 à 21:35, Mount → Mount information) :
  la monture a pour site **E 02°10'02", N 48°48'21"**, la position GPS du téléphone de
  l'utilisateur en région parisienne, et non celle de l'observatoire. L'appli ASIAIR
  pousse la position du téléphone vers la monture (section « Location info », bouton
  « Sync to Mount »). Écart de longitude 3,06° × 4 min = 12,25 min : 20h55m40s + 12 min
  = 21h07, l'heure annoncée. La latitude est aussi fausse de 4,7° (48,8° au lieu de
  44,15°). Tout usage à distance de l'observatoire expose au même piège.
- **Exclu** : les coordonnées de l'objet (DriftApp lit l'AD/Déc de la monture via
  `/api/tracking/asiair/`, même AD des deux côtés) ; `data/config.json` (lu par DriftApp
  seul, l'ASIAIR a son propre site). Le méridien ASIAIR = AD monture − `sidereal_time`
  de `scope_get_info` : seul le temps sidéral de la monture peut porter l'écart.
- **Chiffré sur le zip du 27/10** : à 22:15:36, temps sidéral de la monture 23h49m10s
  (`asiair_monitor.log`) ; astropy donne 23h49m15s à la longitude E 2°10'02" et 0h01m30s
  au site : la monture retarde de **12 min 20 s**, à 5 s près celui de Paris. Même
  écart dans les `Align Sync lst=` d'INDI. Retournement ASIAIR à 21:07:51, coupole
  basculée 21:09:00 après 793 s d'attente (sous `max_wait_minutes`). Seuil d'alerte :
  1 min laisse une marge large.
- **Prochaine étape** : côté ASIAIR, consignes envoyées à Serge le 27/10 (voir
  ci-dessous) ; à confirmer sur le terrain que la localisation refusée fait bien
  demander une saisie manuelle, sans retomber sur la dernière position connue (la capture
  de 21:35 montrait encore le site du téléphone, consignes envoyées après).
- **Recherche du 27/10 (forum ZWO, rien d'officiel)** : aucun réglage ASIAIR ne verrouille
  le site ni ne coupe l'envoi de la position du téléphone. Le site circule de l'appli
  vers la monture seulement (« Sync to Mount », et d'après un relevé USB aussi
  automatiquement à la connexion). La saisie manuelle existe (depuis 1.0.8) mais ne
  survit pas à un redémarrage selon plusieurs utilisateurs. Cas identique sans réponse de
  ZWO : observatoire distant au Texas piloté depuis l'Utah
  (bbs.zwoastro.com/d/22077). Parade retenue : retirer la permission de localisation à
  l'appli sur le téléphone de pilotage, saisir le site à la main, contrôler Mount →
  Mount information **en début de nuit avant tout plate-solve**, ne jamais toucher
  « Sync to Mount » à distance. L'alerte DriftApp (ci-dessous) est donc le seul garde-fou
  automatique possible. Le paquet ASIAIR décompilé le 20/10 n'est plus dans le dépôt :
  pas de vérification côté firmware.
- **31/10 et 2/11** : attentes au méridien de 56 s et 36 s (contre 793 s le 27/10) : le
  site de la monture est redevenu juste, la parade tient pour l'instant.
- **Code** : alerte livrée en 6.30.0, voir « Alerte site ASIAIR sur le dashboard » dans
  « À valider ». Le biais +82 s ne joue pas : il touche le méridien affiché, pas le
  temps sidéral comparé.

### Remplacement du capteur de pluie par un Kemo M152K
- **Ouvert le** 24/10/2026. L'actuel MH-RD s'oxyde, rate la pluie fine et a vu
  « wet » toute la soirée claire du 23/10 (3 fermetures à tort). Le M152K a été commandé
  par Serge ; il est capacitif et chauffé, et se branche en contact sur l'entrée du
  Shelly Plus Uni sans changer de code (contact fermé = pluie, `invert=false`).
- **Posé le 26/10/2026** par Serge. La résistance chauffante est retirée (le boîtier du
  M152K est moulé dans la résine, elle n'y loge pas). Le capteur est alimenté par le
  Shelly 1 .78 (ex-chauffage) ; le Shelly Uni+ .87 reste sous tension. Serge a
  remis l'auto_off de 5 min sur le .78. Essai positif : une goutte → relais + LED.
- **Conséquence** : **garder** `rain_heater_switch` et le keepalive (le plan de retrait
  est abandonné). Le .78 alimente le capteur : `cimier_service` arrêté depuis plus
  de 5 min → capteur hors tension → lu « sec ». 6.28.3 : la pastille dit
  « Capteur de pluie : ON » au lieu de « Chauffage : ON » (clés de config inchangées).
- **31/10 – 3/11 : « wet » au démarrage du Pi, jamais Pi allumé.** Les matins du 31/10
  (`rain_transition from=unreachable to=wet` à 08:03:38, sec à 08:45:04) et du 1/11
  (08:17:02), le Pi avait été éteint la nuit (`shutdown.log` : 30/10 18:58, 1/11 00:44).
  Le .78 coupe alors le capteur (auto_off 5 min) : sans courant, pas de chauffage, le
  capteur se couvre de rosée et il est mouillé dès qu'il est rallumé. On ne peut pas dater la
  mouillure (capteur hors tension, lu « sec »). Nuit du 2 au 3/11, Pi allumé : sec de
  bout en bout (dernière lecture avant le trou de 10:24). Serge a collé l'ancienne plaque
  chauffante contre le réseau de détection (3/11).
- **26–27/11** : sec toute la nuit (20:44 → 00:08), puis le Pi s'éteint sans passer par
  le dashboard (dernière ligne 00:08:30). Redémarrage 08:24, `dry → wet` à 08:25:50
  (86 s après), mouillé jusqu'à l'extinction de 08:37. Test de Serge (il dit que le
  détecteur « fonctionne parfaitement ») ou rosée du capteur resté hors tension la nuit
  (schéma du 31/10) : à lui demander. Protection pluie **désarmée** toute la nuit
  (`armed=False`) : le détecteur lit mais ne commande rien.
- **Reste à valider** : détection sous vraie pluie (et pluie fine), plus de « wet » au
  démarrage du matin avec la plaque chauffante, puis clore.

## Plus tard

- **Résidus mineurs de l'audit du 21/11**, vérifiés mais sans urgence :
  - deux fils de `motor_service` (mouvement continu, boucle principale) écrivent le même
    `motor_status.tmp`, et `json.dumps` d'un dict modifié en parallèle peut lever une
    `RuntimeError` non attrapée (`services/ipc_manager.py:135`) ; statut faux < 50 ms ;
  - `motor_service` au repos ne réécrit plus `motor_status.json` → `/api/health/` répond
    « stale » (503) après 10 s, fausse alerte sur la page Système ;
  - `web/hardware/views.py:213` recalcule le méridien déjà publié par
    `command_handlers.py:705` (doublon, pas de bug d'heure d'été : `get_site_tz_offset()`
    est recalculé à chaque requête) ; latitude/longitude figées à l'import de
    `core/config/config.py` (changer de site demande un redémarrage de Django) ;
  - `AutomationView.post` écrit `config.json` par son propre `_write_atomic`, sans
    rafraîchir `.config.lastgood.json` ;
  - noms d'objets et de sessions injectés en `innerHTML` (`session.js:598`), rendu des
    champs de configuration par `x-html` : pas de faille (API sans authentification sur
    le réseau local), mais un `<` dans un nom casse l'affichage ;
  - simulation seulement : `MoteurRP2040.rotation(..., force_direction=-1)` avance la
    position simulée dans le mauvais sens (`moteur_rp2040.py:357` ajoute `angle_deg`
    positif) ; fausse les essais en dev de l'anticipation méridien ;
  - option `gpio` de `motor_driver.type` inerte (le driver GPIO n'existe plus) ;
    `CLAUDE.md` décrit encore `core/hardware/moteur.py` ;
  - code mort confirmé : `drawTimer`, `initTimer`, `drawArrowHead`, `drawCompassLegend`,
    `CIMIER_PHASE_LABELS` (`dashboard.js`), `core/hardware/encoder_reader.py`,
    `calibration_moteur.py`, `_verifier_arret_anticipe`, `_add_time_component`,
    `test_motor_pins`, `UPDATE_LOG_FILE`, stubs 501 `ParkView`/`EndSessionView`,
    `scripts/migrate_to_v6.4.sh`, `requirements.txt`, `web/requirements.txt` — une passe de
    suppression isolée, avec accord de JP.
  - Faux positifs de l'audit, à ne pas reprendre : `request_stop()` du RP2040 sans verrou
    série (voulu, sinon le STOP attend la fin du MOVE) ; « troncature avant `flock` »
    (fenêtre de quelques µs, le lecteur relit 50 ms plus tard) ; `DEBUG=False` sous
    `runserver` casserait le service des fichiers statiques (pas de whitenoise).
- **Remesurer la ligne 75° de l'abaque** (az 180°) : la valeur mesurée (124°) était déjà
  « après » le retournement, au lieu de 180°–182° comme aux autres hauteurs ; entre 72,5°
  et 77,5° de hauteur la cible mélangeait les deux branches. **Valeur provisoire 230°**
  (entre 226° à 72,5° et 235° à 77,5°) mise dans `data/Loi_coupole.xlsx` en 6.33.11
  (audit croisé C2, décision JP du 29/11). Reste : remesure terrain par Serge, monture
  pas encore retournée, puis remplacer la valeur provisoire et clore.
- **Artefact de l'abaque vers 40° de hauteur** (passage inférieur, objets proches du pôle) :
  saut d'environ 17° entre les lignes 30° et 45°. Tout correctif doit distinguer passage
  inférieur et passage supérieur (le saut nord au-dessus de 53° est voulu).
- **Cimier, résidus de la revue du 11/06** : erreur de preflight écrasée par `idle` au tick
  suivant ; factoriser le HTTP Shelly (3 copies) puis ajouter des relances ; lecture des
  deux butées non atomique ; mineurs (modales countdown dupliquées, `sleep` bloquant dans
  `ParkingSessionView`, `boot_poll_timeout_s` legacy, XSS latent `renderConfigDiffPanel`).
- **Cimier « INCONNU » dans l'UI après un redémarrage du service**, jusqu'au premier cycle
  (le scheduler et la pluie relisent déjà les butées) : rafraîchir les butées au repos.
- **Traçabilité des commandes Django** (incident GOTO 45° du 24/04) : middleware d'audit
  des POST `/api/hardware/*` et `/api/tracking/*`, logs Django doublés vers journald.
- **Calibration testable en dev** : le simulateur saute la routine (`status=simulated`) ;
  ajouter un scénario réaliste (`running` puis `ok` / `degraded`).
- **Filtre anti-saut de 30° d'`ems22d`** pouvant se figer (revue du 15/10) : jamais vu sur le
  terrain, décision JP en attente.

## Écartés (ne pas re-proposer)

- Mode dégradé sans encodeur (JP, 21/10/2026).
- Fenêtre fixe de ±10 min autour du méridien pour interroger l'ASIAIR (21/10) : la règle
  sur le côté du pied la couvre déjà.
- Modèle géométrique de la coupole façon NINA et remesure de l'abaque (17/10) : les
  abaques sont bonnes, seul le moment du retournement posait problème.
- Inclinomètre sur l'axe AD (retiré en 6.26.1, remplacé par le côté du pied ASIAIR).
- Facteurs d'échelle séparés par sens de rotation (24/10) : la correction finale suffit.
- Refontes proposées par l'audit Gemini du 21/11 (lots 2 à 5) : découpage de
  `cimier_service.py` et de `dashboard.js` en modules, module IPC unifié, retrait
  d'admin/auth/DRF, gunicorn, réunification du CSS. Des milliers de lignes réécrites sur
  un système distant pour aucun bug corrigé ; on reprend un point quand on touche le
  fichier.
