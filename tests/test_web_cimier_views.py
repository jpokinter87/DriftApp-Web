"""
Tests pour les vues API Django du module cimier (v6.0 Phase 1).

Couvre :
- CimierServiceClient (singleton IPC)
- Vues : OpenView, CloseView, StopView, StatusView
- Réponses 503 quand l'IPC est indisponible
- AC-6 : aucune IP en dur dans les fichiers Python livrés

Pattern : monkeypatch direct des attributs `command_file` / `status_file`
du singleton `cimier_client`, plus simple et robuste que le reload-after-
patch utilisé pour le moteur (le moteur lit aussi `encoder_file` et a
besoin du reload pour des raisons historiques).
"""

import json
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
os.environ.setdefault("DRIFTAPP_DEBUG", "1")

import django  # noqa: E402

django.setup()

from rest_framework.test import APIClient  # noqa: E402


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def mock_cimier_ipc(tmp_path, monkeypatch):
    """Pointe le singleton cimier_client vers tmp_path/{cimier_command,cimier_status}.json."""
    cmd_file = tmp_path / "cimier_command.json"
    status_file = tmp_path / "cimier_status.json"
    alert_file = tmp_path / "cimier_alert.json"

    from web.common.cimier_client import cimier_client

    monkeypatch.setattr(cimier_client, "command_file", cmd_file)
    monkeypatch.setattr(cimier_client, "status_file", status_file)
    monkeypatch.setattr(cimier_client, "alert_file", alert_file)

    yield {
        "cmd_file": cmd_file,
        "status_file": status_file,
        "alert_file": alert_file,
    }


# =============================================================================
# Vues commandes — open / close / stop
# =============================================================================


class TestCimierViewsCommands:
    def test_open_writes_command_to_ipc(self, api_client, mock_cimier_ipc):
        response = api_client.post("/api/cimier/open/", {}, format="json")

        assert response.status_code == 200
        assert response.json()["action"] == "open"
        assert mock_cimier_ipc["cmd_file"].exists()

        payload = json.loads(mock_cimier_ipc["cmd_file"].read_text())
        assert payload["action"] == "open"
        assert "id" in payload and len(payload["id"]) >= 16  # uuid4 string

    def test_close_writes_command_to_ipc(self, api_client, mock_cimier_ipc):
        response = api_client.post("/api/cimier/close/", {}, format="json")

        assert response.status_code == 200
        assert response.json()["action"] == "close"

        payload = json.loads(mock_cimier_ipc["cmd_file"].read_text())
        assert payload["action"] == "close"
        assert "id" in payload

    def test_stop_writes_command_to_ipc(self, api_client, mock_cimier_ipc):
        response = api_client.post("/api/cimier/stop/", {}, format="json")

        assert response.status_code == 200
        assert response.json()["action"] == "stop"

        payload = json.loads(mock_cimier_ipc["cmd_file"].read_text())
        assert payload["action"] == "stop"

    def test_each_command_uses_unique_id(self, api_client, mock_cimier_ipc):
        api_client.post("/api/cimier/open/", {}, format="json")
        first = json.loads(mock_cimier_ipc["cmd_file"].read_text())["id"]

        api_client.post("/api/cimier/close/", {}, format="json")
        second = json.loads(mock_cimier_ipc["cmd_file"].read_text())["id"]

        assert first != second

    def test_open_returns_503_when_ipc_unwritable(self, api_client, mock_cimier_ipc):
        from web.common.cimier_client import cimier_client

        with patch.object(cimier_client, "send_command", return_value=False):
            response = api_client.post("/api/cimier/open/", {}, format="json")

        assert response.status_code == 503
        assert "error" in response.json()


# =============================================================================
# Vue status
# =============================================================================


class TestCimierViewsStatus:
    def test_status_returns_payload_when_file_exists(self, api_client, mock_cimier_ipc):
        status_payload = {
            "state": "cycle",
            "phase": "cycle_poll",
            "last_action": "open",
            "command_id": "abc-123",
            "error_message": "",
            "pico_state": "opening",
            "last_update": "2026-05-02T12:34:56",
        }
        mock_cimier_ipc["status_file"].write_text(json.dumps(status_payload))

        response = api_client.get("/api/cimier/status/")

        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "cycle"
        assert body["phase"] == "cycle_poll"
        assert body["pico_state"] == "opening"

    def test_status_forwards_rain_heater_payload(self, api_client, mock_cimier_ipc):
        status_payload = {
            "state": "idle",
            "phase": "idle",
            "last_action": None,
            "command_id": None,
            "error_message": "",
            "last_update": "2026-09-10T12:34:56",
            "rain": {
                "state": "dry",
                "armed": True,
                "heater": {
                    "configured": True,
                    "on": True,
                    "last_command_ok": True,
                    "error": None,
                },
            },
        }
        mock_cimier_ipc["status_file"].write_text(json.dumps(status_payload))

        response = api_client.get("/api/cimier/status/")

        assert response.status_code == 200
        body = response.json()
        assert body["rain"]["heater"] == {
            "configured": True,
            "on": True,
            "last_command_ok": True,
            "error": None,
        }

    def test_status_returns_unknown_when_file_missing(self, api_client, mock_cimier_ipc):
        # Le status_file n'existe pas (pas de write au préalable)
        assert not mock_cimier_ipc["status_file"].exists()

        response = api_client.get("/api/cimier/status/")

        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "unknown"
        assert "error" in body


class TestCimierAlert:
    """Erreur cimier gardée sur disque jusqu'à acquittement (6.31.8)."""

    ALERT = {
        "error_message": "cimier_stalled",
        "action": "close",
        "first_at": "2026-11-06T21:42:10+00:00",
        "last_at": "2026-11-07T03:10:00+00:00",
        "count": 36,
    }

    def test_status_includes_alert(self, api_client, mock_cimier_ipc):
        mock_cimier_ipc["status_file"].write_text(json.dumps({"state": "idle"}))
        mock_cimier_ipc["alert_file"].write_text(json.dumps(self.ALERT))
        body = api_client.get("/api/cimier/status/").json()
        assert body["alert"] == self.ALERT

    def test_status_includes_alert_when_service_down(self, api_client, mock_cimier_ipc):
        mock_cimier_ipc["alert_file"].write_text(json.dumps(self.ALERT))
        body = api_client.get("/api/cimier/status/").json()
        assert body["state"] == "unknown"
        assert body["alert"]["count"] == 36

    def test_status_without_alert(self, api_client, mock_cimier_ipc):
        mock_cimier_ipc["status_file"].write_text(json.dumps({"state": "idle"}))
        assert "alert" not in api_client.get("/api/cimier/status/").json()

    def test_ack_removes_alert(self, api_client, mock_cimier_ipc):
        mock_cimier_ipc["alert_file"].write_text(json.dumps(self.ALERT))
        response = api_client.post("/api/cimier/alert/ack/", {}, format="json")
        assert response.status_code == 200
        assert not mock_cimier_ipc["alert_file"].exists()

    def test_ack_without_alert_is_ok(self, api_client, mock_cimier_ipc):
        response = api_client.post("/api/cimier/alert/ack/", {}, format="json")
        assert response.status_code == 200


# =============================================================================
# AC-6 — aucune IP en dur dans le code Python livré
# =============================================================================


class TestNoHardcodedIps:
    def test_no_hardcoded_ips_in_web_cimier(self):
        """Grep `192\\.168\\.` sur les 5 fichiers Python livrés en Tâche 1."""
        files = [
            PROJECT_ROOT / "web" / "cimier" / "__init__.py",
            PROJECT_ROOT / "web" / "cimier" / "apps.py",
            PROJECT_ROOT / "web" / "cimier" / "urls.py",
            PROJECT_ROOT / "web" / "cimier" / "views.py",
            PROJECT_ROOT / "web" / "common" / "cimier_client.py",
        ]
        ip_pattern = re.compile(r"192\.168\.\d+")

        offenders = []
        for f in files:
            assert f.exists(), f"Fichier manquant: {f}"
            content = f.read_text()
            if ip_pattern.search(content):
                offenders.append(str(f))

        assert offenders == [], (
            f"IPs en dur détectées dans : {offenders}. Les chemins/IPs "
            "doivent vivre dans data/config.json (CimierConfig) et "
            "settings.CIMIER_SERVICE_IPC, jamais dans le code Python."
        )


# =============================================================================
# AC-4 (sub-plan v6.0-04-01) — AutomationView GET + POST
# =============================================================================


@pytest.fixture
def writable_config_file(tmp_path, monkeypatch):
    """Pointe settings.DRIFTAPP_CONFIG vers un fichier tmp + payload réaliste."""
    from django.conf import settings as dj_settings

    cfg = {
        "site": {
            "latitude": 44.15,
            "longitude": 5.23,
            "altitude": 800,
            "nom": "Test",
            "fuseau": "Europe/Paris",
        },
        "moteur": {
            "gpio_pins": {"dir": 17, "step": 18},
            "steps_per_revolution": 200,
            "microsteps": 4,
            "gear_ratio": 2230,
            "steps_correction_factor": 1.08849,
            "motor_delay_base": 0.002,
            "motor_delay_min": 0.00001,
            "motor_delay_max": 0.01,
            "max_speed_steps_per_sec": 1000,
            "acceleration_steps_per_sec2": 500,
        },
        "suivi": {
            "seuil_correction_deg": 0.5,
            "intervalle_verification_sec": 60,
            "abaque_file": "data/Loi_coupole.xlsx",
        },
        "encodeur": {"enabled": True, "spi": {}, "mecanique": {}},
        "cimier": {
            "enabled": True,
            "automation": {"mode": "manual"},
        },
    }
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(cfg, indent=2))
    monkeypatch.setattr(dj_settings, "DRIFTAPP_CONFIG", str(config_file))
    return config_file


class TestAutomationView:
    def test_get_returns_configured_mode_and_status_triggers(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        # Config user choice = full ; service confirme = full → cohérents.
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"] = {"mode": "full"}
        writable_config_file.write_text(json.dumps(cfg))
        # Service vivant : last_update = datetime.now() (heure locale naive,
        # format service via cimier_ipc_manager.py:118 et motor_service.py:393).
        from datetime import datetime as _dt

        fresh_iso = _dt.now().isoformat()
        status_payload = {
            "state": "idle",
            "mode": "full",
            "next_open_at": "2026-05-15T21:30:00+00:00",
            "next_close_at": "2026-05-16T04:45:00+00:00",
            "last_update": fresh_iso,
        }
        mock_cimier_ipc["status_file"].write_text(json.dumps(status_payload))
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "full"  # source = config.json (choix user)
        assert body["service_mode"] == "full"  # service en mémoire
        assert body["service_running"] is True  # last_update frais
        assert body["mode_apply_pending"] is False  # mêmes valeurs → pas de restart
        assert body["next_open_at"] == "2026-05-15T21:30:00+00:00"
        assert body["next_close_at"] == "2026-05-16T04:45:00+00:00"

    def test_get_returns_apply_pending_when_config_differs_from_service_mode(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        # Config user choice = full (vient de POSTer) ; service en mémoire = manual
        # (pas redémarré) → l'UI doit afficher le choix user + apply_pending=True.
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"] = {"mode": "full"}
        writable_config_file.write_text(json.dumps(cfg))
        from datetime import datetime as _dt

        fresh_iso = _dt.now().isoformat()
        status_payload = {
            "state": "idle",
            "mode": "manual",
            "next_open_at": None,
            "next_close_at": None,
            "last_update": fresh_iso,
        }
        mock_cimier_ipc["status_file"].write_text(json.dumps(status_payload))
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "full"
        assert body["service_mode"] == "manual"
        assert body["service_running"] is True
        assert body["mode_apply_pending"] is True

    def test_get_apply_pending_false_when_service_down(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        """Service arrêté (last_update absent ou stale > 90s) → apply_pending=False
        car le hot-reload ne se fera jamais. Évite l'UX "application en cours" qui
        ne se résout jamais quand cimier_service est down."""
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"] = {"mode": "full"}
        writable_config_file.write_text(json.dumps(cfg))
        # Status présent mais last_update vieux de 5 min.
        from datetime import datetime as _dt, timedelta

        stale_iso = (_dt.now() - timedelta(minutes=5)).isoformat()
        status_payload = {
            "state": "idle",
            "mode": "manual",
            "last_update": stale_iso,
        }
        mock_cimier_ipc["status_file"].write_text(json.dumps(status_payload))
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "full"
        assert body["service_mode"] == "manual"
        assert body["service_running"] is False  # stale > 90s
        # Apply pending est False car le service ne va pas appliquer.
        assert body["mode_apply_pending"] is False

    def test_get_returns_manual_default_when_config_section_absent(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"].pop("automation", None)
        writable_config_file.write_text(json.dumps(cfg))
        # status_file absent → service rapporte aussi 'manual' (fallback unknown).
        assert not mock_cimier_ipc["status_file"].exists()
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "manual"
        assert body["service_mode"] == "manual"
        assert body["service_running"] is False
        assert body["mode_apply_pending"] is False
        assert body["next_open_at"] is None
        assert body["next_close_at"] is None

    def test_get_handles_legacy_enabled_true(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        # Rétro-compat : config legacy avec enabled=true (sans clé `mode`)
        # doit être lue comme "full".
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"] = {"enabled": True}
        writable_config_file.write_text(json.dumps(cfg))
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "full"

    def test_post_valid_mode_persists_to_config_json(self, api_client, writable_config_file):
        response = api_client.post("/api/cimier/automation/", {"mode": "semi"}, format="json")
        assert response.status_code == 200
        body = response.json()
        # `apply_pending` (et non `restart_required`) : le cimier_service
        # recharge le mode au prochain tick scheduler (≤60s), sans restart.
        assert body["mode"] == "semi"
        assert body["applied"] is True
        assert body["apply_pending"] is True
        # La réponse porte désormais aussi l'état de la protection pluie (2026-08).
        assert body["rain_protection"] is False
        # Fichier réécrit avec mode="semi"
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["automation"]["mode"] == "semi"
        # Reste de la config préservé
        assert cfg["site"]["nom"] == "Test"
        assert cfg["moteur"]["gear_ratio"] == 2230

    def test_post_invalid_mode_returns_400_and_does_not_modify_config(
        self, api_client, writable_config_file
    ):
        original = writable_config_file.read_text()
        response = api_client.post("/api/cimier/automation/", {"mode": "yolo"}, format="json")
        assert response.status_code == 400
        body = response.json()
        assert "error" in body
        assert set(body["valid"]) == {"manual", "semi", "full"}
        # Config inchangée
        assert writable_config_file.read_text() == original

    def test_post_missing_mode_returns_400(self, api_client, writable_config_file):
        response = api_client.post("/api/cimier/automation/", {}, format="json")
        assert response.status_code == 400

    def test_post_strips_legacy_enabled_key(self, api_client, writable_config_file):
        # Pré-écriture : config legacy avec enabled
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"] = {"enabled": True}
        writable_config_file.write_text(json.dumps(cfg))
        response = api_client.post("/api/cimier/automation/", {"mode": "semi"}, format="json")
        assert response.status_code == 200
        cfg_after = json.loads(writable_config_file.read_text())
        assert cfg_after["cimier"]["automation"]["mode"] == "semi"
        assert "enabled" not in cfg_after["cimier"]["automation"]


class TestAutomationViewSecours:
    """Audit croisé 29/11, constat m7 : l'armement pluie n'était pas reporté
    dans .config.lastgood.json (perdu en cas de restauration) et config.json
    passait en mode 0600."""

    def test_copie_de_secours_et_droits_conserves(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        import os
        import stat

        os.chmod(writable_config_file, 0o644)
        response = api_client.post(
            "/api/cimier/automation/", {"rain_protection": True}, format="json"
        )
        assert response.status_code == 200
        secours = writable_config_file.parent / ".config.lastgood.json"
        assert (
            json.loads(secours.read_text())["cimier"]["weather_provider"]["protection_enabled"]
            is True
        )
        # Lisible par les autres comptes (umask), et non 0600 (NamedTemporaryFile).
        assert stat.S_IMODE(writable_config_file.stat().st_mode) & 0o044 == 0o044


class TestAutomationViewRainProtection:
    """La case « Protection pluie » voyage sur l'endpoint automation existant."""

    def test_get_returns_rain_protection_false_by_default(
        self, api_client, mock_cimier_ipc, writable_config_file
    ):
        response = api_client.get("/api/cimier/automation/")
        assert response.status_code == 200
        assert response.json()["rain_protection"] is False

    def test_get_reflects_configured_value(self, api_client, mock_cimier_ipc, writable_config_file):
        cfg = json.loads(writable_config_file.read_text())
        cfg.setdefault("cimier", {})["weather_provider"] = {"protection_enabled": True}
        writable_config_file.write_text(json.dumps(cfg))
        response = api_client.get("/api/cimier/automation/")
        assert response.json()["rain_protection"] is True

    def test_read_rain_protection_returns_false_when_cimier_section_malformed(
        self, writable_config_file
    ):
        # `cimier` n'est pas un dict (config corrompue) : défaut prudent False,
        # pas d'AttributeError (durcissement écart au plan, cf. rapport).
        # Testé en appel direct de la méthode plutôt que via GET /automation/ :
        # ce dernier appelle d'abord `_read_configured_mode`, qui partage la
        # même fragilité mais n'a pas été durci (hors périmètre de cette tâche)
        # et lèverait avant d'atteindre `_read_rain_protection`.
        from web.cimier.views import AutomationView

        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"] = "not-a-dict"
        writable_config_file.write_text(json.dumps(cfg))
        assert AutomationView._read_rain_protection() is False

    def test_post_persists_rain_protection(self, api_client, writable_config_file):
        response = api_client.post(
            "/api/cimier/automation/", {"rain_protection": True}, format="json"
        )
        assert response.status_code == 200
        assert response.json()["rain_protection"] is True
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["weather_provider"]["protection_enabled"] is True

    def test_post_rain_protection_preserves_rest_of_config(self, api_client, writable_config_file):
        api_client.post("/api/cimier/automation/", {"rain_protection": True}, format="json")
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["site"]["nom"] == "Test"
        assert cfg["moteur"]["gear_ratio"] == 2230

    def test_post_mode_alone_leaves_rain_protection_untouched(
        self, api_client, writable_config_file
    ):
        api_client.post("/api/cimier/automation/", {"rain_protection": True}, format="json")
        api_client.post("/api/cimier/automation/", {"mode": "full"}, format="json")
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["weather_provider"]["protection_enabled"] is True
        assert cfg["cimier"]["automation"]["mode"] == "full"

    def test_post_rain_protection_alone_leaves_mode_untouched(
        self, api_client, writable_config_file
    ):
        api_client.post("/api/cimier/automation/", {"mode": "semi"}, format="json")
        api_client.post("/api/cimier/automation/", {"rain_protection": True}, format="json")
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["automation"]["mode"] == "semi"

    def test_post_both_fields_at_once(self, api_client, writable_config_file):
        response = api_client.post(
            "/api/cimier/automation/", {"mode": "semi", "rain_protection": True}, format="json"
        )
        assert response.status_code == 200
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["automation"]["mode"] == "semi"
        assert cfg["cimier"]["weather_provider"]["protection_enabled"] is True

    def test_post_can_disarm(self, api_client, writable_config_file):
        api_client.post("/api/cimier/automation/", {"rain_protection": True}, format="json")
        api_client.post("/api/cimier/automation/", {"rain_protection": False}, format="json")
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["weather_provider"]["protection_enabled"] is False

    def test_post_invalid_mode_still_rejected(self, api_client, writable_config_file):
        response = api_client.post("/api/cimier/automation/", {"mode": "yolo"}, format="json")
        assert response.status_code == 400

    def test_post_rejects_non_boolean_rain_protection(self, api_client, writable_config_file):
        # `bool("false")` vaut True en Python — un piège de coercition sur un
        # organe de sécurité (armement). Doit être rejeté avant toute écriture,
        # pour les deux formes usuelles : chaîne et entier.
        original = writable_config_file.read_text()

        response_str = api_client.post(
            "/api/cimier/automation/", {"rain_protection": "false"}, format="json"
        )
        assert response_str.status_code == 400
        assert writable_config_file.read_text() == original

        response_int = api_client.post(
            "/api/cimier/automation/", {"rain_protection": 0}, format="json"
        )
        assert response_int.status_code == 400
        assert writable_config_file.read_text() == original


class TestAutomationViewAntifreezeProtection:
    """La case « Protection antigel » (6.39.0) suit la même mécanique que la pluie."""

    def test_get_returns_false_by_default(self, api_client, mock_cimier_ipc, writable_config_file):
        response = api_client.get("/api/cimier/automation/")
        assert response.json()["antifreeze_protection"] is False

    def test_post_persists_and_leaves_rain_untouched(self, api_client, writable_config_file):
        api_client.post("/api/cimier/automation/", {"rain_protection": True}, format="json")
        response = api_client.post(
            "/api/cimier/automation/", {"antifreeze_protection": True}, format="json"
        )
        assert response.status_code == 200
        assert response.json()["antifreeze_protection"] is True
        assert response.json()["rain_protection"] is True
        cfg = json.loads(writable_config_file.read_text())
        assert cfg["cimier"]["antifreeze"]["enabled"] is True
        assert cfg["cimier"]["weather_provider"]["protection_enabled"] is True

    def test_get_reflects_configured_value(self, api_client, mock_cimier_ipc, writable_config_file):
        cfg = json.loads(writable_config_file.read_text())
        cfg.setdefault("cimier", {})["antifreeze"] = {"enabled": True}
        writable_config_file.write_text(json.dumps(cfg))
        assert api_client.get("/api/cimier/automation/").json()["antifreeze_protection"] is True

    def test_post_rejects_non_boolean(self, api_client, writable_config_file):
        original = writable_config_file.read_text()
        response = api_client.post(
            "/api/cimier/automation/", {"antifreeze_protection": "true"}, format="json"
        )
        assert response.status_code == 400
        assert writable_config_file.read_text() == original


# =============================================================================
# AC-5 (sub-plan v6.0-04-01) — ParkingSessionView POST atomique
# =============================================================================


@pytest.fixture
def mock_motor_ipc(tmp_path, monkeypatch):
    """Pointe settings.MOTOR_SERVICE_IPC['COMMAND_FILE'/'STATUS_FILE'] vers tmp."""
    from django.conf import settings as dj_settings

    motor_cmd = tmp_path / "motor_command.json"
    motor_status = tmp_path / "motor_status.json"
    # Status « aucun suivi en cours » : la vue parking attend cette confirmation
    # avant d'émettre le GOTO (cf. MotorIpcWriter.wait_tracking_stopped).
    motor_status.write_text(json.dumps({"status": "idle", "tracking_object": None}))
    new_ipc = dict(dj_settings.MOTOR_SERVICE_IPC)
    new_ipc["COMMAND_FILE"] = str(motor_cmd)
    new_ipc["STATUS_FILE"] = str(motor_status)
    monkeypatch.setattr(dj_settings, "MOTOR_SERVICE_IPC", new_ipc)
    return motor_cmd


class TestParkingSessionView:
    def test_post_emits_three_ipc_writes_and_returns_200(
        self,
        api_client,
        mock_cimier_ipc,
        mock_motor_ipc,
        writable_config_file,
    ):
        # ParkingSessionView lit parking_target_azimuth_deg de config.json (45.0 default)
        response = api_client.post("/api/cimier/parking-session/", {}, format="json")
        assert response.status_code == 200
        body = response.json()
        assert body["applied"] is True
        assert body["tracking_stopped"] is True
        assert body["goto_parking_sent"] is True
        assert body["cimier_close_sent"] is True
        assert body["parking_target_deg"] == 45.0
        # IPC cimier : last write = close
        cimier_payload = json.loads(mock_cimier_ipc["cmd_file"].read_text())
        assert cimier_payload["action"] == "close"
        # IPC motor : dernier write = goto 45 (writes successifs au même fichier,
        # tracking_stop puis goto, donc on lit le dernier).
        motor_payload = json.loads(mock_motor_ipc.read_text())
        assert motor_payload["command"] == "park"
        assert motor_payload["angle"] == 45.0

    def test_post_uses_configured_parking_target_azimuth(
        self,
        api_client,
        mock_cimier_ipc,
        mock_motor_ipc,
        writable_config_file,
    ):
        # Override du parking target dans la config
        cfg = json.loads(writable_config_file.read_text())
        cfg["cimier"]["automation"]["parking_target_azimuth_deg"] = 180.0
        writable_config_file.write_text(json.dumps(cfg))
        response = api_client.post("/api/cimier/parking-session/", {}, format="json")
        assert response.status_code == 200
        body = response.json()
        assert body["parking_target_deg"] == 180.0
        motor_payload = json.loads(mock_motor_ipc.read_text())
        assert motor_payload["angle"] == 180.0

    def test_post_returns_503_when_cimier_close_fails(
        self,
        api_client,
        mock_cimier_ipc,
        mock_motor_ipc,
        writable_config_file,
    ):
        from web.common.cimier_client import cimier_client

        # cimier IPC down (send_command renvoie False)
        with patch.object(cimier_client, "send_command", return_value=False):
            response = api_client.post("/api/cimier/parking-session/", {}, format="json")
        assert response.status_code == 503
        body = response.json()
        assert body["applied"] is False
        # Motor commands quand même envoyées (best-effort)
        assert body["tracking_stopped"] is True
        assert body["goto_parking_sent"] is True
        assert body["cimier_close_sent"] is False
        assert "error" in body

    def test_get_method_not_allowed(self, api_client):
        response = api_client.get("/api/cimier/parking-session/")
        assert response.status_code == 405
