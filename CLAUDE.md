# CLAUDE.md

Guide pour Claude Code (claude.ai/code) sur le projet DriftApp Web.

## Apercu du Projet

**DriftApp Web** est un systeme de controle de coupole astronomique pour l'Observatoire Ubik (France). Architecture trois processus avec interface web Django.

**Materiel**: Raspberry Pi 4/5, moteur pas-a-pas NEMA (200 pas/rev), driver DM860T 36 V (4 microsteps), encodeur magnetique EMS22A (10-bit), reduction 2230:1.

**Version actuelle** : celle de `pyproject.toml` (voir « Versionnement » ; historique dans `CHANGELOG.md`)

---

## Commandes de Developpement

```bash
# Installation
uv sync

# Demarrage complet (Raspberry Pi)
sudo ./start_web.sh

# Démarrage dev complet (recommandé) — 4 processus en parallèle :
#   - cimier_simulator.py  (simulateur Shelly unifié V3 — Uni+ RPC + relais 24V/MOT/UPDN)
#   - motor_service.py     (mode SIMULATION auto-détecté)
#   - cimier_service.py    (skip silencieux si cimier.enabled=false dans config.json)
#   - Django runserver     (port 0.0.0.0:8000 par défaut, configurable)
./start_dev.sh start            # Port Django par défaut 8000
./start_dev.sh start 8080       # Port Django alternatif (utile si 8000 occupé)
DJANGO_PORT=8080 ./start_dev.sh start   # Équivalent via env var
./start_dev.sh status           # État des 4 processus + URL Django
./start_dev.sh stop             # Arrêt propre

# Démarrage Django seul (debug minimal — tracking ET cimier inactifs)
cd web && uv run python manage.py runserver 0.0.0.0:8000

# Tests
uv run pytest -v                                    # Tous les tests
uv run pytest tests/test_moteur_rp2040.py -v       # Tests moteur RP2040
uv run pytest tests/ -k "not astropy" -v           # Sans astropy

# Diagnostics manuels (Raspberry Pi)
sudo python3 scripts/diagnostics/diagnostic_moteur_complet.py
```

---

## Architecture Trois Processus (IPC)

```
Django (port 8000) ──► /dev/shm/motor_command.json ──► Motor Service
       ▲                                                    │
       │              ◄── /dev/shm/motor_status.json ◄──────┘
       │                                                    │
       └──────────────── /dev/shm/ems22_position.json ◄─────┘
                                  ▲
                         Encoder Daemon (ems22d_calibrated.py)
```

**Pilotage moteur** (`data/config.json` → `motor_driver.type`, seule valeur : `"rp2040"`) :
Motor Service envoie des commandes série au Pi Pico (RP2040) via USB CDC. Le pilotage
GPIO direct (`moteur.py`) a été retiré : les branchements physiques ne le permettent plus.

```
Motor Service ──► USB serie ──► Pi Pico (PIO 8ns) ──► DM860T
```

**Fichiers IPC**:
- `motor_command.json`: Commandes Django → Motor (GOTO, JOG, TRACKING)
- `motor_status.json`: Etat Motor → Django (position, mode, logs)
- `ems22_position.json`: Position encodeur temps reel (50 Hz)

---

## Repères dans le code

- `core/` logique métier (config, hardware, tracking, observatoire), `services/` Motor Service
  et cimier, `web/` Django, `firmware/` RP2040 (flash et branchements : `firmware/README.md`).
- Le cimier n'utilise plus de Pico W depuis la v6.7 : voir « Architecture cimier V3 ».
- `TrackingSession` est composée de mixins ; leurs attributs partagés se déclarent dans
  `core/tracking/tracking_base.py`.
- L'encodeur se lit par le singleton `get_daemon_reader()`.
- En dev, `MoteurRP2040` reçoit un `SerialSimulator` à la place du port série.

---

## Architecture cimier V3 (tout-Shelly, v6.7)

Suppression totale du Pico W. Le cimier est désormais piloté par 4 Shellys Gen 1 :

| Shelly | IP terrain | Rôle |
|--------|-----------|------|
| SHELLY-1-24V | 192.168.1.83 | Alimentation module cimier (power_switch) |
| SHELLY-UNI+  | 192.168.1.84 | Lecture microswitches HAUT/BAS (switch_reader) |
| SHELLY-1-MOT | 192.168.1.85 | ON/OFF moteur cimier (motor_shelly.host_motor) |
| SHELLY-1-UPDN| 192.168.1.86 | Sens moteur via DPDT externe (motor_shelly.host_dir) |

**Cinématique** : `cimier_service` → Shelly 24V (alim ON) → Shelly MOT (moteur ON) + Shelly UPDN (sens) → Shelly Uni+ (poll microswitches) → Shelly MOT OFF → Shelly 24V OFF.

**Lecture butées** : `core/hardware/shelly_switch_reader.py` (`ShellySwitchReader`) via API RPC `Input.GetStatus`. Config `switch_reader` dans `data/config.json` (`type="shelly_uni"` en prod, `"noop"` dans le template repo).

**Simulateur dev** : `core/hardware/cimier_simulator.py` — émule les 4 Shellys (Uni+ RPC + 3 relais legacy). Activé via `CIMIER_DEV_MODE=1` (exporté par `start_dev.sh`).

**Conventions validées terrain (17-18/06, figées dans `data/config.json`)** : `motor_on_relay_state=false` (le moteur tourne quand le relais MOT est sur `turn=off`), `open_dir_state=true`, `switch_reader.invert=true` (section `motor_shelly` / `switch_reader`).

---

## Vitesse Unique (v5.10)

| Paramètre | Valeur | Constante |
|-----------|--------|-----------|
| Délai moteur | 260 µs/pas (~40°/min) | `SINGLE_SPEED_MOTOR_DELAY` |
| Intervalle correction | 30 s | `SINGLE_SPEED_CHECK_INTERVAL_S` |
| Seuil correction | 0.3° | `SINGLE_SPEED_CORRECTION_THRESHOLD_DEG` |
| Délai grands déplacements (≥ 3°, v6.18) | `motor_driver.fast_delay_us` | `FAST_MOTOR_DELAY`, `motor_delay_for()` |

Définies dans `core/config/config.py`. Retour terrain v5.7.0 (23/04/2026) :
la vitesse max convient pour tout → suppression des 3 modes adaptatifs
(NORMAL/CRITICAL/CONTINUOUS) + flag `force_continuous_tracking` (v5.7) +
rattrapage méridien (`_meridian_catchup_active`, v5.6.5) + gel méridien
GEM (`gem_delay_minutes`, v5.6.2).

---

## Comportement des mouvements

- **GOTO > 3°** : rotation directe fluide, puis correction finale par feedback.
- **GOTO ≤ 3°** : boucle feedback, pour la précision.
- **JOG (boutons)** : toujours rotation directe, pour la fluidité.
- Rampe sigmoïde par défaut (`use_ramp=True`) : 10 pas de mise en route, 500 d'accélération,
  500 de décélération.

---

## Fichiers de Configuration

| Fichier | Description |
|---------|-------------|
| `data/config.json` | Config centralisee (site, moteur, motor_driver, GPIO, seuils, modes) |
| `data/Loi_coupole.xlsx` | Abaque 275 points mesures (interpolation 2D) |
| `ems22d.service` | Service systemd encodeur |
| `motor_service.service` | Service systemd moteur (watchdog 30s) |

---

## Pages Web

| Page | URL | Fonctionnalites |
|------|-----|-----------------|
| **Dashboard** | `/` | Boussole interactive, controles, logs temps reel, modal GOTO |
| **Systeme** | `/api/health/system/` | Etat IPC, config, composants (refresh 2s) |
| **Session** | `/session/` | Graphiques altitude/azimut, stats, historique |
| **Planification** | `/planification/` | Soirée AstroPlan autour de l'objet choisi (onglet visible si `astroplan.url`) |

---

## Tests

- Les commandes sont plus haut. Matériel simulé : tout tourne sans Raspberry Pi ni Pico.
- `scripts/diagnostics/` n'est pas collecté par pytest.
- La CI exige `uv lock --check`, `ruff format --check .`, `ruff check .`, `mypy` et la suite
  complète, avec `uv run --extra dev`.

---

## Debugging Courant

### Tracking ne démarre pas en dev
**Symptôme** : clic « Démarrer le suivi » → bouton STOPPER s'allume brièvement, le cartouche
vert « Suivi Actif » n'apparaît jamais. La timeline cimier peut afficher
`WARNING Service silencieux — cascade ouverture bypassée`.

**Cause** : `motor_service.py` ne tourne pas → `motor_status.json` figé en `idle` →
les commandes écrites dans `motor_command.json` ne sont jamais consommées.

**Fix** :
```bash
./start_dev.sh stop && ./start_dev.sh start
./start_dev.sh status   # Vérifier les 4 processus EN COURS
```
Puis recharger le dashboard (Ctrl+F5).

### Indicateurs cimier vides en dev (UNKNOWN / --)
**Symptôme** : cartouche « CIMIER : INCONNU » sous la boussole + cartouche bas
« ÉTAT : UNKNOWN | PHASE : -- » + activité cimier vide. Le mode auto et le
countdown ouverture/fermeture s'affichent (alimentés par fallback Django).

**Cause** : avant v6.3.2, `cimier_service` skip silencieusement quand
`cimier.enabled=false` dans `data/config.json` (template repo).

**Fix v6.3.2 / V3** : `start_dev.sh` exporte `CIMIER_DEV_MODE=1` automatiquement →
`cimier_service` patche en mémoire enabled=True et pointe le simulateur Shelly unifié
`core.hardware.cimier_simulator` (Uni+ RPC + relais 24V/MOT/UPDN). `data/config.json`
reste intact (template repo respecté pour la prod). Si l'UI reste vide après
`./start_dev.sh restart`, vérifier `cat /dev/shm/cimier_status.json` (présent + state
non-null) et `logs/cimier/cimier_service.log`.

### Simuler une averse en dev

Le simulateur cimier expose une entrée pluie basculable à la main — inutile
d'attendre un orage pour exercer toute la chaîne :

```bash
./start_dev.sh start
curl "http://127.0.0.1:8001/dev/rain?on=1"   # il pleut
curl "http://127.0.0.1:8001/dev/rain?on=0"   # retour au sec
```

En dev le capteur est sur l'entrée `id=2` du Shelly simulé et la veille tourne
toutes les 2 s (`_apply_dev_mode_overrides`) ; en prod c'est l'entrée `id=0`
d'un Shelly dédié (.87) à la cadence `watch_interval_s`. Ce qu'on observe :

```bash
python3 -c "import json;print(json.load(open('/dev/shm/cimier_status.json'))['rain'])"
grep -E "rain_read|rain_transition|rain_emergency" logs/cimier/cimier_service.log
tail logs/nuits/$(date +%Y-%m-%d).jsonl      # journal de nuit (dans le zip de logs/)
```

La protection doit être **armée** (case « Protection pluie » du dashboard, ou
`POST /api/cimier/automation/ {"rain_protection": true}`) pour que la pluie
commande une fermeture ; désarmée, elle est seulement lue et journalisée.

### Tensions et pastille « prêt » en dev (6.31.0)

Le simulateur sert les voltmètres (id 100 batteries, id 101 chargeur) ; les
tensions sont relues toutes les 60 s (`cimier.voltages.read_interval_s`) :

```bash
curl "http://127.0.0.1:8001/dev/voltage?id=100&v=11.8"   # batteries vides → pastille rouge
python3 -c "import json;d=json.load(open('/dev/shm/cimier_status.json'));print(d['voltages'],d['health'])"
```

### Encodeur indisponible
```bash
cat /dev/shm/ems22_position.json  # Verifier fichier
sudo systemctl status ems22d      # Verifier service
```

### Motor Service ne repond pas
```bash
cat /dev/shm/motor_status.json    # Verifier status
sudo journalctl -u motor_service -f  # Logs temps reel
```

### Mode simulation force
```json
// data/config.json
{ "simulation": true }
```

### Driver moteur
Seul `"motor_driver": { "type": "rp2040" }` (Pi Pico) existe ; le pilotage GPIO direct
a été retiré. Historique de la migration : [RP2040_UPGRADE.md](RP2040_UPGRADE.md).

---

## Migrations terrain ponctuelles

Les procédures one-shot (saut 5.10 → 6.4, dé-tracking de `config.json` en 6.9) sont dans
[docs/deploiement_migrations_terrain.md](docs/deploiement_migrations_terrain.md).
Rappel durable : **ne jamais `git stash`** autour de `data/config.json` sur le Pi, et ne jamais
committer `data/config.template.json` depuis le Pi.

---

## Skills Claude Disponibles

| Skill | Description |
|-------|-------------|
| `/diag-terrain` | Protocole de diagnostic à transmettre à Serge pour un incident terrain, puis interprétation de ses retours |
| `/analyse-nuit` | Relire une nuit terrain : zip de Serge rangé dans `logs/terrain/`, chronologie fusionnée (`scripts/diagnostics/chronologie_nuit.py`), tri logiciel/terrain/monture, compte rendu WhatsApp |
| `/chantiers` | Registre des chantiers `docs/chantiers.md` : noter pour plus tard, reprendre après un /clear, faire le point, clore |
| `/message-user` | Message à Serge (ou autre utilisateur terrain) : annonce de mise à jour, compte rendu, demande, au format WhatsApp vérifié et copié dans le presse-papiers ; PDF pour un document important |
| `/pre-push` | Hygiène avant push : tests ciblés, ruff, valeurs en dur, bump, commit + push |

Les anciennes commandes projet (`/diagnose`, `/logs`, `/calibrate`, `/deploy`…) ont été
retirées en 6.21.13 : écrites en janvier 2026, elles décrivaient des modes supprimés en
v5.10. La revue de code passe par la commande intégrée `/code-review`.

---

## Changelog

Historique complet dans [CHANGELOG.md](CHANGELOG.md) (tableau par version, plus récente en haut).
À chaque version poussée, **ajouter la ligne en tête du tableau de `CHANGELOG.md`** (pas ici).

---

## Versionnement

La version est definie dans `pyproject.toml` (champ `version`) et affichee dynamiquement dans le footer de l'interface web via le context processor Django `driftapp_web.context_processors.app_version`.

**Regle** : Mettre a jour la version dans `pyproject.toml` a **chaque commit pousse**, meme mineur :
- Milestone complet : incrementer le mineur (ex: 5.5.0 → 5.6.0)
- Correction/fix/amelioration : incrementer le patch (ex: 5.6.0 → 5.6.1 → 5.6.2...)

Le systeme de mise a jour OTA compare les versions pour proposer les updates.
Sans bump de version, la mise a jour n'est pas proposee a l'utilisateur.
