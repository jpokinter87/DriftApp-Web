"""
Cimier Service — orchestre un cycle complet du cimier (Bloc 2 archi Shelly).

Flow d'un cycle (commande "open" ou "close") — cinématique Shelly (spec §3) :
  0. preflight     : lit les butées via ``ShellySwitchReader.read()`` AVANT
                     toute alim (déjà en butée → noop, both_switches → error,
                     unreachable → error).
  1. power_on      : ``power_switch.turn_on()`` (Shelly 24V).
  2. settle        : ``sleep(shelly_settle_s)`` — attente appairage WiFi
                     Shelly MOTOR + DIR après montée 24V.
  3. motor_off     : ``motor_shelly.turn_off()`` défensif (état connu avant
                     énergisation).
  4. set_direction : ``motor_shelly.set_direction(open_direction=...)``
                     (relais DIR).
  5. motor_on      : ``motor_shelly.turn_on(timer_s=timer_safety_sec)``
                     (relais MOTOR + filet hardware Shelly toggle_after).
  6. poll_switch   : boucle ``ShellySwitchReader.read()`` jusqu'à
                     ``open_switch`` ou ``closed_switch == True``
                     (ou ``cycle_timeout_s``, ou commande stop, ou
                     both_switches → error).
  7. motor_off     : ``motor_shelly.turn_off()`` (cleanup, dans finally).
  8. power_off     : ``power_switch.turn_off()`` — TOUJOURS appelé (sécurité
                     24V, invariant).
  9. cooldown      : attente ``post_off_quiet_s`` avant d'accepter une
                     nouvelle commande (anti-bounce hardware).

Bus : commande-driven via /dev/shm/cimier_command.json (pas de scheduler
éphémérides — c'est Phase 3 v6.2).

Le service est testable sans hardware : NoopPowerSwitch + SimMotorShelly
(piloté par CimierMechanismSim) + FakeSwitchReader pour les butées.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from core.config.config_loader import (
    CimierConfig,
    ConfigLoader,
    MotorShellyConfig,
    PowerSwitchConfig,
    SiteConfig,
    SwitchReaderConfig,
    load_config,
)
from core.hardware.motor_shelly import MotorShelly, NoopMotorShelly
from core.hardware.power_switch import (
    NoopPowerSwitch,
    PowerSwitchError,
    ShellyPowerSwitch,
)
from core.hardware.shelly_switch_reader import (
    NoopSwitchReader,
    ShellySwitchReader,
    SwitchReaderError,
)
from core.hardware.temperature_monitor import TemperatureMonitor
from core.hardware.voltage_monitor import VoltageMonitor
from core.hardware.weather_provider import (
    RAIN_DRY,
    RAIN_WET,
    NoopWeatherProvider,
    WeatherProvider,
    make_weather_provider,
)
from core.utils.log_paths import logs_subdir, ranger_anciens_logs
from services import night_journal
from services.cimier_ipc_manager import CimierIpcManager
from services.cimier_scheduler import (
    CIMIER_STATE_CLOSED,
    CIMIER_STATE_COOLDOWN,
    CIMIER_STATE_ERROR,
    CIMIER_STATE_OPEN,
    CimierScheduler,
)
from services.motor_ipc_writer import MotorIpcWriter

logger = logging.getLogger(__name__)


# Phases publiées dans cimier_status.json["phase"] — archi Shelly (Bloc 2)
PHASE_IDLE = "idle"
PHASE_PREFLIGHT = "preflight"
PHASE_POWER_ON = "power_on"
PHASE_SETTLE = "settle"
PHASE_MOTOR_OFF = "motor_off"
PHASE_SET_DIR = "set_dir"
PHASE_MOTOR_ON = "motor_on"
PHASE_POLL_SWITCH = "poll_switch"
PHASE_POWER_OFF = "power_off"
PHASE_COOLDOWN = "cooldown"

# États de haut niveau publiés dans cimier_status.json["state"]
STATE_IDLE = "idle"
STATE_CYCLE = "cycle"  # un cycle est en cours (phase = sous-état)
STATE_COOLDOWN = "cooldown"
STATE_ERROR = "error"
STATE_DISABLED = "disabled"

# Actions valides
ACTION_OPEN = "open"
ACTION_CLOSE = "close"
ACTION_STOP = "stop"
_VALID_CYCLE_ACTIONS = (ACTION_OPEN, ACTION_CLOSE)

# Polling intervals par défaut (overridables par constructeur pour tests rapides)
DEFAULT_CYCLE_POLL_INTERVAL_S = 0.5
DEFAULT_RUN_LOOP_INTERVAL_S = 0.5

# Traces fichier (2026-08) : en prod le service tourne sous systemd et sa
# sortie standard part dans journald — introuvable pour l'opérateur, qui
# récupère les incidents en zippant `logs/`. Rotation pour borner le disque
# d'un service qui tourne 24/7 (verbose_logging peut être bavard).
# Sous-dossier logs/cimier/, résolu au démarrage du service (pas à l'import :
# Django et les tests importent ce module).
LOG_SUBDIR = "cimier"
LOG_FILE_NAME = "cimier_service.log"

# Heure du dernier déclenchement de la fermeture de fin de nuit (6.24.1) :
# survit aux redémarrages, cf. docstring de services/cimier_scheduler.py.
# Prochains horaires d'ouverture/fermeture : recalcul au plus tous les quarts
# d'heure hors changement de mode ou horaire dépassé (audit 21/11).
NEXT_TRIGGERS_REFRESH_S = 15 * 60
SCHEDULER_STATE_FILE = Path(__file__).resolve().parents[1] / "data" / "cimier_scheduler_state.json"
# Dernière erreur de cycle, gardée jusqu'à acquittement depuis le dashboard
# (Django efface le fichier). Sur disque : survit à un redémarrage du Pi.
ALERT_FILE = Path(__file__).resolve().parents[1] / "data" / "cimier_alert.json"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3


PowerSwitchProtocol = Any  # duck-typed : turn_on() / turn_off()
MotorShellyProtocol = Any  # duck-typed : set_direction() / turn_on() / turn_off()
SwitchReaderProtocol = Any  # duck-typed : read() -> SwitchState


def make_power_switch(cfg: PowerSwitchConfig) -> PowerSwitchProtocol:
    """Factory : instancie le power_switch d'après la config.

    type ∈ {noop, shelly_gen2, shelly_gen1}.
    """
    t = (cfg.type or "noop").lower()
    if t == "noop":
        return NoopPowerSwitch()
    if t == "shelly_gen2":
        if not cfg.host:
            raise ValueError("PowerSwitchConfig.host vide pour shelly_gen2")
        return ShellyPowerSwitch(cfg.host, switch_id=cfg.switch_id, api="rpc")
    if t == "shelly_gen1":
        if not cfg.host:
            raise ValueError("PowerSwitchConfig.host vide pour shelly_gen1")
        return ShellyPowerSwitch(cfg.host, switch_id=cfg.switch_id, api="legacy")
    raise ValueError("PowerSwitchConfig.type inconnu: " + repr(cfg.type))


def make_motor_shelly(cfg: MotorShellyConfig) -> MotorShellyProtocol:
    """Factory MotorShelly. Retourne NoopMotorShelly si hosts incomplets.

    Note : ``cfg.timer_safety_sec`` (filet hardware Shelly toggle_after) est
    distinct du timeout HTTP de MotorShelly — il sera passé à ``turn_on()``
    lors de l'orchestration dans T4. Le constructeur MotorShelly reçoit le
    timeout réseau par défaut (3 s).
    """
    if not cfg.host_motor or not cfg.host_dir:
        return NoopMotorShelly()
    return MotorShelly(
        host_motor=cfg.host_motor,
        host_dir=cfg.host_dir,
        relay_motor=cfg.relay_motor,
        relay_dir=cfg.relay_dir,
        open_dir_state=cfg.open_dir_state,
        motor_on_relay_state=cfg.motor_on_relay_state,
        api=cfg.api,
    )


def make_switch_reader(cfg: SwitchReaderConfig) -> SwitchReaderProtocol:
    """Factory : instancie le reader de butées d'après la config.

    type ∈ {noop, shelly_uni}.
    """
    t = (cfg.type or "noop").lower()
    if t == "noop":
        return NoopSwitchReader()
    if t == "shelly_uni":
        if not cfg.host:
            raise ValueError("SwitchReaderConfig.host vide pour shelly_uni")
        return ShellySwitchReader(
            host=cfg.host,
            api=cfg.api,
            open_input_id=cfg.open_input_id,
            closed_input_id=cfg.closed_input_id,
            invert=cfg.invert,
            timeout_s=cfg.timeout_s,
        )
    raise ValueError("SwitchReaderConfig.type inconnu: " + repr(cfg.type))


class CimierService:
    """Orchestrateur cycle cimier — commande-driven via IPC."""

    def __init__(
        self,
        cimier_config: CimierConfig,
        power_switch: PowerSwitchProtocol,
        motor_shelly: Optional[MotorShellyProtocol] = None,
        switch_reader: Optional[SwitchReaderProtocol] = None,
        rain_heater_switch: Optional[PowerSwitchProtocol] = None,
        ipc_manager: Optional[CimierIpcManager] = None,
        weather_provider: Optional[WeatherProvider] = None,
        site_config: Optional[SiteConfig] = None,
        scheduler: Optional[CimierScheduler] = None,
        motor_ipc: Optional[MotorIpcWriter] = None,
        config_path: Optional[Path] = None,
        scheduler_state_file: Optional[Path] = None,
        alert_file: Optional[Path] = None,
        voltage_monitor: Optional[VoltageMonitor] = None,
        temperature_monitor: Optional[TemperatureMonitor] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        cycle_poll_interval_s: float = DEFAULT_CYCLE_POLL_INTERVAL_S,
        run_loop_interval_s: float = DEFAULT_RUN_LOOP_INTERVAL_S,
    ):
        self._config = cimier_config
        self._power_switch = power_switch
        self._alert_file = alert_file
        self._rain_heater_switch = (
            rain_heater_switch
            if rain_heater_switch is not None
            else make_power_switch(cimier_config.rain_heater_switch)
        )
        self._rain_heater_configured = not isinstance(self._rain_heater_switch, NoopPowerSwitch)
        self._motor_shelly = (
            motor_shelly
            if motor_shelly is not None
            else make_motor_shelly(cimier_config.motor_shelly)
        )
        self._switch_reader = (
            switch_reader
            if switch_reader is not None
            else make_switch_reader(cimier_config.switch_reader)
        )
        self._ipc = ipc_manager or CimierIpcManager()
        self._weather_provider = weather_provider or NoopWeatherProvider()
        # config.json relu à chaud (mode d'automatisation, case « Protection
        # pluie ») — injectable pour que les tests ne dépendent pas du fichier
        # de la machine.
        self._config_path = (
            Path(config_path)
            if config_path is not None
            else Path(__file__).resolve().parents[1] / "data" / "config.json"
        )
        self._clock = clock
        self._sleep = sleep
        self._cycle_poll_interval_s = float(cycle_poll_interval_s)
        self._run_loop_interval_s = float(run_loop_interval_s)

        self._stop_requested = False
        self._cooldown_end_ts: Optional[float] = None
        # Erreur du dernier cycle, republiée pendant le cooldown pour rester
        # visible dans l'UI (sinon écrasée dès le tick suivant — fix review).
        self._last_cycle_error: str = ""
        # Dernière commande traitée (traçabilité status pendant idle/cooldown).
        self._last_action_value: str = ""
        self._last_command_id_value: str = ""
        # Butées Shelly Uni+ observées en dernier (alimente le mapping vers
        # CIMIER_STATE_* pour le scheduler).
        self._last_open_switch: bool = False
        self._last_closed_switch: bool = False

        # Writer IPC moteur : résolu ici (et pas seulement dans la branche
        # scheduler) car la veille pluie s'en sert aussi pour sa fermeture
        # d'urgence, y compris quand l'automatisation est en "manual".
        motor_ipc = motor_ipc or MotorIpcWriter()

        # Phase 3 : scheduler astropy. Créé même en "manual" : c'est lui qui relit
        # le mode à chaud, un passage à semi/full depuis l'UI doit prendre effet.
        self._scheduler: Optional[CimierScheduler] = scheduler
        self._last_scheduler_check_ts: Optional[float] = None
        # Phase 4 : prochains horaires de trigger (pour countdown UI dashboard).
        # Mis à jour dans tick() après maybe_trigger, lus dans _publish_status().
        self._last_next_open_at: Optional[Any] = None  # datetime UTC ou None
        self._last_next_triggers_ts: Optional[float] = None  # horloge monotone
        self._last_next_close_at: Optional[Any] = None  # datetime UTC ou None
        if self._scheduler is None:
            if site_config is None:
                if cimier_config.automation.mode != "manual":
                    logger.warning("cimier_event=automation_disabled reason=site_config_missing")
            else:
                self._scheduler = CimierScheduler(
                    automation_config=cimier_config.automation,
                    site_config=site_config,
                    weather_provider=self._weather_provider,
                    cimier_ipc=self._ipc,
                    motor_ipc=motor_ipc,
                    state_file=scheduler_state_file,
                )

        # ---- Veille pluie (2026-08) ----
        # Active uniquement si le provider sait lire un capteur (RainProtection).
        # Un provider noop laisse tout ce bloc inerte : rétro-compat stricte.
        self._rain_enabled = hasattr(self._weather_provider, "read_now")
        self._rain_watch_interval_s = float(cimier_config.weather_provider.watch_interval_s)
        self._last_rain_watch_ts: Optional[float] = None
        self._last_rain_state: Optional[str] = None
        # Décision à blanc déjà signalée pour l'épisode de pluie en cours.
        self._rain_would_close_notified = False
        # Dernier motif de « il pleut et pourtant on ne ferme pas », pour ne
        # l'écrire qu'une fois par épisode (cf. _log_rain_skip_once).
        self._rain_skip_reason: Optional[str] = None
        # Indirection pour les tests : la séquence réelle est branchée à la
        # première utilisation (elle a besoin des writers IPC).
        self._close_session_fn: Optional[Callable[[str], Dict[str, Any]]] = None
        self._motor_ipc = motor_ipc
        # Coupole garée pour l'épisode de pluie en cours : tant que le cimier
        # n'est pas confirmé fermé, on ne relance que sa fermeture. Terrain
        # 31/10 : un parking toutes les 5 s écrasait les GOTO manuels.
        self._rain_parked = False
        # Prochaine fermeture pluie permise (horloge du service) : un cimier
        # bloqué (gel, terrain 06/11 et 27/11) ne doit pas être relancé à chaque
        # tour de veille (audit M3, ~200 cycles/h). None = tout de suite.
        self._rain_next_close_ts: Optional[float] = None

        # Résistance chauffante (2026-09) : allumée dès le démarrage, armée ou
        # non. Depuis le 24/10/2026 elle ne suit plus l'armement : désarmer la
        # coupait, et un capteur couvert de rosée ne séchait plus jamais.
        self._rain_heater_status: Dict[str, Any] = {}
        # Keepalive (2026-09, retour terrain arrêt électrique manuel post-6.15.6) :
        # renvoie turn_on() périodiquement, pour relancer l'auto_off
        # natif du Shelly (configuré côté app Shelly, hors DriftApp) — coupure du
        # Pi = plus de signal = le Shelly coupe la résistance seul après son délai.
        self._rain_heater_keepalive_interval_s = float(
            cimier_config.rain_heater_keepalive_interval_s
        )
        self._last_rain_heater_keepalive_ts: Optional[float] = None
        self._turn_rain_heater_on()

        # ---- Cartouche « Tensions » et pastille « prêt » (6.31.0) ----
        self._voltage_monitor = (
            voltage_monitor
            if voltage_monitor is not None
            else VoltageMonitor(cimier_config.voltages)
        )
        # Sonde extérieure et indicateur de gel (6.35.0).
        self._temperature_monitor = (
            temperature_monitor
            if temperature_monitor is not None
            else TemperatureMonitor(cimier_config.temperature)
        )
        # Joignabilité des capteurs vérifiables au repos (MOT/UPDN ne sont
        # alimentés qu'une fois le 24 V allumé) : publiée sous « health ».
        self._health: Dict[str, Any] = {}
        self._last_health_ts: Optional[float] = None

        # Protection antigel (6.39.0) : cimier décollé de sa butée d'ouverture
        # par une impulsion, prochain créneau permis, décision à blanc signalée.
        self._antifreeze_away = False
        self._antifreeze_next_ts: Optional[float] = None
        self._antifreeze_would_notified = False
        # Butées perdues pendant un mouvement antigel (terrain 08/12) : plus aucun
        # mouvement antigel jusqu'à la prochaine commande normale.
        self._antifreeze_suspended = False

        self._publish_status(
            state=STATE_IDLE,
            phase=PHASE_IDLE,
            last_action="",
            command_id="",
            error_message="",
        )

    # ------------------------------------------------------------------
    # Boucle principale + lifecycle
    # ------------------------------------------------------------------

    def run_forever(self) -> None:
        """Boucle de poll IPC. Quitte sur SIGINT/SIGTERM."""
        if not self._config.enabled:
            logger.info("cimier_event=disabled enabled=False — exit run_forever")
            self._publish_status(
                state=STATE_DISABLED,
                phase=PHASE_IDLE,
                last_action="",
                command_id="",
                error_message="",
            )
            return

        sr_cfg = self._config.switch_reader
        if sr_cfg.type == "shelly_uni" and not sr_cfg.host:
            logger.error(
                "cimier_event=config_error switch_reader.host vide — "
                "set cimier.switch_reader.host dans data/config.json"
            )
            self._publish_status(
                state=STATE_ERROR,
                phase=PHASE_IDLE,
                last_action="",
                command_id="",
                error_message="switch_reader_not_configured",
            )
            return

        self._install_signal_handlers()
        logger.info(
            "cimier_event=started switch_reader=%s power=%s motor_host=%s dir_host=%s",
            self._config.switch_reader.host or "(noop)",
            self._config.power_switch.host or "(noop)",
            self._config.motor_shelly.host_motor or "(noop)",
            self._config.motor_shelly.host_dir or "(noop)",
        )
        perimee = self._ipc.ignorer_commande_en_attente()
        if perimee is not None:
            logger.info(
                "cimier_event=stale_command_ignored id=%s action=%s",
                perimee.get("id"),
                perimee.get("action"),
            )
        if self._rain_enabled:
            # Le log `started` énumérait les 4 Shellys du cimier mais pas le
            # capteur de pluie : impossible, sur un log terrain, de vérifier
            # quel hôte, quelle entrée et quelle polarité tournaient vraiment.
            logger.info(
                "cimier_event=rain_watch_config weather=%s interval_s=%s",
                json.dumps(
                    self._weather_provider.describe(), separators=(",", ":"), sort_keys=True
                ),
                self._rain_watch_interval_s,
            )

        while not self._stop_requested:
            self.tick()
            self._sleep(self._run_loop_interval_s)

        logger.info("cimier_event=stopped")

    def request_stop(self) -> None:
        """Demande l'arrêt de la boucle run_forever (gracieux)."""
        self._stop_requested = True

    def tick(self) -> None:
        """Un coup de boucle : check IPC, traite cooldown, dispatch commande.

        Découplé pour les tests (avancer la clock entre ticks).
        """
        # Veille pluie — placée AVANT le scheduler pour qu'une décision
        # d'ouverture ne s'appuie jamais sur un état capteur non encore lu.
        if self._rain_enabled:
            now_mono = self._clock()
            if (
                self._last_rain_watch_ts is None
                or (now_mono - self._last_rain_watch_ts) >= self._rain_watch_interval_s
            ):
                try:
                    self._rain_watch_tick()
                except Exception as exc:  # noqa: BLE001 — la veille ne tue jamais le service
                    logger.error("cimier_event=rain_watch_exception exc=%s", exc)
                self._last_rain_watch_ts = now_mono

        # Keepalive résistance chauffante — renvoie turn_on() périodiquement
        # (cf. commentaire __init__). Placé avant les retours anticipés du tick
        # (cooldown / cycle) pour continuer à tourner même quand le cimier
        # lui-même est occupé.
        if self._rain_heater_configured:
            now_mono = self._clock()
            if (
                self._last_rain_heater_keepalive_ts is not None
                and (now_mono - self._last_rain_heater_keepalive_ts)
                >= self._rain_heater_keepalive_interval_s
            ):
                self._turn_rain_heater_on()

        # 0. Phase 3 : scheduler astropy (toutes les scheduler_interval_seconds,
        #    pas à chaque tick). Court-circuit si scheduler None (automation off).
        if self._scheduler is not None:
            interval = self._config.automation.scheduler_interval_seconds
            now_mono = self._clock()
            if (
                self._last_scheduler_check_ts is None
                or (now_mono - self._last_scheduler_check_ts) >= interval
            ):
                # Hot-reload du mode auto depuis data/config.json (v6.0 Phase 4
                # fix UX) — évite à l'utilisateur d'avoir à redémarrer
                # cimier_service après un POST /api/cimier/automation/.
                # Pas critique si ça échoue (mode courant gardé).
                mode_change = False
                try:
                    if hasattr(self._scheduler, "refresh_mode_from_config"):
                        mode_change = bool(
                            self._scheduler.refresh_mode_from_config(self._config_path)
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("cimier_event=mode_refresh_exception exc=%s", exc)
                # Relecture des butées : après un redémarrage, aucun cycle ne
                # les a encore lues et l'état resterait « inconnu ».
                current_state = self._read_cimier_state_now()
                try:
                    decision = self._scheduler.maybe_trigger(current_state)
                    logger.debug(
                        "scheduler_decision trigger=%s alt=%s dir=%s",
                        decision.trigger,
                        decision.sun_alt_deg,
                        decision.direction,
                    )
                except Exception as exc:  # noqa: BLE001 — robustesse runtime, on log et on continue
                    logger.error("cimier_event=scheduler_exception exc=%s", exc)
                # Phase 4 : prochains horaires de trigger pour countdown UI.
                # Calcul coûteux (4 à 5 s par appel sur le Pi, mesuré le 06/11) :
                # refait seulement quand il a pu changer (_next_triggers_due).
                # compute_next_triggers est défensif (retourne (None, None) sur exception).
                try:
                    if hasattr(self._scheduler, "compute_next_triggers") and (
                        self._next_triggers_due(now_mono, mode_change)
                    ):
                        next_open, next_close = self._scheduler.compute_next_triggers(
                            datetime.now(timezone.utc)
                        )
                        self._last_next_open_at = next_open
                        self._last_next_close_at = next_close
                        self._last_next_triggers_ts = now_mono
                except Exception as exc:  # noqa: BLE001
                    logger.error("cimier_event=compute_next_triggers_exception exc=%s", exc)
                    self._last_next_open_at = None
                    self._last_next_close_at = None
                    self._last_next_triggers_ts = None
                self._last_scheduler_check_ts = now_mono

        # 1. Cooldown : republier remaining_quiet_s ; si expiré, débloquer.
        if self._cooldown_end_ts is not None:
            remaining = self._cooldown_end_ts - self._clock()
            if remaining > 0:
                # Mode drop : on consomme (et jette) toute commande reçue pendant
                # le cooldown pour qu'elle ne soit pas rejouée ensuite — pilotage
                # manuel, pas de file d'attente d'ordres périmés.
                self._ipc.read_command()
                self._publish_status(
                    state=STATE_ERROR if self._last_cycle_error else STATE_COOLDOWN,
                    phase=PHASE_COOLDOWN,
                    last_action=self._last_action_for_status(),
                    command_id=self._last_command_id_for_status(),
                    error_message=self._last_cycle_error,
                    remaining_quiet_s=remaining,
                )
                return
            self._cooldown_end_ts = None
            self._last_cycle_error = ""

        # 2. Cooldown terminé : traiter une commande fraîche (mode drop, pas de rejeu).
        cmd = self._ipc.read_command()
        if cmd is None:
            # Pastille « prêt », tensions et température : lectures lentes (une par minute),
            # seulement au repos — elles ne retardent jamais une commande.
            now_mono = self._clock()
            if (
                self._last_health_ts is None
                or (now_mono - self._last_health_ts) >= self._config.health_check_interval_s
            ):
                self._health_check()
                self._last_health_ts = now_mono
            self._voltage_monitor.tick(now_mono)
            self._temperature_monitor.tick(now_mono)
            if self._antifreeze_tick():
                return  # le mouvement a publié son propre statut (repos post-cycle)
            self._publish_status(
                state=STATE_IDLE,
                phase=PHASE_IDLE,
                last_action=self._last_action_for_status(),
                command_id=self._last_command_id_for_status(),
                error_message="",
            )
            return

        self.execute_command(cmd)

    # ------------------------------------------------------------------
    # Exécution d'une commande (synchrone)
    # ------------------------------------------------------------------

    def _next_triggers_due(self, now_mono: float, mode_change: bool) -> bool:
        """Recalculer les prochains horaires : premier calcul, mode changé, un
        horaire dépassé, ou NEXT_TRIGGERS_REFRESH_S écoulées."""
        if self._last_next_triggers_ts is None or mode_change:
            return True
        if (now_mono - self._last_next_triggers_ts) >= NEXT_TRIGGERS_REFRESH_S:
            return True
        maintenant = datetime.now(timezone.utc)
        return any(
            t is not None and t <= maintenant
            for t in (self._last_next_open_at, self._last_next_close_at)
        )

    def execute_command(self, command: Dict[str, Any]) -> None:
        """Exécute une commande complète (cycle ou stop). Synchrone.

        Met à jour cimier_status.json à chaque transition de phase.
        Active le cooldown anti-bounce à la fin (sauf pour stop quand idle).
        """
        action = str(command.get("action", "")).lower()
        cmd_id = str(command.get("id", ""))
        self._last_action_value = action
        self._last_command_id_value = cmd_id
        # Une commande normale remet le cimier en butée : l'antigel repart du
        # début, et laisse le cimier tranquille start_delay_s (retour terrain 07/12 :
        # l'impulsion partait 2 s après l'arrivée en butée haute).
        self._antifreeze_away = False
        self._antifreeze_suspended = False
        self._antifreeze_next_ts = self._clock() + self._config.antifreeze.start_delay_s

        if action == ACTION_OPEN and hasattr(self._weather_provider, "release"):
            # Une ouverture décidée par un humain lève le verrou anti-réouverture :
            # c'est le seul geste qui vaut consentement explicite. Le scheduler,
            # lui, ne peut pas en émettre tant que le verrou tient — son trigger
            # d'ouverture consulte is_safe_to_open(), qui refuse si latched.
            if getattr(self._weather_provider, "latched", False):
                logger.info("cimier_event=rain_latch_released source=manual_open")
            self._weather_provider.release()

        if action == ACTION_STOP:
            self._handle_stop(cmd_id)
            return

        if action not in _VALID_CYCLE_ACTIONS:
            logger.warning("cimier_event=unknown_action action=%s id=%s", action, cmd_id)
            self._publish_status(
                state=STATE_ERROR,
                phase=PHASE_IDLE,
                last_action=action,
                command_id=cmd_id,
                error_message="unknown_action:" + action,
            )
            return

        self._run_cycle(action, cmd_id)

    # ------------------------------------------------------------------
    # Pipeline cycle
    # ------------------------------------------------------------------

    def _preflight_switches(self, action: str, cmd_id: str) -> Tuple[str, str, Dict[str, Any]]:
        """Lit les butées (Shelly Uni+) avant toute action électrique.

        Retourne (decision, reason, payload) :
          - decision: "noop"|"proceed"|"error"|"unreachable"
          - reason: chaîne lisible (vide si proceed)
          - payload: dict {open_switch, closed_switch} si lu, {} sinon
        """
        t0 = self._clock()
        try:
            state = self._switch_reader.read()
        except SwitchReaderError as exc:
            latency_ms = int((self._clock() - t0) * 1000)
            logger.info(
                "cimier_event=preflight action=%s id=%s decision=unreachable latency_ms=%d exc=%s",
                action,
                cmd_id,
                latency_ms,
                exc,
            )
            return ("unreachable", "precheck_unreachable", {})

        latency_ms = int((self._clock() - t0) * 1000)
        open_sw = state.open_switch
        closed_sw = state.closed_switch
        payload = {"open_switch": open_sw, "closed_switch": closed_sw}
        self._last_open_switch = open_sw
        self._last_closed_switch = closed_sw

        if state.both_switches:
            logger.info(
                "cimier_event=preflight action=%s id=%s decision=error "
                "reason=both_switches_triggered open_switch=%s closed_switch=%s latency_ms=%d",
                action,
                cmd_id,
                str(open_sw).lower(),
                str(closed_sw).lower(),
                latency_ms,
            )
            return ("error", "both_switches_triggered", payload)

        if action == ACTION_OPEN and open_sw:
            logger.info(
                "cimier_event=preflight action=%s id=%s decision=noop reason=already_open latency_ms=%d",
                action,
                cmd_id,
                latency_ms,
            )
            return ("noop", "already_open", payload)

        if action == ACTION_CLOSE and closed_sw:
            logger.info(
                "cimier_event=preflight action=%s id=%s decision=noop reason=already_closed latency_ms=%d",
                action,
                cmd_id,
                latency_ms,
            )
            return ("noop", "already_closed", payload)

        logger.info(
            "cimier_event=preflight action=%s id=%s decision=proceed "
            "open_switch=%s closed_switch=%s latency_ms=%d",
            action,
            cmd_id,
            str(open_sw).lower(),
            str(closed_sw).lower(),
            latency_ms,
        )
        return ("proceed", "", payload)

    def _call_motor_logged(self, call_name: str, fn: Callable[[], None], **ctx: Any) -> None:
        """Appelle une méthode de motor_shelly en chronométrant et journalisant.

        Args:
            call_name: nom de la méthode appelée (turn_off / set_direction / turn_on).
            fn: callable sans argument (lambda fermée sur les args réels).
            **ctx: clés/valeurs additionnelles à inclure dans le log
                   (ex: open=True, timer_s=90.0).

        Log INFO sur succès (cimier_event=shelly_call), ERROR sur exception.
        Ré-émet l'exception pour propagation.
        """
        host = getattr(self._motor_shelly, "host_motor", "noop")
        t0 = self._clock()
        try:
            fn()
            latency_ms = int((self._clock() - t0) * 1000)
            extras = (" " + " ".join("%s=%s" % (k, v) for k, v in ctx.items())) if ctx else ""
            logger.info(
                "cimier_event=shelly_call call=%s host=%s latency_ms=%d%s",
                call_name,
                host,
                latency_ms,
                extras,
            )
        except Exception as exc:
            latency_ms = int((self._clock() - t0) * 1000)
            logger.error(
                "cimier_event=shelly_call_failed call=%s host=%s latency_ms=%d exc=%s",
                call_name,
                host,
                latency_ms,
                exc,
            )
            raise

    def _run_cycle(self, action: str, cmd_id: str, max_motor_s: Optional[float] = None) -> None:
        """Pipeline phases — cinématique Shelly (spec §3) :
        preflight → power_on → settle → motor_off → set_direction → motor_on
        → poll_switch → motor_off (cleanup) → power_off → cooldown.

        ``max_motor_s`` (impulsion antigel) : le moteur est coupé après ce délai
        au lieu d'aller jusqu'à la butée cible.

        ``power_switch.turn_off()`` et ``motor_shelly.turn_off()`` sont TOUJOURS
        appelés dans ``finally`` (sécurité 24V + état moteur connu).
        """
        cycle_start = self._clock()
        error_message = ""
        poll_outcome = (
            ""  # "ok"/"stopped"/"timeout"/"error" — propagé au mapping result= du finally
        )

        # Snapshot meteo au demarrage (Phase 2 : log seulement, pas de blocage).
        # Phase 3 consultera is_safe_to_open() pour refuser une ouverture auto.
        weather_desc = self._weather_provider.describe()
        logger.info(
            "cimier_event=cycle_start action=%s id=%s weather=%s",
            action,
            cmd_id,
            json.dumps(weather_desc, separators=(",", ":"), sort_keys=True),
        )

        # ----- Pré-vol garde-fou (avant toute alim) -----
        self._publish_phase(PHASE_PREFLIGHT, action, cmd_id, error_message="")
        decision, reason, _ = self._preflight_switches(action, cmd_id)
        if decision == "noop":
            if action == ACTION_OPEN:
                target_state = CIMIER_STATE_OPEN
            elif action == ACTION_CLOSE:
                target_state = CIMIER_STATE_CLOSED
            else:
                raise AssertionError("preflight noop unreachable for action=" + repr(action))
            self._publish_status(
                state=target_state,
                phase=PHASE_IDLE,
                last_action=action,
                command_id=cmd_id,
                error_message="",
            )
            duration_ms = int((self._clock() - cycle_start) * 1000)
            logger.info(
                "cimier_event=cycle_end action=%s id=%s duration_ms=%d result=noop reason=%s",
                action,
                cmd_id,
                duration_ms,
                reason,
            )
            night_journal.append_event("cimier", action=action, result="noop", reason=reason)
            return
        if decision in ("error", "unreachable"):
            self._record_alert(action, reason)
            # Garder l'erreur affichée pendant la fenêtre de calme : publiée puis
            # effacée au tick suivant (+0,5 s), le dashboard ne la voyait pas (audit m2).
            self._cooldown_end_ts = self._clock() + self._config.post_off_quiet_s
            self._last_cycle_error = reason
            self._publish_status(
                state=STATE_ERROR,
                phase=PHASE_IDLE,
                last_action=action,
                command_id=cmd_id,
                error_message=reason,
            )
            duration_ms = int((self._clock() - cycle_start) * 1000)
            logger.info(
                "cimier_event=cycle_end action=%s id=%s duration_ms=%d result=%s error=%s",
                action,
                cmd_id,
                duration_ms,
                decision,
                reason,
            )
            night_journal.append_event("cimier", action=action, result=decision, reason=reason)
            return

        # ----- Cinématique Shelly (spec §3.1 → §3.4) -----
        try:
            # Phase A : power_on (Shelly 24V).
            self._publish_phase(PHASE_POWER_ON, action, cmd_id, error_message="")
            try:
                self._power_switch.turn_on()
            except PowerSwitchError as exc:
                logger.error("cimier_event=power_on_failed id=%s exc=%s", cmd_id, exc)
                error_message = "power_on_failed"
                return
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_POWER_ON,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            # Phase B : settle (appairage WiFi Shelly aval — 24V montant).
            self._publish_phase(PHASE_SETTLE, action, cmd_id, error_message="")
            settle = float(self._config.shelly_settle_s)
            if settle > 0:
                self._sleep(settle)
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_SETTLE,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            # Phase C : turn_off moteur défensif (état connu avant énergisation).
            self._publish_phase(PHASE_MOTOR_OFF, action, cmd_id, error_message="")
            try:
                self._call_motor_logged("turn_off", lambda: self._motor_shelly.turn_off())
            except Exception:
                error_message = "motor_off_defensive_failed"
                return
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_MOTOR_OFF,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            # Phase D : set_direction selon action.
            self._publish_phase(PHASE_SET_DIR, action, cmd_id, error_message="")
            open_direction = action == ACTION_OPEN
            try:
                self._call_motor_logged(
                    "set_direction",
                    lambda: self._motor_shelly.set_direction(open_direction=open_direction),
                    open=open_direction,
                )
            except Exception:
                error_message = "set_direction_failed"
                return
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_SET_DIR,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            # Settle DPDT : laisser le relais DIR (Shelly UPDN) + le DPDT externe
            # finir de commuter AVANT d'énergiser le moteur. C'est l'équivalent
            # explicite du délai que le standalone (cimier_manual.py) obtient
            # implicitement via sa lecture pré-check entre set_direction et
            # motor_run ; le service ne fait pas cette lecture intermédiaire, d'où
            # ce sleep court pour garantir une bascule mécanique propre du DPDT.
            dir_settle = float(self._config.dir_settle_s)
            if dir_settle > 0:
                self._sleep(dir_settle)

            # STOP reçu pendant les temporisations (≈ 2,3 s) : ne pas énergiser le
            # moteur pour le couper aussitôt (audit m2). Le finally coupe l'alim.
            if self._check_for_stop_command() is not None:
                logger.info("cimier_event=stop_before_motor_on action=%s id=%s", action, cmd_id)
                poll_outcome = "stopped"
                return

            # Phase E : turn_on moteur (filet hardware Shelly toggle_after).
            self._publish_phase(PHASE_MOTOR_ON, action, cmd_id, error_message="")
            timer_safety = float(self._config.motor_shelly.timer_safety_sec)
            try:
                self._call_motor_logged(
                    "turn_on",
                    lambda: self._motor_shelly.turn_on(timer_s=timer_safety),
                    timer_s=timer_safety,
                )
            except Exception:
                error_message = "motor_on_failed"
                return
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_MOTOR_ON,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            # Phase F : poll target switch jusqu'à fin de course / timeout / stop.
            self._publish_phase(PHASE_POLL_SWITCH, action, cmd_id, error_message="")
            outcome = self._poll_target_switch(action, cmd_id, max_motor_s)
            poll_outcome = outcome
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_POLL_SWITCH,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )
            if outcome == "timeout":
                logger.error("cimier_event=poll_timeout id=%s", cmd_id)
                error_message = "cycle_timeout"
                return
            if outcome == "error":
                error_message = "both_switches_triggered"
                return
            if outcome == "lost":
                error_message = "switches_unreachable"
                return
            if outcome == "stalled":
                error_message = "cimier_stalled"
                return
            if outcome == "stopped":
                error_message = ""  # stop = OK (cleanup garanti)
                return
            # outcome == "ok" / "pulse_done" → fall through, cleanup ci-dessous.

        finally:
            # Cleanup garanti : motor_off + power_off (invariant 24V).
            try:
                self._motor_shelly.turn_off()
            except Exception as exc:
                logger.error("cimier_event=motor_off_cleanup_failed id=%s exc=%s", cmd_id, exc)

            self._publish_phase(PHASE_POWER_OFF, action, cmd_id, error_message=error_message)
            try:
                self._power_switch.turn_off()
            except PowerSwitchError as exc:
                logger.error("cimier_event=power_off_failed exc=%s", exc)
            logger.info(
                "cimier_event=phase phase=%s action=%s id=%s elapsed_ms=%d",
                PHASE_POWER_OFF,
                action,
                cmd_id,
                int((self._clock() - cycle_start) * 1000),
            )

            duration_ms = int((self._clock() - cycle_start) * 1000)
            if error_message == "cycle_timeout":
                result = "timeout"
            elif error_message == "cimier_stalled":
                result = "stalled"
            elif poll_outcome == "stopped":
                # Interruption utilisateur pendant le polling — cleanup garanti
                # mais distinct d'un cycle nominal (Bloc 3 dette T4).
                result = "stopped"
            elif error_message == "":
                result = "ok"
            else:
                result = "error"
            logger.info(
                "cimier_event=cycle_end action=%s id=%s duration_ms=%d result=%s error=%s",
                action,
                cmd_id,
                duration_ms,
                result,
                error_message or "none",
            )
            night_journal.append_event("cimier", action=action, result=result)

            # Cooldown : démarrer la fenêtre anti-bounce.
            self._cooldown_end_ts = self._clock() + self._config.post_off_quiet_s
            self._last_cycle_error = error_message
            if error_message:
                self._record_alert(action, error_message)
            state = STATE_ERROR if error_message else STATE_COOLDOWN
            self._publish_status(
                state=state,
                phase=PHASE_COOLDOWN,
                last_action=action,
                command_id=cmd_id,
                error_message=error_message,
                remaining_quiet_s=self._config.post_off_quiet_s,
            )

    # ------------------------------------------------------------------
    # Phases helpers (lecture butées Shelly Uni+)
    # ------------------------------------------------------------------

    def _poll_target_switch(
        self, action: str, cmd_id: str, max_motor_s: Optional[float] = None
    ) -> str:
        """Boucle de lecture Shelly Uni+ jusqu'à fin de course cible atteinte.

        Returns:
            "ok"       : butée cible atteinte.
            "pulse_done" : ``max_motor_s`` écoulées, butée de départ libérée.
            "timeout"  : cycle_timeout_s dépassé.
            "stopped"  : commande stop reçue.
            "error"    : both_switches au cours du polling.
            "lost"     : butées injoignables depuis ``switch_lost_timeout_s``.
            "stalled"  : butée de départ encore enfoncée après ``departure_timeout_s``.
        """
        target_key = "open_switch" if action == ACTION_OPEN else "closed_switch"
        departure_key = "closed_switch" if action == ACTION_OPEN else "open_switch"
        poll_start = self._clock()
        deadline = poll_start + self._config.cycle_timeout_s
        # Le cimier part d'une butée : elle se libère en moins de 0,7 s
        # (terrain, oct.–nov. 2026). Toujours enfoncée passé ce délai, le
        # moteur tourne sans entraîner le cimier (transmission qui patine,
        # gel — nuit du 06/11/2026) : on coupe au lieu d'attendre le timeout.
        # Départ en milieu de course (aucune butée) : rien à surveiller.
        departure_deadline: Optional[float] = None
        first_read = True
        # Le moteur tourne : sans butées, rien ne l'arrête avant le timeout du
        # cycle (90 s) et le cimier va en butée mécanique. Quelques lectures
        # ratées sont un trou Wi-Fi ; au-delà de ce délai on coupe.
        last_good_read = self._clock()

        while self._clock() < deadline:
            if self._stop_requested:
                logger.info(
                    "cimier_event=poll_stopped source=signal action=%s id=%s", action, cmd_id
                )
                return "stopped"
            if self._check_for_stop_command() is not None:
                logger.info(
                    "cimier_event=poll_stopped source=stop_command action=%s id=%s", action, cmd_id
                )
                return "stopped"
            try:
                t0 = self._clock()
                state = self._switch_reader.read()
                latency_ms = int((self._clock() - t0) * 1000)
            except SwitchReaderError as exc:
                logger.debug("cimier_event=poll_exception id=%s exc=%s", cmd_id, exc)
                blind_s = self._clock() - last_good_read
                if blind_s >= self._config.switch_lost_timeout_s:
                    logger.error(
                        "cimier_event=poll_switches_lost id=%s blind_s=%.1f exc=%s",
                        cmd_id,
                        blind_s,
                        exc,
                    )
                    return "lost"
                self._sleep(self._cycle_poll_interval_s)
                continue
            last_good_read = self._clock()

            self._last_open_switch = state.open_switch
            self._last_closed_switch = state.closed_switch
            target_now = state.open_switch if action == ACTION_OPEN else state.closed_switch

            if state.both_switches:
                logger.error("cimier_event=poll_both_switches id=%s", cmd_id)
                return "error"
            if target_now:
                logger.info(
                    "cimier_event=switch_transition switch=%s from=false to=true elapsed_ms=%d id=%s",
                    target_key,
                    latency_ms,
                    cmd_id,
                )
                return "ok"
            departure_now = state.closed_switch if action == ACTION_OPEN else state.open_switch
            if max_motor_s is not None and self._clock() - poll_start >= max_motor_s:
                if departure_now:
                    # Impulsion sans effet : cimier figé (gel), comme un départ bloqué.
                    logger.error(
                        "cimier_event=poll_stalled id=%s switch=%s waited_s=%.1f",
                        cmd_id,
                        departure_key,
                        self._clock() - poll_start,
                    )
                    return "stalled"
                return "pulse_done"
            if first_read and departure_now:
                departure_deadline = poll_start + self._config.departure_timeout_s
            first_read = False
            if not departure_now:
                departure_deadline = None  # butée libérée : le cimier bouge
            if departure_deadline is not None and self._clock() >= departure_deadline:
                logger.error(
                    "cimier_event=poll_stalled id=%s switch=%s waited_s=%.1f",
                    cmd_id,
                    departure_key,
                    self._clock() - poll_start,
                )
                return "stalled"
            if self._config.verbose_logging or os.environ.get("CIMIER_DEV_MODE"):
                logger.debug(
                    "cimier_event=poll_status id=%s open_switch=%s closed_switch=%s",
                    cmd_id,
                    str(state.open_switch).lower(),
                    str(state.closed_switch).lower(),
                )
            self._sleep(self._cycle_poll_interval_s)
        return "timeout"

    def _check_for_stop_command(self) -> Optional[Dict[str, Any]]:
        """Lit l'IPC sans bloquer pour détecter une commande "stop" entrante.

        Retourne le dict si une commande nouvelle d'action="stop" est arrivée,
        None sinon. Mode drop : toute autre commande (open/close) reçue pendant
        un cycle est lue (donc consommée, jamais rejouée) puis ignorée — pas de
        file d'attente d'ordres périmés (pilotage manuel).
        """
        cmd = self._ipc.read_command()
        if cmd is None:
            return None
        action = str(cmd.get("action", "")).lower()
        if action == ACTION_STOP:
            self._last_command_id_value = str(cmd.get("id", ""))
            return cmd
        # Mode drop : commande non-stop reçue pendant un cycle → ignorée.
        return None

    # ------------------------------------------------------------------
    # Stop direct (commande "stop" reçue alors que rien en cours)
    # ------------------------------------------------------------------

    def _handle_stop(self, cmd_id: str) -> None:
        """Cas où "stop" arrive alors qu'aucun cycle n'est en cours.

        On publie last_action=stop dans le status pour traçabilité, mais on
        ne touche ni au power_switch ni au moteur — c'est un no-op métier.
        """
        logger.info("cimier_event=stop_idle id=%s", cmd_id)
        self._publish_status(
            state=STATE_IDLE,
            phase=PHASE_IDLE,
            last_action=ACTION_STOP,
            command_id=cmd_id,
            error_message="",
        )

    # ------------------------------------------------------------------
    # Status publishing
    # ------------------------------------------------------------------

    def _publish_phase(
        self,
        phase: str,
        action: str,
        cmd_id: str,
        error_message: str,
    ) -> None:
        self._publish_status(
            state=STATE_CYCLE,
            phase=phase,
            last_action=action,
            command_id=cmd_id,
            error_message=error_message,
        )

    def _publish_status(
        self,
        *,
        state: str,
        phase: str,
        last_action: str,
        command_id: str,
        error_message: str,
        remaining_quiet_s: Optional[float] = None,
    ) -> None:
        payload: Dict[str, Any] = {
            "state": state,
            "phase": phase,
            "last_action": last_action,
            "last_action_ts": self._clock(),
            "command_id": command_id,
            "error_message": error_message,
            # Butées Shelly Uni+ (alimente UI + scheduler mapping).
            "open_switch": self._last_open_switch,
            "closed_switch": self._last_closed_switch,
            # v6.0 Phase 4 : mode automation + prochains horaires de trigger
            # (consommés par GET /api/cimier/automation/ + countdown UI dashboard).
            "mode": self._config.automation.mode,
            "next_open_at": (
                self._last_next_open_at.isoformat() if self._last_next_open_at is not None else None
            ),
            "next_close_at": (
                self._last_next_close_at.isoformat()
                if self._last_next_close_at is not None
                else None
            ),
        }
        if self._rain_enabled:
            payload["rain"] = self._weather_provider.describe()
        if self._rain_heater_status.get("configured"):
            # setdefault, pas d'index direct : le chauffage peut être configuré
            # sans capteur de pluie réel (_rain_enabled=False, ex. NoopWeatherProvider
            # en bring-up matériel partiel) — "rain" n'existe alors pas encore.
            payload.setdefault("rain", {})["heater"] = self._rain_heater_status
        if self._voltage_monitor.enabled:
            payload["voltages"] = self._voltage_monitor.describe()
        if self._temperature_monitor.enabled:
            payload["temperature"] = self._temperature_monitor.describe()
        if self._health:
            payload["health"] = self._health
        payload["antifreeze"] = self._antifreeze_describe()
        if remaining_quiet_s is not None:
            payload["remaining_quiet_s"] = max(0.0, float(remaining_quiet_s))
        self._ipc.write_status(payload)

    def _record_alert(self, action: str, error_message: str) -> None:
        """Garde l'erreur sur disque jusqu'à son acquittement (dashboard).

        Les erreurs qui se suivent avant acquittement (relances de fermeture)
        incrémentent ``count`` et gardent l'heure de la première.
        """
        if self._alert_file is None:
            return
        now = datetime.now(timezone.utc).isoformat()
        try:
            previous = json.loads(self._alert_file.read_text())
        except (OSError, ValueError):
            previous = {}
        alert = {
            "error_message": error_message,
            "action": action,
            "first_at": previous.get("first_at", now),
            "last_at": now,
            "count": int(previous.get("count", 0)) + 1,
        }
        try:
            tmp = self._alert_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(alert))
            tmp.replace(self._alert_file)
        except OSError as exc:
            logger.warning("cimier_event=alert_write_failed exc=%s", exc)

    def _last_action_for_status(self) -> str:
        return self._last_action_value

    def _last_command_id_for_status(self) -> str:
        return self._last_command_id_value

    def _derive_current_cimier_state(self) -> str:
        """Mappe l'état interne du service vers les labels CIMIER_STATE_* du scheduler.

        Archi V3 tout-Shelly : on dérive l'état du cimier des derniers
        ``open_switch`` / ``closed_switch`` observés (Shelly Uni+).

        - Cooldown actif → CIMIER_STATE_COOLDOWN
        - both switches True → CIMIER_STATE_ERROR (anomalie capteur)
        - open_switch True  → CIMIER_STATE_OPEN
        - closed_switch True → CIMIER_STATE_CLOSED
        - aucun switch (mouvement ou état inconnu au boot) → "unknown"
          (ne matche aucun CIMIER_STATE_* → le scheduler retourne skip:state,
          comportement default-safe au boot).
        """
        if self._cooldown_end_ts is not None:
            return CIMIER_STATE_COOLDOWN
        if self._last_open_switch and self._last_closed_switch:
            return CIMIER_STATE_ERROR
        if self._last_open_switch:
            return CIMIER_STATE_OPEN
        if self._last_closed_switch:
            return CIMIER_STATE_CLOSED
        return "unknown"

    # ------------------------------------------------------------------
    # Veille pluie
    # ------------------------------------------------------------------

    def _refresh_rain_armed_from_config(self) -> None:
        """Relit la case « Protection pluie » depuis data/config.json.

        Même mécanique que le hot-reload du mode d'automatisation : la case
        cochée dans l'UI prend effet au tour de veille suivant, sans qu'on ait
        à redémarrer le service. Un échec de lecture laisse l'état courant.

        Un fichier structurellement inattendu (racine non-dict, section
        ``cimier`` qui n'est pas un objet) est traité comme une absence de
        valeur, jamais comme une erreur : c'est la première instruction du tour
        de veille, une exception ici priverait le reste du tour — lecture du
        capteur comprise — à chaque itération.
        """
        provider = self._weather_provider
        if not hasattr(provider, "armed"):
            return
        armed = self._read_config_flag("weather_provider", "protection_enabled")
        if armed is None:
            return
        if armed != provider.armed:
            logger.info(
                "cimier_event=rain_protection_changed from=%s to=%s source=config_hot_reload",
                provider.armed,
                armed,
            )
            provider.armed = armed

    def _read_config_flag(self, section_name: str, key: str) -> Optional[bool]:
        """Relit ``cimier.<section_name>.<key>`` dans data/config.json.

        None si le fichier est illisible, structurellement inattendu ou sans
        cette clé : l'appelant garde alors son état courant.
        """
        section = self._read_config_section(section_name)
        if key not in section:
            return None
        return bool(section.get(key))

    def _read_config_section(self, section_name: str) -> Dict[str, Any]:
        """Relit ``cimier.<section_name>`` dans data/config.json ({} si illisible)."""
        try:
            with open(self._config_path, "r") as fh:
                cfg = json.load(fh)
        except (IOError, OSError, ValueError) as exc:
            logger.debug("cimier_event=config_flag_refresh_skip key=%s exc=%s", section_name, exc)
            return {}
        if not isinstance(cfg, dict):
            return {}
        cimier_section = cfg.get("cimier")
        section = cimier_section.get(section_name, {}) if isinstance(cimier_section, dict) else {}
        return section if isinstance(section, dict) else {}

    def _turn_rain_heater_on(self) -> None:
        """Allume la résistance chauffante (démarrage et keepalive).

        Une seule tentative : un échec ne doit jamais bloquer la protection
        pluie elle-même (fail-safe), et se voit dans le statut
        publié plutôt que de nécessiter une lecture de log. Rien n'est publié
        si aucun Shelly n'est configuré (`type=noop`) — appeler turn_on/off
        sur le NoopPowerSwitch reste inoffensif, mais un badge sans matériel
        réel derrière induirait en erreur.
        """
        if not self._rain_heater_configured:
            return
        # Repart du tick courant : le keepalive périodique ne doit pas renvoyer
        # un ON quelques secondes après celui-ci, qu'il ait réussi ou non — un
        # échec sera retenté au prochain passage périodique de toute façon.
        self._last_rain_heater_keepalive_ts = self._clock()
        try:
            self._rain_heater_switch.turn_on()
        except PowerSwitchError as exc:
            logger.error("cimier_event=rain_heater_command_failed exc=%s", exc)
            self._rain_heater_status = {
                "configured": True,
                "on": None,
                "last_command_ok": False,
                "error": str(exc),
            }
        else:
            self._rain_heater_status = {
                "configured": True,
                "on": True,
                "last_command_ok": True,
                "error": None,
            }

    def _close_session_for_rain(self, reason: str) -> Dict[str, Any]:
        """Fermeture d'urgence : séquence partagée avec le scheduler et le parking."""
        from services.session_close_sequence import close_session

        cimier_cmd_id = str(uuid.uuid4())

        def _send_close() -> bool:
            # Le booléen compte : la télémétrie ne doit pas affirmer le succès
            # d'une écriture perdue (cf. CimierIpcManager.write_command).
            return bool(self._ipc.write_command({"id": cimier_cmd_id, "action": "close"}))

        return close_session(
            self._motor_ipc,
            _send_close,
            self._config.automation.parking_target_azimuth_deg,
            reason=reason,
        )

    def _read_cimier_state_now(self) -> str:
        """État du cimier sur une lecture fraîche des butées (pluie, scheduler).

        Les butées ne sont interrogées qu'au cours d'un cycle : au repos,
        ``_last_open_switch`` / ``_last_closed_switch`` datent du dernier cycle
        — et valent False/False tant qu'aucun n'a eu lieu, c'est-à-dire après
        chaque démarrage du service (que la mise à jour OTA provoque depuis la
        6.14). Décider sur cette connaissance périmée reviendrait à laisser un
        redémarrage désarmer la protection. Lecture impossible : on retombe sur
        ce qu'on sait, et l'inconnu ferme.
        """
        try:
            switches = self._switch_reader.read()
        except SwitchReaderError as exc:
            logger.info("cimier_event=switch_read_failed exc=%s", exc)
        else:
            self._last_open_switch = switches.open_switch
            self._last_closed_switch = switches.closed_switch
        return self._derive_current_cimier_state()

    def _health_check(self) -> None:
        """Sonde les Shelly vérifiables au repos (pastille « prêt » du dashboard).

        Butées : vraie lecture des entrées (c'est d'elles que dépend l'arrêt du
        moteur). 24 V : lecture d'état, sans commuter. Pluie : dernière lecture
        de la veille, qui interroge déjà le capteur toutes les quelques secondes.
        Journalise chaque changement (log et journal de nuit).
        """
        flags: Dict[str, Any] = {}
        try:
            switches = self._switch_reader.read()
        except SwitchReaderError as exc:
            logger.debug("cimier_event=health_switches_failed exc=%s", exc)
            flags["switches"] = False
        else:
            self._last_open_switch = switches.open_switch
            self._last_closed_switch = switches.closed_switch
            flags["switches"] = True
        probe = getattr(self._power_switch, "probe", None)
        if probe is not None:
            try:
                probe()
                flags["power"] = True
            except PowerSwitchError as exc:
                logger.debug("cimier_event=health_power_failed exc=%s", exc)
                flags["power"] = False
        if self._rain_enabled:
            # Dernière lecture aboutie, pas l'état confirmé : l'anti-rebond
            # laisse ce dernier à « unreachable » pendant les premières lectures.
            flags["rain"] = self._weather_provider.describe().get("shelly_state") is not None

        previous = {k: v for k, v in self._health.items() if k != "checked_at"}
        if flags != previous:
            logger.info(
                "cimier_event=health %s",
                " ".join(f"{k}={str(v).lower()}" for k, v in flags.items()),
            )
            night_journal.append_event("health", **flags)
        self._health = dict(flags, checked_at=datetime.now().isoformat(timespec="seconds"))

    def _log_rain_skip_once(self, reason: str) -> None:
        """Trace, une fois par motif et par épisode, une pluie qui ne commande rien.

        Le 20/08/2026 la veille a vu la pluie, n'a rien fermé et n'a écrit
        aucune ligne : sur le log, « rien à fermer » et « la veille est morte »
        s'écrivaient identiquement, c'est-à-dire pas du tout.
        """
        if self._rain_skip_reason == reason:
            return
        self._rain_skip_reason = reason
        logger.info("cimier_event=rain_close_skipped reason=%s", reason)

    def _rain_watch_tick(self) -> None:
        """Un tour de veille pluie : rafraîchit l'armement, lit, publie, décide."""
        self._refresh_rain_armed_from_config()
        # read_now hors du Protocol : la veille ne tourne que si _rain_enabled (hasattr).
        provider: Any = self._weather_provider
        state = provider.read_now()

        if state != self._last_rain_state:
            logger.info(
                "cimier_event=rain_transition from=%s to=%s armed=%s",
                self._last_rain_state or "unknown",
                state,
                getattr(provider, "armed", False),
            )
            night_journal.append_event(
                "rain", state=state, armed=bool(getattr(provider, "armed", False))
            )
            self._last_rain_state = state
            # Nouvel épisode : la décision à blanc redevient signalable.
            self._rain_would_close_notified = False
            self._rain_skip_reason = None
            # Seul le retour au sec clôt l'épisode : un trou de lecture du
            # capteur (wet → unreachable → wet) ne regare pas la coupole.
            if state == RAIN_DRY:
                self._rain_parked = False
                self._rain_next_close_ts = None

        # On interroge la mesure, pas ``is_safe_to_keep_open()`` : cette
        # dernière est bridée par l'armement (elle répond toujours True quand
        # la protection est désarmée), ce qui rendrait la décision à blanc
        # ci-dessous inatteignable. ``state != wet`` couvre aussi le fail-safe :
        # un capteur injoignable ne ferme jamais.
        if state != RAIN_WET:
            return

        # Mode Drop : une commande écrite pendant le cooldown serait consommée
        # puis jetée. On ne ferme pas — on repassera ici au tour suivant. Le
        # reste à courir est recalculé plutôt que lu dans l'état dérivé : ce
        # dernier n'efface le cooldown que plus loin dans le tick, ce qui
        # coûterait un tour de veille de retard.
        if self._cooldown_end_ts is not None and self._cooldown_end_ts > self._clock():
            self._log_rain_skip_once("cooldown")
            return

        # Il pleut. La seule raison de ne rien faire est un cimier *confirmé*
        # fermé : fermer un cimier déjà fermé ne coûte rien, ne pas fermer
        # coûte le télescope. Terrain 20/08/2026 — le cimier était entrouvert
        # (cycle de fermeture stoppé), donc sans butée active, donc "unknown" ;
        # la garde d'alors exigeait "open" et la protection armée n'a rien fait,
        # en silence. Un état inconnu, une anomalie capteur ou un cimier en
        # mouvement déclenchent désormais la fermeture.
        cimier_state = self._read_cimier_state_now()
        if cimier_state == CIMIER_STATE_CLOSED:
            self._log_rain_skip_once("already_closed")
            return

        if not getattr(provider, "armed", False):
            # Décision à blanc : ce qu'on aurait fait, sans le faire. C'est ce
            # qui permet de valider le déclenchement avant d'armer.
            # Une seule fois par épisode : la veille repasse ici à chaque tour
            # tant qu'il pleut, et le journal enregistre des transitions, pas
            # des échantillons (une averse de 6 h écrirait 2 160 lignes).
            if not self._rain_would_close_notified:
                logger.info("cimier_event=rain_would_close state=%s armed=false", state)
                night_journal.append_event("decision", action="would_close", reason="rain")
                self._rain_would_close_notified = True
            return

        if self._rain_next_close_ts is not None and self._clock() < self._rain_next_close_ts:
            self._log_rain_skip_once("retry_wait")
            return
        self._rain_next_close_ts = (
            self._clock() + self._config.automation.close_retry_interval_minutes * 60
        )
        self._rain_skip_reason = None

        logger.warning(
            "cimier_event=rain_emergency_close state=%s cimier_state=%s", state, cimier_state
        )
        night_journal.append_event("decision", action="close", reason="rain")
        if self._rain_parked:
            # Coupole déjà garée : le manuel reste libre, seul le cimier est relancé.
            self._ipc.write_command({"id": str(uuid.uuid4()), "action": "close"})
        else:
            closer = self._close_session_fn or self._close_session_for_rain
            closer("rain")
            self._rain_parked = True
        if hasattr(provider, "latch"):
            provider.latch()

    # ------------------------------------------------------------------
    # Protection antigel (6.39.0)
    # ------------------------------------------------------------------

    def _antifreeze_cold(self) -> bool:
        t_c = self._temperature_monitor.describe().get("t_c")
        return t_c is not None and t_c <= self._config.antifreeze.threshold_c

    def _antifreeze_tick(self) -> bool:
        """Un créneau antigel, au repos. Rend True si le cimier a bougé.

        Cimier ouvert, froid et case cochée : impulsion vers la fermeture. Au
        créneau suivant, retour jusqu'à la butée d'ouverture, même si le froid
        a cessé entre-temps. Fermé : rien. Si le poids a déjà ramené le cimier
        en butée haute, le créneau du retour sert directement à l'impulsion
        suivante (6.41.5).

        Case décochée pendant le décollement : le retour est abandonné, le
        cimier reste entrouvert. Butées injoignables : l'antigel se suspend
        jusqu'à la prochaine commande normale (terrain 08/12, 6.43.8).
        """
        cfg = self._config.antifreeze
        now = self._clock()
        if self._antifreeze_suspended:
            return False
        if self._antifreeze_next_ts is not None and now < self._antifreeze_next_ts:
            return False
        if self._last_rain_state == RAIN_WET:
            return False  # la pluie a la main
        if getattr(self._scheduler, "close_pending", False):
            return False  # fermeture du matin en attente du parking (nuit du 06/12)
        if self._antifreeze_away:
            self._antifreeze_reload_config()
            if self._read_cimier_state_now() != CIMIER_STATE_OPEN:
                if not cfg.enabled:
                    self._antifreeze_away = False
                    t_c = self._temperature_monitor.describe().get("t_c")
                    logger.info(
                        "cimier_event=antifreeze_return_abandoned reason=disabled t_c=%s", t_c
                    )
                    night_journal.append_event(
                        "antifreeze", action="return_abandoned", reason="disabled", t_c=t_c
                    )
                    return False
                self._antifreeze_move(ACTION_OPEN, None, "return")
                return True
            self._antifreeze_away = False
            t_c = self._temperature_monitor.describe().get("t_c")
            logger.info("cimier_event=antifreeze_fell_back t_c=%s", t_c)
            night_journal.append_event("antifreeze", action="fell_back", t_c=t_c)
        if not self._antifreeze_cold():
            self._antifreeze_would_notified = False
            return False
        # Une évaluation complète (lecture des butées, de config.json) par créneau.
        self._antifreeze_reload_config()
        self._antifreeze_next_ts = now + cfg.interval_s
        if self._read_cimier_state_now() != CIMIER_STATE_OPEN:
            return False
        t_c = self._temperature_monitor.describe().get("t_c")
        if not cfg.enabled:
            if not self._antifreeze_would_notified:
                logger.info("cimier_event=antifreeze_would_pulse t_c=%s armed=false", t_c)
                night_journal.append_event("antifreeze", action="would_pulse", t_c=t_c)
                self._antifreeze_would_notified = True
            return False
        self._antifreeze_move(ACTION_CLOSE, cfg.pulse_s, "pulse")
        return True

    def _antifreeze_reload_config(self) -> None:
        """Relit à chaud la case, ``pulse_s``, ``interval_s`` et ``start_delay_s``."""
        cfg = self._config.antifreeze
        section = self._read_config_section("antifreeze")
        if "enabled" in section and bool(section["enabled"]) != cfg.enabled:
            logger.info(
                "cimier_event=antifreeze_protection_changed from=%s to=%s source=config_hot_reload",
                cfg.enabled,
                bool(section["enabled"]),
            )
            cfg.enabled = bool(section["enabled"])
        for key in ("pulse_s", "interval_s", "start_delay_s"):
            if key not in section:
                continue
            try:
                value = float(section[key])
            except (TypeError, ValueError):
                continue
            if value > 0 and value != getattr(cfg, key):
                logger.info(
                    "cimier_event=antifreeze_setting_changed key=%s from=%s to=%s "
                    "source=config_hot_reload",
                    key,
                    getattr(cfg, key),
                    value,
                )
                setattr(cfg, key, value)

    def _antifreeze_move(self, action: str, max_motor_s: Optional[float], kind: str) -> None:
        """Impulsion (``pulse``) ou retour en butée d'ouverture (``return``)."""
        t_c = self._temperature_monitor.describe().get("t_c")
        cmd_id = "antifreeze-%s-%s" % (kind, uuid.uuid4().hex[:8])
        logger.info("cimier_event=antifreeze_%s id=%s t_c=%s", kind, cmd_id, t_c)
        self._last_action_value = action
        self._last_command_id_value = cmd_id
        self._run_cycle(action, cmd_id, max_motor_s=max_motor_s)
        # Décollé = sur aucune butée après le mouvement. Un retour raté ou
        # stoppé laisse le cimier décollé : on retente au créneau suivant.
        self._antifreeze_away = not (self._last_open_switch or self._last_closed_switch)
        result = self._last_cycle_error or "ok"
        night_journal.append_event("antifreeze", action=kind, result=result, t_c=t_c)
        self._antifreeze_next_ts = self._clock() + self._config.antifreeze.interval_s
        if result in ("switches_unreachable", "precheck_unreachable"):
            # Sans butées, l'antigel ne sait plus où est le cimier : il s'arrête au
            # lieu de retenter toutes les interval_s (56 essais le 08/12).
            self._antifreeze_away = False
            self._antifreeze_suspended = True
            logger.warning("cimier_event=antifreeze_suspended reason=%s t_c=%s", result, t_c)
            night_journal.append_event("antifreeze", action="suspended", reason=result, t_c=t_c)

    def _antifreeze_describe(self) -> Dict[str, Any]:
        """État publié dans ``cimier_status.json`` (cartouche cimier)."""
        cfg = self._config.antifreeze
        active = not self._antifreeze_suspended and (
            self._antifreeze_away
            or (cfg.enabled and self._last_open_switch and self._antifreeze_cold())
        )
        next_in: Optional[float] = None
        if active and self._antifreeze_next_ts is not None:
            next_in = round(max(0.0, self._antifreeze_next_ts - self._clock()), 1)
        return {
            "enabled": cfg.enabled,
            "active": active,
            "away": self._antifreeze_away,
            "threshold_c": cfg.threshold_c,
            "next_move_in_s": next_in,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _install_signal_handlers(self) -> None:
        """Handlers SIGINT/SIGTERM pour arrêt gracieux. Ignore si déjà installé
        ou si on n'est pas dans le main thread (cas tests)."""

        def _handler(signum, frame):  # noqa: ARG001
            logger.info("cimier_event=signal_received signum=%d", signum)
            self.request_stop()

        try:
            signal.signal(signal.SIGINT, _handler)
            signal.signal(signal.SIGTERM, _handler)
        except (ValueError, OSError):
            # Tests : signal handlers ne fonctionnent que dans main thread.
            pass


# ----------------------------------------------------------------------
# Entry-point
# ----------------------------------------------------------------------

# ----------------------------------------------------------------------
# Dev-mode overrides (v6.3.2)
# ----------------------------------------------------------------------
# Activées uniquement quand CIMIER_DEV_MODE=1 (ou autre valeur truthy) dans
# l'environnement. Ne touchent jamais data/config.json sur disque — patch
# en mémoire seulement. Permettent à `start_dev.sh` de lancer
# `cimier_service` contre le simulateur HTTP local (`localhost:8001`)
# au lieu des Shelly réels (cimier.switch_reader.host de data/config.json) sans modifier le template repo.
_DEV_MODE_TRUTHY = {"1", "true", "yes", "on"}


def _is_dev_mode_enabled() -> bool:
    raw = os.environ.get("CIMIER_DEV_MODE", "").strip().lower()
    return raw in _DEV_MODE_TRUTHY


def _apply_dev_mode_overrides(cimier_cfg) -> None:
    """Patche en place la config cimier pour pointer le simulateur dev unifié.

    Le simulateur (`core.hardware.cimier_simulator`) émule sur 127.0.0.1:8001 :
      - les butées Shelly Uni+ (RPC Input.GetStatus id=0 BAS / id=1 HAUT),
      - 3 relais legacy : id=0 → 24V, id=1 → MOT, id=2 → UPDN,
      - le capteur de pluie sur l'entrée id=2 (GET /dev/rain?on=0|1),
      - les voltmètres batteries (id=100) et chargeur (id=101), modifiables
        par GET /dev/voltage?id=<n>&v=<V>,
      - les sondes de température extérieure (id=100) et intérieure (id=101),
        modifiables par GET /dev/temperature?id=<n>&t=<°C>.
    Conventions naturelles côté sim (relais ON = actif) ; les conventions
    terrain potentiellement inversées sont validées au banc, pas en dev.
    Ne touche jamais data/config.json sur disque (patch mémoire seulement).
    """
    cimier_cfg.enabled = True
    cimier_cfg.switch_reader.type = "shelly_uni"
    cimier_cfg.switch_reader.host = "127.0.0.1:8001"
    cimier_cfg.switch_reader.api = "rpc"
    cimier_cfg.switch_reader.open_input_id = 1
    cimier_cfg.switch_reader.closed_input_id = 0
    cimier_cfg.switch_reader.invert = True
    # Capteur de pluie simulé : 3e entrée du Shelly unifié (id=2), basculée
    # par GET /dev/rain?on=1. Désarmé par défaut, comme en production — c'est
    # l'UI qui arme, et on veut exercer le mode observation en priorité.
    cimier_cfg.weather_provider.type = "shelly_rain"
    cimier_cfg.weather_provider.host = "127.0.0.1:8001"
    cimier_cfg.weather_provider.input_id = 2
    cimier_cfg.weather_provider.invert = False
    cimier_cfg.weather_provider.watch_interval_s = 2.0
    cimier_cfg.weather_provider.confirm_reads = 2
    cimier_cfg.power_switch.type = "shelly_gen1"
    cimier_cfg.power_switch.host = "127.0.0.1:8001"
    cimier_cfg.power_switch.switch_id = 0
    # Résistance chauffante simulée : 4e relais legacy du Shelly unifié (id=3).
    cimier_cfg.rain_heater_switch.type = "shelly_gen1"
    cimier_cfg.rain_heater_switch.host = "127.0.0.1:8001"
    cimier_cfg.rain_heater_switch.switch_id = 3
    cimier_cfg.motor_shelly.host_motor = "127.0.0.1:8001"
    cimier_cfg.motor_shelly.host_dir = "127.0.0.1:8001"
    cimier_cfg.motor_shelly.relay_motor = 1
    cimier_cfg.motor_shelly.relay_dir = 2
    cimier_cfg.motor_shelly.api = "legacy"
    cimier_cfg.motor_shelly.motor_on_relay_state = True
    cimier_cfg.motor_shelly.open_dir_state = True
    cimier_cfg.motor_shelly.timer_safety_sec = 0.0
    # Voltmètres simulés (6.31.0) : id 100 batteries, id 101 chargeur.
    cimier_cfg.voltages.battery_host = "127.0.0.1:8001"
    cimier_cfg.voltages.battery_id = 100
    cimier_cfg.voltages.charger_host = "127.0.0.1:8001"
    cimier_cfg.voltages.charger_id = 101
    # Sonde de température simulée (6.35.0) : GET /dev/temperature?id=100&t=-2.
    cimier_cfg.temperature.host = "127.0.0.1:8001"
    cimier_cfg.temperature.sensor_id = 100
    # Sonde intérieure simulée (6.36.0) : id 101 du même Shelly simulé.
    cimier_cfg.temperature.indoor_host = "127.0.0.1:8001"
    cimier_cfg.temperature.indoor_sensor_id = 101


def _build_service_from_config(config_path=None) -> CimierService:
    """Construit un service depuis le config.json local (entry-point réel)."""
    cfg = load_config(config_path) if config_path else ConfigLoader().load()
    if _is_dev_mode_enabled():
        _apply_dev_mode_overrides(cfg.cimier)
        logger.info(
            "cimier_dev_mode=on switch_reader=%s power=%s",
            cfg.cimier.switch_reader.host,
            cfg.cimier.power_switch.host,
        )
    power_switch = make_power_switch(cfg.cimier.power_switch)
    switch_reader = make_switch_reader(cfg.cimier.switch_reader)
    weather_provider = make_weather_provider(cfg.cimier.weather_provider)
    rain_heater_switch = make_power_switch(cfg.cimier.rain_heater_switch)
    return CimierService(
        cimier_config=cfg.cimier,
        power_switch=power_switch,
        switch_reader=switch_reader,
        weather_provider=weather_provider,
        rain_heater_switch=rain_heater_switch,
        site_config=cfg.site,
        config_path=config_path,
        scheduler_state_file=SCHEDULER_STATE_FILE,
        alert_file=ALERT_FILE,
        cycle_poll_interval_s=cfg.cimier.cycle_poll_interval_s,
    )


def _build_log_handlers() -> list:
    """Handlers de log du service : stdout, plus un fichier hors dev-mode.

    En dev, `start_dev.sh` redirige déjà stdout vers
    `logs/cimier/cimier_service.log` ; y ajouter un FileHandler écrirait chaque
    ligne deux fois dans le même fichier. En prod (systemd), stdout part dans
    journald et le fichier est la seule trace récupérable sans SSH.

    Les logs d'avant la 6.22, restés à la racine de `logs/`, sont d'abord rangés
    dans `logs/cimier/` (en dev aussi). Un `logs/` non écrivable n'empêche
    jamais le démarrage : on perd la trace, pas la protection pluie.
    """
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    ranger_anciens_logs([LOG_FILE_NAME, LOG_FILE_NAME + ".*"], LOG_SUBDIR)
    if _is_dev_mode_enabled():
        return handlers
    try:
        handlers.append(
            RotatingFileHandler(
                logs_subdir(LOG_SUBDIR) / LOG_FILE_NAME,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
        )
    except OSError as exc:
        logger.warning("cimier_event=log_file_unavailable subdir=%s exc=%s", LOG_SUBDIR, exc)
    return handlers


def main() -> int:
    """Entry-point CLI : `python -m services.cimier_service`."""
    # Chantier A : garantir un config.json valide + publier le rapport.
    from core.config.config_resilience import ensure_config_ready
    from core.config.config_status_writer import write_config_status

    write_config_status(ensure_config_ready(force=True))
    night_journal.ranger_ancien_journal()
    night_journal.purge_old()

    # Niveau DEBUG si verbose_logging (ou dev mode) : sans ça, les lignes
    # `logger.debug` du poll (poll_status open/closed_switch) restent filtrées
    # par le niveau INFO — verbose_logging était de fait inopérant.
    verbose = False
    try:
        verbose = bool(ConfigLoader().load().cimier.verbose_logging) or _is_dev_mode_enabled()
    except Exception:  # noqa: BLE001 — défaut sûr si config illisible au boot
        verbose = _is_dev_mode_enabled()
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=_build_log_handlers(),
    )
    service = _build_service_from_config()
    service.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
