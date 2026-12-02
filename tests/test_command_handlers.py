"""
Tests pour le module Command Handlers.

Ce module teste les gestionnaires de commandes moteur:
- GotoHandler: déplacements absolus
- JogHandler: déplacements relatifs
- ContinuousHandler: mouvements continus
- TrackingHandler: suivi d'objets célestes

Note: Ces tests nécessitent astropy (via core.tracking.tracker).
Ils sont automatiquement ignorés si astropy n'est pas installé.
"""

import time
from unittest.mock import MagicMock, patch

import pytest

# Skip ce module si astropy n'est pas installé
pytest.importorskip("astropy", reason="astropy requis pour les tests command_handlers")

pytestmark = pytest.mark.slow


# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def mock_moteur():
    """Mock du moteur."""
    moteur = MagicMock()
    moteur.rotation = MagicMock()
    moteur.clear_stop_request = MagicMock()
    moteur.request_stop = MagicMock()
    moteur.stop_requested = False
    return moteur


@pytest.fixture
def mock_daemon_reader():
    """Mock du lecteur d'encodeur."""
    reader = MagicMock()
    reader.is_available = MagicMock(return_value=True)
    reader.read_angle = MagicMock(return_value=45.0)
    return reader


@pytest.fixture
def mock_feedback_controller():
    """Mock du contrôleur de feedback."""
    controller = MagicMock()
    controller.rotation_avec_feedback = MagicMock(
        return_value={
            "success": True,
            "position_initiale": 0.0,
            "position_finale": 90.0,
            "erreur_finale": 0.1,
            "iterations": 2,
        }
    )
    controller.request_stop = MagicMock()
    return controller


@pytest.fixture
def mock_config():
    """Mock de la configuration (v5.10 : vitesse unique, plus de adaptive)."""

    class MockTracking:
        seuil_correction_deg = 0.5
        intervalle_verification_sec = 60
        abaque_file = "data/Loi_coupole.xlsx"

    class MockThresholds:
        feedback_min_deg = 3.0
        large_movement_deg = 30.0
        feedback_protection_deg = 20.0
        default_tolerance_deg = 0.5

    class MockSite:
        latitude = 44.15
        longitude = 5.23
        tz_offset = 1

    class MockMotor:
        pass

    class MockEncoder:
        pass

    class MockConfig:
        tracking = MockTracking()
        thresholds = MockThresholds()
        site = MockSite()
        motor = MockMotor()
        encoder = MockEncoder()

    return MockConfig()


@pytest.fixture(autouse=True)
def _config_asiair_inactive():
    """Le démarrage d'un suivi relit la section asiair : jamais le vrai config.json ici."""
    from core.config.config_loader import AsiairConfig

    with patch("services.command_handlers._lire_config_asiair", return_value=AsiairConfig()):
        yield


@pytest.fixture
def status_callback():
    """Mock du callback de status."""
    return MagicMock()


@pytest.fixture
def log_callback():
    """Mock du callback de log."""
    return MagicMock()


# =============================================================================
# TESTS GOTO HANDLER
# =============================================================================


class TestGotoHandler:
    """Tests pour le handler GOTO."""

    @pytest.fixture
    def handler(
        self,
        mock_moteur,
        mock_daemon_reader,
        mock_feedback_controller,
        mock_config,
        status_callback,
    ):
        """Crée un GotoHandler."""
        from services.command_handlers import GotoHandler

        return GotoHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            feedback_controller=mock_feedback_controller,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
        )

    def test_stop_pendant_rotation_directe_annule_la_correction_finale(
        self, handler, mock_moteur, mock_feedback_controller
    ):
        """Un STOP reçu pendant la rotation directe ne relance pas le moteur."""

        def rotation_interrompue(*_args, **_kwargs):
            mock_moteur.stop_requested = True

        mock_moteur.rotation.side_effect = rotation_interrompue

        status = handler.execute(180.0, {"position": 45.0})

        mock_feedback_controller.rotation_avec_feedback.assert_not_called()
        assert status["status"] == "idle"

    def test_correction_finale_autorise_un_grand_reste(self, handler, mock_feedback_controller):
        """Rotation directe arrêtée loin de la cible (> 20°) : la correction
        finale doit finir le trajet, pas abandonner."""
        handler.execute(180.0, {"position": 45.0})

        kwargs = mock_feedback_controller.rotation_avec_feedback.call_args.kwargs
        assert kwargs["allow_large_movement"] is True

    def test_correction_finale_en_echec_signale_une_erreur(self, handler, mock_feedback_controller):
        mock_feedback_controller.rotation_avec_feedback.return_value = {
            "success": False,
            "position_initiale": 45.0,
            "position_finale": 150.0,
            "erreur_finale": 30.0,
            "iterations": 3,
        }

        status = handler.execute(180.0, {"position": 45.0})

        assert status["status"] == "error"
        assert "error" in status

    def test_petit_goto_en_echec_horodate_l_erreur(self, handler, mock_feedback_controller):
        """Sans error_timestamp, la récupération automatique ne remet jamais
        idle : un parking raté à moins de 3° restait en erreur indéfiniment."""
        mock_feedback_controller.rotation_avec_feedback.return_value = {
            "success": False,
            "position_initiale": 44.0,
            "position_finale": 44.0,
            "erreur_finale": 1.0,
            "iterations": 10,
        }

        status = handler.execute(45.0, {"position": 44.0})

        assert status["status"] == "error"
        assert status["error_timestamp"] is not None

    def test_get_motor_speed_default(self, handler, mock_config):
        """Utilise la vitesse unique v5.10 (260 µs) par défaut."""
        from services.command_handlers import _get_motor_speed
        from core.config.config import SINGLE_SPEED_MOTOR_DELAY

        speed = _get_motor_speed(mock_config)
        assert speed == SINGLE_SPEED_MOTOR_DELAY

    def test_get_motor_speed_explicit(self, mock_config):
        """Utilise la vitesse explicite si fournie."""
        from services.command_handlers import _get_motor_speed

        speed = _get_motor_speed(mock_config, 0.002)
        assert speed == 0.002

    def test_execute_small_goto_uses_feedback(self, handler, mock_feedback_controller):
        """Les petits déplacements utilisent le feedback."""
        mock_feedback_controller.rotation_avec_feedback.return_value = {
            "success": True,
            "position_initiale": 0.0,
            "position_finale": 2.0,
            "erreur_finale": 0.1,
            "iterations": 1,
        }

        status = {"status": "idle", "position": 0.0}

        # Petit déplacement (< 3°)
        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(2.0, status)

        mock_feedback_controller.rotation_avec_feedback.assert_called()

    def test_execute_large_goto_direct_rotation(self, handler, mock_moteur):
        """Les grands déplacements utilisent la rotation directe."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(90.0, status)

        # Rotation directe appelée
        mock_moteur.rotation.assert_called()

    def test_execute_updates_status_moving(self, handler, mock_moteur):
        """Le status est mis à jour en 'moving' pendant l'exécution."""
        status = {"status": "idle", "position": 0.0}
        status_history = []

        def record_status(s):
            # Capture une copie pour éviter les problèmes de référence
            status_history.append(dict(s))

        handler.status_callback = record_status

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(45.0, status)

        # Le callback a été appelé avec status='moving' à un moment
        assert any(s.get("status") == "moving" for s in status_history)

    def test_execute_clears_target_after(self, handler):
        """La cible est effacée après exécution."""
        status = {"status": "idle", "position": 0.0, "target": None}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            result = handler.execute(90.0, status)

        assert result["target"] is None


# =============================================================================
# TESTS JOG HANDLER
# =============================================================================


class TestJogHandler:
    """Tests pour le handler JOG."""

    @pytest.fixture
    def handler(self, mock_moteur, mock_daemon_reader, mock_config, status_callback):
        """Crée un JogHandler."""
        from services.command_handlers import JogHandler

        return JogHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
        )

    def test_jog_positive(self, handler, mock_moteur):
        """JOG positif (sens horaire)."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(10.0, status)

        mock_moteur.rotation.assert_called()
        # Vérifie que le delta est positif
        call_args = mock_moteur.rotation.call_args
        assert call_args[0][0] == 10.0

    def test_jog_negative(self, handler, mock_moteur):
        """JOG négatif (sens anti-horaire)."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(-10.0, status)

        call_args = mock_moteur.rotation.call_args
        assert call_args[0][0] == -10.0

    def test_jog_no_feedback(self, handler, mock_moteur):
        """JOG n'utilise pas le feedback (fluidité)."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(45.0, status)

        # Rotation directe, pas de feedback
        mock_moteur.rotation.assert_called_once()

    def test_jog_clears_stop_before(self, handler, mock_moteur):
        """JOG efface la requête de stop avant rotation."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(5.0, status)

        mock_moteur.clear_stop_request.assert_called()

    def test_jog_updates_position(self, handler, mock_daemon_reader):
        """JOG met à jour la position depuis l'encodeur."""
        mock_daemon_reader.read_angle.return_value = 55.0
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            result = handler.execute(10.0, status)

        assert result["position"] == 55.0


# =============================================================================
# TESTS CONTINUOUS HANDLER
# =============================================================================


class TestContinuousHandler:
    """Tests pour le handler de mouvement continu."""

    @pytest.fixture
    def handler(self, mock_moteur, mock_daemon_reader, mock_config, status_callback):
        """Crée un ContinuousHandler."""
        from services.command_handlers import ContinuousHandler

        return ContinuousHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
        )

    def test_start_creates_thread(self, handler):
        """start() crée un thread de mouvement."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.start("cw", status)
            time.sleep(0.1)

        assert handler.thread is not None
        assert handler.thread.is_alive()

        handler.stop()

    def test_start_sets_status_moving(self, handler, status_callback):
        """start() met le status en 'moving'."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.start("cw", status)
            time.sleep(0.1)

        assert status["status"] == "moving"
        handler.stop()

    def test_stop_terminates_thread(self, handler):
        """stop() termine le thread."""
        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.start("cw", status)
            time.sleep(0.1)

        handler.stop()
        time.sleep(0.2)

        assert handler.thread is None or not handler.thread.is_alive()

    def test_cw_direction(self, handler):
        """Direction 'cw' incrémente la position."""
        status = {"status": "idle", "position": 0.0}

        with (
            patch("core.hardware.moteur_simule.set_simulated_position"),
            patch("core.hardware.moteur_simule.get_simulated_position", return_value=0.0),
        ):
            handler.start("cw", status)
            time.sleep(0.15)  # Attendre au moins une itération

        handler.stop()
        # En mode simulation, la position devrait avoir augmenté

    def test_ccw_direction(self, handler):
        """Direction 'ccw' décrémente la position."""
        status = {"status": "idle", "position": 180.0}

        with (
            patch("core.hardware.moteur_simule.set_simulated_position"),
            patch("core.hardware.moteur_simule.get_simulated_position", return_value=180.0),
        ):
            handler.start("ccw", status)
            time.sleep(0.15)

        handler.stop()


# =============================================================================
# TESTS TRACKING HANDLER
# =============================================================================


class TestTrackingHandler:
    """Tests pour le handler de suivi."""

    @pytest.fixture
    def handler(
        self, mock_moteur, mock_feedback_controller, mock_config, status_callback, log_callback
    ):
        """Crée un TrackingHandler."""
        from services.command_handlers import TrackingHandler

        return TrackingHandler(
            moteur=mock_moteur,
            feedback_controller=mock_feedback_controller,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
            log_callback=log_callback,
        )

    def test_is_active_initially_false(self, handler):
        """Le suivi est inactif au démarrage."""
        assert handler.is_active is False

    def test_stop_when_inactive(self, handler, status_callback):
        """stop() ne plante pas si le suivi est inactif."""
        status = {"status": "idle"}
        handler.stop(status)

        assert handler.is_active is False

    def test_session_none_initially(self, handler):
        """La session est None au démarrage."""
        assert handler.session is None

    def test_start_transmet_coords_a_la_session(self, handler):
        """start(coords=...) transmet les coordonnées à TrackingSession.start."""
        handler.config = MagicMock()
        with (
            patch("services.command_handlers.TrackingSession") as session_cls,
            patch("services.command_handlers.TrackingLogger"),
            patch("services.command_handlers.AstronomicalCalculations"),
        ):
            session_cls.return_value.start.return_value = (False, "stop")
            handler.start("Cible", {"status": "idle"}, coords=(83.82, -5.39))
        session_cls.return_value.start.assert_called_once_with(
            "Cible", skip_goto=False, coords=(83.82, -5.39)
        )

    def test_start_en_exception_horodate_l_erreur(self, handler):
        handler.config = MagicMock()
        status = {"status": "idle"}
        with (
            patch("services.command_handlers.TrackingSession") as session_cls,
            patch("services.command_handlers.TrackingLogger"),
            patch("services.command_handlers.AstronomicalCalculations"),
        ):
            session_cls.return_value.start.side_effect = RuntimeError("encodeur")
            handler.start("Cible", status)
        assert status["status"] == "error"
        assert status["error_timestamp"] is not None

    def test_start_fait_tourner_le_log_de_session(self, handler):
        handler.config = MagicMock()
        handler.rotate_log = MagicMock()
        with (
            patch("services.command_handlers.TrackingSession") as session_cls,
            patch("services.command_handlers.TrackingLogger"),
            patch("services.command_handlers.AstronomicalCalculations"),
        ):
            session_cls.return_value.start.return_value = (False, "stop")
            handler.start("M 31", {"status": "idle"})
        handler.rotate_log.assert_called_once_with("M 31")

    def test_watcher_cree_seulement_si_option_et_hote(self, handler):
        from core.config.config_loader import AsiairConfig

        handler.config = MagicMock()
        cas = [
            (AsiairConfig(host="10.0.0.5", dome_flip_on_pierside=False), False),
            (AsiairConfig(host="", dome_flip_on_pierside=True), False),
            (AsiairConfig(host="10.0.0.5", dome_flip_on_pierside=True, max_wait_minutes=12), True),
        ]
        for cfg, attendu in cas:
            with (
                patch("services.command_handlers._lire_config_asiair", return_value=cfg),
                patch("services.command_handlers.AsiairPierWatcher") as watcher_cls,
                patch("services.command_handlers.TrackingSession") as session_cls,
                patch("services.command_handlers.TrackingLogger"),
                patch("services.command_handlers.AstronomicalCalculations"),
            ):
                session_cls.return_value.start.return_value = (True, "ok")
                session_cls.return_value.get_status.return_value = {}
                handler.start("Cible", {"status": "idle"})
                kwargs = session_cls.call_args.kwargs
                assert watcher_cls.called is attendu
                assert (kwargs["pier_watcher"] is not None) is attendu
                assert kwargs["flip_max_wait_minutes"] == cfg.max_wait_minutes
                watcher = handler.pier_watcher
                handler.stop({"status": "tracking"})
                if attendu:
                    watcher.stop.assert_called_once()
                assert handler.pier_watcher is None

    def test_watcher_arrete_si_le_demarrage_echoue(self, handler):
        from core.config.config_loader import AsiairConfig

        handler.config = MagicMock()
        cfg = AsiairConfig(host="10.0.0.5", dome_flip_on_pierside=True)
        with (
            patch("services.command_handlers._lire_config_asiair", return_value=cfg),
            patch("services.command_handlers.AsiairPierWatcher") as watcher_cls,
            patch("services.command_handlers.TrackingSession") as session_cls,
            patch("services.command_handlers.TrackingLogger"),
            patch("services.command_handlers.AstronomicalCalculations"),
        ):
            session_cls.return_value.start.return_value = (False, "objet introuvable")
            handler.start("Cible", {"status": "idle"})
        watcher_cls.return_value.start.return_value.stop.assert_called_once()
        assert handler.pier_watcher is None

    def test_update_transmet_l_etat_asiair(self, handler):
        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (False, "dome_flip_wait")
        handler.session.ra_deg = None
        handler.session.get_status.return_value = {
            "running": True,
            "asiair_pier": "west",
            "flip_wait": {"elapsed_s": 240, "max_s": 1800},
        }
        handler.session.get_session_data.return_value = {}
        current_status = {"status": "tracking"}
        handler.update(current_status)
        info = current_status["tracking_info"]
        assert info["asiair_pier"] == "west"
        assert info["flip_wait"] == {"elapsed_s": 240, "max_s": 1800}
        assert info["flip_early"] is None

    def test_update_transmet_la_tenue_apres_retournement_en_avance(self, handler):
        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (True, "correction")
        handler.session.ra_deg = None
        handler.session.get_status.return_value = {
            "running": True,
            "asiair_pier": "east",
            "flip_wait": None,
            "flip_early": {"target": 36.1},
        }
        handler.session.get_session_data.return_value = {}
        current_status = {"status": "tracking"}
        handler.update(current_status)
        assert current_status["tracking_info"]["flip_early"] == {"target": 36.1}

    def test_update_transmet_l_alerte_site_asiair(self, handler):
        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (False, "")
        handler.session.ra_deg = None
        handler.session.get_status.return_value = {
            "running": True,
            "asiair_site_alert": {"offset_min": -12.3, "lon_deg": 2.15},
        }
        handler.session.get_session_data.return_value = {}
        current_status = {"status": "tracking"}
        handler.update(current_status)
        assert current_status["tracking_info"]["asiair_site_alert"] == {
            "offset_min": -12.3,
            "lon_deg": 2.15,
        }

    def test_update_includes_meridian_data(self, handler):
        """update() ajoute meridian_seconds et meridian_time dans tracking_info."""
        from core.observatoire import AstronomicalCalculations

        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (False, "")
        handler.session.ra_deg = 83.63  # Betelgeuse ~5h35m RA
        handler.session.dec_deg = 7.41
        handler.session.get_status.return_value = {
            "running": True,
            "obj_az_raw": 180.0,
            "obj_alt": 45.0,
            "position_cible": 90.0,
            "remaining_seconds": 30,
            "adaptive_interval": 60,
            "total_corrections": 2,
            "total_movement": 1.5,
            "mode_icon": "",
            "encoder_offset": 0.0,
            "adaptive_mode": "normal",
        }
        handler.session.get_session_data.return_value = {}

        handler._calc = AstronomicalCalculations(latitude=44.15, longitude=5.23, tz_offset=1)

        current_status = {"status": "tracking"}
        handler.update(current_status)

        tracking_info = current_status.get("tracking_info", {})
        assert "meridian_seconds" in tracking_info
        assert "meridian_time" in tracking_info
        assert isinstance(tracking_info["meridian_seconds"], int)
        assert "h" in tracking_info["meridian_time"]

    def test_update_includes_jnow_coords_computed_once(self, handler):
        """6.38.1 : tracking_info porte l'AD/Déc JNow du cartouche Suivi,
        calculée une seule fois par objet (pas à chaque tour de boucle)."""
        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (False, "")
        handler.session.ra_deg = 83.63
        handler.session.dec_deg = 7.41
        handler.session.get_status.return_value = {"running": True}
        handler.session.get_session_data.return_value = {}
        handler._calc = MagicMock()
        handler._calc.calculer_angle_horaire.return_value = 0.0
        handler._calc.calculer_heure_passage_meridien.return_value = MagicMock(
            strftime=lambda fmt: "22h10"
        )
        handler._calc.convertir_j2000_vers_jnow_equinoxe.return_value = (83.95, 7.42)

        for _ in range(3):
            current_status = {"status": "tracking"}
            handler.update(current_status)

        tracking_info = current_status["tracking_info"]
        assert tracking_info["ra_jnow"] == 83.95
        assert tracking_info["dec_jnow"] == 7.42
        assert handler._calc.convertir_j2000_vers_jnow_equinoxe.call_count == 1

    def test_update_without_ra_deg_no_meridian(self, handler):
        """update() sans ra_deg n'inclut pas de données méridien."""
        handler.active = True
        handler.session = MagicMock()
        handler.session.check_and_correct.return_value = (False, "")
        handler.session.ra_deg = None
        handler.session.dec_deg = None
        handler.session.get_status.return_value = {
            "running": True,
            "obj_az_raw": 180.0,
            "obj_alt": 45.0,
            "position_cible": 90.0,
            "remaining_seconds": 30,
            "adaptive_interval": 60,
            "total_corrections": 0,
            "total_movement": 0.0,
            "mode_icon": "",
            "encoder_offset": 0.0,
            "adaptive_mode": "normal",
        }
        handler.session.get_session_data.return_value = {}

        handler._calc = MagicMock()

        current_status = {"status": "tracking"}
        handler.update(current_status)

        tracking_info = current_status.get("tracking_info", {})
        assert "meridian_seconds" not in tracking_info
        assert "meridian_time" not in tracking_info


# =============================================================================
# TESTS SEUIL FEEDBACK (via config.thresholds.feedback_min_deg)
# =============================================================================


class TestSeuilFeedback:
    """Tests pour le seuil de feedback configuré dans config.thresholds.feedback_min_deg."""

    def test_threshold_from_config(self, mock_config):
        """Le seuil de feedback vient de config.thresholds.feedback_min_deg."""
        assert mock_config.thresholds.feedback_min_deg == 3.0

    def test_small_goto_uses_feedback(
        self,
        mock_moteur,
        mock_daemon_reader,
        mock_feedback_controller,
        mock_config,
        status_callback,
    ):
        """Les déplacements ≤ seuil utilisent le feedback."""
        from services.command_handlers import GotoHandler

        handler = GotoHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            feedback_controller=mock_feedback_controller,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
        )

        # Simuler position actuelle = 0
        mock_daemon_reader.read_angle.return_value = 0.0
        mock_feedback_controller.rotation_avec_feedback.return_value = {
            "success": True,
            "position_initiale": 0.0,
            "position_finale": 3.0,
            "erreur_finale": 0.1,
            "iterations": 1,
        }

        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(3.0, status)  # Exactement au seuil (3°)

        # Feedback utilisé car delta <= feedback_min_deg
        mock_feedback_controller.rotation_avec_feedback.assert_called()

    def test_large_goto_uses_direct_rotation(
        self,
        mock_moteur,
        mock_daemon_reader,
        mock_feedback_controller,
        mock_config,
        status_callback,
    ):
        """Les déplacements > seuil utilisent la rotation directe."""
        from services.command_handlers import GotoHandler

        handler = GotoHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            feedback_controller=mock_feedback_controller,
            config=mock_config,
            simulation_mode=True,
            status_callback=status_callback,
        )

        # Simuler position actuelle = 0
        mock_daemon_reader.read_angle.return_value = 0.0

        status = {"status": "idle", "position": 0.0}

        with patch("core.hardware.moteur_simule.set_simulated_position"):
            handler.execute(3.1, status)  # Juste au-dessus du seuil

        # Rotation directe utilisée
        mock_moteur.rotation.assert_called()


# =============================================================================
# DEUX VITESSES (v6.18)
# =============================================================================

SLOW, FAST = 260e-6, 124e-6


@pytest.fixture
def deux_vitesses():
    """Vitesse rapide distincte de la lente (la config du dépôt les confond)."""
    with (
        patch("core.config.config.SINGLE_SPEED_MOTOR_DELAY", SLOW),
        patch("core.config.config.FAST_MOTOR_DELAY", FAST),
        patch("services.command_handlers.SINGLE_SPEED_MOTOR_DELAY", SLOW),
    ):
        yield


class TestDeuxVitesses:
    """Haute vitesse pour les déplacements ≥ 3° et le continu, 260 µs sinon."""

    def test_vitesse_selon_amplitude(self, mock_config, deux_vitesses):
        from services.command_handlers import _get_motor_speed

        assert _get_motor_speed(mock_config, delta=1.0) == SLOW
        assert _get_motor_speed(mock_config, delta=-10.0) == FAST
        assert _get_motor_speed(mock_config) == SLOW

    def test_vitesse_explicite_prioritaire(self, mock_config, deux_vitesses):
        """Le script de mesure impose sa vitesse via le champ IPC `speed`."""
        from services.command_handlers import _get_motor_speed

        assert _get_motor_speed(mock_config, 0.0002, delta=10.0) == 0.0002

    def _goto(self, mock_moteur, mock_daemon_reader, mock_feedback_controller, mock_config):
        from services.command_handlers import GotoHandler

        return GotoHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            feedback_controller=mock_feedback_controller,
            config=mock_config,
            simulation_mode=False,
            status_callback=MagicMock(),
        )

    def test_grand_goto_rapide_puis_correction_lente(
        self, mock_moteur, mock_daemon_reader, mock_feedback_controller, mock_config, deux_vitesses
    ):
        """Rotation directe à haute vitesse, correction finale (< 3°) à 260 µs."""
        mock_daemon_reader.read_angle.side_effect = [0.0, 89.0]
        handler = self._goto(mock_moteur, mock_daemon_reader, mock_feedback_controller, mock_config)

        handler.execute(90.0, {"status": "idle", "position": 0.0})

        assert mock_moteur.rotation.call_args.kwargs["vitesse"] == FAST
        assert mock_feedback_controller.rotation_avec_feedback.call_args.kwargs["vitesse"] == SLOW

    def test_petit_goto_lent(
        self, mock_moteur, mock_daemon_reader, mock_feedback_controller, mock_config, deux_vitesses
    ):
        mock_daemon_reader.read_angle.return_value = 44.0
        handler = self._goto(mock_moteur, mock_daemon_reader, mock_feedback_controller, mock_config)

        handler.execute(45.0, {"status": "idle", "position": 44.0})

        assert mock_feedback_controller.rotation_avec_feedback.call_args.kwargs["vitesse"] == SLOW

    @pytest.mark.parametrize(
        "delta, attendu", [(1.0, SLOW), (-1.0, SLOW), (10.0, FAST), (-10.0, FAST)]
    )
    def test_jog(self, mock_moteur, mock_daemon_reader, mock_config, deux_vitesses, delta, attendu):
        from services.command_handlers import JogHandler

        handler = JogHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            config=mock_config,
            simulation_mode=False,
            status_callback=MagicMock(),
        )

        handler.execute(delta, {"status": "idle", "position": 0.0})

        assert mock_moteur.rotation.call_args.kwargs["vitesse"] == attendu

    def test_continu_rapide(self, mock_moteur, mock_daemon_reader, mock_config, deux_vitesses):
        """Bouton maintenu : distance inconnue, vitesse maximale (décision 27/09/2026)."""
        from services.command_handlers import ContinuousHandler

        handler = ContinuousHandler(
            moteur=mock_moteur,
            daemon_reader=mock_daemon_reader,
            config=mock_config,
            simulation_mode=False,
            status_callback=MagicMock(),
        )
        mock_moteur.rotation.side_effect = lambda *a, **k: handler.stop_flag.set()

        handler.start("cw", {"status": "idle", "position": 0.0})
        handler.thread.join(timeout=2)

        assert mock_moteur.rotation.call_args.kwargs["vitesse"] == FAST
