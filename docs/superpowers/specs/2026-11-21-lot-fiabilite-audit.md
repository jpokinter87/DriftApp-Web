# Lot de fiabilité issu de l'audit du 21/11

**Date** : 21/11/2026 — audit externe (Gemini) revérifié dans le code et sur les logs
terrain du 06/11 ; périmètre validé par JP.

## Besoin

Corriger les défauts confirmés qui peuvent laisser la coupole ou le cimier dans un état
dangereux, ou fausser le suivi, sans refonte. Chaque correctif est chirurgical, précédé
d'un test qui échoue avant et passe après. Les résidus mineurs et les refontes écartées
sont dans `docs/chantiers.md` (« Plus tard », « Écartés »).

## Décisions

- JP, 21/11 : une calibration invalide **ne bloque pas** le suivi. Le GOTO manuel reste
  verrouillé comme aujourd'hui (`:disabled`, fonctionne déjà).
- Serveur web : `runserver --noreload`, ni gunicorn ni `DEBUG=False` (sans whitenoise,
  `runserver` ne servirait plus le CSS/JS).

## Conception

### 1. Arrêt du Pico quand `motor_service` s'arrête
Constat : `cleanup()` ferme le port série sans `STOP` ; `signal_handler()` ne fait que
`running = False` (`services/motor_service.py:843-866`). Un SIGTERM pendant un GOTO, une
correction ou un mouvement continu (MOVE de 360°) laisse le firmware finir le mouvement.
- `signal_handler` : `running = False`, puis `feedback_controller.request_stop()` et
  `moteur.request_stop()` (écriture série directe, déjà prévue pour être appelée hors du
  fil qui attend le MOVE).
- `cleanup()` : `continuous_handler.stop()` puis `moteur.request_stop()` avant l'arrêt de
  la session de suivi et `moteur.nettoyer()`.
- Tests : `signal_handler` appelle `request_stop` ; `cleanup()` envoie `STOP` avant de
  fermer le port (ordre vérifié sur un `SerialSimulator` ou un mock).

### 2. Fermeture de fin de nuit gardée après un redémarrage de `cimier_service`
Constat : seul `last_close_trigger_utc` est écrit dans `data/cimier_scheduler_state.json`.
Si le service redémarre entre la fin de nuit et la confirmation « fermé »,
`_close_pending_since` revient à `None` et la règle anti-répétition de 12 h
(`_is_in_cooldown(_last_close_trigger_ts)`) empêche toute nouvelle fermeture : cimier
ouvert au lever du jour. `_last_open_trigger_ts` n'est pas gardé non plus : après un
redémarrage, le mode `full` peut rouvrir un cimier refermé à la main ou par la pluie.
- Le fichier d'état garde en plus : `close_pending_since_utc`,
  `last_close_attempt_utc`, `close_retry_count`, `suivi_arrete_vu`,
  `last_open_trigger_utc`. Clés absentes (ancien fichier) → valeurs par défaut actuelles.
- `_parked_seen_at` n'est pas gardé : après redémarrage, l'attente au parking
  (`close_delay_after_parking_s`) repart de zéro, ce qui est sûr.
- Écriture (tmp + `replace`, comme aujourd'hui) à chaque changement de ces champs :
  `_trigger_close`, envoi et relance de `close`, confirmation, annulation, abandon,
  `_trigger_open`, et remise à zéro en mode `manual`.
- Tests : scheduler recréé sur le même fichier pendant l'attente du parking → il envoie
  `close` une fois la coupole au parking ; recréé pendant les relances → les relances
  continuent avec le bon compteur ; ancien fichier à une seule clé → lu sans erreur ;
  ouverture puis redémarrage → pas de seconde ouverture dans les 12 h.

### 3. Suivi de la Lune et des planètes
Constat : `GestionnaireCatalogue.rechercher()` renvoie `"type": "planet"` sans
`is_planet` (`core/observatoire/catalogue.py:289`), alors que `tracking_goto_mixin.py:126`
lit `result.get("is_planet", False)` : RA/Dec restent figés au démarrage. Le calcul part
de `datetime.now()` naïf (heure locale) lu comme UTC : 1 h d'écart en hiver, 2 h en été.
Sensible pour la Lune (~0,5°/h), négligeable pour les planètes.
- Ajouter `"is_planet": True` ; passer `datetime.now(timezone.utc)`.
- Le chemin `is_planet` de `tracker.py:193` et `:266` n'a jamais tourné : test de
  bout en bout en simulation (démarrage sur « Lune », deux mises à jour à 1 h
  d'intervalle → RA/Dec changent, azimut cohérent avec `get_planet_position`).
- Vérifier que `_compute_anticipation_schedule()` reste inactif pour une planète
  (`tracking_meridian_anticipation_mixin.py:80`).

### 4. Option `legacy` de `cimier.switch_reader.api`
Constat : la page Configuration propose `legacy` (`core/config/config_resilience.py:42`),
mais `ShellySwitchReader` lève `ValueError` pour toute autre valeur que `rpc` :
`cimier_service` ne démarre plus.
- `ENUM_REGISTRY["cimier.switch_reader.api"] = ["rpc"]` ; texte d'aide corrigé
  (Uni+ Gen 2 seulement). Ne pas toucher `cimier.motor_shelly.api` (`legacy` y est
  valide et utilisé).
- Profiter du passage pour retirer `gpio` de `motor_driver.type` et de son aide (driver
  supprimé, option inerte).
- Tests : le schéma ne propose plus `legacy` pour `switch_reader.api` ; une config
  existante avec `legacy` est signalée invalide par `validate_and_coerce` (ou corrigée
  en `rpc` selon la règle de résilience déjà en place — à vérifier, ne pas inventer de
  nouvelle règle).

### 5. Lecture encodeur : erreur SPI et statut inconnu
Constats (`core/hardware/daemon_encoder_reader.py:129-146`) :
- un statut `SPI…` renvoie l'angle publié, or `ems22d_calibrated.py:436` publie
  `angle=0.0` en cas d'erreur SPI : la coupole se croit à 0° ;
- un statut inconnu (ni `OK*`, ni `FROZEN`, ni `SPI*`) fait tourner la boucle sans pause
  ni délai maximal (100 % CPU, `motor_service` figé).
Jamais vu sur le terrain (aucune erreur SPI dans les logs du 06/11), mais ce sont deux
pièges sur la seule source de position.
- `SPI*` et statut inconnu : journaliser, `sleep(0.01)`, relire jusqu'à `timeout_ms`,
  puis lever `RuntimeError` (comme pour un démon absent). Les appelants gèrent déjà
  `RuntimeError` (`motor_service.read_encoder_position` → `None`).
- Vérifier les autres appelants de `read_angle` / `read_fast` (feedback, suivi,
  calibration) : un `RuntimeError` y est-il bien traité comme « position inconnue » ?
- Tests : statut `SPI ERROR x` → `RuntimeError` après le délai, jamais 0.0 ; statut
  `INIT` → `RuntimeError` après le délai ; statut repassé à `OK` pendant le délai → angle.

### 6. Bouton « Démarrer le suivi » et calibration
Constat : `dashboard.html:239` applique `pointer-events-none opacity-50` quand la
calibration est invalide, classes absentes de `tailwind-output.css` → sans effet depuis
des mois. Décision JP : ne pas bloquer.
- Retirer le `:class` du bouton et son commentaire ; corriger le texte du bandeau
  (`dashboard.html:75`) : « Le GOTO est verrouillé (position absolue non fiable) ; le suivi
  reste possible. » Le reste du bandeau ne change pas.
- Ainsi, la future recompilation de Tailwind (chantier séparé) ne réactivera pas de
  blocage.
- Vérification visuelle en dev (http://localhost:8080/) dans les trois thèmes.

### 7. Django sans rechargement automatique
Constat : `driftapp_web.service` lance `runserver` avec le rechargement automatique : deux
processus, et `web/cimier/apps.py:19` (`RUN_MAIN == "true" or not RUN_MAIN`) fait tourner
`ensure_config_ready()` dans les deux, en parallèle, sur `data/config.json`.
- `ExecStart=… manage.py runserver --noreload 0.0.0.0:8000`. L'OTA réinstalle les
  `.service` et redémarre `driftapp_web` (`scripts/update_driftapp.sh:293`) : rien d'autre
  ne dépend du rechargement automatique.
- `apps.py` : ne lancer `ensure_config_ready()` que dans le processus qui sert
  (`RUN_MAIN == "true"` sous rechargement, ou `--noreload`) ; garder le comportement en dev
  (`start_dev.sh` peut continuer avec le rechargement).
- Tests : condition de `ready()` — exécutée sans `RUN_MAIN` quand `--noreload`, une seule
  fois sous rechargement.

### 8. Prochains horaires du cimier calculés moins souvent
Constat : `compute_next_triggers()` (jusqu'à 288 pas × 6 appels astropy) tourne à chaque
passage du scheduler (60 s). Mesuré : 2 à 4 s sur la machine de dev ; sur le terrain
(06/11), une lecture pluie sur douze arrive après 9 à 10 s au lieu de 5 s, soit 4 à 5 s
de gel du `tick()` par minute (pluie, commandes manuelles retardées d'autant).
- Dans `cimier_service.tick()`, recalculer seulement si : premier calcul, mode changé
  (`refresh_mode_from_config` renvoie `True`), un des horaires gardés est dépassé, ou
  15 min écoulées depuis le dernier calcul. Pas de vectorisation.
- Tests : deux passages du scheduler à 60 s d'écart → un seul calcul ; changement de mode
  → recalcul ; horaire dépassé → recalcul ; 15 min → recalcul.

## Critères de succès

- Chaque point a un test qui échouait avant le correctif.
- `uv run --extra dev pytest` ciblé (motor_service, command_handlers, cimier_scheduler,
  cimier_service, catalogue/tracking, config_resilience, daemon_encoder_reader,
  apps/web) puis suite complète verte ; `ruff format` + `ruff check` propres.
- Point 6 vérifié à l'œil en dev dans les trois thèmes.
- Un bump de version, une ligne `CHANGELOG.md`, entrée « À valider sur le terrain » dans
  `docs/chantiers.md` (points 1, 2, 7, 8 surtout observables en nuit réelle).

## Hors périmètre

Les résidus mineurs et faux positifs listés dans `docs/chantiers.md` (« Résidus mineurs
de l'audit du 21/11 ») ; la recompilation de Tailwind ; les refontes écartées.
