# Spec — capteur 45° : fronts acceptés seulement près de 45°

## Constat

`ems22d_calibrated.py` recale sur 45° à **chaque** front 1→0 de GPIO27, où que soit la
coupole. Avec le capteur optique (E3Z-S10N3 via PC817), Serge craint les faux positifs
(22/11) : un faux front n'importe où sur la course remet la position à 45°, le suivi et le
parking partent à côté sans que rien ne le signale.

Logs de nuit (zips du 26/10 au 06/11) : les vrais recalages corrigent 0,2 à 0,5°
(`ecart=-0.24°`, `+0.22°`, `-0.47°`) ; les écarts d'environ 45° sont les premiers recalages
après démarrage du démon (angle initial ≈ 0°, sans référence).

## Règle

Une fois le démon calibré, un front n'est accepté que si l'angle encodeur est à
`SWITCH_WINDOW_DEG = 3.0`° ou moins de 45° (distance circulaire). Hors fenêtre : pas de
recalage, une ligne de log `front ignoré | angle=… ecart=…`.

Inchangé :
- démon **non calibré** (démarrage) : front accepté partout (aucune référence pour juger) ;
  c'est le cas de la calibration au démarrage de `motor_service` après un reboot ;
- démon calibré, seul `motor_service` redémarré : le balayage ±7° autour du parking passe
  dans la fenêtre ;
- parking final : la coupole arrive sur 45°, le front tombe dans la fenêtre ;
- anti-rebond 2 s, « Forcer à 45° » (non soumis à la fenêtre : c'est la sortie si la dérive
  dépassait un jour 3°), log `recalage | …`.

Constante dans le démon, à côté de `SWITCH_DEBOUNCE_SEC` (décision JP du 22/11).

## Tests (`tests/test_ems22d_force_calibration.py`)

- calibré, front à 120° → angle inchangé, `last_calibration_at` inchangé, log « front ignoré » ;
- calibré, front à 43,2° et à 47,9° → recalage ;
- calibré, front à 48,5° → ignoré ;
- non calibré, front à 200° → recalage ;
- calibré, « Forcer à 45° » à 120° → recalage.
