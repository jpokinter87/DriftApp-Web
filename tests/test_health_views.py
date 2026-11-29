"""
Tests pour web/health/views.py

Couvre :
- _check_file_freshness() : fichier frais/stale/manquant
- _read_ipc_file_content() : JSON valide/vide/corrompu/manquant
- _load_config() : config valide/manquante
- health_check : healthy → 200, unhealthy → 503
- motor_health : healthy/stale/missing
- encoder_health : healthy/stale/missing
- ipc_status : retourne fraîcheur des 3 fichiers
- diagnostic : bundle complet
- check_update : mocked
- apply_update : mocked
"""

import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")

import django

django.setup()

from rest_framework.test import APIClient


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def health_ipc(tmp_path, monkeypatch):
    """Environnement IPC isolé pour les tests health.

    Redirige par monkeypatch (auto-révoqué en fin de test) les chemins lus par
    les vues — via ``settings``, relu à chaque appel — et le singleton
    ``motor_client`` qui, lui, fige ses chemins à la construction. On évite
    ``importlib.reload`` : il rechargeait des modules partagés sans jamais
    restaurer leur état, ce qui faisait fuir les chemins entre tests et
    provoquait des échecs aléatoires sous pytest-xdist (suite parallèle CI).
    """
    from django.conf import settings
    from web.common.ipc_client import motor_client

    cmd_file = tmp_path / "motor_command.json"
    status_file = tmp_path / "motor_status.json"
    encoder_file = tmp_path / "ems22_position.json"

    status_file.write_text(
        json.dumps(
            {
                "status": "idle",
                "position": 45.0,
                "mode": "idle",
                "simulation": True,
                "tracking_object": None,
                "last_update": "2025-01-01T00:00:00",
            }
        )
    )
    encoder_file.write_text(
        json.dumps(
            {
                "angle": 45.0,
                "calibrated": True,
                "status": "OK",
                "raw_value": 512,
            }
        )
    )

    config_file = tmp_path / "config.json"
    config_file.write_text(
        json.dumps(
            {
                "site": {"nom": "Test", "latitude": 44.15},
                "moteur": {"steps_per_revolution": 200, "microsteps": 4, "gear_ratio": 2230},
                "suivi": {"seuil_correction_deg": 0.5},
                "encodeur": {"enabled": True, "calibration_factor": 0.01},
                "simulation": False,
            }
        )
    )

    ipc_settings = {
        "COMMAND_FILE": str(cmd_file),
        "STATUS_FILE": str(status_file),
        "ENCODER_FILE": str(encoder_file),
    }
    monkeypatch.setattr(settings, "MOTOR_SERVICE_IPC", ipc_settings)
    monkeypatch.setattr(settings, "DRIFTAPP_CONFIG", str(config_file))
    monkeypatch.setattr(motor_client, "command_file", cmd_file)
    monkeypatch.setattr(motor_client, "status_file", status_file)
    monkeypatch.setattr(motor_client, "encoder_file", encoder_file)

    return {
        "cmd_file": cmd_file,
        "status_file": status_file,
        "encoder_file": encoder_file,
        "config_file": config_file,
    }


@pytest.fixture
def lenient_freshness(monkeypatch):
    """Désarme la course mtime/STALE_THRESHOLD sur runner lent (CI parallèle).

    Les tests « healthy » des endpoints valident le code (fichiers présents et
    lus → 200), pas le seuil de fraîcheur de 10 s — ce dernier est couvert
    isolément par ``TestCheckFileFreshness``. Sans cela, un runner CI sous
    charge peut dépasser 10 s entre l'écriture du fichier et la requête, et
    rendre un faux 503.

    Les URL chargent ``health.views`` (``web/`` est dans sys.path), module
    distinct de ``web.health.views`` : on patche les deux copies, sinon la vue
    servie garde le seuil réel.
    """
    import health.views
    import web.health.views

    for health_views in (health.views, web.health.views):
        monkeypatch.setattr(health_views, "STALE_THRESHOLD_SEC", 3600.0)


# =============================================================================
# _check_file_freshness
# =============================================================================


class TestCheckFileFreshness:
    def test_fresh_file(self, health_ipc):
        from web.health.views import _check_file_freshness

        result = _check_file_freshness(Path(health_ipc["status_file"]))
        assert result["exists"] is True
        assert result["fresh"] is True
        assert result["age_sec"] is not None

    def test_missing_file(self, health_ipc):
        from web.health.views import _check_file_freshness

        result = _check_file_freshness(Path("/nonexistent/file.json"))
        assert result["exists"] is False
        assert result["fresh"] is False
        assert result["age_sec"] is None

    def test_stale_file(self, health_ipc, tmp_path):
        from web.health.views import _check_file_freshness

        stale_file = tmp_path / "stale.json"
        stale_file.write_text("{}")
        # Set mtime to 60 seconds ago
        old_time = time.time() - 60
        os.utime(stale_file, (old_time, old_time))
        result = _check_file_freshness(stale_file)
        assert result["exists"] is True
        assert result["fresh"] is False


# =============================================================================
# _read_ipc_file_content
# =============================================================================


class TestReadIpcFileContent:
    def test_valid_json(self, health_ipc):
        from web.health.views import _read_ipc_file_content

        result = _read_ipc_file_content(Path(health_ipc["status_file"]))
        assert result["exists"] is True
        assert result["content"]["status"] == "idle"
        assert result["error"] is None
        assert result["empty"] is False

    def test_empty_file(self, health_ipc, tmp_path):
        from web.health.views import _read_ipc_file_content

        empty = tmp_path / "empty.json"
        empty.write_text("")
        result = _read_ipc_file_content(empty)
        assert result["exists"] is True
        assert result["empty"] is True
        assert result["content"] is None

    def test_corrupt_json(self, health_ipc, tmp_path):
        from web.health.views import _read_ipc_file_content

        bad = tmp_path / "bad.json"
        bad.write_text("{invalid json")
        result = _read_ipc_file_content(bad)
        assert result["exists"] is True
        assert "JSON invalide" in result["error"]

    def test_missing_file(self, health_ipc):
        from web.health.views import _read_ipc_file_content

        result = _read_ipc_file_content(Path("/nonexistent.json"))
        assert result["exists"] is False


# =============================================================================
# Health check endpoints
# =============================================================================


class TestHealthCheck:
    def test_healthy(self, api_client, health_ipc, lenient_freshness):
        response = api_client.get("/api/health/")
        assert response.status_code == 200
        assert response.data["healthy"] is True
        assert "components" in response.data

    def test_unhealthy_missing_status(self, api_client, health_ipc):
        health_ipc["status_file"].unlink()
        response = api_client.get("/api/health/")
        assert response.status_code == 503
        assert response.data["healthy"] is False


class TestMotorHealth:
    def test_healthy(self, api_client, health_ipc, lenient_freshness):
        response = api_client.get("/api/health/motor/")
        assert response.status_code == 200
        assert response.data["healthy"] is True

    def test_missing_file(self, api_client, health_ipc):
        health_ipc["status_file"].unlink()
        response = api_client.get("/api/health/motor/")
        assert response.status_code == 503
        assert response.data["status"] == "unavailable"


class TestEncoderHealth:
    def test_healthy(self, api_client, health_ipc, lenient_freshness):
        response = api_client.get("/api/health/encoder/")
        assert response.status_code == 200
        assert response.data["healthy"] is True

    def test_erreur_spi_pas_saine(self, api_client, health_ipc, lenient_freshness):
        """Audit croisé 29/11, constat M5 : « SPI ERROR » répondait healthy=True."""
        payload = {"ts": time.time(), "angle": 0.0, "raw": 0, "status": "SPI ERROR [Errno 5]"}
        health_ipc["encoder_file"].write_text(json.dumps(payload))
        response = api_client.get("/api/health/encoder/")
        assert response.data["healthy"] is False
        assert "SPI ERROR" in response.data["details"]

    def test_valeur_brute_publiee(self, api_client, health_ipc, lenient_freshness):
        data = json.loads(health_ipc["encoder_file"].read_text())
        data["raw"] = 512
        health_ipc["encoder_file"].write_text(json.dumps(data))
        response = api_client.get("/api/health/encoder/")
        assert response.data["details"]["raw"] == 512

    def test_lenient_freshness_atteint_la_vue_servie(
        self, api_client, health_ipc, lenient_freshness
    ):
        """Fichier vieux de 60 s : la fixture doit lever le seuil de la vue servie.

        Les URL chargent ``health.views`` (``web/`` est dans sys.path), un module
        distinct de ``web.health.views`` : patcher le second laissait le seuil réel
        de 10 s, d'où des 503 aléatoires sous charge.
        """
        old = time.time() - 60
        os.utime(health_ipc["encoder_file"], (old, old))
        response = api_client.get("/api/health/encoder/")
        assert response.status_code == 200

    def test_missing_file(self, api_client, health_ipc):
        health_ipc["encoder_file"].unlink()
        response = api_client.get("/api/health/encoder/")
        assert response.status_code == 503
        assert response.data["status"] == "unavailable"


class TestIpcStatus:
    def test_returns_all_files(self, api_client, health_ipc):
        response = api_client.get("/api/health/ipc/")
        assert response.status_code == 200
        assert "files" in response.data
        files = response.data["files"]
        assert "command_file" in files
        assert "status_file" in files
        assert "encoder_file" in files


class TestDiagnostic:
    def test_returns_complete_bundle(self, api_client, health_ipc):
        response = api_client.get("/api/health/diagnostic/")
        assert response.status_code == 200
        data = response.data
        assert "components" in data
        assert "ipc" in data
        assert "config" in data
        assert "timestamp" in data


class TestVersionTuple:
    """Tests pour _version_tuple."""

    def test_version_normale(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("5.4.0") == (5, 4, 0)

    def test_version_deux_segments(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("5.4") == (5, 4)

    def test_version_unknown(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("unknown") == (0,)

    def test_version_vide(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("") == (0,)

    def test_version_none(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple(None) == (0,)

    def test_comparaison_superieure(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("5.5.0") > _version_tuple("5.4.0")

    def test_comparaison_egale(self):
        from web.health.update_checker import _version_tuple

        assert _version_tuple("5.4.0") == _version_tuple("5.4.0")


class TestCheckForUpdatesLogic:
    """Tests pour la logique de check_for_updates."""

    def test_meme_version_pas_de_mise_a_jour(self):
        """Même version locale/distante → update_available=False."""
        from web.health.update_checker import check_for_updates

        with (
            patch("web.health.update_checker.fetch_remote", return_value=True),
            patch("web.health.update_checker.get_local_commit", return_value="abc1234"),
            patch("web.health.update_checker.get_remote_commit", return_value="def5678"),
            patch("web.health.update_checker.count_commits_behind", return_value=3),
            patch("web.health.update_checker.get_local_version", return_value="5.4.0"),
            patch("web.health.update_checker.get_remote_version", return_value="5.4.0"),
        ):
            result = check_for_updates()
            assert result["update_available"] is False

    def test_version_distante_superieure_mise_a_jour(self):
        """Version distante > locale → update_available=True."""
        from web.health.update_checker import check_for_updates

        with (
            patch("web.health.update_checker.fetch_remote", return_value=True),
            patch("web.health.update_checker.get_local_commit", return_value="abc1234"),
            patch("web.health.update_checker.get_remote_commit", return_value="def5678"),
            patch("web.health.update_checker.count_commits_behind", return_value=5),
            patch("web.health.update_checker.get_local_version", return_value="5.4.0"),
            patch("web.health.update_checker.get_remote_version", return_value="5.5.0"),
            patch("web.health.update_checker.get_commit_messages", return_value=["abc feat"]),
        ):
            result = check_for_updates()
            assert result["update_available"] is True
            assert result["commits_behind"] == 5

    def test_fetch_echoue_pas_de_mise_a_jour(self):
        """Fetch échoue → update_available=False."""
        from web.health.update_checker import check_for_updates

        with (
            patch("web.health.update_checker.fetch_remote", return_value=False),
            patch("web.health.update_checker.get_local_commit", return_value="abc1234"),
            patch("web.health.update_checker.get_remote_commit", return_value="def5678"),
            patch("web.health.update_checker.count_commits_behind", return_value=3),
            patch("web.health.update_checker.get_local_version", return_value="5.4.0"),
            patch("web.health.update_checker.get_remote_version", return_value="5.5.0"),
        ):
            result = check_for_updates()
            assert result["update_available"] is False
            assert result["fetch_success"] is False

    def test_version_locale_superieure_pas_de_mise_a_jour(self):
        """Version locale > distante (hotfix terrain) → update_available=False."""
        from web.health.update_checker import check_for_updates

        with (
            patch("web.health.update_checker.fetch_remote", return_value=True),
            patch("web.health.update_checker.get_local_commit", return_value="abc1234"),
            patch("web.health.update_checker.get_remote_commit", return_value="def5678"),
            patch("web.health.update_checker.count_commits_behind", return_value=1),
            patch("web.health.update_checker.get_local_version", return_value="5.5.0"),
            patch("web.health.update_checker.get_remote_version", return_value="5.4.0"),
        ):
            result = check_for_updates()
            assert result["update_available"] is False


class TestCheckUpdate:
    def test_check_update_success(self, api_client, health_ipc):
        mock_result = {"update_available": False, "local_version": "5.4.0"}
        # La vue routée est health.views (app "health") : son import relatif charge
        # health.update_checker, pas web.health.update_checker. Patcher l'autre nom
        # laissait passer un vrai git fetch, rouge en CI dès qu'un push suivait.
        with patch("health.update_checker.check_for_updates", return_value=mock_result):
            response = api_client.get("/api/health/update/check/")
            assert response.status_code == 200
            assert response.data["update_available"] is False

    def test_check_update_error(self, health_ipc):
        """check_update retourne 500 si check_for_updates lève une exception."""
        from rest_framework.test import APIRequestFactory
        from web.health.views import check_update

        factory = APIRequestFactory()
        request = factory.get("/api/health/update/check/")
        with patch("web.health.update_checker.check_for_updates", side_effect=OSError("git error")):
            response = check_update(request)
        assert response.status_code == 500
        assert "error" in response.data


class TestApplyUpdate:
    def test_apply_script_missing(self, api_client, health_ipc):
        # Django route via l'app "health" (INSTALLED_APPS + include('health.urls')),
        # donc la vue exécutée est health.views.apply_update. À cause du
        # sys.path.insert(web) du bootstrap, web.health.views et health.views sont
        # deux objets module distincts : il faut patcher CELUI que Django utilise,
        # sinon le patch est sans effet (échec aléatoire sous xdist : 200 ≠ 500).
        with patch("health.views.UPDATE_SCRIPT", Path("/nonexistent/script.sh")):
            response = api_client.post("/api/health/update/apply/")
            assert response.status_code == 500
            assert response.data["success"] is False


class TestRestartServices:
    """POST /api/health/restart/ — appliquer une config sans SSH.

    Même piège de routage que TestApplyUpdate : patcher `health.views`, le
    module que Django exécute réellement.
    """

    def _fake_run(self, returncode=0, stderr=""):
        class _Result:
            def __init__(self):
                self.returncode = returncode
                self.stdout = ""
                self.stderr = stderr

        return _Result()

    def _script_writing(self, status_file, payload, returncode=0):
        """Double fidèle : le vrai script écrit son rapport en s'exécutant."""

        def _run(*args, **kwargs):
            status_file.write_text(json.dumps(payload), encoding="utf-8")
            return self._fake_run(returncode=returncode)

        return _run

    def test_script_missing_returns_500(self, api_client):
        with patch("health.views.RESTART_SCRIPT", Path("/nonexistent/restart.sh")):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 500
        assert response.data["success"] is False

    def test_successful_restart_reports_each_service(self, api_client, tmp_path):
        status_file = tmp_path / "restart_status.json"
        payload = {
            "done": True,
            "message": "Services redémarrés",
            "services": [
                {"name": "ems22d.service", "state": "active"},
                {"name": "motor_service.service", "state": "active"},
                {"name": "cimier_service.service", "state": "active"},
            ],
        }
        with (
            patch("health.views.RESTART_STATUS_FILE", status_file),
            patch(
                "health.views.subprocess.run",
                side_effect=self._script_writing(status_file, payload),
            ),
        ):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 200
        assert response.data["success"] is True
        assert len(response.data["services"]) == 3

    def test_failed_service_is_reported_as_error(self, api_client, tmp_path):
        status_file = tmp_path / "restart_status.json"
        payload = {
            "done": True,
            "message": "1 service(s) non redémarré(s)",
            "services": [{"name": "cimier_service.service", "state": "failed"}],
        }
        with (
            patch("health.views.RESTART_STATUS_FILE", status_file),
            patch(
                "health.views.subprocess.run",
                side_effect=self._script_writing(status_file, payload, returncode=1),
            ),
        ):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 500
        assert response.data["success"] is False
        assert response.data["services"][0]["state"] == "failed"

    def test_sudo_refusal_is_explained(self, api_client, tmp_path):
        # Sudoers pas encore redéployé sur le Pi : le message doit le dire.
        with (
            patch("health.views.RESTART_STATUS_FILE", tmp_path / "absent.json"),
            patch(
                "health.views.subprocess.run",
                return_value=self._fake_run(returncode=1, stderr="sudo: a password is required"),
            ),
        ):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 500
        assert "sudo" in response.data["error"].lower()

    def test_timeout_is_reported(self, api_client, tmp_path):
        import subprocess as _sp

        with (
            patch("health.views.RESTART_STATUS_FILE", tmp_path / "absent.json"),
            patch("health.views.subprocess.run", side_effect=_sp.TimeoutExpired("cmd", 60)),
        ):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 500
        assert "timeout" in response.data["error"].lower()

    def test_get_is_not_allowed(self, api_client):
        # Une action matérielle ne doit jamais partir sur une simple navigation.
        assert api_client.get("/api/health/restart/").status_code == 405

    def test_stale_status_is_not_reported_when_the_script_never_ran(self, api_client, tmp_path):
        # Un rapport laissé par un redémarrage précédent ne doit pas être
        # présenté comme le résultat de celui-ci (sudo refusé → rien n'a tourné).
        status_file = tmp_path / "restart_status.json"
        status_file.write_text(
            json.dumps({"services": [{"name": "ems22d.service", "state": "active"}]}),
            encoding="utf-8",
        )
        with (
            patch("health.views.RESTART_STATUS_FILE", status_file),
            patch(
                "health.views.subprocess.run",
                return_value=self._fake_run(returncode=1, stderr="sudo: authentication required"),
            ),
        ):
            response = api_client.post("/api/health/restart/")
        assert response.status_code == 500
        assert response.data["services"] == []
        assert not status_file.exists()


class TestShutdownPi:
    """GET/POST /api/health/shutdown/ — bouton « Éteindre le Pi » du dashboard.

    Refus tant que la session n'est pas rangée (suivi, ou cimier non confirmé
    fermé) ; un moteur muet ne bloque pas. Patcher `health.views` (cf. TestApplyUpdate).
    """

    RANGE_MOTEUR = {"status": "idle"}
    RANGE_CIMIER = {"state": "idle", "open_switch": False, "closed_switch": True}

    def _etats(self, moteur=None, cimier=None):
        from unittest.mock import MagicMock

        motor = MagicMock()
        motor.get_motor_status.return_value = moteur or self.RANGE_MOTEUR
        cim = MagicMock()
        cim.get_status.return_value = cimier or self.RANGE_CIMIER
        return (
            patch("health.views.motor_client", motor),
            patch("health.views.cimier_client", cim),
        )

    def _get(self, api_client, **etats):
        p1, p2 = self._etats(**etats)
        with p1, p2:
            return api_client.get("/api/health/shutdown/")

    def test_autorise_quand_tout_est_range(self, api_client):
        response = self._get(api_client)
        assert response.status_code == 200
        assert response.data["allowed"] is True

    def test_refuse_pendant_le_suivi(self, api_client):
        response = self._get(api_client, moteur={"status": "tracking"})
        assert response.data["allowed"] is False
        assert "suivi" in response.data["reason"].lower()

    def test_refuse_pendant_un_deplacement(self, api_client):
        for status in ("moving", "initializing", "calibrating"):
            response = self._get(api_client, moteur={"status": status})
            assert response.data["allowed"] is False, status

    def test_refuse_cimier_ouvert(self, api_client):
        response = self._get(
            api_client, cimier={"state": "idle", "open_switch": True, "closed_switch": False}
        )
        assert response.data["allowed"] is False
        assert "cimier" in response.data["reason"].lower()

    def test_refuse_cimier_en_mouvement(self, api_client):
        response = self._get(api_client, cimier={"state": "cycle", "open_switch": False})
        assert response.data["allowed"] is False

    def test_cimier_desactive_ne_bloque_pas(self, api_client):
        response = self._get(api_client, cimier={"state": "disabled", "open_switch": True})
        assert response.data["allowed"] is True

    def test_moteur_muet_ne_bloque_pas(self, api_client):
        response = self._get(api_client, moteur={"status": "unknown"})
        assert response.data["allowed"] is True

    # Audit croisé 29/11, constat C5 (décision JP) : sans butée « fermé »
    # confirmée, le Pi ne s'éteint pas depuis l'UI (le bouton du Pi reste).
    def test_refuse_cimier_service_muet(self, api_client):
        response = self._get(api_client, cimier={"state": "unknown"})
        assert response.data["allowed"] is False
        assert "fermé" in response.data["reason"]

    def test_refuse_cimier_arrete_a_mi_course(self, api_client):
        for state in ("idle", "error", "cooldown"):
            response = self._get(
                api_client,
                cimier={"state": state, "open_switch": False, "closed_switch": False},
            )
            assert response.data["allowed"] is False, state

    def test_post_refuse_sans_lancer_le_script(self, api_client):
        p1, p2 = self._etats(moteur={"status": "tracking"})
        with p1, p2, patch("health.views.subprocess.run") as run:
            response = api_client.post("/api/health/shutdown/")
        assert response.status_code == 409
        assert response.data["success"] is False
        run.assert_not_called()

    def test_post_lance_le_script_via_sudo(self, api_client):
        from unittest.mock import MagicMock

        p1, p2 = self._etats()
        resultat = MagicMock(returncode=0, stdout="SHUTDOWN_SCHEDULED\n", stderr="")
        with p1, p2, patch("health.views.subprocess.run", return_value=resultat) as run:
            response = api_client.post("/api/health/shutdown/")
        assert response.status_code == 200
        assert response.data["success"] is True
        commande = run.call_args[0][0]
        assert commande[:2] == ["sudo", "-n"]
        assert commande[2].endswith("scripts/shutdown_pi.sh")

    def test_post_echec_du_script_remonte(self, api_client):
        from unittest.mock import MagicMock

        p1, p2 = self._etats()
        resultat = MagicMock(
            returncode=1, stdout="SHUTDOWN_REFUSED not a Raspberry Pi\n", stderr=""
        )
        with p1, p2, patch("health.views.subprocess.run", return_value=resultat):
            response = api_client.post("/api/health/shutdown/")
        assert response.status_code == 500
        assert response.data["success"] is False
        assert "Raspberry Pi" in response.data["error"]


# =============================================================================
# Contrôle du matériel au démarrage (27/11)
# =============================================================================


class TestHardwareCheck:
    @pytest.fixture
    def pi(self, tmp_path, monkeypatch, health_ipc):
        from django.conf import settings

        port = tmp_path / "ttyACM0"
        port.touch()
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"motor_driver": {"serial": {"port": str(port)}}}))
        monkeypatch.setattr(settings, "DRIFTAPP_CONFIG", config)
        (tmp_path / "ems22_position.json").write_text(
            json.dumps({"ts": time.time(), "status": "OK", "gpio_chip": "gpiochip15"})
        )
        monkeypatch.setattr(
            "core.hardware.hardware_detector.HardwareDetector.is_raspberry_pi",
            staticmethod(lambda: True),
        )
        return tmp_path

    def test_hors_pi_inactif(self, api_client, monkeypatch):
        monkeypatch.setattr(
            "core.hardware.hardware_detector.HardwareDetector.is_raspberry_pi",
            staticmethod(lambda: False),
        )
        response = api_client.get("/api/health/hardware_check/")
        assert response.status_code == 200
        assert response.json()["etat"] == "inactif"

    def test_sur_pi_reference_puis_panne(self, api_client, pi):
        r = api_client.get("/api/health/hardware_check/").json()
        assert r["etat"] == "ok"
        assert r["empreinte"]["capteur_45"] is True
        assert (pi / "hardware_reference.json").exists()

        (pi / "ttyACM0").unlink()
        r = api_client.get("/api/health/hardware_check/").json()
        assert r["etat"] == "panne"
        assert r["pannes"] == ["pico"]
