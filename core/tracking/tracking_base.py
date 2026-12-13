"""
Déclarations communes à `TrackingSession` et à ses mixins, pour le typage.

Les mixins lisent des attributs posés par `TrackingSession.__init__` ou par
un autre mixin, et s'appellent entre eux. Cette base les déclare une seule fois
pour mypy : annotations sans valeur et méthodes sous `TYPE_CHECKING`, elle
n'ajoute rien à l'exécution (ni attribut, ni méthode, ni effet sur `hasattr`).
"""

from __future__ import annotations

import logging
from collections import deque
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Optional, Tuple

if TYPE_CHECKING:
    from core.observatoire import AstronomicalCalculations
    from core.tracking.abaque_manager import AbaqueManager


class TrackingSessionBase:
    """Attributs et méthodes partagés entre `TrackingSession` et ses mixins."""

    # Posés par TrackingSession.__init__
    logger: logging.Logger
    moteur: Any  # MoteurRP2040 | MoteurSimule | None, affiné au palier strict
    calc: AstronomicalCalculations
    seuil: float
    goto_callback: Optional[Callable[..., Any]]
    abaque_manager: AbaqueManager
    running: bool
    encoder_available: bool

    # Posés par TrackingStateMixin
    ra_deg: Optional[float]
    dec_deg: Optional[float]
    max_failed_feedback: int
    total_corrections: int
    total_movement: float
    correction_history: deque
    drift_tracking: dict
    steps_correction_factor: float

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
        ) -> Tuple[float, dict]: ...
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
