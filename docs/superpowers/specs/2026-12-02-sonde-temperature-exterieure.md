# Sonde de température extérieure et indicateur de gel

**Date** : 02/12/2026. Serge a câblé une sonde de température extérieure ; spec validée par JP.

## Besoin

Le cimier gèle en position ouverte ou fermée (06/11 à +4 °C, 27/11, 01/12 à −2 °C,
nuit du 01 au 02/12 à −4 °C : 9 fermetures calées, cimier resté ouvert). Avant de
faire bouger le cimier pour l'empêcher de geler (chantier séparé), il faut connaître la
température extérieure et la voir sur le dashboard dès qu'elle devient critique.

Sonde : `http://192.168.1.87/rpc/Temperature.GetStatus?id=100` (Shelly Plus Uni du
capteur de pluie, toujours sous tension). Réponse : `{"id": 100, "tC": 2.8, "tF": 37.0}`,
on lit `tC`.

## Décisions (JP, 02/12)

- **Seuils** : vigilance ≤ 3 °C (ambre, « risque de gel » : par ciel clair la trappe
  peut geler au-dessus de 0 °C), gel ≤ 0 °C (rouge + ❄). Réglables dans la config.
- **Affichage** : pastille colorée avec flocon fixe, sans clignotement.
- **Périmètre** : lecture, pastille, journal de nuit, ligne « Température » de la
  frise de la page Session. Les allers-retours anti-gel sont un chantier à part.

## Conception (calquée sur les tensions, spec `2026-11-05-cartouche-tensions.md`)

- **Lecture** : `core/hardware/shelly_rpc.read_temperature(host, id, timeout_s)` →
  `tC` en °C, mêmes erreurs que `read_voltage`. Nouveau
  `core/hardware/temperature_monitor.py` (`TemperatureMonitor`) appelé par
  `cimier_service` dans la même branche « au repos » que `VoltageMonitor.tick()`.
- **Zone** : calculée côté service et publiée (une seule règle) : `normal` > vigilance,
  `vigilance` ≤ `vigilance_c`, `frost` ≤ `frost_c`, `null` si la sonde est muette.
- **Config** `cimier.temperature` : `host` (vide = fonction absente), `sensor_id`
  (100), `timeout_s` (2 s), `read_interval_s` (60 s), `journal_interval_s` (300 s),
  `vigilance_c` (3,0), `frost_c` (0,0). L'IP vit dans `data/config.json` et le
  template, jamais dans le code.
- **Publication** : clé `temperature` de `/dev/shm/cimier_status.json` :
  `t_c` (ou `null`), `zone`, `read_at`, `error`, `vigilance_c`, `frost_c`.
- **Journal** : événement `temperature` (`t_c`, `zone`, `reason` = `start` |
  `change` | `periodic`) ; `change` = changement de zone ou sonde qui apparaît /
  disparaît. Ligne `cimier_event=temperature` dans `cimier_service.log` (chronologie).
- **Dashboard** : pastille `Extérieur 2,8 °C` dans le panneau Supervision, à côté
  des tensions : vert (normal), ambre (vigilance), rouge avec `❄` (gel), ambre
  « Extérieur injoignable » (Shelly toujours alimenté). Classes `level-*`
  existantes : thèmes nuit et jour déjà couverts.
- **Frise Session** : 5ᵉ ligne « Température » ; la ligne « Batteries » est
  généralisée en ligne de mesure (bandes ambre / rouge sous les seuils, trait coupé
  aux trous, dernière valeur et minimum). Seuils servis par `night_report`.
- **Dev** : le simulateur répond à `Temperature.GetStatus?id=100` (8,0 °C par
  défaut) ; `GET /dev/temperature?id=100&t=-2` change la valeur ;
  `_apply_dev_mode_overrides` pointe la sonde sur le simulateur.

## Hors périmètre

Allers-retours anti-gel du cimier, prise en compte dans la pastille « prêt ».
