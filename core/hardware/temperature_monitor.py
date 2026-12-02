"""Sonde de température extérieure et indicateur de gel (6.35.0).

Lue par ``cimier_service`` au repos, toutes les ``read_interval_s``, via
``Temperature.GetStatus`` sur le Shelly Plus Uni du capteur de pluie (toujours
sous tension). La zone (``normal`` / ``vigilance`` / ``frost``) est calculée ici,
une seule fois, et publiée telle quelle au dashboard.

Journal de nuit : un relevé toutes les ``journal_interval_s``, plus une ligne
immédiate quand la zone change (sonde muette comprise). Ne lève jamais : une
lecture ratée est publiée comme telle.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from core.config.config_loader import TemperatureConfig
from core.hardware.shelly_rpc import ShellyRpcError, read_temperature

logger = logging.getLogger(__name__)


class TemperatureMonitor:
    def __init__(
        self,
        cfg: TemperatureConfig,
        reader: Optional[Callable[[str, int, float], float]] = None,
        journal: Optional[Callable[..., Any]] = None,
    ) -> None:
        if journal is None:
            from services import night_journal

            journal = night_journal.append_event
        self._cfg = cfg
        self._reader = reader or read_temperature
        self._journal = journal
        self._reading: Dict[str, Any] = {"t_c": None, "zone": None, "read_at": None, "error": ""}
        self._last_read: Optional[float] = None
        self._last_journal: Optional[float] = None

    @property
    def enabled(self) -> bool:
        return bool(self._cfg.host)

    def _zone(self, celsius: Optional[float]) -> Optional[str]:
        if celsius is None:
            return None
        if celsius <= self._cfg.frost_c:
            return "frost"
        if celsius <= self._cfg.vigilance_c:
            return "vigilance"
        return "normal"

    def tick(self, now_mono: float) -> None:
        """Lit la sonde si l'intervalle est écoulé, journalise si besoin."""
        if not self.enabled:
            return
        if self._last_read is not None and now_mono - self._last_read < self._cfg.read_interval_s:
            return
        self._last_read = now_mono
        zone_before = self._reading["zone"]
        try:
            celsius: Optional[float] = round(
                self._reader(self._cfg.host, self._cfg.sensor_id, self._cfg.timeout_s), 1
            )
            error = ""
        except ShellyRpcError as exc:
            celsius, error = None, str(exc)
        zone = self._zone(celsius)
        self._reading = {
            "t_c": celsius,
            "zone": zone,
            "read_at": datetime.now().isoformat(timespec="seconds"),
            "error": error,
        }

        if self._last_journal is None:
            reason = "start"
        elif zone != zone_before:
            reason = "change"
        elif now_mono - self._last_journal >= self._cfg.journal_interval_s:
            reason = "periodic"
        else:
            return
        self._last_journal = now_mono
        logger.info("cimier_event=temperature t_c=%s zone=%s reason=%s", celsius, zone, reason)
        self._journal("temperature", t_c=celsius, zone=zone, reason=reason)

    def describe(self) -> Dict[str, Any]:
        """Dernière mesure, zone et seuils, pour ``cimier_status.json``."""
        payload = dict(self._reading)
        payload["vigilance_c"] = self._cfg.vigilance_c
        payload["frost_c"] = self._cfg.frost_c
        return payload
