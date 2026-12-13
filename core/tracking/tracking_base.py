"""
Déclarations communes à `TrackingSession` et à ses mixins, pour le typage.

Les mixins lisent des attributs posés par `TrackingSession.__init__` ou par
un autre mixin, et s'appellent entre eux. Cette base les déclare une seule fois
pour mypy : annotations sans valeur et méthodes sous `TYPE_CHECKING`, elle
n'ajoute rien à l'exécution (ni attribut, ni méthode, ni effet sur `hasattr`).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Deque, Dict, Optional, Tuple

if TYPE_CHECKING:
    from core.observatoire import AstronomicalCalculations
    from core.tracking.abaque_manager import AbaqueManager


class TrackingSessionBase:
    """Attributs et méthodes partagés entre `TrackingSession` et ses mixins."""

    # Posés par TrackingSession.__init__
    logger: logging.Logger
    moteur: Any  # MoteurRP2040 | MoteurSimule | None : pas d'interface commune déclarée
    calc: AstronomicalCalculations
    seuil: float
    goto_callback: Optional[Callable[..., Any]]
    abaque_manager: AbaqueManager
    running: bool
    encoder_available: bool
    next_correction_time: Optional[datetime]

    # Posés par TrackingStateMixin (None jusqu'au démarrage du suivi)
    objet: Optional[str]
    is_planet: bool
    ra_deg: Optional[float]
    dec_deg: Optional[float]
    azimut_initial: Optional[float]
    altitude_initiale: Optional[float]
    angle_horaire_initial: Optional[float]
    max_failed_feedback: int
    total_corrections: int
    total_movement: float
    correction_history: Deque[float]
    drift_tracking: Dict[str, Any]
    steps_correction_factor: float
    _cached_position_cible: Optional[float]
    _position_cible_history: Deque[float]
    _last_position_log_time: Optional[float]
    _mode_time_last_mode: Optional[str]
    _mode_time_last_time: Optional[float]

    # Posés par TrackingGotoMixin
    encoder_offset: float
    position_relative: float

    # Constante de TrackingCorrectionsMixin, lue par TrackingGotoMixin
    MAX_OFFSET_ABSORBE_DEG: float

    if TYPE_CHECKING:
        # TrackingSession
        def _calculate_current_coords(self, now: datetime) -> Tuple[float, float]: ...
        def _calculate_target_position(
            self, azimut_objet: float, altitude_objet: float
        ) -> Tuple[float, Dict[str, Any]]: ...
        def _check_session_milestone(self) -> None: ...
        def stop(self) -> None: ...

        # TrackingStateMixin
        def _log_goto(
            self, start_position: float, target_position: float, delta: float, reason: str
        ) -> None: ...
        def _log_position_sample(
            self, azimut: float, altitude: float, dome_position: float, mode: str
        ) -> None: ...
        def _track_correction_direction(self, correction_deg: float) -> None: ...
        def _update_mode_time(self, current_mode: str) -> None: ...

        # TrackingCorrectionsMixin
        def _resync_encoder_offset(self, position_cible_logique: float) -> None: ...

        # TrackingMeridianAnticipationMixin
        def _maybe_rescan_anticipation(self, now_utc: datetime) -> None: ...
        def _should_execute_anticipatory_slew(self, now_utc: datetime) -> bool: ...
        def _execute_anticipatory_slew(self) -> None: ...
