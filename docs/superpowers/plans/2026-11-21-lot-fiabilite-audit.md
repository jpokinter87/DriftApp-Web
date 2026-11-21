# Plan — lot de fiabilité issu de l'audit du 21/11

Spec : `docs/superpowers/specs/2026-11-21-lot-fiabilite-audit.md`. Un test qui échoue
avant chaque correctif, puis le correctif.

1. Encodeur (`tests/test_daemon_encoder_reader.py`) : `SPI ERROR` et statut inconnu →
   `RuntimeError` après le délai ; retour à `OK` → angle. Puis
   `daemon_encoder_reader.read_angle`. Relire les appelants de `read_angle`/`read_fast`.
2. Arrêt du Pico (`tests/test_motor_service.py`) : `signal_handler` et `cleanup()`
   demandent l'arrêt moteur (et du continu) avant de fermer le port.
3. Planètes (`tests/test_catalogue.py`, `tests/test_tracker*.py`) : `is_planet` vrai, heure
   UTC ; session « Lune » → RA/Dec recalculés à chaque mise à jour.
4. Config (`tests/test_config_resilience.py`) : `switch_reader.api` = `["rpc"]`,
   `motor_driver.type` = `["rp2040"]`, aides corrigées ; comportement d'une valeur hors
   liste selon la règle existante.
5. Scheduler (`tests/test_cimier_scheduler.py`) : redémarrage pendant l'attente du parking,
   pendant les relances, ancien fichier à une clé, ouverture puis redémarrage. Puis
   persistance des champs dans `_ecrire_etat` / `_lire_etat`.
6. `cimier_service.tick()` (`tests/test_cimier_service.py`) : `compute_next_triggers`
   appelé une fois sur deux passages à 60 s, recalcul sur changement de mode, horaire
   dépassé, 15 min.
7. Django : `driftapp_web.service` `--noreload` ; `apps.py` `ready()` une seule fois.
8. Dashboard : retrait du `:class` du bouton de suivi, texte du bandeau ; contrôle visuel
   en dev (http://localhost:8080/), trois thèmes.
9. ruff format + check, pytest ciblé puis complet, bump 6.32.0, CHANGELOG, registre
   (« À valider sur le terrain », retrait de l'entrée « Plus tard » du lot), commit, push.
