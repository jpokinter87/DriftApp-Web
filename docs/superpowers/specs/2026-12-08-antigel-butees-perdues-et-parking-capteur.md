# Antigel sans butées et parking sur le capteur 45° (6.43.8)

## Origine : nuit du 07 au 08/12/2026 (zip `logs/terrain/2026-12-07_nuit.zip`, Pi en 6.43.5)

- 05:50:00, −2,8 °C, batteries 11,22 V : retour antigel, moteur cimier lancé ; 05:50:03
  l'Uni+ s'éteint (chute de tension sous la charge du moteur). La coupure à l'aveugle
  (`blind_s=3`) coupe le 24 V : le moteur n'a tourné que 3 s.
- 05:53 → 08:25 : l'antigel retente le retour toutes les 3 min (56 fois), refusé au
  contrôle préalable. Il continue après que Serge a décoché la case (07:03:22) :
  le retour en attente ignorait la case par conception. Au retour de l'Uni+ le cimier
  serait reparti seul.
- 07:03:28 : Parking → GOTO 45° « précis du premier coup » (44,5° encodeur). À 07:40:54
  le capteur 45° déclenche à 46,59° encodeur : 1,6° de dérive depuis le recalage de
  16:50. La coupole était à ~43° réels, hors de la zone de charge.

## Décisions (JP, 08/12)

1. **Antigel**
   - Case décochée pendant le décollement → retour abandonné
     (`antifreeze_return_abandoned reason=disabled`), le cimier reste entrouvert ; la
     fermeture du matin ou une commande manuelle le remet en butée.
   - Mouvement antigel terminé en `precheck_unreachable` ou `switches_unreachable` →
     antigel **suspendu** (`antifreeze_suspended`), plus aucun mouvement antigel jusqu'à
     la prochaine commande normale (manuelle, scheduler, pluie) ou un redémarrage du
     service. `antifreeze.active` vaut False pendant la suspension.
2. **Parking**
   - Nouvelle commande moteur `park angle=<deg>` (remplace le `goto` de
     `close_session`, donc parking manuel, fin de nuit et pluie) : arrêt du suivi, GOTO,
     puis si la cible est à ±1° de 45° et que le capteur n'a pas été franchi pendant le
     GOTO, balayage de calibration existant (`CalibrationRoutine`, −N° puis +2N°,
     dépassement 0,5°). Pas de balayage après STOP ou GOTO en erreur.
   - Le balayage s'interrompt sur un STOP de l'opérateur pendant la première branche
     (avant : la seconde branche repartait).

## Hors périmètre

- Capacité batteries / réglage `interval_s` : terrain (Serge).
- Dérive > 3° : le démon ignore un front hors fenêtre ±3°, le balayage échoue
  (calibration « degraded », bannière) ; à surveiller.
