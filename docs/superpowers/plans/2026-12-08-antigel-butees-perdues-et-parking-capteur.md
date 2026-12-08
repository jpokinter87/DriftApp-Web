# Plan : antigel sans butées et parking sur le capteur 45° (6.43.8)

Spec : `docs/superpowers/specs/2026-12-08-antigel-butees-perdues-et-parking-capteur.md`.

1. Tests antigel (`tests/test_cimier_antifreeze.py`) : case décochée → retour abandonné ;
   Uni+ injoignable au contrôle préalable → suspension jusqu'à commande normale ; Uni+
   éteint au démarrage du moteur → suspension. → vérifier : 3 échecs sur 6.43.7.
2. `services/cimier_service.py` : `_antifreeze_suspended`, abandon du retour, suspension
   après résultat injoignable, levée dans `execute_command`. → vérifier : 22/22.
3. `CalibrationRoutine` : STOP opérateur entre les deux branches → arrêt
   (`tests/test_calibration_routine.py`).
4. `MotorIpcWriter.send_goto` → `send_park` (commande `park`), `close_session` l'utilise ;
   doublures de test renommées.
5. `MotorService` : branche `park` + `_park()` (GOTO, puis balayage si 45° et capteur
   non franchi, ni STOP ni erreur) ; tests `TestParkCommand`.
6. Suite complète, ruff, CHANGELOG, `docs/chantiers.md`, bump 6.43.8, push.

## À valider sur le terrain

- Parking : `ipc_command | type=park`, puis `parking_calibration | status=ok` (ou
  `park | capteur 45° franchi pendant le GOTO`) ; coupole en charge sans jog manuel.
- Antigel : sur une perte de l'Uni+, un seul `antifreeze_suspended`, plus aucun
  `antifreeze_return` ensuite ; case décochée pendant le décollement →
  `antifreeze_return_abandoned`.
