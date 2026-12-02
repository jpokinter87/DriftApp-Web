"""Sonde de température extérieure et indicateur de gel (6.35.0), sonde intérieure (6.36.0).

Lue par ``cimier_service`` au repos, toutes les ``read_interval_s``, via
``Temperature.GetStatus`` sur le Shelly Plus Uni du capteur de pluie (toujours
sous tension). La zone (``normal`` / ``vigilance`` / ``frost``) est calculée ici,
une seule fois, et publiée telle quelle au dashboard.

Journal de nuit : un relevé toutes les ``journal_interval_s``, plus une ligne
immédiate quand la zone change (sonde muette comprise) ou quand la sonde
intérieure apparaît / disparaît. La sonde intérieure, sur le Uni+ des butées,
n'est alimentée que coupole sous tension et n'a aucun rôle opérationnel : elle
ne compte pas dans la zone. Ne lève jamais : une lecture ratée est publiée comme
telle.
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
        self._indoor: Dict[str, Any] = {"t_c": None, "read_at": None, "error": ""}
        self._last_read: Optional[float] = None
        self._last_journal: Optional[float] = None

    @property
    def enabled(self) -> bool:
        return bool(self._cfg.host or self._cfg.indoor_host)

    def _read(self, host: str, sensor_id: int) -> "tuple[Optional[float], str]":
        if not host:
            return None, ""
        try:
            return round(self._reader(host, sensor_id, self._cfg.timeout_s), 1), ""
        except ShellyRpcError as exc:
            return None, str(exc)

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
        indoor_before = self._indoor["t_c"] is not None
        read_at = datetime.now().isoformat(timespec="seconds")
        celsius, error = self._read(self._cfg.host, self._cfg.sensor_id)
        zone = self._zone(celsius)
        self._reading = {"t_c": celsius, "zone": zone, "read_at": read_at, "error": error}
        indoor_c, indoor_error = self._read(self._cfg.indoor_host, self._cfg.indoor_sensor_id)
        self._indoor = {"t_c": indoor_c, "read_at": read_at, "error": indoor_error}

        if self._last_journal is None:
            reason = "start"
        elif zone != zone_before or (indoor_c is not None) != indoor_before:
            reason = "change"
        elif now_mono - self._last_journal >= self._cfg.journal_interval_s:
            reason = "periodic"
        else:
            return
        self._last_journal = now_mono
        fields: Dict[str, Any] = {"t_c": celsius, "zone": zone}
        if self._cfg.indoor_host:
            fields["indoor_t_c"] = indoor_c
        logger.info(
            "cimier_event=temperature %s reason=%s",
            " ".join(f"{k}={v}" for k, v in fields.items()),
            reason,
        )
        self._journal("temperature", **fields, reason=reason)

    def describe(self) -> Dict[str, Any]:
        """Dernières mesures, zone et seuils, pour ``cimier_status.json``."""
        payload = dict(self._reading)
        if self._cfg.indoor_host:
            payload["indoor"] = dict(self._indoor)
        payload["vigilance_c"] = self._cfg.vigilance_c
        payload["frost_c"] = self._cfg.frost_c
        return payload
