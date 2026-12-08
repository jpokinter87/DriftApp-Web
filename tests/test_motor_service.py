"""
Tests pour le module Motor Service.

Ce module teste le service principal de controle moteur:
- Dispatch via process_command (if/elif)
- Handler delegation
- Error handling

Note: Ces tests necessitent astropy (via core.tracking.tracker).
Ils sont automatiquement ignores si astropy n'est pas installe.
"""

import json
import logging
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

# Skip ce module si astropy n'est pas installe
pytest.importorskip("astropy", reason="astropy requis pour les tests motor_service")

pytestmark = pytest.mark.slow


# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def mock_hardware_info():
    """Hardware info dict for simulation mode."""
    return {
        "raspberry_pi": False,
        "rpi_model": None,
        "gpio": False,
        "gpio_error": "Non teste",
        "encoder_daemon": False,
        "encoder_error": "Non teste",
        "encoder_position": None,
        "daemon_process": False,
        "motor": False,
        "motor_error": "Non teste",
        "spi_available": False,
        "spi_devices": [],
        "platform": "Linux-test",
        "machine": "x86_64",
        "system": "Linux",
    }


@pytest.fixture
def motor_service(mock_hardware_info, tmp_path):
    """
    Cree un MotorService en mode simulation avec la vraie config.

    Utilise des fichiers temporaires pour l'IPC.
    """
    with (
        patch(
            "services.motor_service.HardwareDetector.detect_hardware",
            return_value=(False, mock_hardware_info),
        ),
        patch(
            "services.motor_service.HardwareDetector.get_hardware_summary",
            return_value="Test Hardware Summary",
        ),
        patch("services.ipc_manager.COMMAND_FILE", tmp_path / "command.json"),
        patch("services.ipc_manager.STATUS_FILE", tmp_path / "status.json"),
        patch("services.ipc_manager.ENCODER_FILE", tmp_path / "encoder.json"),
    ):
        from services.motor_service import MotorService

        return MotorService()


# =============================================================================
# TESTS PROCESS COMMAND DISPATCH
# =============================================================================


class TestProcessCommand:
    """Tests pour la methode process_command dispatch."""

    def test_process_command_goto(self, motor_service):
        """process_command handles GOTO correctly."""
        with patch.object(motor_service.goto_handler, "execute") as mock_execute:
            mock_execute.return_value = {"status": "idle", "position": 90.0}
            motor_service.process_command({"command": "goto", "angle": 90.0})
            mock_execute.assert_called_once()
            assert mock_execute.call_args[0][0] == 90.0

    def test_process_command_goto_with_speed(self, motor_service):
        """process_command passes speed to GOTO handler."""
        with patch.object(motor_service.goto_handler, "execute") as mock_execute:
            mock_execute.return_value = {"status": "idle", "position": 90.0}
            motor_service.process_command({"command": "goto", "angle": 90.0, "speed": 0.001})
            mock_execute.assert_called_once()
            assert mock_execute.call_args[0][0] == 90.0
            assert mock_execute.call_args[0][2] == 0.001

    def test_process_command_goto_stops_active_tracking_first(self, motor_service):
        """Un GOTO prend la main sur la coupole: le suivi en cours est arrete avant.

        Un GOTO est toujours un repositionnement absolu decide ailleurs que par la
        boucle de suivi (commande manuelle, ou parking de fin de session). Laisser
        le suivi actif le fait reprendre la main juste apres, avec une position
        interne devenue fausse (bug terrain parking 08-09/08/2026).
        """
        motor_service.tracking_handler.active = True
        calls = []
        with (
            patch.object(
                motor_service.tracking_handler,
                "stop",
                side_effect=lambda status: calls.append("tracking_stop"),
            ),
            patch.object(
                motor_service.goto_handler,
                "execute",
                side_effect=lambda *a, **kw: (calls.append("goto"), {"status": "idle"})[1],
            ),
        ):
            motor_service.process_command({"command": "goto", "angle": 45.0})

        assert calls == ["tracking_stop", "goto"]

    def test_process_command_goto_leaves_tracking_alone_when_idle(self, motor_service):
        """Aucun suivi actif: le GOTO ne declenche pas d'arret superflu."""
        motor_service.tracking_handler.active = False
        with (
            patch.object(motor_service.tracking_handler, "stop") as mock_stop,
            patch.object(motor_service.goto_handler, "execute", return_value={"status": "idle"}),
        ):
            motor_service.process_command({"command": "goto", "angle": 45.0})

        mock_stop.assert_not_called()

    def test_process_command_jog(self, motor_service):
        """process_command handles JOG correctly."""
        with patch.object(motor_service.jog_handler, "execute") as mock_execute:
            mock_execute.return_value = {"status": "idle", "position": 10.0}
            motor_service.process_command({"command": "jog", "delta": 10.0})
            mock_execute.assert_called_once()
            assert mock_execute.call_args[0][0] == 10.0

    def test_process_command_stop(self, motor_service):
        """process_command handles STOP correctly."""
        with (
            patch.object(motor_service.continuous_handler, "stop"),
            patch.object(motor_service.moteur, "request_stop"),
        ):
            motor_service.process_command({"command": "stop"})
            assert motor_service.current_status["status"] == "idle"

    def test_process_command_type_alternative_key(self, motor_service):
        """process_command supports 'type' as alternative to 'command' key."""
        motor_service.process_command({"type": "status"})  # Should not raise

    def test_process_command_clears_after(self, motor_service):
        """process_command clears the command after processing."""
        with patch.object(motor_service.ipc, "clear_command") as mock_clear:
            motor_service.process_command({"command": "status"})
            mock_clear.assert_called_once()

    def test_unknown_command_logs_warning(self, motor_service, caplog):
        """Verify unknown commands are handled gracefully with warning."""
        with caplog.at_level(logging.WARNING):
            motor_service.process_command({"command": "unknown_command_xyz"})
        assert "ipc_command | type=unknown_command_xyz error=unknown_command" in caplog.text

    def test_invalid_command_missing_type(self, motor_service, caplog):
        """Verify commands without type are logged as invalid."""
        with caplog.at_level(logging.WARNING):
            motor_service.process_command({"angle": 90})
        assert "Commande invalide" in caplog.text

    def test_empty_command_handled(self, motor_service, caplog):
        """Verify empty commands are handled gracefully."""
        with caplog.at_level(logging.WARNING):
            motor_service.process_command({})
        assert "Commande invalide" in caplog.text


# =============================================================================
# TESTS HANDLER DELEGATION
# =============================================================================


class TestHandlerDelegation:
    """Tests pour la délégation aux handlers via process_command."""

    def test_continuous_stops_tracking_first(self, motor_service):
        """continuous stops tracking if active before starting."""
        motor_service.tracking_handler.active = True

        with (
            patch.object(motor_service, "handle_stop") as mock_stop,
            patch.object(motor_service.continuous_handler, "start"),
        ):
            motor_service.process_command({"command": "continuous", "direction": "cw"})
            mock_stop.assert_called_once()

    # Audit croisé 29/11, constat M8.
    def test_jog_pendant_le_suivi_arrete_le_suivi(self, motor_service):
        """Comme GOTO et continu : sinon le suivi continuait en douce, l'UI
        affichant « Inactif » (le JOG écrit status=idle)."""
        motor_service.tracking_handler.active = True
        with (
            patch.object(motor_service.tracking_handler, "stop") as mock_stop,
            patch.object(motor_service.jog_handler, "execute", return_value={"status": "idle"}),
        ):
            motor_service.process_command({"command": "jog", "delta": 1.0})
        mock_stop.assert_called_once()

    @pytest.mark.parametrize(
        "commande",
        [
            {"command": "goto", "angle": 90.0},
            {"command": "jog", "delta": 1.0},
            {"command": "tracking_start", "object": "M31"},
            {"command": "calibrate"},
        ],
        ids=lambda c: c["command"],
    )
    def test_mouvement_continu_arrete_avant_une_autre_commande(self, motor_service, commande):
        """Deux mouvements à la fois : le thread continu et la nouvelle commande."""
        with (
            patch.object(motor_service.continuous_handler, "stop") as mock_stop,
            patch.object(motor_service.goto_handler, "execute", return_value={}),
            patch.object(motor_service.jog_handler, "execute", return_value={}),
            patch.object(motor_service.tracking_handler, "start"),
            patch.object(motor_service, "_execute_calibration_routine"),
        ):
            motor_service.process_command(commande)
        mock_stop.assert_called()

    def test_tracking_start_with_name(self, motor_service):
        """tracking_start starts tracking with object name."""
        with patch.object(motor_service.tracking_handler, "start") as mock_start:
            motor_service.process_command(
                {"command": "tracking_start", "object": "M31", "skip_goto": True}
            )
            mock_start.assert_called_once()
            call_args = mock_start.call_args
            assert call_args[0][0] == "M31"
            assert call_args[1]["skip_goto"] is True

    def test_tracking_start_with_coords(self, motor_service):
        """tracking_start transmet les coordonnées manuelles au handler."""
        with patch.object(motor_service.tracking_handler, "start") as mock_start:
            motor_service.process_command(
                {
                    "command": "tracking_start",
                    "object": "Cible",
                    "ra_deg": 83.82,
                    "dec_deg": -5.39,
                }
            )
            assert mock_start.call_args[1]["coords"] == (83.82, -5.39)

    def test_tracking_start_without_coords(self, motor_service):
        """Sans coordonnées, coords=None (recherche catalogue inchangée)."""
        with patch.object(motor_service.tracking_handler, "start") as mock_start:
            motor_service.process_command({"command": "tracking_start", "object": "M31"})
            assert mock_start.call_args[1]["coords"] is None

    def test_tracking_start_alternative_key(self, motor_service):
        """tracking_start supports 'name' as alternative to 'object'."""
        with patch.object(motor_service.tracking_handler, "start") as mock_start:
            motor_service.process_command({"command": "tracking_start", "name": "NGC 3079"})
            call_args = mock_start.call_args
            assert call_args[0][0] == "NGC 3079"

    def test_tracking_start_no_name_warns(self, motor_service, caplog):
        """tracking_start warns if no object name provided."""
        with caplog.at_level(logging.WARNING):
            motor_service.process_command({"command": "tracking_start"})
        assert "ipc_command | type=tracking_start error=missing_object" in caplog.text

    def test_tracking_stop_delegates(self, motor_service):
        """tracking_stop delegates to tracking_handler.stop."""
        with patch.object(motor_service.tracking_handler, "stop") as mock_stop:
            motor_service.process_command({"command": "tracking_stop"})
            mock_stop.assert_called_once()

    def test_status_is_noop(self, motor_service):
        """status command is a no-op."""
        motor_service.process_command({"command": "status"})  # Should not raise


# =============================================================================
# TESTS HANDLE_STOP
# =============================================================================


class TestSharedFeedbackController:
    """Le suivi (corrections, GOTO initial) passe par moteur.rotation_avec_feedback :
    il doit utiliser le contrôleur que le veilleur STOP arrête, sinon un STOP
    pendant une correction relance la boucle jusqu'à 10 fois."""

    def test_moteur_uses_service_controller(self, motor_service):
        assert motor_service.moteur.get_feedback_controller() is motor_service.feedback_controller


class TestTrackingLogRotation:
    """motor_service tourne en __main__ : la rotation de log doit être celle de
    ce module-là, pas d'un second import de services.motor_service (qui créait
    un log vide et laissait le handler d'origine attaché)."""

    def test_tracking_handler_uses_rotation_of_service_module(self, motor_service):
        import sys

        module = sys.modules[type(motor_service).__module__]
        assert motor_service.tracking_handler.rotate_log is module.rotate_log_for_tracking


class TestHandleStop:
    """Tests pour handle_stop() public method."""

    def test_handle_stop_sets_idle(self, motor_service):
        """handle_stop() sets status to idle."""
        motor_service.handle_stop()
        assert motor_service.current_status["status"] == "idle"

    def test_handle_stop_stops_continuous(self, motor_service):
        """handle_stop() stops continuous handler."""
        with patch.object(motor_service.continuous_handler, "stop") as mock_cont:
            motor_service.handle_stop()
            mock_cont.assert_called_once()

    def test_handle_stop_clears_tracking_object(self, motor_service):
        """handle_stop() clears tracking_object."""
        motor_service.current_status["tracking_object"] = "M42"
        motor_service.handle_stop()
        assert motor_service.current_status["tracking_object"] is None


# =============================================================================
# TESTS BOOT CALIBRATION INTEGRATION (v6.4 Phase 2)
# =============================================================================


class TestBootCalibrationIntegration:
    """v6.4 Phase 2 : intégration routine boot dans MotorService."""

    def test_initial_calibration_state_unknown(self, motor_service):
        """Avant la routine, calibration[status]=='unknown'."""
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "unknown"
        assert cal["last_calibration_at"] is None
        assert cal["method"] is None
        assert cal["error_msg"] is None

    def test_run_invokes_boot_calibration_in_simulation(self, motor_service):
        """En simulation, la routine retourne 'simulated' immédiatement."""
        motor_service._run_boot_calibration()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "simulated"
        assert cal["method"] == "skipped_simulation"
        assert motor_service.current_status["status"] == "idle"

    def test_run_boot_calibration_handles_routine_exception(self, motor_service):
        """Une exception non gérée → status=degraded + error_msg renseigné."""
        from core.hardware.calibration_routine import CalibrationRoutine

        with patch.object(CalibrationRoutine, "run", side_effect=RuntimeError("boom")):
            motor_service._run_boot_calibration()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "degraded"
        assert cal["method"] == "exception"
        assert "unexpected_exception" in (cal["error_msg"] or "")
        assert "boom" in (cal["error_msg"] or "")
        assert motor_service.current_status["status"] == "idle"

    def test_run_boot_calibration_idle_after_completion(self, motor_service):
        """Après la routine, current_status['status'] == 'idle'."""
        motor_service._run_boot_calibration()
        assert motor_service.current_status["status"] == "idle"

    def test_run_boot_calibration_propagates_ok_result(self, motor_service):
        """Routine retournant 'ok' → champs calibration propagés correctement."""
        from core.hardware.calibration_routine import CalibrationResult, CalibrationRoutine

        ok_result = CalibrationResult(
            status="ok",
            method="sweep",
            last_calibration_at="2026-05-04T12:00:00+00:00",
            duration_sec=1.5,
        )
        with patch.object(CalibrationRoutine, "run", return_value=ok_result):
            motor_service._run_boot_calibration()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "ok"
        assert cal["method"] == "sweep"
        assert cal["last_calibration_at"] == "2026-05-04T12:00:00+00:00"
        assert cal["duration_sec"] == 1.5
        assert motor_service.current_status["status"] == "idle"


class TestParkCommand:
    """Parking : GOTO puis passage sur le capteur 45° (terrain 08/12 : GOTO 45°
    arrêté à 43° réels après 1,6° de dérive de l'encodeur, hors zone de charge)."""

    def _park(
        self, motor_service, *, angle=45.0, calib=("t0", "t0"), goto_status="idle", stopped=False
    ):
        from unittest.mock import MagicMock

        def _goto(a, status, speed):
            status["status"] = goto_status
            motor_service.moteur.stop_requested = stopped
            return status

        reads = iter(calib)
        with (
            patch.object(motor_service.goto_handler, "execute", side_effect=_goto) as goto,
            patch.object(
                motor_service.daemon_reader,
                "read_status",
                side_effect=lambda: {"last_calibration_at": next(reads)},
            ),
            patch.object(
                motor_service, "_execute_calibration_routine", new=MagicMock()
            ) as calib_mock,
        ):
            motor_service.process_command({"command": "park", "angle": angle})
        return goto, calib_mock

    def test_park_goes_to_target_then_sweeps_the_switch(self, motor_service):
        goto, calib = self._park(motor_service)
        assert goto.call_args[0][0] == 45.0
        calib.assert_called_once_with(trigger_label="parking_calibration")

    def test_no_sweep_when_switch_crossed_during_goto(self, motor_service):
        _, calib = self._park(motor_service, calib=("t0", "t1"))
        calib.assert_not_called()

    def test_no_sweep_after_stop(self, motor_service):
        _, calib = self._park(motor_service, stopped=True)
        calib.assert_not_called()

    def test_no_sweep_after_failed_goto(self, motor_service):
        _, calib = self._park(motor_service, goto_status="error")
        calib.assert_not_called()

    def test_no_sweep_when_parking_elsewhere(self, motor_service):
        _, calib = self._park(motor_service, angle=180.0)
        calib.assert_not_called()

    def test_park_stops_tracking_first(self, motor_service):
        from unittest.mock import MagicMock

        motor_service.tracking_handler.active = True
        with patch.object(motor_service.tracking_handler, "stop", new=MagicMock()) as stop:
            self._park(motor_service)
        stop.assert_called_once()


class TestManualCalibrationCommand:
    """v6.4 Phase 3 Plan 01 : déclenchement manuel via process_command(cmd_type='calibrate')."""

    def test_process_command_calibrate_dispatches_routine(self, motor_service):
        """process_command('calibrate') invoque _execute_calibration_routine(manual)."""
        from unittest.mock import MagicMock

        with (
            patch.object(
                motor_service, "_execute_calibration_routine", new=MagicMock()
            ) as mock_exec,
            patch.object(motor_service.ipc, "clear_command") as mock_clear,
        ):
            motor_service.process_command({"command": "calibrate", "id": "test-1"})
            mock_exec.assert_called_once_with(trigger_label="manual_calibration")
            mock_clear.assert_called_once()

    def test_calibrate_refused_while_tracking(self, motor_service):
        """Le balayage déplacerait la coupole sous le suivi puis publierait idle
        alors que les corrections continuent (même refus que calibrate_force)."""
        from unittest.mock import MagicMock

        motor_service.tracking_handler.active = True
        with patch.object(
            motor_service, "_execute_calibration_routine", new=MagicMock()
        ) as mock_exec:
            motor_service.process_command({"command": "calibrate", "id": "test-2"})
        mock_exec.assert_not_called()

    def test_calibrate_publishes_calibrating_then_idle(self, motor_service):
        """Cycle de statuts : calibrating + running pendant, idle + ok après."""
        import copy
        from core.hardware.calibration_routine import CalibrationResult, CalibrationRoutine

        snapshots = []

        def snapshot_status(_=None):
            snapshots.append(copy.deepcopy(motor_service.current_status))

        ok_result = CalibrationResult(
            status="ok",
            method="sweep",
            last_calibration_at="2026-05-05T12:00:00+00:00",
            duration_sec=12.3,
        )
        with (
            patch.object(CalibrationRoutine, "run", return_value=ok_result),
            patch.object(motor_service, "_write_status", side_effect=snapshot_status),
        ):
            motor_service.process_command({"command": "calibrate"})

        running_seen = any(
            s.get("status") == "calibrating" and s["calibration"].get("status") == "running"
            for s in snapshots
        )
        assert running_seen, "Aucun snapshot avec status=calibrating + calibration.status=running"
        final = snapshots[-1]
        assert final["status"] == "idle"
        assert final["calibration"]["status"] == "ok"
        assert final["calibration"]["method"] == "sweep"

    def test_calibrate_propagates_calibration_subdict(self, motor_service):
        """Les 5 clés du CalibrationResult sont copiées dans current_status['calibration']."""
        from core.hardware.calibration_routine import CalibrationResult, CalibrationRoutine

        result = CalibrationResult(
            status="ok",
            method="sweep",
            last_calibration_at="2026-05-05T12:00:00+00:00",
            duration_sec=42.0,
            error_msg=None,
        )
        with patch.object(CalibrationRoutine, "run", return_value=result):
            motor_service.process_command({"command": "calibrate"})
        cal = motor_service.current_status["calibration"]
        assert cal == {
            "status": "ok",
            "method": "sweep",
            "last_calibration_at": "2026-05-05T12:00:00+00:00",
            "duration_sec": 42.0,
            "error_msg": None,
        }

    def test_calibrate_handles_routine_exception_gracefully(self, motor_service):
        """Exception non gérée dans la routine → degraded + idle, pas de propagation."""
        from core.hardware.calibration_routine import CalibrationRoutine

        with patch.object(CalibrationRoutine, "run", side_effect=RuntimeError("encoder dead")):
            motor_service.process_command({"command": "calibrate"})  # ne doit pas raise
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "degraded"
        assert cal["method"] == "exception"
        assert "encoder dead" in (cal["error_msg"] or "")
        assert motor_service.current_status["status"] == "idle"


class TestLiveRecalibration:
    """v6.7.1 : recalage live au franchissement manuel du microswitch 45°.

    Le daemon encodeur republie `last_calibration_at` à chaque front du switch.
    `_check_live_recalibration` lève l'état « calibration requise » sans imposer
    un sweep, en s'appuyant sur le changement de ce timestamp.
    """

    def _set_calib_status(self, motor_service, status):
        motor_service.current_status["calibration"] = {
            "status": status,
            "method": "sweep" if status != "unknown" else None,
            "last_calibration_at": None,
            "error_msg": "boom" if status in ("degraded", "exception") else None,
            "duration_sec": None,
        }

    def test_flips_degraded_to_ok_on_new_timestamp(self, motor_service):
        """Switch franchi (timestamp change) alors que dégradé → status ok / live_switch."""
        self._set_calib_status(motor_service, "degraded")
        motor_service._last_seen_calibration_at = "2026-06-14T20:00:00+00:00"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "2026-06-14T20:05:00+00:00"},
        ):
            motor_service._check_live_recalibration()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "ok"
        assert cal["method"] == "live_switch"
        assert cal["last_calibration_at"] == "2026-06-14T20:05:00+00:00"
        assert cal["error_msg"] is None
        assert motor_service._last_seen_calibration_at == "2026-06-14T20:05:00+00:00"

    def test_unknown_also_flips_to_ok(self, motor_service):
        """Même comportement depuis l'état 'unknown'."""
        self._set_calib_status(motor_service, "unknown")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T2"},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "ok"

    def test_no_change_is_noop(self, motor_service):
        """Timestamp identique → aucun changement de statut."""
        self._set_calib_status(motor_service, "degraded")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T1"},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "degraded"

    def test_first_observation_sets_baseline_without_flip(self, motor_service):
        """Premier passage (baseline pas encore lue) : on enregistre le ts hérité
        du boot, sans considérer cela comme un franchissement → pas de bascule."""
        self._set_calib_status(motor_service, "degraded")
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T-boot"},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "degraded"
        assert motor_service._last_seen_calibration_at == "T-boot"

    def test_first_crossing_after_uncalibrated_boot_flips_to_ok(self, motor_service):
        """Terrain 24/10 : Pi redémarré, sweep raté → le démon n'a jamais publié
        de timestamp. Le premier franchissement manuel du switch doit suffire."""
        self._set_calib_status(motor_service, "degraded")
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": None},
        ):
            motor_service._check_live_recalibration()
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T1"},
        ):
            motor_service._check_live_recalibration()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "ok"
        assert cal["method"] == "live_switch"

    def test_does_not_downgrade_when_already_ok(self, motor_service):
        """Si déjà ok, un nouveau ts n'altère pas le sous-dict (baseline avance seulement)."""
        self._set_calib_status(motor_service, "ok")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T2"},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "ok"
        assert motor_service.current_status["calibration"]["method"] == "sweep"
        assert motor_service._last_seen_calibration_at == "T2"

    def test_does_not_interfere_during_running_sweep(self, motor_service):
        """Pendant un sweep (running), la routine possède le statut → pas de bascule,
        mais la baseline avance pour ne pas redéclencher après coup."""
        self._set_calib_status(motor_service, "running")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"last_calibration_at": "T2"},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "running"
        assert motor_service._last_seen_calibration_at == "T2"

    def test_missing_status_dict_is_safe(self, motor_service):
        """read_status renvoie None (daemon indispo) → no-op sans exception."""
        self._set_calib_status(motor_service, "degraded")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(motor_service.daemon_reader, "read_status", return_value=None):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "degraded"

    def test_missing_timestamp_key_is_safe(self, motor_service):
        """Dict sans last_calibration_at → no-op."""
        self._set_calib_status(motor_service, "degraded")
        motor_service._last_seen_calibration_at = "T1"
        with patch.object(
            motor_service.daemon_reader,
            "read_status",
            return_value={"angle": 45.0},
        ):
            motor_service._check_live_recalibration()
        assert motor_service.current_status["calibration"]["status"] == "degraded"


class TestForcedCalibrationCommand:
    """v6.20 : calibration forcée — l'opérateur a placé la coupole à 45° à vue
    (caméra) quand le microswitch ne détecte plus. Pas de sweep, pas de
    mouvement : le démon encodeur est recalé à 45° et la bannière se lève.
    """

    def _set_calib_status(self, motor_service, status):
        motor_service.current_status["calibration"] = {
            "status": status,
            "method": "sweep",
            "last_calibration_at": None,
            "error_msg": "switch_not_found",
            "duration_sec": 180.0,
        }

    def test_success_marks_calibration_ok_forced(self, motor_service):
        self._set_calib_status(motor_service, "degraded")
        with (
            patch.object(
                motor_service.daemon_reader, "force_calibration", return_value=True
            ) as mock_force,
            patch.object(motor_service.moteur, "rotation") as mock_rot,
        ):
            motor_service.process_command({"command": "calibrate_force"})
        mock_force.assert_called_once()
        mock_rot.assert_not_called()
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "ok"
        assert cal["method"] == "manual_forced"
        assert cal["error_msg"] is None
        assert cal["last_calibration_at"] is not None

    def test_daemon_failure_keeps_status_and_reports(self, motor_service):
        self._set_calib_status(motor_service, "degraded")
        with patch.object(motor_service.daemon_reader, "force_calibration", return_value=False):
            motor_service.process_command({"command": "calibrate_force"})
        cal = motor_service.current_status["calibration"]
        assert cal["status"] == "degraded"
        assert "force" in cal["error_msg"]

    def test_refused_while_tracking_active(self, motor_service):
        """Pendant un suivi, la coupole n'est pas au parking : refus."""
        self._set_calib_status(motor_service, "degraded")
        with (
            patch.object(
                type(motor_service.tracking_handler),
                "is_active",
                new_callable=lambda: property(lambda self: True),
            ),
            patch.object(motor_service.daemon_reader, "force_calibration") as mock_force,
        ):
            motor_service.process_command({"command": "calibrate_force"})
        mock_force.assert_not_called()
        assert motor_service.current_status["calibration"]["status"] == "degraded"


class TestLogVitessesAuDemarrage:
    """v6.18.1 : les vitesses retenues sont lisibles dans le log, sans SSH.

    Terrain 27/09/2026 : fast_delay_us réglé à 110 mais JOG/GOTO restés à
    260 µs, et rien dans le log ne permettait de savoir ce que le service
    avait lu dans config.json.
    """

    def test_vitesses_journalisees(self, mock_hardware_info, tmp_path, caplog):
        with (
            patch("core.config.config.SINGLE_SPEED_MOTOR_DELAY", 260e-6),
            patch("core.config.config.FAST_MOTOR_DELAY", 110e-6),
            patch("core.config.config.RAMP_TIME_S", 2.0),
            patch("core.config.config.FAST_ACCEL_STEPS_S2", 4545),
            caplog.at_level(logging.INFO),
        ):
            with (
                patch(
                    "services.motor_service.HardwareDetector.detect_hardware",
                    return_value=(False, mock_hardware_info),
                ),
                patch(
                    "services.motor_service.HardwareDetector.get_hardware_summary",
                    return_value="Test Hardware Summary",
                ),
                patch("services.ipc_manager.COMMAND_FILE", tmp_path / "command.json"),
                patch("services.ipc_manager.STATUS_FILE", tmp_path / "status.json"),
                patch("services.ipc_manager.ENCODER_FILE", tmp_path / "encoder.json"),
            ):
                from services.motor_service import MotorService

                MotorService()

        assert (
            "vitesses | delay_us=260 fast_delay_us=110 seuil_rapide_deg=3.0 ramp_time_s=2.0 accel=4545"
            in caplog.text
        )


# =============================================================================
# STOP PENDANT UN MOUVEMENT BLOQUANT
# =============================================================================


class TestStopPendantMouvementBloquant:
    """GOTO et JOG s'exécutent dans la boucle principale : sans veilleur, le
    STOP envoyé pendant le mouvement n'était lu qu'à la fin, puis effacé par
    clear_command() (revue du 15/10/2026)."""

    DUREE_ROTATION_S = 5.0

    @pytest.fixture
    def service(self, mock_hardware_info, tmp_path):
        with (
            patch(
                "services.motor_service.HardwareDetector.detect_hardware",
                return_value=(False, mock_hardware_info),
            ),
            patch(
                "services.motor_service.HardwareDetector.get_hardware_summary", return_value="Test"
            ),
            patch("services.ipc_manager.COMMAND_FILE", tmp_path / "command.json"),
            patch("services.ipc_manager.STATUS_FILE", tmp_path / "status.json"),
            patch("services.ipc_manager.ENCODER_FILE", tmp_path / "encoder.json"),
        ):
            from services.motor_service import MotorService

            service = MotorService()
            moteur = service.moteur

            def rotation_lente(*_args, **_kwargs):
                # Comme les vrais moteurs : le drapeau est effacé au départ
                moteur.clear_stop_request()
                fin = time.monotonic() + self.DUREE_ROTATION_S
                while time.monotonic() < fin and not moteur.stop_requested:
                    time.sleep(0.01)

            moteur.rotation = rotation_lente
            service.running = True
            service._start_stop_watcher_thread()
            yield service, tmp_path / "command.json"
            service.running = False

    @staticmethod
    def _ecrire(cmd_file, commande):
        cmd_file.write_text(json.dumps(commande))

    @pytest.mark.parametrize(
        "commande",
        [
            {"id": "goto-1", "command": "goto", "angle": 180.0},
            {"id": "jog-1", "command": "jog", "delta": 90.0},
        ],
    )
    def test_stop_interrompt_le_mouvement_et_reste_a_traiter(self, service, commande):
        service, cmd_file = service
        self._ecrire(cmd_file, commande)
        cmd = service.ipc.read_command()
        threading.Timer(0.3, self._ecrire, (cmd_file, {"id": "stop-1", "command": "stop"})).start()

        debut = time.monotonic()
        service.process_command(cmd)

        assert time.monotonic() - debut < 2.0
        assert service.ipc.read_command()["id"] == "stop-1"


class TestArretDuServiceStoppeLeMoteur:
    """Un arrêt du service (SIGTERM, OTA) ne doit pas laisser le Pico finir un MOVE."""

    def test_signal_handler_demande_l_arret_moteur(self, motor_service):
        motor_service.moteur = MagicMock()
        motor_service.feedback_controller = MagicMock()

        motor_service.signal_handler(15, None)

        assert motor_service.running is False
        motor_service.moteur.request_stop.assert_called_once()
        motor_service.feedback_controller.request_stop.assert_called_once()

    def test_cleanup_stoppe_avant_de_fermer_le_port(self, motor_service):
        ordre = []
        moteur = MagicMock()
        moteur.request_stop.side_effect = lambda: ordre.append("stop")
        moteur.nettoyer.side_effect = lambda: ordre.append("nettoyer")
        motor_service.moteur = moteur

        with patch.object(
            motor_service.continuous_handler, "stop", side_effect=lambda: ordre.append("continu")
        ):
            motor_service.cleanup()

        assert ordre == ["continu", "stop", "nettoyer"]


class TestStatutRafraichiAuRepos:
    """Au repos, le statut doit être réécrit régulièrement : sinon la page Système
    affiche « PÉRIMÉ » (fichier > 10 s) alors que le service tourne."""

    def test_reecrit_le_statut_apres_un_silence(self, motor_service):
        motor_service.ipc = MagicMock()
        motor_service._write_status()
        motor_service.ipc.write_status.reset_mock()

        motor_service._refresh_status_if_quiet(
            time.time() + motor_service.STATUS_REFRESH_INTERVAL + 0.1
        )

        motor_service.ipc.write_status.assert_called_once()

    def test_n_ecrit_pas_si_le_statut_est_recent(self, motor_service):
        motor_service.ipc = MagicMock()
        motor_service._write_status()
        motor_service.ipc.write_status.reset_mock()

        motor_service._refresh_status_if_quiet(time.time())

        motor_service.ipc.write_status.assert_not_called()

    def test_intervalle_sous_le_seuil_de_la_page_systeme(self, motor_service):
        # STALE_THRESHOLD_SEC = 10 s dans web/health/views.py : marge d'un facteur 2.
        assert motor_service.STATUS_REFRESH_INTERVAL < 5.0


class TestCommandeEnAttenteAuDemarrage:
    """Audit croisé 29/11, constat M8 : la dédup par id est en mémoire ; un
    motor_service redémarré pendant un GOTO rejouait la commande en cours
    (même correctif que cimier_service, terrain 22/10)."""

    def test_commande_d_avant_le_redemarrage_ignoree(self, mock_hardware_info, tmp_path):
        import json

        (tmp_path / "command.json").write_text(
            json.dumps({"id": "avant-crash", "command": "goto", "angle": 180})
        )
        with (
            patch(
                "services.motor_service.HardwareDetector.detect_hardware",
                return_value=(False, mock_hardware_info),
            ),
            patch(
                "services.motor_service.HardwareDetector.get_hardware_summary",
                return_value="Test",
            ),
            patch("services.ipc_manager.COMMAND_FILE", tmp_path / "command.json"),
            patch("services.ipc_manager.STATUS_FILE", tmp_path / "status.json"),
            patch("services.ipc_manager.ENCODER_FILE", tmp_path / "encoder.json"),
        ):
            from services.motor_service import MotorService

            service = MotorService()
            assert service.ipc.read_command() is None
