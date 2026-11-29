# Audit de code — DriftApp Web

| Champ | Valeur |
|---|---|
| Auteur du code | Claude (avec JP) |
| Auditeur | Gemini 4 Neon |
| Date | 2026-11-29 |
| Dépôt / SHA audité | `/home/jp/PythonProject/DriftApp` @ `2b7f980` (`2b7f980bcc98644ccd747d3d32e414519860cd4b`, `v6.33.5`) |
| Périmètre | `core/`, `services/`, `web/` (Python, templates, JS, CSS), `firmware/`, `ems22d_calibrated.py`, scripts d'exploitation (`scripts/` hors `diagnostics/`, `start_dev.sh`, `start_web.sh`), unités `*.service`, `setup/`, `.github/workflows/ci.yml`, `pyproject.toml`, docs de référence (`README.md`, `PRODUCT.md`, `TRACKING_LOGIC.md`, `CLAUDE.md`) — Exclus : `scripts/diagnostics/`, `web/static/vendor/`, `logs/`, `docs/superpowers/`, `UPAN/` |
| Round | 1 (audit initial) |

## 1. Synthèse exécutive

DriftApp Web (`v6.33.5`) repose sur une architecture saine (services systemd découplés, logique métier injectable, **1 895 tests verts** et 85 % de couverture sur `core/`+`services/`+`web/`). Toutefois, l'audit croisé indépendant met au jour **5 défauts critiques** et **10 défauts majeurs**, tous reproduits par scripts exécutables, qui exposent directement la coupole ou faussent silencieusement le suivi :

1. **Garde-fou anti-clic fantôme (NGC 3675) neutralisé en permanence (`C1`)** : Alpine `:disabled` retire `disabled` < 1 ms après `setManualControlsDisabled(true)` sur les 7 boutons manuels (dont `GOTO 45°`), les laissant cliquables sur l'écran tactile pendant un suivi actif.
2. **Erreurs silencieuses de pointage coupole (`C2`, `C3`, `M1`, `M2`)** : ligne `Hauteur 75°` de `Loi_coupole.xlsx` inversée (`~55°` d'écart dès `az=166°`), extrapolation non bouclée sur `[345°, 360°[` (`+17°` à `+30°` au Nord), ré-exécution possible d'un flip anticipé sur `+359,9°` à vitesse lente, réfraction Sæmundsson fausse d'un facteur 60 (`+28,5°` à l'horizon) et biais systématique CIRS/LMST (`+82,6 s`).
3. **Sécurité matérielle et résilience (`C4`, `C5`, `M3`, `M4`, `M7`)** : `shutdown_pi` autorise l'extinction du Pi avec le cimier bloqué à mi-course ; `validate_and_coerce` peut corrompre simultanément `config.json` et `.config.lastgood.json` ; la veille pluie relance le moteur ~204 fois/h sur un cimier gelé ; la fenêtre ±3° d'`ems22d` contredit le sweep ±7° de `CalibrationRoutine` ; un `git pull` échoué dans `update_driftapp.sh` laisse les 4 services arrêtés (pluie incluse).

**Recommandation** : corriger en priorité `C1`, `C4`, `C5`, `C2`, `C3` et `M3`–`M7` par correctifs chirurgicaux munis de tests de non-régression (aucune refonte architecturale requise).

| Gravité | Nombre | Dont CONFIRMÉ |
|---|---:|---:|
| Critique | 5 | 5 |
| Majeur | 10 | 10 |
| Mineur | 7 | 6 |
| Info | 3 | — |

## 2. Méthode et contrôles automatiques

### Contrôles automatiques exécutés sur `2b7f980`
- `uv run --extra dev ruff format --check .` → **exit 0** (`202 files already formatted`).
- `uv run --extra dev ruff check .` → **exit 0** (`All checks passed!`).
- `uv run --extra dev pytest tests/ --tb=short -q` → **exit 0** (`1895 passed, 36 warnings in 20.25s`).
- `uv run --extra dev pytest tests/ --cov=core --cov=services --cov=web --cov-report=term --tb=no -q` → **exit 0** (`TOTAL 7846 stmts, 1152 missed, 85%`).
  - Zones les moins couvertes : `core/hardware/encoder_reader.py` (0 %), `core/tracking/tracking_goto_mixin.py` (49 %), `core/hardware/hardware_detector.py` (50 %), `core/observatoire/catalogue.py` (63 %), `services/motor_service.py` (65 %), `core/observatoire/ephemerides.py` (67 %), `web/health/views.py` (77 %), `core/hardware/moteur_rp2040.py` (78 %).
  - Hors couverture CI : `web/`, `ems22d_calibrated.py`, `firmware/`, JavaScript front-end et scripts shell.
- Présence d'une licence : `ls LICENSE* COPYING*` → **aucun fichier** (`NO LICENSE FILE`).

### Lecture et preuves
- **Lecture intégrale** des 115+ fichiers applicatifs du périmètre (liste exhaustive en **Annexe A**).
- **6 scripts de preuve exécutables** enregistrés dans `docs/audits/2026-11-29-preuves/` (détail et commandes en **Annexe B**).

### Limites de l'audit
- Poste d'audit distant à 800 km du Raspberry Pi 5 de production : pas d'exécution sur le matériel physique (SPI EMS22A, RP2040 PIO, Shellys réels, Firefox kiosque sur Pi 5). Les preuves matérielles/réseau reposent sur des doubles fidèles et le code réel du dépôt.
- Aucun test d'intégration navigateur headless (Playwright) exécuté : les preuves front-end s'appuient sur le code exact chargé (`alpinejs-3.17.5.min.js`, `dashboard.js`, `night_frieze.js`, `tailwind-output.css`), Node.js et Django `APIClient`.

## 3. Points forts

- **Calcul solaire front-end (`web/static/js/theme.js`)** : vérifié contre `astropy` sur 12 dates (solstices, équinoxes, crépuscules, DST) → écart **< 0,008°**, indépendant du fuseau horaire (`Date.getTime()` UTC), chargé synchronement dans `<head>` (zéro flash blanc nocturne).
- **Firmware RP2040 (`firmware/ramp.py`, `firmware/step_generator.py`)** : profil d'accélération constante en paliers de 20 ms, `JALONS_MAX = 8` bornant la RAM, symétrie exacte du STOP doux malgré la suspension sur `yield`.
- **Sécurité 24 V du cimier (`services/cimier_service.py`)** : bloc `finally` garantissant `motor_shelly.turn_off()` + `power_switch.turn_off()` sur tous les chemins d'erreur, doublé par le timer matériel Shelly ; rejet explicite des entrées *stateless* (`state=None`) dans `core/hardware/shelly_rpc.py` et fail-safe asymétrique dans `core/hardware/weather_provider.py`.
- **Résilience hors-ligne et UTC dans la boucle astronomique** : `iers.conf.auto_max_age = None` (`core/observatoire/__init__.py`), suivi en `datetime.now(timezone.utc)` (`tracker.py:263,388`), `TETE` exact sur les conversions ASIAIR (`convertir_jnow_vers_j2000`), détection d'écart de site ASIAIR (`tracker.py:467-490`).
- **Séquence d'arrêt/parking centralisée (`services/session_close_sequence.py`)** et **verrouillage `flock`** dans `scripts/kiosk.sh` + garde-fou `/proc/device-tree/model` dans `scripts/shutdown_pi.sh` + persistance d'état du scheduler (`6.32.0`) proprement testée.
- **`PRODUCT.md`** fidèle aux contraintes terrain (écran tactile sans survol, reprise en main manuelle, 4 pages).

## 4. Constats

### C1 — Garde-fou anti-clic fantôme (NGC 3675) détruit chaque seconde par Alpine `:disabled` · Critique · CONFIRMÉ
- **Localisation** : `web/templates/dashboard.html:268-294`, `web/static/js/dashboard.js:2041, 2075, 2206-2220, 2313`
- **Constat** : Pendant un suivi actif (`motor.status === 'tracking'`), `setManualControlsDisabled(true)` met `btn.disabled = true` sur les 7 boutons manuels (`#btn-cont-ccw`, `#btn-jog-ccw-10`, `#btn-jog-ccw-1`, `#btn-jog-cw-1`, `#btn-jog-cw-10`, `#btn-cont-cw`, `#btn-goto`). Or à chaque poll 1 Hz (`L2041`), `Alpine.store('dashboard').calibration = { ... }` déclenche la ré-évaluation Alpine de `:disabled="$store.dashboard.calibration?.status === 'running'"` et `:disabled="$store.dashboard.calibrationBlocked()"`, qui valent `false` et appellent `e.removeAttribute('disabled')`.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_05_frontend.py` (section 1) vérifie les bindings `:disabled` présents sur les 7 boutons de `dashboard.html:268-294` et le binder réel de `web/static/vendor/alpinejs-3.17.5.min.js` :
  ```text
  Alpine boolean attribute binder : function Ht(e,t,r){[null,void 0,!1].includes(r)&&Ki(t)?e.removeAttribute(t):...}
  ```
  Dès que `calibration.status` est `ok` ou `simulated`, Alpine supprime `disabled` en microtask < 1 ms après `setManualControlsDisabled(true)`. Seul `#goto-angle` (sans `:disabled`) reste grisé ; les 7 boutons (dont `GOTO` pré-rempli à `45°`) redeviennent immédiatement cliquables.
- **Impact** : Sur l'écran tactile du kiosque, un appui involontaire pendant une pose envoie un `GOTO 45°` ou un `JOG` (exactement l'incident NGC 3675 que ce garde-fou devait empêcher).
- **Correctif recommandé** : Unifier la source de vérité dans le store Alpine (`trackingActive: boolean` mis à jour dans `updateStatus()`) et lier `:disabled="$store.dashboard.trackingActive || $store.dashboard.calibration?.status === 'running'"` (et `trackingActive || calibrationBlocked()` sur `#btn-goto`), puis retirer la manipulation impérative `btn.disabled` sur ces 7 boutons.
- **Test de non-régression** : Vérifier que les bindings `:disabled` des 7 boutons incluent l'état `trackingActive` (test template + essai en dev : démarrer un suivi, attendre 3 s, vérifier `document.querySelector('#btn-goto').disabled === true`).

### C2 — Abaque `Loi_coupole.xlsx` (ligne 75° inversée) et extrapolations non bornées dans `abaque_manager.py` · Critique · CONFIRMÉ
- **Localisation** : `data/Loi_coupole.xlsx` (section `Hauteur 75°`, `az=180°`), `core/tracking/abaque_manager.py:165-170, 179-221, 245-256, 284`
- **Constat** : Quatre défauts cumulés faussent silencieusement la cible coupole :
  1. À `Hauteur 75°`, la colonne `az=180°` vaut `124°` (branche *après* retournement) alors que toutes les autres altitudes placent `180°` *avant* retournement (`226°` à 72°, `235°` à 78°). L'interpolation linéaire mélange les deux branches dès `az=166°` et entre `Alt=72°` et `78°`.
  2. La grille azimutale s'arrête à `345°` (sans boucler sur `0°/360°`) : pour `az ∈ ]345°, 360°[`, `frac_az ∈ ]1, 2[` extrapole linéairement vers l'extérieur (`+17°` à `+30°` d'erreur), corrompant le suivi au passage Nord et `_cible_avance` de `dome_flip_early` (`tracking_corrections_mixin.py:249-252`).
  3. `frac_alt` (L220) n'est pas clampé dans `[0, 1]` → extrapolation divergente sous `30°` et au-dessus de `85°` ; `NaN` retourne `nan` sans erreur.
  4. `_create_interpolator` ne lit les azimuts que sur `Alt=30°` (25 points) et ignore silencieusement le 26e point mesuré `(Alt=72°, Az=278° → 341°)`.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_01_astro_et_abaque.py` (section 3) :
  ```text
  Alt=73.5° : az=165:223.4° | az=172.5:204.3° | az=180:185.2° | az=180.1:121.8° | az=182:121.8°
  Alt=75.0° : az=165:230.0° | az=172.5:177.0° | az=180:124.0° | az=180.1:123.0° | az=182:123.0°
  Alt=53.0° : az=330.0:341.0°(in=True) | az=345.0: 11.0°(in=True) | az=352.5: 26.0°(in=False) | az=359.9: 40.8°(in=False) | az=  0.0:333.0°(in=True)
  (Alt=10°, Az=15°)  → 60.7° (vs Alt=30° mesuré=34.0°)
  (Alt=72°, Az=278°) → 290.8° (mesuré dans xlsx = 341.0°)
  (Alt=NaN, Az=180°) → nan
  ```
- **Impact** : Obturation du tube jusqu'à ~55° d'écart avant le méridien pour les cibles culminant entre 72° et 78° ; dérive de 17° à 30° au passage Nord ; erreur de 50,2° à `(72°, 278°)` ; pointage aberrant sous 30° d'altitude.
- **Correctif recommandé** : (1) Corriger `(75°, 180°)` dans `Loi_coupole.xlsx` (~231° ou remesure terrain) ; (2) clamper `frac_alt` dans `[0, 1]` et valider `math.isfinite(alt/az)` ; (3) sur `]345°, 360°[`, interpoler circulairement entre `345°` et `0°` quand l'écart est continu et tenir la branche pré-flip (ou la borne `345°`) quand `|Δ(345°→0°)|` correspond au saut de retournement Nord ; (4) intégrer les azimuts par altitude (ou `az=278°` sur la ligne 72°).
- **Test de non-régression** : Tests sur `AbaqueManager` couvrant `Alt ∈ [72..78]` × `az ∈ [165..182]`, `az ∈ [345..359.9]`, `Alt=10°`, `(72°, 278°)` et `NaN`.

### C3 — Re-scan d'anticipation méridien ré-armant le même flip avec risque de tour complet `+359,9°` à vitesse lente · Critique · CONFIRMÉ
- **Localisation** : `core/tracking/tracking_meridian_anticipation_mixin.py:140-160, 202-227`, `core/tracking/tracking_corrections_mixin.py:92-97`
- **Constat** : Tant qu'un schedule est armé, `_maybe_rescan_anticipation()` retourne en L151 sans rafraîchir `_anticipation_last_scan_at`. À l'exécution du slew anticipatif (`_execute_anticipatory_slew()`), `_anticipation_consumed` passe à `True` (L227) mais `_anticipation_last_scan_at` reste figé à `t0` (> 300 s dans le passé). Si le slew échoue (`OSError`) ou se termine avant `flip.start` (ex. `fast_delay_us` rapide), le tick suivant (`check_and_correct`) déclenche immédiatement un re-scan qui redétecte le **même flip** et relance `rotation_absolue(..., force_direction=direction)`. Si la coupole a dépassé `target` de `0,1°`, `force_direction=+1` commande **`+359,9°`** à **`260 µs/pas`** (car `motor_delay_for(shortest_angular_distance(40.1, 40.0))` voit `0,1° < 3°`).
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_02_tracking_et_calibration.py` (section 1) :
  ```text
  Appels moteur.rotation_absolue = 2 (attendu: 1)
    Appel 1: kwargs={'position_cible_deg': 40.0, 'position_actuelle_deg': 330.0, 'vitesse': 0.00026, 'use_ramp': True, 'force_direction': 1}
    Appel 2: kwargs={'position_cible_deg': 40.0, 'position_actuelle_deg': 40.1, 'vitesse': 0.00026, 'use_ramp': True, 'force_direction': 1}
    Au 2e appel (pos=40.1° → target=40.0°, force_direction=+1) : rotation = +359.9° à vitesse=260 µs/pas !
  ```
- **Impact** : En cas d'activation de `meridian_anticipation` : ré-exécution immédiate sur erreur série ou tour complet de 360° (~8 min) juste avant le transit si le slew finit avant `flip.start`.
- **Correctif recommandé** : Mettre à jour `self._anticipation_last_scan_at = now_utc` (ou mémoriser `self._anticipation_cooldown_until = anchor + timedelta(seconds=schedule.flip.end + 60)`) dans `_execute_anticipatory_slew()`, et vérifier `abs(shortest_angular_distance(pos, target)) > seuil` avant tout slew forcé.
- **Test de non-régression** : Reprendre le scénario de `preuve_02` section 1 (succès avant `flip.start` + cas `OSError`) et vérifier `moteur.rotation_absolue.call_count == 1`.

### C4 — Corruption simultanée de `data/config.json` ET `.config.lastgood.json` via `validate_and_coerce` · Critique · CONFIRMÉ
- **Localisation** : `core/config/config_resilience.py:454-462, 546-580, 622-628, 758-762`, `web/configuration/views.py:37-54`
- **Constat** : (1) `_infer_type(value)` retourne `"str"` par défaut pour tout type autre que `bool`/`int`/`float`, y compris `dict` : envoyer `{"site": "corrompu"}` passe `validate_and_coerce`, est conservé par `_structural_merge` et **écrase à la fois `config.json` et la sauvegarde `.config.lastgood.json`**. (2) `validate_and_coerce` ne vérifie ni `ENUM_REGISTRY`, ni les bornes métier (`cycle_timeout_s > 0`, `math.isfinite`), ni la validité `ZoneInfo` de `site.fuseau` : une valeur invalide écrase également `.config.lastgood.json` puis fait crasher tous les services au démarrage suivant.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_04_web_config_ota.py` (section 1) :
  ```text
  1a write_user_config({'site': 'corrompu'}) → SUCCÈS ! cfg['site']='corrompu' bak['site']='corrompu'
     ConfigLoader.load() → CRASH AttributeError: 'str' object has no attribute 'get'
  1b cycle_timeout_s=0 → écrit dans cfg & bak, puis CRASH ValueError: cimier.cycle_timeout_s doit être > 0, reçu 0.0
  ```
- **Impact** : Une saisie ou requête invalide sur `/api/configuration/` détruit le filet de résilience `.config.lastgood.json` et empêche les services de redémarrer sur le Pi à 800 km.
- **Correctif recommandé** : Dans `validate_and_coerce`, rejeter immédiatement tout non-`dict` quand `isinstance(tmpl_val, dict)`, valider les valeurs contre `ENUM_REGISTRY`, rejeter `NaN`/`Inf`, et valider la config fusionnée via `ConfigLoader` (ou `CimierConfig`/validations de domaine + `ZoneInfo`) **avant** d'écrire `config.json` et `.config.lastgood.json`.
- **Test de non-régression** : Vérifier que `write_user_config({"site": "oops"})`, `write_user_config({"cimier": {"cycle_timeout_s": 0}})` et `write_user_config({"site": {"fuseau": "Bad/TZ"}})` lèvent `ConfigValidationError` sans modifier `config.json` ni `.config.lastgood.json`.

### C5 — `shutdown_pi` autorise l'extinction du Pi quand le cimier est bloqué ou arrêté à mi-course · Critique · CONFIRMÉ
- **Localisation** : `web/health/views.py:667-680`
- **Constat** : `_raison_refus_extinction()` ne refuse l'extinction côté cimier que si `state == "cycle"` ou `open_switch is True`. Or quand un cycle a été stoppé en cours de route, expiré (`cycle_timeout`), bloqué (`cimier_stalled`) ou avec butées injoignables (`switches_unreachable`), `cimier_status.json` publie `open_switch: False, closed_switch: False` et `state: "idle"|"error"|"cooldown"`. L'extinction est alors autorisée. De même, si `motor_status.json` est momentanément verrouillé (`LOCK_SH|LOCK_NB`), `get_motor_status()` renvoie `status="unknown"` et autorise l'extinction.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_04_web_config_ota.py` (section 2) :
  ```text
  Cimier state='error', open_switch=False, closed_switch=False → raison_refus='' (autorisé=True)
  ```
- **Impact** : Le Raspberry Pi peut être éteint alors que le cimier est entrouvert/bloqué : le télescope reste exposé à la pluie sans aucune surveillance automatique possible.
- **Correctif recommandé** : Lorsque le cimier est activé (`cimier.enabled`), exiger une confirmation positive de fermeture (`closed_switch is True and open_switch is False and state != "cycle"`) pour autoriser l'extinction (tout état intermédiaire/inconnu/erreur refuse avec un message explicite).
- **Test de non-régression** : Tester `_raison_refus_extinction()` avec `(open_switch=False, closed_switch=False, state="error"|"idle")` → refus non vide (`allowed=False`).

---

### M1 — Formule de réfraction atmosphérique fausse d'un facteur 60 (+28,5° à l'horizon) · Majeur · CONFIRMÉ
- **Localisation** : `core/observatoire/calculations.py:263-272`
- **Constat** : Ligne 269 écrit `math.tan(math.radians(altitude_min + 10.3 / 60 / (altitude_min + 5.11)))`. Dans la formule de Sæmundsson (Meeus, *Astronomical Algorithms*, eq. 16.4), `10.3 / (h + 5.11)` est déjà en **degrés**, pas en arcminutes : le `/ 60` divise l'argument de `tan()` près de l'horizon et fait exploser la réfraction à `+28,99°`.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_01_astro_et_abaque.py` (section 1) :
  ```text
  h= -0.51° | code= -0.510° (d= +0.000°) | Sæmundsson= -0.510° (d=+0.000°) | err= +0.000°
  h= -0.49° | code= 28.504° (d=+28.994°) | Sæmundsson= -0.007° (d=+0.483°) | err=+28.511°
  h=  0.00° | code= 28.994° (d=+28.994°) | Sæmundsson=  0.483° (d=+0.483°) | err=+28.511°
  h=  1.00° | code=  1.947° (d= +0.947°) | Sæmundsson=  1.362° (d=+0.362°) | err= +0.585°
  ```
- **Impact** : Négligeable au-dessus de 15° (`≤ 0,002°`), mais tout objet proche ou juste sous l'horizon (`h ∈ [-0,5°, 2°]`) affiche une altitude fausse de `+2°` à `+29°` lors de la recherche/affichage ou en suivi bas.
- **Correctif recommandé** : Retirer `/ 60` dans l'argument de `tan()` : `math.tan(math.radians(altitude_min + 10.3 / (altitude_min + 5.11)))`.
- **Test de non-régression** : Vérifier `_apply_refraction_correction(0.0) == pytest.approx(0.483, abs=0.02)` et absence de saut > 0,6° autour de `h = -0,5°`.

### M2 — Biais systématique `+0,345°` (+82,6 s) sur angle horaire et méridien (CIRS soustrait à LMST) · Majeur · CONFIRMÉ
- **Localisation** : `core/observatoire/calculations.py:63-91, 144-184, 210-236, 274-292`
- **Constat** : `convertir_j2000_vers_jnow()` projette ICRS dans `CIRS` (origine CIO), alors que `calculer_temps_sideral()` renvoie le temps sidéral local moyen `LMST` (origine équinoxe). `calculer_angle_horaire()` soustrait `LMST - RA_CIRS` sans l'équation des origines (`≈ +0,345°` en 2026, +50,3"/an).
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_01_astro_et_abaque.py` (section 2, 50 cibles sur 5 déclinaisons comparées à `Astropy TETE/AltAz`) :
  ```text
  n=50 | ΔHA médiane=+0.3453° (+82.6s) | max=+0.3457°
  Alt>10° (n=50) : |ΔAz| médiane=0.253° | max=1.274°
  Alt>75° (n=4)  : max |ΔAz|=1.274° (à Alt=86.5°)
  ```
- **Impact** : Tous les passages au méridien DriftApp tombent ~83 s trop tôt par rapport à la monture/ASIAIR (allongeant l'attente de bascule), l'azimut est décalé de `0,25°` en médiane et de plus de `1,2°` près du zénith, et le biais augmente chaque année. *(Déjà noté en « Plus tard » dans `docs/chantiers.md:499` en attente d'arbitrage JP.)*
- **Correctif recommandé** : Utiliser `TETE` (comme le fait déjà `convertir_j2000_vers_jnow_equinoxe` dans le même module) avec `Time.sidereal_time('apparent')`, ou calculer `AltAz` directement.
- **Test de non-régression** : Comparer `calculer_angle_horaire` et `calculer_coords_horizontales` à `Astropy TETE/AltAz` sur 10 cibles avec tolérance `< 0,02°`.

### M3 — Veille pluie armée sur cimier bloqué (gel / `cimier_stalled`) : ~204 cycles moteur/heure sans backoff · Majeur · CONFIRMÉ
- **Localisation** : `services/cimier_service.py:776-795, 1445-1486`
- **Constat** : Contrairement à `CimierScheduler._maybe_retry_close` (qui espace les relances toutes les 5 min), `_rain_watch_tick()` n'applique ni backoff ni plafond après un échec mécanique (`cimier_stalled` au bout de 5 s, `cycle_timeout`) ni sur erreur préflight (`both_switches_triggered` / `precheck_unreachable` qui n'arment même pas de cooldown).
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_03_services_et_securite.py` (section 1) :
  ```text
  En 5 min de pluie avec cimier bloqué : power.turn_on=17, motor.turn_on=17 (~204 cycles/heure !)
  ```
- **Impact** : Lors d'une averse hivernale avec transmission collée par le gel (scénario réel des 06/11 et 27/11), le moteur force 5 s toutes les ~17 s pendant toute la durée de l'averse (~200 cycles/h), au risque de vider les batteries 24 V ou d'endommager le mécanisme/relais. Sur échec préflight, la boucle tourne toutes les 5 s (~720 écritures/h sur `cimier_alert.json` et `night_journal`).
- **Correctif recommandé** : Introduire un backoff sur relance pluie après échec (`cimier_stalled`, `cycle_timeout`, `both_switches_triggered`, `precheck_unreachable`), par exemple 1 min → 5 min (aligné sur le scheduler), et journaliser `decision` uniquement sur transition ou nouvel essai réel.
- **Test de non-régression** : Simuler 5 min de pluie avec cimier bloqué et vérifier `motor.turn_on <= 3`.

### M4 — Fenêtre ±3° d'`ems22d` (6.32.1) verrouillant `CalibrationRoutine` (±7°) et le recalage live après une dérive > 3° · Majeur · CONFIRMÉ
- **Localisation** : `ems22d_calibrated.py:60, 254-273`, `core/hardware/calibration_routine.py:122-141`, `core/config/config_loader.py:425`
- **Constat** : `ems22d` tourne dans son propre daemon et conserve `self.calibrated = True` quand `motor_service` redémarre. Depuis la 6.32.1, tout front sur GPIO 27 à plus de `SWITCH_WINDOW_DEG = 3.0°` de 45° est ignoré une fois `calibrated == True`. Or `CalibrationRoutine` effectue un sweep de **`±7°`** (`fallback_sweep_deg = 7.0`) justement pour rattraper une dérive mécanique/glissement jusqu'à 7°. De plus, avant la première calibration (`calibrated == False`), un seul faux positif optique verrouille la mauvaise position puis rejette tous les vrais passages sur 45°.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_02_tracking_et_calibration.py` (section 2) :
  ```text
  [ems22d] INFO front ignoré | angle=41.50° ecart=+3.50° (hors ±3.0°)
  angle entrée=41.5° (dérive -3.5°), switch=1→0 : angle renvoyé=41.5°, last_calibration_at changé=False
  ```
- **Impact** : Toute dérive de 3,1° à 7° empêche `CalibrationRoutine` (au boot ou sur clic « Recalibrer ») et le passage manuel de recaler l'encodeur : la coupole reste bloquée en `degraded` jusqu'à un « Forcer à 45° » manuel ou un redémarrage d'`ems22d`.
- **Correctif recommandé** : Soit aligner `SWITCH_WINDOW_DEG` au-dessus de `fallback_sweep_deg` (ex. `8.0°`), soit exposer une commande TCP `ARM_CALIB` sur `ems22d` activée par `CalibrationRoutine` durant le sweep (tout en gardant `±3°` en suivi normal).
- **Test de non-régression** : Vérifier qu'un sweep de `CalibrationRoutine` avec dérive de 4° (dans `±7°`) recale effectivement `ems22d`.

### M5 — Erreur SPI de l'encodeur masquée en vert dans l'UI (`✓ PRÊT`, `0.00°`) et `/api/health/encoder/` (`healthy: True`) + clé `raw` vs `raw_value` · Majeur · CONFIRMÉ
- **Localisation** : `ems22d_calibrated.py:328, 450`, `web/hardware/views.py:192-200`, `web/health/views.py:144-161`, `web/static/js/dashboard.js:1698-1699, 2135-2166, 2189`
- **Constat** : En `6.32.0`, `DaemonEncoderReader.read_angle()` rejette correctement `SPI ERROR`, mais `ems22d_calibrated.py:450` continue de publier `{"angle": 0.0, "raw": 0, "status": "SPI ERROR ...", "calibrated": true}` dans `/dev/shm/ems22_position.json`. Les couches HTTP et front lisent directement ce JSON sans tester `status.startswith("OK")` :
  - `EncoderView` renvoie HTTP 200 sans clé `"error"` ;
  - `_check_encoder_daemon` renvoie `healthy: True` (et lit `raw_value` au lieu de `raw`, renvoyant toujours `None`) ;
  - `dashboard.js` affiche la pastille **`✓ PRÊT`**, le cartouche ENCODEUR vert à **`0.00°`** et `0.0°` dans la modale GOTO.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_04_web_config_ota.py` (section 3) :
  ```text
  /api/hardware/encoder/ → status=200 data={'angle': 0.0, 'calibrated': True, 'status': 'SPI ERROR [Errno 5]', 'raw': 0, 'last_calibration_at': None}
  /api/health/encoder/   → status=200 data={'healthy': True, 'status': 'SPI ERROR [Errno 5]', 'details': {'angle': 0.0, 'calibrated': True, 'raw_value': None}, ...}
  ```
- **Impact** : Sur une vraie panne du bus SPI (câble débranché ou parasite), l'opérateur voit un observatoire « ✓ PRÊT » et un encodeur calibré à `0.00°` sur le dashboard et sur la page Système.
- **Correctif recommandé** : (1) Dans `EncoderView` et `_check_encoder_daemon`, considérer tout statut ne commençant pas par `"OK"` (et non `"FROZEN"`) comme dégradé (`healthy: False`, clé `error` renseignée), et lire `raw` au lieu de `raw_value` ; (2) côté `dashboard.js` (`updateReadiness`, `updatePositionDisplay`, `updateGotoModal`), vérifier `encoder.status?.startsWith('OK')`.
- **Test de non-régression** : Avec un JSON `status="SPI ERROR"`, vérifier `/api/health/encoder/` → `healthy is False` (503), `details["raw"] == 0`, et `/api/hardware/encoder/` signale `error`.

### M6 — `hardware_fingerprint.py` (6.33.0) : 1er boot en panne mémorisé comme sain, référence écrasée sur `None`, `capteur_45=True` sur `ems22d` mort · Majeur · CONFIRMÉ
- **Localisation** : `core/hardware/hardware_fingerprint.py:27-47, 50-53, 115-130`, `web/health/views.py:377-411`
- **Constat** : Trois défauts fragilisent le filet matériel introduit en 6.33.0 :
  1. **1er démarrage en panne** (`hardware_reference.json` absent avec Pico débranché ou `ems22d` non prêt) : `comparer(None, actuelle)` retourne `"ok"` et `verifier()` enregistre `False` comme empreinte de référence → aucune alerte ni au 1er boot ni aux suivants.
  2. **`ems22d` mort (fichier périmé > 5 s)** : `encodeur` passe à `False`, mais `capteur_45` lit `ems22["gpio_chip"]` sans vérifier l'âge du fichier → affiche `capteur_45: True` (« ✓ répond ») alors que le démon qui lit le GPIO 27 est mort.
  3. **Écrasement silencieux sur `None`** : si `config.json` est momentanément illisible (ou en cours d'écriture), `pico_port` vaut `None` → `actuelle["pico"] = None` → `comparer()` ne lève pas de panne et `verifier()` écrase `pico: True` par `null` dans `hardware_reference.json`, désactivant définitivement la détection de panne Pico suivante.
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_03_services_et_securite.py` (section 4) :
  ```text
  4a (1er boot Pico absent): r1=ok ref_pico=False | r2=ok
  4b (ems22d mort 120s): encodeur=False capteur_45=True pannes=['encodeur']
  4c (pico_port=None puis débranché): apres_None=ok | apres_debranche=ok pannes=[]
  ```
- **Impact** : Faux sentiment de sécurité après une mise à jour OS du Pi (une panne Pico ou capteur 45° peut passer inaperçue).
- **Correctif recommandé** : (1) Ne promouvoir la référence sur 1er boot que pour les éléments `True` (ou fusionner élément par élément : ne jamais écraser un `True` de référence par `None`/`False`) ; (2) ne déduire `capteur_45` depuis `ems22` que si le fichier est frais (`now - ts < ENCODEUR_MAX_AGE_S`) ; (3) utiliser un `.tmp` unique par PID/UUID dans `_ecrire()`.
- **Test de non-régression** : Ajouter les 3 cas 4a, 4b, 4c dans `tests/test_hardware_fingerprint.py`.

### M7 — OTA `update_driftapp.sh` & `update_checker.py` : services laissés arrêtés si `git pull` échoue, `sudoers` non restauré si `visudo` échoue, conflit `.upstream` faux (`:1:`) et suppression d'objets git sur `GET` · Majeur · CONFIRMÉ
- **Localisation** : `scripts/update_driftapp.sh:142-145, 214-225, 238-246, 278-282, 331-347, 359-379`, `web/health/update_checker.py:124-147`
- **Constat** :
  1. L'étape 1 (`L142-145`) arrête `motor_service`, `ems22d`, `cimier_service` (protection pluie) et `asiair_monitor`. Si `git pull --ff-only` échoue à l'étape 2 (`L217-224`), le script fait `exit 1` **sans redémarrer les 4 services**.
  2. L'étape 4 (`L335-340`) copie le nouveau sudoers **directement** sur `/etc/sudoers.d/driftapp-updater` avant `visudo -cf` ; en cas d'erreur de syntaxe, le fichier invalide est laissé en place (cassant `sudo` sur tout le Pi).
  3. Sur conflit de stash (`L240`), `git show ":1:$f"` extrait le stage 1 (ancêtre commun pré-pull) et non le fichier upstream (`:2:$f` / `HEAD:$f`).
  4. Ni un échec de `uv sync --frozen` (`L281`) ni un service resté inactif (`L372`) n'empêchent le rapport final `Mise à jour terminée avec succès` (`L379`), et aucun verrou `flock` n'empêche un double-clic concurrent.
  5. Dans `update_checker.py:124-127`, `repair_git_objects()` (déclenché depuis un simple `GET /api/health/update/check/`) supprime **tout** fichier de 0 octet sous `.git/objects/??/*`, y compris un `tmp_obj_*` en cours d'écriture par un `git fetch` concurrent de l'OTA.
- **Preuve / scénario** :
  - `preuve_04b_ota_et_moteur.py` (section 1) : `git show :1:f.txt (update_driftapp.sh:240) = 'V1_BASE' | git show :2:f.txt (vrai upstream) = 'V2_UPSTREAM'`
  - `preuve_04_web_config_ota.py` (section 6) : `tmp_obj_inflight encore présent=False | repaired=['objet vide abtmp_obj_inflight', 'origin/main ramené sur HEAD']`
- **Impact** : Une coupure réseau pendant l'OTA laisse l'observatoire sans surveillance pluie ; une erreur sudoers bloque toute administration future à distance ; un `GET` concurrent pendant un fetch peut corrompre un objet git en transit.
- **Correctif recommandé** : (1) Ajouter un `trap` / helper `restart_all_services` sur échec de `git pull` + un verrou `flock` dans `update_driftapp.sh` et `restart_services.sh` ; (2) valider `visudo -cf "$SUDOERS_SRC"` **avant** la copie vers `/etc/sudoers.d/` ; (3) utiliser `:2:$f` au lieu de `:1:$f` et reporter les échecs `uv sync` / `start_service` dans `write_status` ; (4) dans `repair_git_objects()`, ne supprimer que les noms hexadécimaux de 38 caractères (`re.fullmatch(r"[0-9a-f]{38}", obj.name)`) et ignorer si un verrou OTA est actif.
- **Test de non-régression** : Tester que `repair_git_objects()` ignore `tmp_obj_*` ; tester sur un repo git temporaire le script de résolution de conflit avec `:2:` ; vérifier en test unitaire que `update_driftapp.sh` valide `visudo -cf` avant `cp` et redémarre les services en cas d'échec `git pull`.

### M8 — Concurrence `MotorService`/`ContinuousHandler`, rejeu de commande résiduelle au boot, et `jog` passant `status` à `"idle"` en suivi actif · Majeur · CONFIRMÉ
- **Localisation** : `services/motor_service.py:222, 550-556, 667-737, 799-808`, `services/ipc_manager.py:40-43, 135-166`, `services/command_handlers.py:332, 422-458`
- **Constat** : Trois défauts d'état/concurrence dans `motor_service` :
  1. `self.status_lock` n'est pas utilisé dans `_write_status()`, `run()`, `GotoHandler`/`JogHandler`/`TrackingHandler`, et `IpcManager.write_status()` écrit sur un `.tmp` fixe (`motor_status.tmp`) → en mode `continuous`, le thread daemon et le thread principal se battent sur `.tmp` (`FileNotFoundError`). En outre `process_command()` ne stoppe pas `continuous_handler` avant `goto`, `jog`, `tracking_start` ou `calibrate`.
  2. Contrairement à `cimier_service` (`ignorer_commande_en_attente`), `IpcManager` démarre avec `last_command_id = None` : une vieille commande non effacée avant un crash/reboot dans `/dev/shm/motor_command.json` est **rejouée automatiquement** au redémarrage.
  3. `process_command("jog")` n'arrête pas `tracking_handler` et `JogHandler.execute()` écrit `current_status["status"] = "idle"` : le suivi continue silencieusement de piloter la coupole tandis que l'UI affiche « Inactif ».
- **Preuve / scénario** :
  - `preuve_04b_ota_et_moteur.py` (sections 2 et 3) :
    ```text
    Nouvelle instance IpcManager() lit vieille commande : {'id': 'old-crash-1', 'command': 'goto', 'angle': 180}
    Erreur écriture status: [Errno 2] No such file or directory: '.../motor_status.tmp' -> '.../motor_status.json' (14 occurrences sur 80 itérations)
    ```
  - `preuve_03_services_et_securite.py` (section 6) :
    ```text
    Après jog pendant tracking : tracking_handler.stop appelé=0, status='idle'
    ```
- **Impact** : Mouvement inattendu de la coupole après un redémarrage de `motor_service`, perte ponctuelle d'état IPC en mode continu, ou suivi actif invisible à l'écran après un `jog`.
- **Correctif recommandé** : (1) Copier `status` sous `status_lock` et utiliser un `.tmp` par thread/PID (`f"motor_status.{os.getpid()}.{threading.get_ident()}.tmp"`) + appeler `continuous_handler.stop()` avant `goto`/`jog`/`tracking_start`/`calibrate` ; (2) purger/ignorer `motor_command.json` au démarrage de `MotorService` ; (3) sur `jog`, restaurer `status = "tracking"` si `tracking_handler.is_active` (ou arrêter le suivi comme `goto`, selon le comportement voulu).
- **Test de non-régression** : Tests unitaires couvrant 2 threads dans `write_status`, commande pré-existante ignorée au boot de `MotorService`, et `jog` pendant `tracking`.

### M9 — `ensureCimierOpenForTracking()` : contrat cassé avec `displayedCimierState()` → `POST /api/cimier/open/` parasite · Majeur · CONFIRMÉ
- **Localisation** : `web/static/js/dashboard.js:171-188, 1445, 1469-1484`
- **Constat** : `ensureCimierOpenForTracking()` teste `if (cimierState === 'cycle' || cimierState === 'cooldown')` pour ne pas renvoyer d'ordre d'ouverture. Or `displayedCimierState()` ne renvoie **jamais** `'cycle'` ni `'cooldown'` : elle traduit `state === 'cycle'` en `'opening'` / `'closing'`, et en `'cooldown'` elle renvoie l'état des butées (`'open'`/`'closed'`/`'unknown'`).
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_05_frontend.py` (section 5a) :
  ```text
  ensureCimierOpen({"state":"cycle","last_action":"open"}) -> displayed='opening', guardMatches=false (envoie POST open=true)
  ensureCimierOpen({"state":"cycle","last_action":"close"}) -> displayed='closing', guardMatches=false (envoie POST open=true)
  ensureCimierOpen({"state":"cooldown","open_switch":false,"closed_switch":true}) -> displayed='closed', guardMatches=false (envoie POST open=true)
  ```
- **Impact** : Démarrer un suivi alors que le cimier est déjà en train de s'ouvrir, de se fermer ou en cooldown envoie un `POST /api/cimier/open/` parasite (qui écrase le slot IPC commande cimier).
- **Correctif recommandé** : Lire `store.cimier?.state` (état brut `'cycle'`/`'cooldown'`) en plus de `displayedCimierState()` (ou tester `['opening', 'closing', 'disabled'].includes(cimierState) || store.cimier?.state === 'cooldown'`).
- **Test de non-régression** : Test Node/JS vérifiant qu'aucun `POST /api/cimier/open/` n'est émis pour `state: 'cycle'` (open ou close) ni `state: 'cooldown'`.

### M10 — Sécurité LAN (CSRF form cross-site + `ALLOWED_HOSTS=['*']` + `sudo` sur scripts `slenk`) et validations API produisant `NaN` / HTTP 500 · Majeur · CONFIRMÉ
- **Localisation** : `web/driftapp_web/settings.py:21,25,28,107`, `setup/driftapp-updater.sudoers:10-28`, `web/hardware/views.py:29-86`, `web/session/views.py:85`, `web/static/js/dashboard.js:643`
- **Constat** :
  1. DRF active `FormParser` et `AllowAny` sans contrôle CSRF pour les requêtes anonymes, et `ALLOWED_HOSTS = ["*"]` : une page web visitée sur le PC portable du LAN (cas d'usage documenté dans `PRODUCT.md:12`) peut soumettre un `<form method="POST">` vers `/api/cimier/open/`, `/api/hardware/goto/` ou `/api/health/shutdown/` sans aucun jeton CSRF, et un DNS rebinding atteint tous les endpoints JSON. Inversement, si le navigateur a un cookie `sessionid` (`/admin/`), `dashboard.js`/`session.js`/`system.js` n'envoient pas `X-CSRFToken` et tous les boutons échouent en 403.
  2. `setup/driftapp-updater.sudoers:10-11` affirme qu'une compromission de Django ne donne pas `root`, alors que les 3 scripts exécutés en `sudo -n` appartiennent à `slenk` (modifiable par le processus Django).
  3. `GotoView` / `JogView` acceptent `angle="nan"` / `"inf"` et `speed <= 0`, écrivant `NaN` dans l'IPC puis levant une HTTP 500 ; `session_history` lève une HTTP 500 sur `?limit=abc` (et accepte `limit=-1`).
- **Preuve / scénario** : `uv run --extra dev python docs/audits/2026-11-29-preuves/preuve_04_web_config_ota.py` (sections 4 et 5) :
  ```text
  POST /api/hardware/goto/ angle='nan' → ValueError: Out of range float values are not JSON compliant: nan (après appel motor_client.send_command avec angle=nan)
  GET /api/session/history/?limit=abc  → ValueError: invalid literal for int() with base 10: 'abc'
  POST form-urlencoded sans CSRF + Host=evil.rebind.example → HTTP 200 {'message': 'Ouverture cimier demandée', 'action': 'open'}
  ```
- **Impact** : Sur un PC portable naviguant sur Internet tout en étant connecté au LAN de l'observatoire, un site malveillant peut actionner le cimier ou la coupole par simple `<form POST>`. Côté validation, des entrées mal formées polluent l'IPC (`NaN`) et retournent des tracebacks `DEBUG=True`.
- **Correctif recommandé** : (1) Retirer `FormParser` de `REST_FRAMEWORK['DEFAULT_PARSER_CLASSES']` (n'accepter que `JSONParser` → bloque déjà les `<form POST>` cross-site simples) et restreindre `ALLOWED_HOSTS` au réseau local / hostname du Pi (ou config) ; (2) valider `math.isfinite()` sur `angle`/`delta`/`speed`, `speed > 0`, `try/except ValueError` + bornes `[1, 500]` sur `limit`, et `isinstance(request.data, dict)` ; (3) en prod, installer les scripts `sudo` sous `/usr/local/sbin/` (propriété `root:root`, `0755`) ou corriger le commentaire du sudoers pour ne pas revendiquer une isolation inexistante.
- **Test de non-régression** : Tests `APIClient` sur `angle="nan"`, `speed=0`, `?limit=abc`, et `POST` `application/x-www-form-urlencoded` sur `/api/cimier/open/` → HTTP 415/400.

---

### m1 — Suivi : seuil `0,3°` vs tolérance `0,5°` (no-op comptabilisés), `_finaliser_correction` après échec, et `encoder_frozen` contourné · Mineur · CONFIRMÉ
- **Localisation** : `core/tracking/tracking_corrections_mixin.py:138, 290-300, 350`, `core/hardware/feedback_controller.py:447-472`
- **Constat** : (1) Un écart dans `[0,3°, 0,5°[` déclenche une correction qui fait 0 pas moteur (`tolerance=0.5`) mais avance `position_relative` et incrémente `total_corrections`. (2) `_finaliser_correction` avance `position_relative` même si `result["success"]` est `False`, pouvant bloquer le rattrapage derrière la protection `20°`. (3) Dans `FeedbackController`, `total_movement >= 1.0°` remet `stagnant_count = 0` à chaque itération : un blocage survenant après 1° de course n'est jamais détecté comme `encoder_frozen` (et à `max_iterations=3`, `MAX_STAGNANT_CORRECTIONS=3` est inatteignable).
- **Preuve / scénario** : `preuve_02_tracking_et_calibration.py` (section 3) :
  ```text
  Écart +0.35° (seuil 0.3°, tol 0.5°) : success=True iterations=0 appels_moteur=0
  Coupole bloquée après +2° (cible +15°) : encoder_frozen=False iterations=6 appels_moteur=6
  ```
- **Impact** : Statistiques de corrections faussées (~50 % de no-op déjà observés le 27/10), et 6 à 10 itérations inutiles en cas de blocage mécanique en cours de rotation.
- **Correctif recommandé** : Aligner `tolerance` sous le seuil (`0.25°`) ou le seuil à `0.5°` (arbitrage JP dans `chantiers.md:453`), ne pas avancer `position_relative` sur la cible en cas d'échec feedback, et compter `stagnant_count` sur la stagnation consécutive indépendamment de `total_movement`.
- **Test de non-régression** : Test `FeedbackController` bloqué après `+2°` sur cible `+15°` → `encoder_frozen is True` et arrêt avant `max_iterations`.

### m2 — `cimier_service` : erreur préflight écrasée en 0,5 s par `idle` et `STOP` ignoré pendant `PHASE_SETTLE` · Mineur · CONFIRMÉ
- **Localisation** : `services/cimier_service.py:538-557, 751-795, 799-895`
- **Constat** : (1) Sur échec préflight (`both_switches_triggered`, `precheck_unreachable`), `_run_cycle` publie `STATE_ERROR` sans armer de cooldown ; au tick suivant (+0,5 s), `tick()` publie `state='idle', error_message=''` avant que le poll UI (1–2 s) ne l'ait lu. (2) Un `stop` envoyé pendant `PHASE_SETTLE` (2 s) ou `PHASE_SET_DIR` (0,3 s) n'est pas lu avant `motor_shelly.turn_on()`, provoquant un démarrage puis arrêt immédiat du moteur.
- **Preuve / scénario** : `preuve_03_services_et_securite.py` (sections 2 et 3) :
  ```text
  Après tick 1 : state='error' error='precheck_unreachable'
  Après tick 2 (+0.5s) : state='idle' error=''
  STOP injecté pendant PHASE_SETTLE : motor.turn_on appelé = 1 fois (attendu: 0)
  ```
- **Impact** : État d'erreur transitoire manqué dans le bandeau temps réel (même si l'encart persisté `cimier_alert.json` prend désormais le relais) et à-coup moteur inutile sur arrêt d'urgence pendant le settle.
- **Correctif recommandé** : Découper le sleep de `PHASE_SETTLE` (ex. pas de 0,2 s) avec `_check_for_stop_command()` avant `motor_shelly.turn_on()`, et conserver `error_message` / `STATE_ERROR` pendant `post_off_quiet_s` (ou jusqu'au cycle suivant).
- **Test de non-régression** : Reprendre les sections 2 et 3 de `preuve_03` dans `tests/test_cimier_service.py`.

### m3 — Interface nuit rouge, Journal sans couleur et `tailwind-output.css` périmé · Mineur · CONFIRMÉ
- **Localisation** : `web/templates/dashboard.html:553`, `web/static/css/tailwind-input.css:293-311`, `web/static/css/tailwind-output.css`, `web/templates/configuration.html:44`, `web/static/css/dashboard.css:272-277`, `web/static/js/session.js:608, 646-664`
- **Constat** : (1) `dashboard.html:553` pose `:class="entry.type"` (`log-entry error`), alors que les règles CSS s'appellent `.log-entry-error`, `.log-entry-warning`, etc. (et ont été purgées par Tailwind v4) : **toutes** les entrées du Journal s'affichent uniformément en gris-beige. (2) En mode nuit (`#night-red`), `.cfg-modal-confirm` (`#fff` sur `#ff0000`) rend **rouge sur rouge (contraste 1,00:1)** et `.btn-primary.flash-success` rend **`#f60000` sur `#ff0000` (1,07:1)** pendant 5 s après chaque recherche/import ASIAIR. (3) `/session/` utilise `window.confirm()`/`window.alert()` (flash blanc hors filtre nuit) et `title="Supprimer"` (survol). (4) 10 classes présentes dans les templates (`border-accent-amber`, `border-accent-red`, `opacity-50`, `max-w-4xl`, `py-6`, `px-2.5`, `rounded-badge`, `items-start`, `mr-3`, `text-right`) manquent dans `tailwind-output.css`.
- **Preuve / scénario** : `preuve_05_frontend.py` (sections 2, 3, 4) :
  ```text
  Règles .log-entry.error dans CSS : 0 | Règles .log-entry-error dans CSS : 0
  .cfg-modal-confirm nuit : fg=(255, 0, 0) bg=(255, 0, 0) contraste=1.00:1
  .btn-primary.flash-success nuit : fg=(246, 0, 0) bg=(255, 0, 0) contraste=1.07:1
  10 classes utilitaires absentes de tailwind-output.css (toutes False)
  ```
- **Impact** : Les alertes du Journal (erreurs MAJ, matériel, ASIAIR) ne ressortent pas visuellement ; deux boutons deviennent illisibles en mode nuit ; flash blanc à la suppression de session.
- **Correctif recommandé** : Changer `:class="entry.type"` en `:class="'log-entry-' + entry.type"`, ajouter les surcharges `html[data-theme="night"]` pour `.cfg-modal-confirm` et `.btn-primary.flash-success` (texte `#000` ou fond sombre), remplacer `confirm()`/`alert()` de `session.js` par une modale Alpine, et recompiler `tailwind-output.css` avec captures avant/après.
- **Test de non-régression** : Vérifier la présence des classes `.log-entry-error` dans le CSS compilé et le contraste >= 4,5:1 en nuit sur `.cfg-modal-confirm` et `.btn-primary.flash-success`.

### m4 — `updateGotoModalPosition` (6.33.2) aux bords `0°` / `180°` + `refreshHardwareBanner` (6.33.0) · Mineur · CONFIRMÉ
- **Localisation** : `web/static/js/dashboard.js:473-518, 1121-1154`
- **Constat** : (1) Dans `updateGotoModalPosition`, `delta === 0` affiche **`NaN%`** ; pour `225° → 45°`, le backend choisit `+180°` (CW) mais la modale recalcule `-180°` (CCW) et reste figée à **`0 %`** ; et `((x%360+540)%360)-180` produit `[-180, +180)`, donc un overshoot de `0,6°` sur un GOTO de `179,5°` fait chuter la barre de `100 %` à **`0 %`**. (2) Dans `refreshHardwareBanner`, en panne le `window.scrollTo({ top: 0 })` renvoie en haut de page toutes les 30 s ; une erreur réseau coupe définitivement le timer de retry ; et `etat === 'erreur'` masque le bandeau.
- **Preuve / scénario** : `preuve_05_frontend.py` (section 5b) :
  ```text
  GOTO delta=0 (10→10 @10)              : NaN%
  GOTO 225°→45° (backend CW +180° @315°): 0.0% (attendu: 50.0%)
  GOTO 0°→179.5° avec overshoot @180.1° : 0.0% (attendu: 100.0%)
  ```
- **Impact** : Barre de progression GOTO incohérente autour de 180° ; bandeau matériel gênant le défilement pendant un diagnostic ou figé après une coupure réseau.
- **Correctif recommandé** : Utiliser `gotoInfo.delta` (sens autoritaire du backend), garder `totalDistance === 0` → `100 %`, tolérer un léger dépassement au-delà de 180° ; ne faire `scrollTo(0)` qu'à l'apparition initiale du bandeau matériel et replanifier `setTimeout` dans `catch`.
- **Test de non-régression** : Tests unitaires JS (Node) sur `0°→0°`, `225°→45°` et `0°→179.5°` @ `180.1°`.

### m5 — Changement d'heure (DST) : gel 1 h des graphiques session (`TrackingStateMixin`) et graduations fausses de ±1 h (`night_frieze.js`) · Mineur · CONFIRMÉ
- **Localisation** : `core/tracking/tracking_state_mixin.py:190-196, 236-246`, `core/tracking/tracker.py:325-340, 453`, `web/static/js/night_frieze.js:347-364`
- **Constat** : (1) Le suivi astronomique utilise UTC (OK), mais les échantillons `position_log`, les milestones 5 min et `_mode_time_counters` utilisent `datetime.now()` local naïf : au recul d'1 h en octobre, `elapsed < 0` fige l'enregistrement pendant 1 h et fausse `duration_seconds`. `AttenteRetournement` reçoit `now.timestamp()` (wall-clock) au lieu de `time.monotonic()`. (2) `night_frieze.js` place des graduations tous les `+2 h` absolus en affichant `(12 + hour) % 24`, décalant 5 graduations de ±1 h les nuits de 25 h (octobre) et 23 h (mars).
- **Preuve / scénario** :
  - `preuve_02_tracking_et_calibration.py` (section 5) : `Après recul DST 02:59:50→02:00:20 : position_log len=0 (attendu: 1), mode_time['continuous']=100.0s (attendu: ~150s)`
  - `preuve_05_frontend.py` (section 5c) : `night_frieze DST Hiver (25h) : 5/13 graduations fausses | Été (23h) : 5/12 graduations fausses`
- **Impact** : Deux nuits par an, graphiques de session troués pendant 1 h et axe temporel de la frise décalé d'1 h.
- **Correctif recommandé** : Utiliser `time.monotonic()` pour les intervalles/durées dans `TrackingSession`/`TrackingStateMixin`/`AttenteRetournement`, et afficher `new Date(ts).getHours()` dans `night_frieze.js` (avec pas horaire recalé sur l'heure locale).
- **Test de non-régression** : Étendre `tests/test_tracking_dst.py` à `_log_position_sample` et `_update_mode_time` ; test Node sur `night_frieze` aux nuits 2026-10-24 et 2026-03-28.

### m6 — Simulation RP2040 `force_direction=-1` inversée, faux passage méridien `asiair_monitor`, exception GPIO traitée en `SPI ERROR` dans `ems22d` · Mineur · CONFIRMÉ
- **Localisation** : `core/hardware/moteur_rp2040.py:357, 392-393`, `services/asiair_monitor.py:129-131`, `ems22d_calibrated.py:368-373, 441-452`
- **Constat** : (1) `MoteurRP2040.rotation_absolue(20°, 100°, force_direction=-1)` passe `diff=+80` avec `force_direction=-1` à `rotation()`, mais en simulation L357 ajoute `+angle_deg` sans le signe de `force_direction` → position simulée = `180°` au lieu de `20°`. (2) `asiair_monitor.py:130` ne vérifie pas la continuité de `RA` ni `abs(delta_h) < 0.25` : un GOTO vers une autre cible passant de `delta_h ∈ [0, 1[` à `delta_h < 0` journalise un faux `>>> PASSAGE AU MÉRIDIEN`. (3) Dans `ems22d_calibrated.py`, `process_switch()` (GPIO) est dans le `try:` du SPI : une erreur `lgpio` publie `SPI ERROR` (`angle=0.0`) et réinitialise le SPI ; le serveur TCP `GET` renvoie `0.000` sans vérifier `status`.
- **Preuve / scénario** :
  - `preuve_02_tracking_et_calibration.py` (section 4) : `rotation_absolue(cible=20°, actuelle=100°, force_direction=-1) → position simulée = 180.0° (attendu: 20.0°)`
  - `preuve_03_services_et_securite.py` (section 5) : `Cible A (RA=10.2h) → Cible B (RA=5.0h) : événements=[">>> PASSAGE AU MÉRIDIEN ..."]`
- **Impact** : Fausse les tests en dev de l'anticipation méridien ; faux événements méridien dans les logs ASIAIR ; dégradation inutile du SPI sur incident GPIO.
- **Correctif recommandé** : Appliquer le signe de `force_direction` dans `moteur_rp2040.py:357` ; exiger `abs(self.delta_h) < 0.25` (ou continuité de `ra_h`) dans `asiair_monitor.py:130` ; sortir `process_switch()` du `try:` SPI dans `ems22d_calibrated.py`.
- **Test de non-régression** : Tests unitaires sur chacun des 3 points.

### m7 — `AutomationView.post` contournant `.config.lastgood.json` + cache site `config.py` figé + schéma obsolète `config.py` · Mineur · PROBABLE
- **Localisation** : `web/cimier/views.py:319-399`, `core/config/config.py:24-108, 254-259, 281-297`, `web/health/views.py:586-587`, `scripts/restart_services.sh:12-14`
- **Constat** : (1) `AutomationView.post` réécrit `data/config.json` via son propre `_write_atomic` (`NamedTemporaryFile` mode `0600`) sans mettre à jour `.config.lastgood.json` et sans verrou face à `/api/configuration/` (si `/configuration/` est ouvert, enregistrer un autre champ peut silencieusement désarmer `rain_protection`). (2) `core/config/config.py` fige `SITE_LATITUDE`/`SITE_LONGITUDE`/`SITE_FUSEAU` à l'import (contredisant `restart_services.sh:12-14` qui évite de redémarrer Django en affirmant que son cache est invalidé), lit un schéma obsolète (`"motor"`, `"site.simulation"`, `"gpio"`), et expose une `save_config()` destructrice (non appelée).
- **Preuve / scénario** : Démontré par lecture directe (`config_resilience.write_user_config` n'invalide que `_REPORT_CACHE`, jamais `core.config.config` ; `AutomationView._write_atomic` n'écrit pas `DEFAULT_BACKUP_PATH`). Non exécuté séparément car impact limité aux éditions de site/configuration.
- **Impact** : Changement de site inopérant côté Django tant que `driftapp_web` n'est pas redémarré ; armement pluie/mode auto perdu en cas de restauration depuis `.config.lastgood.json`.
- **Correctif recommandé** : Faire passer `AutomationView.post` par un helper atomique de `config_resilience` mettant à jour `.config.lastgood.json` ; recharger `site` à la volée (ou redémarrer `driftapp_web` si `site` change) et retirer `save_config()` morte.
- **Test de non-régression** : Vérifier que `POST /api/cimier/automation/` met à jour `.config.lastgood.json` et conserve les permissions fichier.

---

### I1 — CI aveugle sur `uv.lock`, double exécution `pytest`, couverture partielle · Info · —
- **Localisation** : `.github/workflows/ci.yml:22-35`, `scripts/update_driftapp.sh:278`
- **Constat** : La CI exécute `uv sync --extra dev` **sans `--frozen`**, alors que l'OTA en prod impose `--frozen` : un oubli de mise à jour de `uv.lock` passe en CI mais casse l'OTA sur le Pi. La CI lance aussi `pytest` deux fois de suite (`L32` puis `L35`) et n'inclut pas `web/` ni `ems22d_calibrated.py` dans `--cov`.
- **Correctif recommandé** : Passer la CI en `uv sync --extra dev --frozen` et fusionner les deux appels `pytest` en un seul (`--cov=core --cov=services --cov=web`).

### I2 — Absence de fichier `LICENSE`, documentation et scripts obsolètes · Info · —
- **Localisation** : `README.md` (entier), `TRACKING_LOGIC.md`, `CLAUDE.md:44-50, 75, 216-221`, `scripts/migrate_to_v6.4.sh`, `start_web.sh:116-135`, `web/db.sqlite3`
- **Constat** : `README.md:5,579` revendique MIT avec un lien `[LICENSE](LICENSE)` mort (aucun fichier `LICENSE` ni champ `license` dans `pyproject.toml`). `README.md` (v5.3.0), `TRACKING_LOGIC.md` et `CLAUDE.md` référencent encore `moteur.py`, `acceleration_ramp.py`, `adaptive_tracking.py` (supprimés) et le driver `gpio` par défaut. `start_web.sh` gère `motor_service` hors systemd (contrairement aux autres services) et teste `systemctl list-unit-files` sans `grep -q`. `scripts/migrate_to_v6.4.sh` (obsolète, detached HEAD + `config.json` dé-tracké) et `web/db.sqlite3` (0 octet) restent trackés dans git.
- **Correctif recommandé** : Ajouter `LICENSE` (si open source) ou retirer le badge ; actualiser `CLAUDE.md`/`README.md` ; supprimer `scripts/migrate_to_v6.4.sh` et dé-tracker `web/db.sqlite3`.

### I3 — Finitions front-end : onglet Contrôle inactif, `0°` falsy, `/configuration/` et `/session/` · Info · —
- **Localisation** : `web/driftapp_web/urls.py:20`, `web/static/js/dashboard.js:2027-2030, 2121, 2330, 3003-3047`, `web/static/js/session.js:196-203, 436-442, 606, 763`, `web/templates/configuration.html:7-44, 70, 125`, `web/static/js/configuration.js:74-96`
- **Constat** : (1) `/` omet `extra_context={"active_tab": "control"}` → l'onglet « Contrôle » n'est jamais surligné (`preuve_05` section 2). (2) `encoder.angle || motor.position`, `state.target || '--'`, `info.azimut || '--'` traitent `0°` (Nord exact) comme falsy. (3) Sur `/session/`, `updateNoActiveSession()` vide `datasets[0]` mais laisse les points rouges `datasets[1]` ; `object_name` est injecté brut en `innerHTML` ; `#night-selector` ne se recharge plus à 30 nuits. (4) Sur `/configuration/`, `x-html="renderField(field)"` recrée les inputs à chaque frappe, les cases à cocher font 22 px (`<span>` au lieu de `<label>`), et la modale n'a pas `Escape`. (5) `formatDMS`/`formatHMS` peuvent afficher `60''` / `60.0s`.
- **Correctif recommandé** : Correctifs ponctuels à l'occasion des passages sur ces fichiers (priorité immédiate : `extra_context={"active_tab": "control"}` en 1 ligne et `??` à la place de `||` sur les angles).

## 5. Conformité à la spécification

| Exigence (source) | Statut | Commentaire |
|---|---|---|
| Boutons manuels grisés pendant un suivi actif (`dashboard.html:262`, `dashboard.js:2206`, incident NGC 3675) | **Non conforme (`C1`)** | Neutralisé chaque seconde par `:disabled` Alpine sur les 7 boutons. |
| Contrôle manuel toujours actif si calibration invalide, suivi non bloqué (`PRODUCT.md`, 6.32.0) | **Conforme** | Vérifié dans `dashboard.html:235, 267-295` et `motor_service.py`. |
| Extinction Pi refusée si suivi actif ou cimier ouvert (`docs/superpowers/specs/2026-10-27-bouton-eteindre-le-pi.md`) | **Partiel (`C5`)** | Refuse si `open_switch=True` ou `state="cycle"`, mais autorise si cimier bloqué/arrêté à mi-course (`open=False, closed=False`). |
| Mode nuit rouge pur sans élément blanc, contraste lisible (`docs/superpowers/specs/2026-10-25-mode-nuit-rouge.md`) | **Partiel (`m3`)** | Formule solaire `theme.js` excellente (< 0,008°), mais `.cfg-modal-confirm` (1,00:1), `.btn-primary.flash-success` (1,07:1) et `confirm()`/`alert()` blancs dans `/session/`. |
| Interface tactile 44 px sans dépendance au survol (`PRODUCT.md`) | **Partiel (`m3`, `I3`)** | Dashboard conforme ; manquent `title="Supprimer"` + `.btn-delete` sur `/session/` et cases 22 px + `.cfg-head` sur `/configuration/`. |
| Contrôle matériel au démarrage : filet après MAJ OS Pi (`docs/superpowers/specs/2026-11-27-controle-materiel-demarrage.md`, 6.33.0) | **Partiel (`M6`, `m4`)** | Fonctionne sur cas nominal, mais 1er boot en panne mémorisé sain, `capteur_45=True` sur `ems22d` mort, effacement sur `pico_port=None`, `scrollTo(0)` toutes les 30 s. |
| Position réelle dans la fenêtre GOTO initial (`6.33.2`) | **Partiel (`m4`)** | Suit bien l'encodeur sur cas courant, mais `NaN%` à `delta=0` et bloqué/chute à `0 %` autour de `180°`. |
| Capteur 45° : fenêtre ±3° évitant les faux positifs (`docs/superpowers/specs/2026-11-22-capteur-45-fenetre.md`, 6.32.1) | **Partiel (`M4`)** | Filtre bien les faux positifs en suivi, mais entre en conflit avec `CalibrationRoutine` (`±7°`). |
| Vérification MAJ robuste (`docs/superpowers/specs/2026-11-22-maj-verification-robuste.md`, 6.32.2) | **Partiel (`M7`)** | Répare bien les objets vides et rend l'échec visible, mais `glob("??/*")` peut effacer un `tmp_obj_*` concurrent sur `GET`. |
| Protection pluie : fermeture sûre et non bloquante (`PRODUCT.md`, 6.31.1, 6.31.4) | **Partiel (`M3`)** | Arrêt anticipé 5 s validé, mais boucle sans backoff à ~204 cycles/h si cimier gelé pendant une averse. |
| Résilience config : valeurs terrain préservées + backup `.config.lastgood.json` | **Partiel (`C4`, `m7`)** | Merge structurel solide en lecture, mais `validate_and_coerce` laisse corrompre config + backup simultanément. |
| Licence open source MIT (`README.md:5, 579`) | **Non conforme (`I2`)** | Fichier `LICENSE` absent. |

## 6. Plan de remédiation priorisé

1. **`C1`** — Lier `:disabled` des 7 boutons manuels à `$store.dashboard.trackingActive` — **S**
2. **`C5`** — Refuser l'extinction du Pi dès que le cimier activé n'est pas confirmé fermé (`closed_switch is True and open_switch is False`) — **S**
3. **`C4`** — Bloquer `dict → str`, enums, `NaN`/`Inf` et valider `ConfigLoader`/`ZoneInfo` avant écriture dans `config_resilience.py` — **S**
4. **`M3`** — Ajouter un backoff sur relance pluie après échec (`cimier_stalled`, `cycle_timeout`, préflight) — **S**
5. **`M5`** — Traiter `status` != `OK*` comme dégradé dans `EncoderView`, `/api/health/encoder/` (+ clé `raw`) et `dashboard.js` — **S**
6. **`M6`** — Corriger les 3 cas limites de `hardware_fingerprint.py` (1er boot, `ems22d` stale, `None` n'écrase pas `True`) — **S**
7. **`C3`** — Mettre à jour `_anticipation_last_scan_at` / cooldown post-slew dans `tracking_meridian_anticipation_mixin.py` — **S**
8. **`M4`** — Résoudre le conflit fenêtre `±3°` d'`ems22d` vs sweep `±7°` de `CalibrationRoutine` — **S**
9. **`M1`** — Retirer `/ 60` dans la réfraction Sæmundsson (`calculations.py:269`) — **S**
10. **`M7`** — Durcir `update_driftapp.sh` (redémarrer les services si `git pull` échoue, `visudo -cf` avant `cp`, `:2:`, `flock`) et filtrer `tmp_obj_*` dans `repair_git_objects()` — **M**
11. **`M9`** — Corriger la garde `ensureCimierOpenForTracking()` dans `dashboard.js:1469` — **S**
12. **`M8`** — Corriger `motor_status.tmp` par PID/thread + `status_lock`, ignorer vieille commande au boot de `MotorService`, gérer `jog` en suivi actif — **M**
13. **`M10`** — Retirer `FormParser` DRF, valider `isfinite`/`speed`/`limit`, durcir `ALLOWED_HOSTS` — **S**
14. **`C2`** — Corriger `(75°, 180°)` dans `Loi_coupole.xlsx`, clamper `frac_alt`, boucler/protéger `[345°, 360°[` et intégrer `(72°, 278°)` dans `abaque_manager.py` — **M**
15. **`M2`** — Basculer `convertir_j2000_vers_jnow` vers `TETE` + `GAST` (selon arbitrage JP déjà suivi dans `chantiers.md`) — **M**
16. **`m1`–`m7`, `I1`–`I3`** — Corrections ciblées au fil des touches (`:class="'log-entry-' + entry.type"`, contrastes nuit, `updateGotoModalPosition`, DST, `uv sync --frozen` en CI, `active_tab`, `LICENSE`).

## 7. Droit de réponse de l'auteur (à remplir par l'IA A)

Réponse de Claude (IA A), le 29/11/2026, sur `2b7f980` → `51e42a2` (`v6.33.18`) pour les Critiques et Majeurs, puis → `8db346b` (`v6.33.27`) pour les Mineurs et Infos. Arbitrages de JP le même jour : C5 (refuser tant que le cimier n'est pas confirmé fermé), C2 point 1 (230° provisoire + remesure en chantier), M2 (en attente), M10 (pas de durcissement de la sécurité locale).

Contrôles après correctifs : `uv run --extra dev pytest tests/ -q` → **1947 passed** (1895 avant) après les Majeurs, **1973 passed** après les Mineurs ; `ruff format --check .` et `ruff check .` → propres. Un commit par constat (`fix(<zone>): <ID> …`).

Scripts de preuve rejoués : certains ne peuvent pas refléter les correctifs, ce qui est attendu. `preuve_01` passe et montre les correctifs M1 et C2(1). `preuve_02` s'arrête sur une `IndexError` : C3 ne produit plus qu'un appel. `preuve_03` s'arrête au §6 parce que sa doublure de `MotorService` n'a pas de `continuous_handler`. `preuve_04` lève désormais `ConfigValidationError` dès le §1 (C4 corrigé) ; ses §2 à §6, rejoués à part, confirment C5, M5, M7(5) et M10(3), le CSRF restant possible comme décidé. `preuve_04b` §1-2 et `preuve_05` §5 démontrent git, `IpcManager` seul et des copies du code JS, pas le code corrigé : ils restent donc inchangés.

| ID | Réponse (ACCEPTÉ / CONTESTÉ / PRÉCISÉ) | Argument ou preuve | Commit du correctif |
|---|---|---|---|
| C1 | ACCEPTÉ | Confirmé par lecture : `Alpine.store('dashboard').calibration` est réassigné à chaque poll, ce qui réévalue les `:disabled` et retire l'attribut posé par `setManualControlsDisabled`. Le script ne voyait que 5 boutons (expression regex), mais les 7 sont bien concernés. Correctif : `$store.dashboard.trackingVisible` dans les `:disabled` des 7 boutons + `#goto-angle`, manipulation impérative supprimée. Test : `tests/test_dashboard_garde_fou_suivi.py`. Reste à voir en navigateur (round 3 ou terrain). | `a5f9f0f` |
| C2 | PRÉCISÉ | (1) **ACCEPTÉ**, déjà connu (`docs/chantiers.md`, question posée à Serge le 27/10) : (75°, 180°) passée à 230° provisoire (décision JP), remesure terrain notée en chantier. Test `test_ligne_75_reste_avant_le_retournement_jusqu_a_180`. (2) **CONTESTÉ** : le saut 345°→0° au-dessus de 53° est le vrai retournement de la monture (colonne 345° mesurée après, 0° avant) ; l'extrapolation au-delà de 345° place la bascule au passage supérieur nord, et les tests de régression de l'anticipation (IC 445, M 101, Capella) en dépendent. Un bouclage a déjà été essayé puis retiré en 6.21.15 (balayage lent de 100° sur 9 min). Seul défaut réel connu : artefact de ~17° vers 40° (passage inférieur), noté en chantier. (3)-(4) **ACCEPTÉS en Mineur** (pas d'objet suivi sous 30° en pratique, NaN impossible en entrée de suivi) : non corrigés à ce round. Gravité d'ensemble proposée : Majeur. | `84478ba` (point 1) |
| C3 | ACCEPTÉ | Reproduit ; l'anticipation est activée par défaut (`meridian_anticipation.enabled=true`). Correctif : pas de re-scan avant `anchor + flip.end` du schedule consommé, et slew sauté si la coupole est déjà à moins du seuil de la cible (plus de `force_direction` sur 0,1°). `preuve_02` §1 : 1 appel au lieu de 2. +3 tests. | `6c2b10c` |
| C4 | ACCEPTÉ (gravité : Majeur proposé) | Reproduit. La section remplacée par une chaîne demande une requête forgée, mais `cycle_timeout_s=0` est une simple faute de frappe dans l'UI. Correctif : section dict exigée, flottants finis, `ENUM_REGISTRY` vérifié, et config fusionnée passée au parseur des services (`ConfigLoader._build_config`) + `ZoneInfo` **avant** toute écriture. +6 tests (les 3 cas du constat + NaN + enum + cas valide). | `81ea685` |
| C5 | ACCEPTÉ | Décision JP du 29/11 : refus tant que la butée « fermé » n'est pas confirmée (hors cimier désactivé), y compris service cimier muet. Le moteur muet ne bloque toujours pas ; le bouton du Pi reste la sortie. Spec `2026-10-27-bouton-eteindre-le-pi.md` mise à jour. `preuve_04` §2 : refus avec raison. | `ec55410` |
| M1 | ACCEPTÉ | `/ 60` retiré. `preuve_01` §1 : 0,483° à h=0 (égal à Sæmundsson). +2 tests. | `f6fdda5` |
| M2 | ACCEPTÉ | Décision JP du 29/11 : corriger. `convertir_j2000_vers_jnow` délègue à `convertir_j2000_vers_jnow_equinoxe` (TETE), import `CIRS` retiré. Le temps sidéral reste moyen : l'écart résiduel est l'équation des équinoxes (≤ 1,2 s). `preuve_01` §2 rejouée : ΔHA médiane −0,0019° (−0,4 s), \|ΔAz\| max 0,007° (1,274° avant). La bascule de la coupole reste réglée sur le côté du pied ASIAIR (règle 6.24) : elle n'est pas retardée. Test de non-régression demandé : 16 cibles comparées à Astropy, tolérance 0,02°. +2 tests. | `8686f8e` |
| M3 | ACCEPTÉ | Reproduit. Fermeture pluie relancée au plus toutes les `automation.close_retry_interval_minutes` (5 min, même réglage que la fermeture de fin de nuit), remise à zéro au retour au sec. `preuve_03` §1 : 1 cycle en 5 min (17 avant). Deux tests existants de relance avancent désormais l'horloge de l'intervalle (le comportement « réessaie » reste vérifié). +1 test. | `39f37e9` |
| M4 | PRÉCISÉ (gravité : Mineur proposé) | La fenêtre de ±3° est une décision documentée (spec `2026-11-22-capteur-45-fenetre.md`, décision JP du 22/11) : dérives mesurées de 0,2 à 0,5° sur les nuits du 26/10 au 06/11, et « Forcer à 45° » sert de sortie si la dérive dépasse 3°. Le balayage ±7° sert à *trouver* le capteur depuis un parking imprécis, pas à rattraper une dérive de l'encodeur. Point nouveau retenu : un faux front avant la première calibration fixe une mauvaise référence (récupérable par « Forcer à 45° »). Pas de correctif à ce round. | — |
| M5 | ACCEPTÉ | `statut_encodeur_valide()` (logique déjà présente dans `DaemonEncoderReader`) partagée : clé `error` sur `/api/hardware/encoder/` (le dashboard passe en ABSENT, pastille « prêt » rouge), `healthy: False` (503) sur `/api/health/encoder/`, `raw` au lieu de `raw_value`. `preuve_04` §3 confirmé. +3 tests. | `cd70296` |
| M6 | ACCEPTÉ (points 2-3), PRÉCISÉ (point 1) | (2) capteur 45° inconnu si le fichier ems22d est périmé ; (3) un élément connu bon n'est plus effacé par une lecture inconnue, `.tmp` par PID. `preuve_03` §4c : panne Pico détectée. (1) 1er démarrage en panne : sans référence connue bonne, rien ne permet de juger, c'est voulu ; la surveillance démarre dès que l'élément a répondu une fois (test ajouté). +3 tests. | `07f5167` |
| M7 | ACCEPTÉ | Les 5 points sont corrigés : relance des 4 services si `git pull` échoue, `visudo -cf` sur la source avant la copie, `:2:` au lieu de `:1:`, bilan « avec avertissements » si un service reste inactif ou si `uv sync` échoue, `flock` contre deux MAJ, `repair_git_objects()` limité aux noms 38 hex. Tests statiques du script (`tests/test_ota_robustesse.py`) + test `tmp_obj_*`. NB : `preuve_04b` §1 démontre le comportement de git indépendamment du script et reste donc inchangée. Non testé sur le Pi. | `aadcad3` |
| M8 | ACCEPTÉ, PRÉCISÉ (point 2) | (1) `continuous_handler.stop()` avant goto/jog/tracking_start/calibrate, `.tmp` par PID et thread. (2) Précision : `clear_command()` efface la commande après traitement, donc le rejeu ne concerne que la commande *en cours* d'un service tombé avant l'effacement (ex. pendant un GOTO), pas « une vieille commande » quelconque. Corrigé quand même comme pour le cimier (`ignorer_commande_en_attente()` au démarrage). (3) un JOG pendant le suivi arrête le suivi, comme GOTO et continu. NB : `preuve_04b` §2-3 instancie `IpcManager` directement (hors `MotorService`) et reste inchangée ; la doublure `MotorService.__new__` de `preuve_03` §6 n'a pas de `continuous_handler` (AttributeError attendu). +8 tests. | `44619f3` |
| M9 | ACCEPTÉ | La garde lit `cimier.state` (brut). Test : la vraie fonction est extraite de `dashboard.js` et exécutée sous Node. NB : `preuve_05` §5a recopie l'ancien code et non le fichier, elle reste donc inchangée. +4 tests. | `6b3e3ca` |
| M10 | PRÉCISÉ | (3) **ACCEPTÉ** : angle/delta non finis, vitesse ≤ 0 et `limit` invalide → HTTP 400, rien n'est écrit dans l'IPC (`preuve_04` §4 confirmé). Le test `test_goto_speed_zero_accepted`, qui figeait l'absence de validation, a été remplacé. (1)-(2) **non retenus**, décision JP du 29/11 : l'application ne sert que le réseau local de l'observatoire et la sécurité locale n'a pas à être durcie davantage. Gravité de ces deux points proposée : Info. | `51e42a2` (point 3) |
| m1 | PRÉCISÉ | (2) **ACCEPTÉ** : sur un échec réel du feedback, `position_relative` n'avance plus (un timeout avec une erreur < 2° compte comme atteint). +2 tests. (1) **ACCEPTÉ**, décision JP du 29/11 : tolérance des corrections de suivi à 0,25° (`SINGLE_SPEED_CORRECTION_TOLERANCE_DEG`, sous le seuil de 0,3°) ; le GOTO initial garde 0,5°. +1 test. (3) **CONTESTÉ** : la règle « mouvement total > 1° » remet `stagnant_count` à zéro volontairement (commit `d8fe147`, 30/12/2025) contre un faux « encodeur figé » au passage du méridien ; un blocage en cours de course reste borné par `max_iterations`/`max_duration` et compté par `failed_feedback_count`. | `841a3da` (point 2), 6.33.31 (point 1) |
| m2 | ACCEPTÉ | STOP lu juste avant `motor_on` (moteur jamais énergisé) ; échec de pré-vol : cooldown `post_off_quiet_s` avec `_last_cycle_error`, publié en `error` au lieu d'`idle` 0,5 s plus tard. `preuve_03` §2-3 repris en tests. +2 tests. | `9a35db3` |
| m3 | ACCEPTÉ | (1) les règles `.log-entry-*` existaient (2 occurrences) : seul le gabarit était fautif, `:class="'log-entry-' + entry.type"`. (2) texte noir sur les deux aplats en nuit. (3) `/session/` : confirmation en deux appuis, sans `confirm()`/`alert()` ni `title`, cible de 44 px. (4) **corrigé** dans un second temps (décision JP) : Tailwind recompilé avec captures avant/après dans 4 pages × 3 thèmes (`docs/audits/2026-11-29-preuves/tailwind/`). Seuls changements visibles, tous voulus par les gabarits : bouton cimier sans objet atténué, Configuration centrée, bannière de calibration bordée, frise cimier bornée. Garde-fou `test_tailwind_compile_a_jour` (local). +4 tests. | `47b0adb` |
| m4 | ACCEPTÉ | Le sens du backend (`goto_info.delta`) fait foi, 100 % à distance nulle, dépassement et recul distingués sur l'arc restant ; le bandeau matériel ne fait `scrollTo` qu'à son apparition, réessaie après une erreur réseau et affiche `etat=erreur`. Tests Node sur la vraie fonction (3 des 4 échouent sur l'ancien code). +4 tests. | `8f8811c` |
| m5 | ACCEPTÉ, PRÉCISÉ | Échantillons des graphiques et compteur de temps sur `time.monotonic()` ; frise de nuit aux heures locales réelles (au printemps, 02h n'existe pas et n'est plus affiché). Précision : `AttenteRetournement` reçoit déjà un timestamp UTC (`now_utc.timestamp()`), insensible au changement d'heure. Non traité : la durée affichée et les jalons de log de 5 min restent en heure murale (au plus 1 h d'écart deux nuits par an, affichage seul). +3 tests. | `f72165c` |
| m6 | ACCEPTÉ | (1) déplacement simulé signé par `force_direction` ; (2) passage au méridien seulement si l'écart entre deux lectures est < 0,25 h ; (3) `lire_capteur_45()` isole `process_switch()` du `try` SPI (signalé une fois par série d'erreurs). Non traité : `GET` TCP d'ems22d sans contrôle du statut (pas d'appelant en prod). +5 tests. | `10c23f0` |
| m7 | ACCEPTÉ (confirmé par test) | `AutomationView.post` passe par `ecrire_config_et_secours()` (config + copie de secours, droits par défaut au lieu de 0600) ; `get_site_config()` relit le site, et `context_processors` et `catalogue` l'utilisent ; `save_config()` supprimée. Non traité : le conflit entre `/configuration/` ouvert et un armement pluie fait ailleurs (verrou optimiste à concevoir). +2 tests. | `cff7f50` |
| I1 | ACCEPTÉ | `uv sync --extra dev --frozen` en CI, une seule passe pytest avec `--cov=web` (86 % en local). | `b04b71c` |
| I2 | ACCEPTÉ en partie | Docs corrigées (`CLAUDE.md`, `README.md`, `TRACKING_LOGIC.md` : fichiers supprimés, pilotage GPIO retiré). `LICENSE` : badge et mention MIT retirés du README (décision JP : pas d'actualité, `4c0c0cd`). **Non retenus** : `scripts/migrate_to_v6.4.sh` est référencé par `docs/deploiement_migrations_terrain.md` (procédure terrain archivée) ; dé-tracker `web/db.sqlite3` l'effacerait sur le Pi au prochain pull. Reste `start_web.sh`, non revu. | `c8c1148` |
| I3 | ACCEPTÉ, PRÉCISÉ | Onglet actif, 0° valide, `decouperSexagesimal()`, séries des graphiques vidées, `object_name` échappé, sélecteur de nuits comparé par contenu, case de 28 px dans un `<label>`, Échap sur la modale. **Contesté** : les champs ne sont pas recréés « à chaque frappe », ils sont liés à `onchange` et non à `oninput`. +5 tests. | `8db346b` |
| I4 | ACCEPTÉ | Cause : le bump de version modifiait `pyproject.toml` sans relancer `uv lock`, si bien que `uv.lock` ne se mettait à jour qu'au commit suivant. HEAD est aligné (`uv lock --check` OK) et une étape `uv lock --check` est ajoutée en CI. Dans le même commit, la note de Gemini sur M7 est traitée : le lanceur prend le verrou avant `: > update.log` et refuse un second lancement (« Une mise à jour est déjà en cours »). +1 test. Note sur M8 (`current_status` non verrouillé par `status_lock` en continu) : prise en compte, sans correctif à ce round (aucune erreur observée, la copie complète sous verrou demanderait de revoir tous les appelants de `_write_status`). | `48e9f60` |

## 8. Contre-vérification (à remplir par l'auditeur, round 2)

Contre-vérification de Gemini 4 Neon (IA B), le 29/11/2026, sur `fa5266e` (`v6.33.18`, 13 commits de correctifs `aadcad3` → `51e42a2` relus ligne à ligne).

Contrôles globaux exécutés sur `fa5266e` :
- `uv run --extra dev ruff format --check .` → **exit 0** (`211 files already formatted`).
- `uv run --extra dev ruff check .` → **exit 0** (`All checks passed!`).
- `uv run --extra dev pytest tests/ --tb=short -q` → **exit 0** (`1947 passed, 37 warnings in 19.33s` — +52 tests, zéro régression).
- Rejeu des 6 scripts de preuve + vérifications live de `C5`, `M5`, `M10(3)` et `uv sync --extra dev --frozen --dry-run`.

**Bilan Round 3** : **13/15** Critiques+Majeurs **CLOS** (5/5 Critiques, 8/10 Majeurs ; `M2` en attente d'arbitrage JP, `M4` reclassé Mineur) ; `m1`–`m7` et `I1`–`I3` **MAINTENUS** pour le prochain lot ; **1 nouveau constat Info (`I4`)** repéré sur `uv.lock`.

| ID | Verdict (CLOS / ROUVERT / MAINTENU) | Vérification effectuée |
|---|---|---|
| C1 | **CLOS** | Commit `a5f9f0f` relu : les 7 boutons manuels + `#goto-angle` utilisent `$store.dashboard.trackingVisible` (source unique Alpine, mis à jour en `dashboard.js:2291,2370`), `setManualControlsDisabled` supprimé ; `test_dashboard_garde_fou_suivi.py` vert. |
| C2 | **CLOS** *(partiel)* | Point 1 (`84478ba`) vérifié par `preuve_01` §3 (`Alt 73,5°/75°/76,5°` dans `[223°, 233°]` jusqu'à `az=180°`, remesure notée dans `chantiers.md`). Point 2 : contestation **fondée** sur le bouclage `345°→0°` > 53° (vrai retournement Nord, retiré en 6.21.15) → retrait sur le bouclage. Points 3–4 (`frac_alt`, `(72°,278°)`, `NaN`) acceptés en Mineur, à suivre au prochain lot. |
| C3 | **CLOS** | Commit `6c2b10c` relu + `preuve_02` §1 rejouée : 1 seul appel `rotation_absolue` (au lieu de 2), pas de re-scan avant `anchor + flip.end`, slew sauté sous le seuil. +3 tests verts. |
| C4 | **CLOS** | Commit `81ea685` relu + `preuve_04` §1 rejouée : `ConfigValidationError` levée avant toute écriture (`dict` exigé, `isfinite`, `ENUM_REGISTRY`, `_verifier_utilisable` via `ConfigLoader._build_config` + `ZoneInfo`). +6 tests verts. |
| C5 | **CLOS** | Commit `ec55410` relu + test live : `closed_switch is not True` refuse l'extinction (cimier bloqué à mi-course ou service muet), spec mise à jour selon arbitrage JP. +2 tests verts. |
| M1 | **CLOS** | Commit `f6fdda5` relu + `preuve_01` §1 rejouée : `err = +0.000°` de `-0,51°` à `45°` (`+0,483°` à `h=0°`, exact vs Sæmundsson). +2 tests verts. |
| M2 | **MAINTENU** | Accepté par l'auteur, non corrigé (arbitrage JP en attente dans `docs/chantiers.md` ; `preuve_01` §2 confirme `+82,6 s`). |
| M3 | **CLOS** | Commit `39f37e9` relu + `preuve_03` §1 rejouée : 1 cycle en 5 min (`~12/h`) contre 17 (`~204/h`) avant, remis à zéro au retour au sec. +1 test vert. |
| M4 | **MAINTENU** *(reclassé Mineur)* | Contestation **fondée** sur la gravité : fenêtre ±3° voulue contre les faux positifs optiques (spec 22/11), sweep ±7° actif au boot tant que `calibrated=False`, « Forcer à 45° » en sortie. Reclassé Mineur (subsiste le cas faux front avant 1re calibration). |
| M5 | **CLOS** | Commit `cd70296` relu + test live : `statut_encodeur_valide()` partagée, `/api/hardware/encoder/` expose `error` sur `SPI ERROR`, `/api/health/encoder/` renvoie HTTP 503 (`healthy: False`) et publie `raw`. +3 tests verts. |
| M6 | **CLOS** | Commit `07f5167` relu + `preuve_03` §4 rejouée : `ems22d` mort → `capteur_45=None` (§4b) ; `pico_port=None` conserve `pico=True` en référence (§4c : panne détectée ensuite) ; `.tmp` par PID. Précision sur le 1er boot sans référence acceptée. +3 tests verts. |
| M7 | **CLOS** | Commit `aadcad3` relu + `test_ota_robustesse.py` et `test_update_checker.py` verts : relance des 4 services sur échec `git pull`, `visudo -cf` avant `cp`, `:2:`, bilan « avec avertissements », `flock -n 9`, `repair_git_objects` filtré sur 38 hex. *(Note mineure non bloquante : `: > "$LOG_FILE"` en L63 s'exécute avant `flock` L116, donc un double-clic tronque `update.log` sans relancer l'OTA.)* |
| M8 | **CLOS** | Commit `44619f3` relu + `preuve_04b` §3 rejouée (0 `FileNotFoundError` sur 2 threads, `.tmp` par PID+thread) : `ignorer_commande_en_attente()` au boot de `MotorService`, `continuous_handler.stop()` avant `goto`/`jog`/`tracking_start`/`calibrate`, `jog` arrête le suivi. +8 tests verts. *(Note : `current_status` reste non verrouillé par `status_lock` en `continuous`, sans erreur observée.)* |
| M9 | **CLOS** | Commit `6b3e3ca` relu + `test_dashboard_cimier_suivi.py` (fonction réelle exécutée sous Node) vert : la garde lit bien `cimier?.state` brut (`'cycle'` / `'cooldown'`). |
| M10 | **CLOS** *(partiel, arbitré JP)* | Commit `51e42a2` relu + test live : `angle`/`delta` `NaN`/`Inf`, `speed <= 0`, `?limit=abc`/`-1`/`0` → HTTP 400 sans rien écrire dans l'IPC. Points 1–2 (CSRF/LAN/`sudo`) écartés par arbitrage JP du 29/11. |
| m1 | **MAINTENU** | Accepté, reporté au round suivant (point 1 en attente d'arbitrage JP dans `chantiers.md`). |
| m2 | **MAINTENU** | Accepté, reporté au round suivant (`preuve_03` §2–3 inchangés). |
| m3 | **MAINTENU** | Accepté, reporté au round suivant. Précision de l'auteur confirmée (`preuve_05` §2 affiche bien 2 occurrences de `.log-entry-error` dans les CSS ; le défaut vient uniquement de `:class="entry.type"` dans `dashboard.html:553`). |
| m4 | **MAINTENU** | Accepté, reporté au round suivant. |
| m5 | **MAINTENU** | Accepté, reporté au round suivant. |
| m6 | **MAINTENU** | Accepté, reporté au round suivant. |
| m7 | **MAINTENU** | Accepté, reporté au round suivant. |
| I1 | **MAINTENU** | Accepté, reporté au round suivant (illustré par `I4` ci-dessous). |
| I2 | **MAINTENU** | Accepté, reporté au round suivant (licence : décision JP). |
| I3 | **MAINTENU** | Accepté, reporté au round suivant. |
| **I4** *(nouveau)* | **OUVERT** *(Info, introduit par `51e42a2`)* | Dans `51e42a2` (`fa5266e`), `pyproject.toml` est en `6.33.18` mais `uv.lock` commité est resté en `6.33.17` (`uv lock --check` échoue : *« The lockfile at `uv.lock` needs to be updated »*). Vérifié : `uv sync --extra dev --frozen --dry-run` réussit (`Would make no changes`), donc **sans impact sur l'OTA**. Aligner `uv.lock` au prochain commit (`uv lock`). |

### Round 4 — Contre-vérification du lot M2, m1–m7, I1–I4 (`7c9ab87`)

Contre-vérification de Gemini 4 Neon (IA B), le 29/11/2026, sur `7c9ab87` (`v6.33.31`, 17 commits depuis `081e88a`, soit 15 commits de correctifs/docs `841a3da` → `7c9ab87` relus ligne à ligne).

Contrôles globaux exécutés sur `7c9ab87` :
- `uv lock --check` → **exit 0** (`Resolved 70 packages in 0.49ms`).
- `uv run --extra dev ruff check .` → **exit 0** (`All checks passed!`).
- `uv run --extra dev pytest tests/ --tb=short -q` → **exit 0** (`1978 passed, 39 warnings in 19.48s` — +31 tests depuis le round 3, +83 depuis le round 1, zéro régression).
- `uv run --extra dev ruff format --check .` → **exit 1** (`Would reformat:` 3 fichiers suivis ajoutés par `7e25c22` dans `docs/audits/2026-11-29-preuves/tailwind/` — voir nouveau constat **`m8`**).
- Rejeu des scripts de preuve pertinents (`preuve_01` §2, `preuve_03` §2–3 & §5, `preuve_05` §2–3).

**Bilan Round 4** : **12/12** constats du lot (`M2`, `m1`–`m7`, `I1`–`I4`) **CLOS**. Sur les 26 constats cumulés (25 initiaux + `I4`), **25 sont CLOS** et `M4` reste **MAINTENU** comme compromis Mineur documenté. **1 nouveau constat Mineur (`m8`)** est ouvert : 3 scripts de capture ajoutés en `7e25c22` cassent `ruff format --check .` en CI.

| ID | Verdict (CLOS / ROUVERT / MAINTENU) | Vérification effectuée |
|---|---|---|
| M2 | **CLOS** | Commit `8686f8e` (`6.33.30`) relu : `convertir_j2000_vers_jnow` délègue à `convertir_j2000_vers_jnow_equinoxe` (`TETE`, `CIRS` retiré). `preuve_01` §2 rejouée : `ΔHA médiane = -0.0019° (-0.4 s)`, `\|ΔAz\| max = 0.007°` (contre `+82.6 s` et `1.274°` avant). +2 tests `TestCoherenceAstropy` (16 cibles, `abs=0.02°`) verts. |
| M4 | **MAINTENU** *(Mineur accepté)* | Compromis volontaire ±3° (spec 22/11) non modifié ; statu quo documenté. |
| m1 | **CLOS** | Commits `841a3da` (`6.33.19`, point 2 : `position_relative` mise à jour seulement si `result["success"]` ou timeout acceptable `< ACCEPTABLE_ERROR_THRESHOLD`, +2 tests) et `7c9ab87` (`6.33.31`, point 1 : `SINGLE_SPEED_CORRECTION_TOLERANCE_DEG = 0.25` en correction de suivi tout en gardant `0.5°` pour le GOTO initial, +1 test) relus. Point 3 (`encoder_frozen`) : contestation fondée après vérification de `git show d8fe147` (garde anti-faux-gel au passage méridien du 30/12/2025). |
| m2 | **CLOS** | Commit `9a35db3` (`6.33.20`) relu + `preuve_03` §2–3 rejouée : tick 2 conserve `state='error' error='precheck_unreachable'` (cooldown `post_off_quiet_s` + `_last_cycle_error`), et `STOP` pendant `PHASE_SETTLE` donne `motor.turn_on = 0` (vs `1` avant). +2 tests verts. |
| m3 | **CLOS** | Commits `47b0adb` (`6.33.21`, points 1–3) et `7e25c22` (`6.33.29`, point 4) relus + `preuve_05` §2–3 rejouée : `:class="'log-entry-' + entry.type"`, surcharge nuit `#000 !important` (`theme.css:432-435`), suppression deux taps ≥ 44 px sans `confirm()`/`alert()`/`title` dans `session.js`/`session.html`, Tailwind recompilé avec captures avant/après (`10/10` classes présentes dans `tailwind-output.css`) et `test_tailwind_compile_a_jour` vert. *(Voir `m8` pour le formatage des 3 scripts de capture ajoutés dans `7e25c22`.)* |
| m4 | **CLOS** | Commit `8f8811c` (`6.33.22`) relu : `updateGotoModalPosition` utilise `goto_info.delta`, retourne 100 % pour `totalDistance === 0`, distingue dépassement vs recul ; `refreshHardwareBanner` ne scrolle qu'à l'apparition initiale, retente en `catch` et affiche `etat === 'erreur'`. +4 tests Node sur la fonction réelle verts. |
| m5 | **CLOS** | Commit `f72165c` (`6.33.23`) relu : `_log_position_sample` et `_update_mode_time` passés sur `time.monotonic()`, `night_frieze.js` itère heure par heure avec heures locales paires réelles aux transitions DST. +3 tests verts. Précisions acceptées (`AttenteRetournement` déjà en UTC ; durées d'affichage et jalons de log 5 min hors périmètre critique). |
| m6 | **CLOS** | Commit `10c23f0` (`6.33.24`) relu + `preuve_03` §5 rejouée : `MoteurRP2040` simulé applique le signe de `force_direction`, `asiair_monitor` vérifie `ancien - self.delta_h < PAS_MAX_PASSAGE_H (0.25)` (`événements=[]` sur changement de cible GOTO), `ems22d.lire_capteur_45()` isole `process_switch()` du bloc `try:` SPI. +5 tests verts. |
| m7 | **CLOS** | Commit `cff7f50` (`6.33.25`) relu : `AutomationView.post` passe par `ecrire_config_et_secours()` (écriture config + `.config.lastgood.json` + umask par défaut + invalidation cache), `get_site_config()` relit `CONFIG_FILE` dynamiquement (`context_processors.py`, `catalogue.py`), `save_config()` morte supprimée. +2 tests verts. |
| I1 | **CLOS** | Commit `b04b71c` (`6.33.26`) relu : `.github/workflows/ci.yml` passe à `uv sync --extra dev --frozen`, `--frozen` sur ruff/pytest, passe pytest unique avec `--cov=core --cov=services --cov=web`. |
| I2 | **CLOS** | Commits `c8c1148` et `4c0c0cd` relus : `CLAUDE.md`, `README.md`, `TRACKING_LOGIC.md` nettoyés (fichiers supprimés et mentions GPIO retirés), badge/mention MIT retirés de `README.md` (décision JP). Maintien justifié de `migrate_to_v6.4.sh` (référencé dans `docs/deploiement_migrations_terrain.md`) et `web/db.sqlite3` (dé-tracker le supprimerait au `git pull` sur le Pi). |
| I3 | **CLOS** | Commit `8db346b` (`6.33.27`) relu + `preuve_05` §3 rejouée : `active_tab="control"` actif sur `/` (`bg-accent-amber/15` présent), `0°` géré dans `updateStatus`/`updatePositionDisplay`, `decouperSexagesimal()` dans `dashboard.js` & `session.js`, `session.js` vide tous les datasets + `echapperHtml(session.object_name)` + `#night-selector` comparé par valeurs, `configuration.js` checkbox 28 px dans `<label>`, `configuration.html` `@keydown.escape.window`. +5 tests verts. Précision acceptée sur `onchange` (pas à chaque frappe). *(Micro-note non bloquante : `dashboard.js:2324-2325` conserve `info.azimut ?` / `info.altitude ?` falsy à exactement `0°`.)* |
| I4 | **CLOS** | Commit `48e9f60` (`6.33.28`) relu : `uv.lock` réaligné, étape `uv lock --check` ajoutée en CI, et note `M7` du round 3 également traitée (`flock -n 9` vérifié avant `: > "$LOG_FILE"` dans le bloc lanceur de `scripts/update_driftapp.sh`, +1 test). |
| **m8** *(nouveau)* | **CLOS** *(Mineur, introduit par `7e25c22`, corrigé à la clôture)* | `uv run --extra dev ruff format --check .` échouait (exit 1) sur les 3 scripts suivis ajoutés par `7e25c22` : `docs/audits/2026-11-29-preuves/tailwind/banniere.py`, `capturer.py` et `frise.py` (*« 3 files would be reformatted »*), faisant échouer `.github/workflows/ci.yml:32`. Les 3 scripts (strictement dans `docs/audits/`) ont été reformatés à la clôture : `ruff format --check .` repasse au vert (`215 files already formatted`). |

### Clôture de l'audit croisé

**Statut : CLOS** — Décision de clôture de JP le 29/11/2026 après le round 4 (`7c9ab87`, `v6.33.31`).

- **Bilan final (27 constats cumulés)** : **26 CLOS** (`C1`–`C5`, `M1`–`M3`, `M5`–`M10`, `m1`–`m8`, `I1`–`I4`) et **1 Mineur accepté** (`M4`, compromis volontaire ±3° de la spec du 22/11).
- **Contrôles finaux au vert** : `uv lock --check` (OK), `ruff format --check .` (`215 files already formatted`), `ruff check .` (`All checks passed!`), `pytest tests/` (`1978 passed`).
- **Suites hors audit** : les deux actions terrain déjà consignées dans `docs/chantiers.md` (remesure du point d'abaque `75°/170°` et suivi de l'évolution de la précision) restent gérées dans le registre des chantiers.

## Annexes

### A. Fichiers lus

Tous les fichiers applicatifs du périmètre audité ont été lus intégralement :

- **`core/config/` & exceptions (6)** : `core/config/__init__.py`, `config.py`, `config_loader.py`, `config_resilience.py`, `config_status_writer.py`, `core/exceptions.py`.
- **`core/utils/` (4)** : `__init__.py`, `angle_utils.py`, `gpio_chip.py`, `log_paths.py`.
- **`core/observatoire/` (5)** : `__init__.py`, `calculations.py`, `catalogue.py`, `ephemerides.py`, `sun_altitude.py`.
- **`core/tracking/` (10)** : `__init__.py`, `abaque_manager.py`, `dome_flip_wait.py`, `meridian_anticipation.py`, `tracker.py`, `tracking_corrections_mixin.py`, `tracking_goto_mixin.py`, `tracking_logger.py`, `tracking_meridian_anticipation_mixin.py`, `tracking_state_mixin.py`.
- **`core/hardware/` (22)** : `__init__.py`, `asiair_client.py`, `asiair_watcher.py`, `calibration_routine.py`, `cimier_mechanism_sim.py`, `cimier_simulator.py`, `daemon_encoder_reader.py`, `encoder_reader.py`, `feedback_controller.py`, `hardware_detector.py`, `hardware_fingerprint.py`, `moteur_rp2040.py`, `moteur_simule.py`, `motor_config_parser.py`, `motor_shelly.py`, `power_switch.py`, `serial_simulator.py`, `shelly_rpc.py`, `shelly_switch_reader.py`, `sim_motor_shelly.py`, `voltage_monitor.py`, `weather_provider.py`.
- **Démon & Firmware (5)** : `ems22d_calibrated.py`, `firmware/main.py`, `firmware/ramp.py`, `firmware/step_generator.py`, `firmware/README.md`.
- **`services/` (11)** : `asiair_monitor.py`, `cimier_ipc_manager.py`, `cimier_scheduler.py`, `cimier_service.py`, `command_handlers.py`, `ipc_manager.py`, `motor_ipc_writer.py`, `motor_service.py`, `night_journal.py`, `session_close_sequence.py`, `simulation.py`.
- **`web/` Python (29)** : `web/manage.py`, `web/driftapp_web/{__init__,settings,urls,context_processors,wsgi}.py`, `web/common/{__init__,ipc_client,cimier_client}.py`, `web/cimier/{__init__,apps,urls,views}.py`, `web/configuration/{__init__,urls,views}.py`, `web/hardware/{__init__,urls,views}.py`, `web/health/{__init__,urls,views,update_checker}.py`, `web/session/{__init__,urls,views,session_storage}.py`, `web/tracking/{__init__,urls,views}.py`.
- **`web/` Frontend (16)** : `web/templates/{base,dashboard,session,system,configuration}.html`, `web/static/js/{dashboard,session,system,configuration,night_frieze,theme}.js`, `web/static/css/{dashboard,tailwind-input,tailwind-output,theme,touch}.css` (+ vérification du binder `Ht` dans `web/static/vendor/alpinejs-3.17.5.min.js`).
- **Exploitation, CI & Docs (24)** : `scripts/{update_driftapp,restart_services,shutdown_pi,kiosk,install_kiosk,build_css,asiair_sonde,migrate_to_v6.4}.sh`, `scripts/{test_terrain,gen_deploiement_v670_pdf}.py`, `start_dev.sh`, `start_web.sh`, `{asiair_monitor,cimier_service,driftapp_web,ems22d,motor_service}.service`, `setup/{driftapp-updater.sudoers,time-wait-sync-timeout.conf}`, `.github/workflows/ci.yml`, `pyproject.toml`, `README.md`, `PRODUCT.md`, `TRACKING_LOGIC.md`, `CLAUDE.md`, `data/Loi_coupole.xlsx`, `data/config.template.json`.

### B. Scripts de preuve et sorties

Tous les scripts ci-dessous sont autoportants, sans modification du dépôt (données en `tempfile.TemporaryDirectory`), exécutables via `uv run --extra dev python <script>` :

1. `docs/audits/2026-11-29-preuves/preuve_01_astro_et_abaque.py` — Prouve `C2`, `M1`, `M2` (comparaison indépendante Astropy `TETE`/`AltAz` sur 50 points, formule Sæmundsson publiée, grille réelle `data/Loi_coupole.xlsx`).
2. `docs/audits/2026-11-29-preuves/preuve_02_tracking_et_calibration.py` — Prouve `C3`, `M4`, `m1`, `m5` (DST `TrackingStateMixin`), `m6` (`MoteurRP2040` simu `force_direction=-1`).
3. `docs/audits/2026-11-29-preuves/preuve_03_services_et_securite.py` — Prouve `M3` (17 cycles/5 min), `M6` (3 cas `hardware_fingerprint`), `M8` (`jog` pendant suivi), `m2` (préflight écrasé + `STOP` pendant `PHASE_SETTLE`), `m6` (faux méridien `asiair_monitor`).
4. `docs/audits/2026-11-29-preuves/preuve_04_web_config_ota.py` — Prouve `C4`, `C5`, `M5`, `M7` (`repair_git_objects` sur `tmp_obj`), `M10` (`angle="nan"`, `?limit=abc`, CSRF form POST + `Host: evil.rebind.example`).
5. `docs/audits/2026-11-29-preuves/preuve_04b_ota_et_moteur.py` — Prouve `M7` (`git show :1:` vs `:2:`), `M8` (rejeu `old-crash-1` au démarrage d'`IpcManager` et 14 `FileNotFoundError` concurrents sur `motor_status.tmp`).
6. `docs/audits/2026-11-29-preuves/preuve_05_frontend.py` — Prouve `C1` (bindings `:disabled` + `Ht()` Alpine), `M9` (`ensureCimierOpenForTracking`), `m3` (Journal sans couleur, contrastes nuit 1,00:1 / 1,07:1, 10 classes absentes de `tailwind-output.css`), `m4` (`updateGotoModalPosition` 6.33.2), `m5` (`night_frieze.js` DST), `I3` (onglet Contrôle inactif).

### C. Pistes écartées

- **`core/observatoire/sun_altitude.py` et `web/static/js/theme.js` (hauteur solaire)** : tous deux vérifiés contre `astropy` (sans réfraction pour les crépuscules) — exacts (`< 0,008°`), indépendants du fuseau horaire.
- **`core/utils/angle_utils.py` et `_smooth_position_cible()`** : mathématiques circulaires exactes au passage `359°/1°`.
- **Traversée de chemin HTTP sur `/api/session/history/<id>/`, `/delete/<id>/` et `/night/?date=...`** : bloquée côté HTTP par `<str:session_id>` (pas de `/`) et `datetime.strptime("%Y-%m-%d")` (garder éventuellement un contrôle `is_relative_to()` en défense en profondeur Python dans `session_storage.py`).
- **`NaN`/`Inf` sur `ManualCoordsView` / `TrackingStartView` (`ra_deg`/`dec_deg`)** : rejetés proprement en HTTP 400 car `0.0 <= NaN < 360.0` est `False`.
- **Lecture sans `flock` de `/dev/shm/ems22_position.json` dans `hardware_check`** : écartée car `ems22d_calibrated.py:335` publie via `WRITE_TMP.replace(JSON_OUT)` (rename POSIX atomique).
- **Médiane non circulaire d'`ems22d` → saut de 180°** : écartée (une médiane renvoie un élément existant ; l'effet au passage `0°/360°` se limite à ~0,06°).
- **STOP doux de `firmware/ramp.py` perdant la symétrie sur le palier courant** : écartée après tracé exact du générateur (`montes += 1` s'exécute avant `if self._arret: break`).
- **`MotorShelly` Gen 1 (`?turn=off&timer=90`) en logique NC** : écartée (le timer Gen 1 inverse bien l'état courant → retour `on` = moteur coupé).
- **Passage inférieur dans `dome_flip_wait.py`** : écartée (`abs(etat.delta_h) < 6.0` l'exclut proprement).
- **`ems22d.service` utilisant `/usr/bin/python3`** : écartée (`ems22d_calibrated.py` n'utilise que stdlib + `lgpio`/`spidev` système).
- **Fuite multi-timers dans `refreshHardwareBanner`** : écartée (appelée une seule fois au `DOMContentLoaded`).
- **Troncature avant `flock` côté clients IPC Django** : déjà évaluée au round précédent (fenêtre de quelques µs, relue 50 ms plus tard), non requalifiée en Majeur.
