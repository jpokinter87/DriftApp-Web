# Plan — Protection antigel du cimier

Spec : [2026-12-03-protection-antigel-cimier.md](../specs/2026-12-03-protection-antigel-cimier.md)

1. **Config** — `AntifreezeConfig` (`enabled`, `threshold_c`, `pulse_s`, `interval_s`)
   dans `core/config/config_loader.py`, parsée sous `cimier.antifreeze` ; section ajoutée
   à `data/config.template.json` (et `data/config.json` local).
   → vérifier : `tests/test_config_loader.py`.
2. **Impulsion** — `_run_cycle(action, cmd_id, max_motor_s=None)` : avec `max_motor_s`,
   `_poll_target_switch` rend `"pulse_done"` passé ce délai de moteur (résultat `ok`),
   ou `"stalled"` si la butée de départ est encore enfoncée. Tous les garde-fous du
   cycle (STOP, butées perdues, alim coupée dans `finally`) restent ceux du cycle.
3. **Décision** — `CimierService._antifreeze_tick()` appelé au repos (branche « pas de
   commande » de `tick`) : armement relu à chaud, température de `TemperatureMonitor`,
   créneau `interval_s`, pluie mouillée = rien ; décollé → retour (cycle d'ouverture
   normal) ; ouvert + froid + armé → impulsion ; désarmé → `would_pulse` une fois par
   épisode. Toute commande normale remet `away` à faux.
   → vérifier : nouveau `tests/test_cimier_antifreeze.py` (critères de la spec).
4. **Statut** — `antifreeze` dans `cimier_status.json`.
5. **Web** — `antifreeze_protection` en GET/POST sur `/api/cimier/automation/`
   (`tests/test_web_cimier_views.py`), case sur le cartouche cimier (dashboard.js +
   template), à côté de « Protection pluie ».
6. **Dev** — vérifier dans la stack (port 8080) avec `/dev/temperature?id=100&t=-2`.
7. **Livraison** — ruff, tests ciblés, CHANGELOG, bump mineur, chantier « à valider
   sur le terrain », commit + push.

Risques : impulsion trop courte pour décoller (réglage `pulse_s`) ; ouverture
automatique (mode full) retardée d'au plus un créneau quand le cimier est décollé —
sans objet puisque l'antigel n'agit que cimier ouvert.
