# Spec — Protection antigel du cimier

Date : 03/12/2026. Contexte : nuits du 06/11 et du 27/11, transmission du cimier qui
patine ou gèle par temps froid et humide (`cimier_stalled`). Idée : bouger un peu le
cimier à intervalle régulier tant qu'il fait froid, pour qu'il ne se fige pas.

## Comportement

- **Quand** : case « Protection antigel » cochée **et** température extérieure
  (sonde 6.35.0) ≤ `cimier.antifreeze.threshold_c` (3,0 °C au départ, à régler sur le
  terrain ; seuil distinct de `temperature.vigilance_c` pour ne pas déplacer la pastille).
- **Seulement cimier ouvert** (décision JP) : fermé, rien ne se passe.
- **Cycle**, un mouvement par créneau, `interval_s` (180 s) entre deux mouvements :
  1. cimier sur la butée d'ouverture → impulsion **vers la fermeture** de `pulse_s`
     secondes de moteur (1,5 s au départ ; la butée se libère en moins de 0,7 s) ;
  2. créneau suivant → retour **vers l'ouverture** jusqu'à la butée haute (cycle
     d'ouverture normal, avec tous ses garde-fous) ;
  3. et ainsi de suite. Pas d'aller-retour par mouvement : consommation divisée par deux.
- **Fin** (température remontée au-dessus du seuil, sonde muette) alors que le cimier
  est décollé : il regagne la butée d'ouverture **au créneau suivant** (décision JP),
  puis l'antigel s'arrête.
- **Case décochée** alors que le cimier est décollé (6.43.8, terrain 08/12) : le retour
  est **abandonné**, le cimier reste entrouvert. Décocher = plus rien ne bouge.
- **Butées injoignables** (contrôle préalable refusé ou perte en plein mouvement,
  6.43.8) : l'antigel se **suspend** jusqu'à la prochaine commande normale, même si
  l'Uni+ revient entre-temps.
- **Case décochée** (défaut au déploiement) : décision à blanc — le journal de nuit
  note une fois par épisode de froid ce que l'antigel aurait fait (comme la pluie).
- **Sonde muette** (`t_c` absent) : aucune impulsion.

## Cohabitation

- Toute commande normale (manuel, scheduler, pluie) passe avant : elle remet le cimier
  en butée, l'antigel oublie son décollement et repart du début, **pas avant
  `start_delay_s`** (10 min, 6.43.6 : retour terrain 07/12, l'impulsion partait 2 s
  après l'arrivée en butée haute d'une ouverture manuelle).
- Décollé, le cimier n'est sur aucune butée (affiché « ENTROUVERT » depuis la 6.43.6) : la pluie et la fermeture du
  matin le ferment normalement — c'est voulu.
- Jamais d'impulsion pendant le repos post-cycle (`post_off_quiet_s`) ni s'il pleut
  (capteur mouillé) : la pluie a la main.
- Rien non plus pendant que la fermeture de fin de nuit attend le parking de la coupole
  (`CimierScheduler.close_pending`, 6.43.7 : impulsion inutile à 07:13 le 07/12).
- STOP pendant une impulsion : honoré (même boucle que les cycles).
- Impulsion sans effet (butée haute encore enfoncée à la fin) : cimier probablement
  gelé → erreur `cimier_stalled` (alerte habituelle), journal de nuit ; on retentera au créneau suivant.

## Configuration (`cimier.antifreeze`)

| Clé | Défaut | Rôle |
|-----|--------|------|
| `enabled` | `false` | Case du cartouche cimier (relue à chaud) |
| `threshold_c` | `3.0` | Déclenchement à ce seuil et en dessous |
| `pulse_s` | `1.5` | Durée de moteur de l'impulsion vers la fermeture |
| `interval_s` | `180.0` | Délai entre deux mouvements |
| `start_delay_s` | `600.0` | Délai après une commande normale avant la première impulsion |

## Interface

- Case « Protection antigel » sur le cartouche cimier, à côté de « Protection pluie »,
  même mécanique (`POST /api/cimier/automation/ {"antifreeze_protection": bool}`).
- `cimier_status.json` publie `antifreeze` : `enabled`, `active`, `away`,
  `threshold_c`, `next_move_in_s`.

## Journal

`cimier_event=antifreeze_*` dans le log et événements `antifreeze` dans le journal de
nuit (`action=pulse|return|would_pulse`, `result`, `t_c`).

## Critères de succès

Tests : impulsion depuis l'ouverture, retour au créneau suivant, rien si fermé, rien
sous le seuil désarmé (décision à blanc unique), retour puis arrêt quand le froid cesse,
rien sous la pluie, une commande normale réinitialise, butée non libérée → alerte.
Vérification dev : simulateur (`/dev/temperature?id=100&t=-2`) → le cimier ouvert
bat d'un pas toutes les 3 min.
