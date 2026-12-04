"""
Tests pour les vues API Django (web/hardware/ et web/tracking/).

Couvre :
- MotorServiceClient (IPC)
- Hardware views : GotoView, JogView, StopView, ContinuousView, EncoderView,
  MotorStatusView, ParkView, CalibrateView, EndSessionView
- Tracking views : TrackingStartView, TrackingStopView, TrackingStatusView,
  ObjectSearchView
- Validation des entrées
- Gestion des erreurs IPC

Utilise le test client Django avec des fichiers IPC mockés.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Setup Django avant les imports
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")  # Tests en mode debug pour ALLOWED_HOSTS

import django

django.setup()

from rest_framework.test import APIClient


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def mock_ipc(tmp_path, monkeypatch):
    """Mock les fichiers IPC pour les tests.

    Redirige les chemins du singleton ``motor_client`` par monkeypatch (révoqué
    en fin de test). Pas d'``importlib.reload`` : il remplaçait le singleton et
    les vues importées avant gardaient l'ancien objet (503 aléatoires dans
    test_health_views selon la répartition xdist).
    """
    cmd_file = tmp_path / "motor_command.json"
    status_file = tmp_path / "motor_status.json"
    encoder_file = tmp_path / "ems22_position.json"

    # Status par défaut
    status_data = {
        "status": "idle",
        "position": 45.0,
        "target": None,
        "simulation": True,
        "tracking_object": None,
        "last_update": "2025-01-01T00:00:00",
    }
    status_file.write_text(json.dumps(status_data))

    # Encoder par défaut
    encoder_data = {
        "angle": 45.0,
        "calibrated": True,
        "status": "OK",
        "raw": 512,
    }
    encoder_file.write_text(json.dumps(encoder_data))

    ipc_settings = {
        "COMMAND_FILE": str(cmd_file),
        "STATUS_FILE": str(status_file),
        "ENCODER_FILE": str(encoder_file),
    }

    from django.conf import settings
    from web.common.ipc_client import motor_client

    monkeypatch.setattr(settings, "MOTOR_SERVICE_IPC", ipc_settings)
    monkeypatch.setattr(motor_client, "command_file", cmd_file)
    monkeypatch.setattr(motor_client, "status_file", status_file)
    monkeypatch.setattr(motor_client, "encoder_file", encoder_file)

    return {
        "cmd_file": cmd_file,
        "status_file": status_file,
        "encoder_file": encoder_file,
    }


# =============================================================================
# MotorServiceClient (hardware)
# =============================================================================


class TestMotorServiceClientHardware:
    def test_send_command(self, mock_ipc):
        from web.common.ipc_client import motor_client

        result = motor_client.send_command("stop")
        assert result is True
        # Vérifier que le fichier a été écrit
        data = json.loads(mock_ipc["cmd_file"].read_text())
        assert data["command"] == "stop"
        assert "id" in data

    def test_send_command_with_params(self, mock_ipc):
        from web.common.ipc_client import motor_client

        result = motor_client.send_command("goto", angle=90.0)
        assert result is True
        data = json.loads(mock_ipc["cmd_file"].read_text())
        assert data["angle"] == 90.0

    def test_get_motor_status(self, mock_ipc):
        from web.common.ipc_client import motor_client

        status = motor_client.get_motor_status()
        assert status["status"] == "idle"
        assert status["position"] == 45.0

    def test_get_motor_status_missing_file(self, tmp_path):
        from web.common.ipc_client import MotorServiceClient

        with patch(
            "django.conf.settings.MOTOR_SERVICE_IPC",
            {
                "COMMAND_FILE": str(tmp_path / "cmd.json"),
                "STATUS_FILE": str(tmp_path / "nonexistent.json"),
                "ENCODER_FILE": str(tmp_path / "enc.json"),
            },
        ):
            client = MotorServiceClient()
            status = client.get_motor_status()
            assert "error" in status

    def test_get_encoder_status(self, mock_ipc):
        from web.common.ipc_client import motor_client

        status = motor_client.get_encoder_status()
        assert status["angle"] == 45.0
        assert status["calibrated"] is True


# =============================================================================
# Hardware API Views
# =============================================================================


class TestGotoView:
    def test_goto_success(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/goto/", {"angle": 90.0}, format="json")
        assert response.status_code == 200
        assert "GOTO" in response.data["message"]

    def test_goto_missing_angle(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/goto/", {}, format="json")
        assert response.status_code == 400

    def test_goto_invalid_angle(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/goto/", {"angle": "abc"}, format="json")
        assert response.status_code == 400

    # Audit croisé 29/11, constat M10 : NaN partait dans l'IPC, puis HTTP 500.
    @pytest.mark.parametrize("angle", ["nan", "inf", "-inf"])
    def test_goto_angle_non_fini_refuse(self, api_client, mock_ipc, angle):
        response = api_client.post("/api/hardware/goto/", {"angle": angle}, format="json")
        assert response.status_code == 400
        assert not mock_ipc["cmd_file"].exists() or "goto" not in mock_ipc["cmd_file"].read_text()

    @pytest.mark.parametrize("speed", [0, -0.001, "nan"])
    def test_goto_vitesse_invalide_refusee(self, api_client, mock_ipc, speed):
        response = api_client.post(
            "/api/hardware/goto/", {"angle": 90.0, "speed": speed}, format="json"
        )
        assert response.status_code == 400

    @pytest.mark.parametrize("delta", ["nan", "inf"])
    def test_jog_delta_non_fini_refuse(self, api_client, mock_ipc, delta):
        response = api_client.post("/api/hardware/jog/", {"delta": delta}, format="json")
        assert response.status_code == 400

    def test_goto_normalizes_angle(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/goto/", {"angle": 370.0}, format="json")
        assert response.status_code == 200
        assert response.data["target"] == pytest.approx(10.0)

    def test_goto_with_speed(self, api_client, mock_ipc):
        response = api_client.post(
            "/api/hardware/goto/", {"angle": 90.0, "speed": 0.001}, format="json"
        )
        assert response.status_code == 200

    def test_goto_invalid_speed(self, api_client, mock_ipc):
        """H-19 : speed invalide → 400."""
        response = api_client.post(
            "/api/hardware/goto/", {"angle": 90.0, "speed": "abc"}, format="json"
        )
        assert response.status_code == 400


class TestJogView:
    def test_jog_success(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/jog/", {"delta": 10.0}, format="json")
        assert response.status_code == 200

    def test_jog_negative(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/jog/", {"delta": -10.0}, format="json")
        assert response.status_code == 200

    def test_jog_missing_delta(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/jog/", {}, format="json")
        assert response.status_code == 400

    def test_jog_invalid_delta(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/jog/", {"delta": "abc"}, format="json")
        assert response.status_code == 400

    def test_jog_invalid_speed(self, api_client, mock_ipc):
        """H-19 : speed invalide → 400."""
        response = api_client.post(
            "/api/hardware/jog/", {"delta": 10.0, "speed": "xyz"}, format="json"
        )
        assert response.status_code == 400


class TestStopView:
    def test_stop_success(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/stop/")
        assert response.status_code == 200
        assert "Arrêt" in response.data["message"]


class TestContinuousView:
    def test_continuous_cw(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/continuous/", {"direction": "cw"}, format="json")
        assert response.status_code == 200

    def test_continuous_ccw(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/continuous/", {"direction": "ccw"}, format="json")
        assert response.status_code == 200

    def test_continuous_invalid_direction(self, api_client, mock_ipc):
        response = api_client.post(
            "/api/hardware/continuous/", {"direction": "invalid"}, format="json"
        )
        assert response.status_code == 400


class TestEncoderView:
    def test_erreur_spi_signalee(self, api_client, mock_ipc):
        """Audit croisé 29/11, constat M5 : ems22d publie angle=0 et
        status « SPI ERROR » ; l'UI affichait un encodeur vert à 0,00°."""
        import hardware.views as routed

        payload = {"angle": 0.0, "calibrated": True, "status": "SPI ERROR [Errno 5]", "raw": 0}
        with patch.object(routed.motor_client, "get_encoder_status", return_value=payload):
            response = api_client.get("/api/hardware/encoder/")
        assert response.status_code == 200
        assert "SPI ERROR" in response.data["error"]

    def test_encoder_available(self, api_client, mock_ipc):
        response = api_client.get("/api/hardware/encoder/")
        assert response.status_code == 200
        assert "angle" in response.data

    def test_encoder_unavailable_simulation(self, api_client, mock_ipc):
        """Encodeur absent mais simulation → retourne position simulée."""
        # Supprimer le fichier encodeur
        mock_ipc["encoder_file"].unlink()
        # Mettre simulation=True dans le status
        status = json.loads(mock_ipc["status_file"].read_text())
        status["simulation"] = True
        mock_ipc["status_file"].write_text(json.dumps(status))

        response = api_client.get("/api/hardware/encoder/")
        assert response.status_code == 200

    def test_encoder_exposes_last_calibration_at(self, api_client, mock_ipc):
        """v6.7.1 : le timestamp de recalage est forwardé pour le signal UI.

        Patch direct sur le module routé par Django (doublon sys.modules
        `hardware.views` vs `web.hardware.views`, cf. tests calibration ci-dessous).
        """
        import hardware.views as routed

        encoder_payload = {
            "angle": 45.0,
            "calibrated": True,
            "status": "OK",
            "raw": 512,
            "last_calibration_at": "2026-06-14T20:05:00+00:00",
        }
        with patch.object(routed.motor_client, "get_encoder_status", return_value=encoder_payload):
            response = api_client.get("/api/hardware/encoder/")
        assert response.status_code == 200
        assert response.data["last_calibration_at"] == "2026-06-14T20:05:00+00:00"


class TestMotorStatusView:
    def test_status(self, api_client, mock_ipc):
        response = api_client.get("/api/hardware/status/")
        assert response.status_code == 200
        assert "status" in response.data

    def test_status_includes_calibration_subdict(self, api_client, mock_ipc):
        """v6.4 Phase 3 Plan 01 AC-6 : MotorStatusView passthrough du sous-dict calibration."""
        # Patch direct sur motor_client.get_motor_status du module effectivement
        # routé par Django (cf. doublon sys.modules `hardware.views` vs
        # `web.hardware.views` documenté dans Plan 01 SUMMARY).
        import hardware.views as routed

        status_payload = {
            "status": "idle",
            "position": 45.0,
            "target": None,
            "simulation": False,
            "tracking_object": None,
            "last_update": "2026-05-05T12:00:00",
            "calibration": {
                "status": "ok",
                "method": "sweep",
                "last_calibration_at": "2026-05-05T12:00:00+00:00",
                "duration_sec": 12.3,
                "error_msg": None,
            },
        }
        with patch.object(routed.motor_client, "get_motor_status", return_value=status_payload):
            response = api_client.get("/api/hardware/status/")
        assert response.status_code == 200
        assert "calibration" in response.data
        assert response.data["calibration"] == status_payload["calibration"]


class TestCalibrateView:
    """v6.4 Phase 3 Plan 01 — POST /api/hardware/calibrate/ remplace stub 501."""

    def test_calibrate_post_writes_command_and_returns_202(self, api_client, mock_ipc):
        """POST sans body → 202 + commande IPC écrite."""
        # Patch direct sur motor_client.send_command du module routé pour
        # observer l'argument sans dépendre du chemin physique du command_file
        # (cf. doublon sys.modules `hardware.views` vs `web.hardware.views`).
        import hardware.views as routed

        with patch.object(routed.motor_client, "send_command", return_value=True) as mock_send:
            response = api_client.post("/api/hardware/calibrate/")
        assert response.status_code == 202
        mock_send.assert_called_once_with("calibrate")

    def test_calibrate_post_returns_503_when_motor_client_fails(self, api_client, mock_ipc):
        """Si motor_client.send_command échoue, retourne 503."""
        # Patch sur le module effectivement routé par Django (hardware.views), pas
        # web.hardware.views. Importé ici : le lire dans sys.modules supposait qu'un
        # test précédent du même processus l'avait déjà chargé (échec selon xdist).
        import hardware.views as routed

        with patch.object(routed.motor_client, "send_command", return_value=False):
            response = api_client.post("/api/hardware/calibrate/")
        assert response.status_code == 503
        assert "error" in response.data

    def test_calibrate_post_message_format(self, api_client, mock_ipc):
        """La réponse 202 contient une clé 'message' non vide."""
        response = api_client.post("/api/hardware/calibrate/")
        assert response.status_code == 202
        assert "message" in response.data
        assert isinstance(response.data["message"], str)
        assert len(response.data["message"]) > 0


class TestForceCalibrateView:
    """v6.20 — POST /api/hardware/calibrate/force/ : calibration forcée à 45°."""

    def test_force_post_writes_command_and_returns_202(self, api_client, mock_ipc):
        import hardware.views as routed

        with patch.object(routed.motor_client, "send_command", return_value=True) as mock_send:
            response = api_client.post("/api/hardware/calibrate/force/")
        assert response.status_code == 202
        mock_send.assert_called_once_with("calibrate_force")

    def test_force_post_returns_503_when_motor_client_fails(self, api_client, mock_ipc):
        import hardware.views as routed

        with patch.object(routed.motor_client, "send_command", return_value=False):
            response = api_client.post("/api/hardware/calibrate/force/")
        assert response.status_code == 503


class TestStubRoutes:
    """Routes park, end-session retournent 501 Not Implemented (calibrate livré v6.4)."""

    def test_park_returns_501(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/park/")
        assert response.status_code == 501

    def test_end_session_returns_501(self, api_client, mock_ipc):
        response = api_client.post("/api/hardware/end-session/")
        assert response.status_code == 501


# =============================================================================
# Tracking API Views
# =============================================================================


class TestTrackingStartView:
    def test_start_missing_object(self, api_client, mock_ipc):
        response = api_client.post("/api/tracking/start/", {}, format="json")
        assert response.status_code == 400

    def test_start_unknown_object(self, api_client, mock_ipc):
        """Objet introuvable au catalogue → 404, sans commande au moteur.

        Catalogue simulé : le vrai interrogeait SIMBAD par le réseau."""
        with (
            patch("tracking.views.GestionnaireCatalogue") as cat,
            patch("tracking.views.motor_client") as client,
        ):
            cat.return_value.rechercher.return_value = None
            response = api_client.post(
                "/api/tracking/start/", {"object": "NONEXISTENT_OBJECT_XYZ"}, format="json"
            )
        assert response.status_code == 404
        client.send_command.assert_not_called()


class TestTrackingStartManualCoords:
    """Démarrage du suivi sur coordonnées saisies à la main (v6.17).

    Django résout les vues sous `tracking.views` (sys.path contient web/) :
    c'est ce module qu'il faut patcher, pas `web.tracking.views`.
    """

    def test_start_with_coords_skips_catalogue(self, api_client):
        with (
            patch("tracking.views.GestionnaireCatalogue") as cat,
            patch("tracking.views.motor_client") as client,
        ):
            client.send_command.return_value = True
            response = api_client.post(
                "/api/tracking/start/",
                {"object": "Cible faible", "ra_deg": 83.8221, "dec_deg": -5.3911},
                format="json",
            )
        cat.assert_not_called()
        assert response.status_code == 200
        client.send_command.assert_called_once_with(
            "tracking_start",
            object="Cible faible",
            skip_goto=False,
            ra_deg=83.8221,
            dec_deg=-5.3911,
        )

    @pytest.mark.parametrize(
        "payload",
        [
            {"ra_deg": 360.0, "dec_deg": 10.0},
            {"ra_deg": -1.0, "dec_deg": 10.0},
            {"ra_deg": 10.0, "dec_deg": 90.5},
            {"ra_deg": 10.0, "dec_deg": -91.0},
            {"ra_deg": "abc", "dec_deg": 10.0},
            {"ra_deg": 10.0},
            {"dec_deg": 10.0},
        ],
    )
    def test_start_invalid_coords(self, api_client, payload):
        with patch("tracking.views.motor_client") as client:
            response = api_client.post(
                "/api/tracking/start/", {"object": "X", **payload}, format="json"
            )
        assert response.status_code == 400
        client.send_command.assert_not_called()


class TestManualCoordsView:
    def test_coords_returns_meridian(self, api_client, mock_ipc):
        response = api_client.get("/api/tracking/coords/?ra_deg=83.8221&dec_deg=-5.3911")
        assert response.status_code == 200
        assert response.data["ra_deg"] == 83.8221
        assert response.data["dec_deg"] == -5.3911
        assert isinstance(response.data["meridian_seconds"], int)
        assert "h" in response.data["meridian_time"]
        # Affichage en JNow (comme l'ASIAIR) : M42 a avancé d'environ 0,3° en RA.
        assert 83.9 < response.data["ra_jnow"] < 84.3
        assert response.data["dec_jnow"] == pytest.approx(-5.38, abs=0.05)

    def test_coords_nom_retrouve(self, api_client, mock_ipc):
        """Saisie manuelle : nom de l'objet le plus proche, comme pour l'ASIAIR (6.41.2)."""
        # M33 (Galaxie du Triangle), J2000 01h33m50.9s +30°39'35.8"
        response = api_client.get("/api/tracking/coords/?ra_deg=23.4621&dec_deg=30.6599")
        assert response.data["nom"] == "M33"
        assert response.data["nom_source"] == "OpenNGC"

    def test_coords_sans_objet_connu(self, api_client, mock_ipc):
        with patch("tracking.views.identifier", return_value=None):
            response = api_client.get("/api/tracking/coords/?ra_deg=23.4621&dec_deg=30.6599")
        assert response.status_code == 200
        assert response.data["nom"] is None

    @pytest.mark.parametrize(
        "query",
        [
            "",
            "ra_deg=10",
            "ra_deg=400&dec_deg=0",
            "ra_deg=10&dec_deg=95",
            "ra_deg=x&dec_deg=0",
        ],
    )
    def test_coords_invalid(self, api_client, mock_ipc, query):
        response = api_client.get(f"/api/tracking/coords/?{query}")
        assert response.status_code == 400


class TestAsiairCoordsView:
    """Import de l'AD/Déc pointée par l'ASIAIR (20/10/2026)."""

    def test_asiair_returns_j2000_and_meridian(self, api_client, mock_ipc):
        """L'ASIAIR renvoie du JNow (vérifié par Serge, 20/10) : converti en J2000."""
        from core.config.config_loader import AsiairConfig

        # M31 en JNow (octobre 2026) — J2000 : 10,6847° / +41,2688°
        with (
            patch("tracking.views._asiair_config", return_value=AsiairConfig("10.0.0.5")),
            patch("tracking.views.lire_coordonnees", return_value=(11.06, 41.4193)) as lire,
        ):
            response = api_client.get("/api/tracking/asiair/")
        lire.assert_called_once_with("10.0.0.5", 4400, 3.0)
        assert response.status_code == 200
        assert response.data["ra_deg"] == pytest.approx(10.6847, abs=0.1)
        assert response.data["dec_deg"] == pytest.approx(41.2688, abs=0.05)
        assert isinstance(response.data["meridian_seconds"], int)
        # Affichage : les valeurs brutes de l'ASIAIR, pour coller à son écran.
        assert (response.data["ra_jnow"], response.data["dec_jnow"]) == (11.06, 41.4193)
        # Nom retrouvé d'après la position (6.40.0), catalogue embarqué.
        assert response.data["nom"] == "M31"
        assert response.data["nom_source"] == "OpenNGC"

    def test_asiair_sans_objet_connu(self, api_client, mock_ipc):
        from core.config.config_loader import AsiairConfig

        with (
            patch("tracking.views._asiair_config", return_value=AsiairConfig("10.0.0.5")),
            patch("tracking.views.lire_coordonnees", return_value=(11.06, 41.4193)),
            patch("tracking.views.identifier", return_value=None),
        ):
            response = api_client.get("/api/tracking/asiair/")
        assert response.status_code == 200
        assert response.data["nom"] is None

    def test_asiair_not_configured(self, api_client, mock_ipc):
        from core.config.config_loader import AsiairConfig

        with (
            patch("tracking.views._asiair_config", return_value=AsiairConfig("")),
            patch("tracking.views.lire_coordonnees") as lire,
        ):
            response = api_client.get("/api/tracking/asiair/")
        lire.assert_not_called()
        assert response.status_code == 400
        assert "non configuré" in response.data["error"]

    def test_asiair_unreachable(self, api_client, mock_ipc):
        from core.config.config_loader import AsiairConfig
        from core.hardware.asiair_client import AsiairError

        with (
            patch("tracking.views._asiair_config", return_value=AsiairConfig("10.0.0.5")),
            patch(
                "tracking.views.lire_coordonnees",
                side_effect=AsiairError("ASIAIR injoignable (10.0.0.5:4400) : délai dépassé"),
            ),
        ):
            response = api_client.get("/api/tracking/asiair/")
        assert response.status_code == 502
        assert "délai dépassé" in response.data["error"]


class TestTrackingStopView:
    def test_stop(self, api_client, mock_ipc):
        response = api_client.post("/api/tracking/stop/")
        assert response.status_code == 200


class TestTrackingStatusView:
    def test_status(self, api_client, mock_ipc):
        response = api_client.get("/api/tracking/status/")
        assert response.status_code == 200


class TestObjectListView:
    def test_list_objects_returns_list(self, api_client, mock_ipc):
        """ObjectListView retourne la liste des objets du cache."""
        response = api_client.get("/api/tracking/objects/")
        assert response.status_code == 200
        assert "count" in response.data
        assert "objects" in response.data
        assert isinstance(response.data["objects"], list)


class TestObjectSearchView:
    def test_search_empty_query(self, api_client, mock_ipc):
        response = api_client.get("/api/tracking/search/?q=")
        assert response.status_code == 400

    def test_search_adds_jnow_for_display(self, api_client, mock_ipc):
        found = {"nom": "M42", "ra_deg": 83.8221, "dec_deg": -5.3911}
        with patch("tracking.views.GestionnaireCatalogue") as cat:
            cat.return_value.rechercher.return_value = found
            response = api_client.get("/api/tracking/search/?q=M42")
        assert response.status_code == 200
        assert response.data["ra_deg"] == 83.8221
        assert 83.9 < response.data["ra_jnow"] < 84.3

    def test_search_known_object(self, api_client, mock_ipc):
        """Recherche d'un objet — résultat dépend du cache."""
        response = api_client.get("/api/tracking/search/?q=M42")
        # 200 si trouvé dans le cache, 404 sinon
        assert response.status_code in (200, 404)


class TestConfigStatusView:
    # Note : la résolution d'URL importe l'app sous le nom court ``health.views``
    # (cf. INSTALLED_APPS = "health"), tandis que ``web.health.views`` est un
    # second objet module pour le même fichier. On patche donc le module
    # effectivement servi par l'URL pour que le monkeypatch atteigne la vue.
    def test_config_status_endpoint_lit_le_fichier_ipc(self, api_client, tmp_path, monkeypatch):
        import health.views as health_views

        status_file = tmp_path / "config_status.json"
        status_file.write_text(
            json.dumps(
                {
                    "status": "migrated",
                    "added": ["x"],
                    "removed": [],
                    "backup_timestamp": None,
                    "message": "Configuration migrée",
                }
            )
        )
        monkeypatch.setattr(health_views, "CONFIG_STATUS_FILE", status_file)
        resp = api_client.get("/api/health/config_status/")
        assert resp.status_code == 200
        assert resp.json()["status"] == "migrated"

    def test_config_status_endpoint_absent_renvoie_unchanged(
        self, api_client, tmp_path, monkeypatch
    ):
        import health.views as health_views

        monkeypatch.setattr(health_views, "CONFIG_STATUS_FILE", tmp_path / "absent.json")
        resp = api_client.get("/api/health/config_status/")
        assert resp.status_code == 200
        assert resp.json()["status"] == "unchanged"
