"""Preuves Phase 3 — Config resilience, Django API, shutdown_pi, EncoderView SPI, update_checker."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd() / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
import django

django.setup()

from rest_framework.test import APIClient  # noqa: E402
from core.config.config_loader import ConfigLoader  # noqa: E402
from core.config.config_resilience import DEFAULT_TEMPLATE_PATH, write_user_config  # noqa: E402
from health import views as health_views  # noqa: E402
from health import update_checker  # noqa: E402

print("=== 1. CONFIG_RESILIENCE: CORRUPTION DE config.json ET .config.lastgood.json ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    cfg, bak = tdp / "config.json", tdp / ".config.lastgood.json"
    # 1a. Section dict remplacée par str
    write_user_config(
        {"site": "corrompu"}, config_path=cfg, template_path=DEFAULT_TEMPLATE_PATH, backup_path=bak
    )
    print(
        f"1a write_user_config({{'site': 'corrompu'}}) → SUCCÈS ! cfg['site']={json.loads(cfg.read_text())['site']!r} bak['site']={json.loads(bak.read_text())['site']!r}"
    )
    try:
        ConfigLoader(cfg).load()
        print("   ConfigLoader.load() → OK")
    except Exception as e:
        print(f"   ConfigLoader.load() → CRASH {type(e).__name__}: {e}")

    # 1b. Valeur hors bornes (cycle_timeout_s=0) → écrit dans cfg & bak puis crash ConfigLoader
    cfg2, bak2 = tdp / "config2.json", tdp / ".config2.lastgood.json"
    write_user_config(
        {"cimier": {"cycle_timeout_s": 0}},
        config_path=cfg2,
        template_path=DEFAULT_TEMPLATE_PATH,
        backup_path=bak2,
    )
    try:
        ConfigLoader(cfg2).load()
        print("1b cycle_timeout_s=0 → OK")
    except Exception as e:
        print(f"1b cycle_timeout_s=0 → écrit dans cfg & bak, puis CRASH {type(e).__name__}: {e}")

print("\n=== 2. SHUTDOWN_PI AUTORISE EXTINCTION CIMIER BLOQUÉ À MI-COURSE ===")
with (
    patch.object(health_views, "motor_client") as mc,
    patch.object(health_views, "cimier_client") as cc,
):
    mc.get_motor_status.return_value = {"status": "idle"}
    cc.get_status.return_value = {
        "state": "error",
        "open_switch": False,
        "closed_switch": False,
        "error_message": "cimier_stalled",
    }
    raison = health_views._raison_refus_extinction()
    print(
        f"Cimier state='error', open_switch=False, closed_switch=False → raison_refus={raison!r} (autorisé={raison == ''})"
    )

print("\n=== 3. ENCODER SPI ERROR MASQUÉ PAR EncoderView ET /api/health/encoder/ ===")
client = APIClient()
with tempfile.TemporaryDirectory() as td:
    enc_file = Path(td) / "ems22_position.json"
    enc_file.write_text(
        json.dumps(
            {
                "ts": time.time(),
                "angle": 0.0,
                "raw": 0,
                "status": "SPI ERROR [Errno 5]",
                "calibrated": True,
            }
        )
    )
    with (
        patch(
            "web.common.ipc_client.MotorServiceClient.get_encoder_status",
            return_value=json.loads(enc_file.read_text()),
        ),
        patch.object(
            health_views.motor_client,
            "get_encoder_status",
            return_value=json.loads(enc_file.read_text()),
        ),
        patch.dict(health_views.settings.MOTOR_SERVICE_IPC, {"ENCODER_FILE": str(enc_file)}),
    ):
        r_enc = client.get("/api/hardware/encoder/")
        r_hlth = client.get("/api/health/encoder/")
        print(f"/api/hardware/encoder/ → status={r_enc.status_code} data={r_enc.json()}")
        print(f"/api/health/encoder/   → status={r_hlth.status_code} data={r_hlth.json()}")

print("\n=== 4. VALIDATION API: GOTO angle='nan' ET session/history?limit=abc ===")
with tempfile.TemporaryDirectory() as td:
    cmd_file = Path(td) / "motor_command.json"
    with patch("hardware.views.motor_client") as mc_hw:
        written = {}
        mc_hw.send_command.side_effect = lambda cmd, **kw: (
            written.update({"cmd": cmd, **kw}) or True
        )
        try:
            r_nan = client.post("/api/hardware/goto/", {"angle": "nan"}, format="json")
            print(
                f"POST /api/hardware/goto/ angle='nan' → HTTP {r_nan.status_code}, IPC reçu={written}"
            )
        except Exception as e:
            print(
                f"POST /api/hardware/goto/ angle='nan' → CRASH {type(e).__name__}: {e} | IPC DÉJÀ ÉCRIT={written}"
            )

    try:
        r_lim = client.get("/api/session/history/?limit=abc")
        print(f"GET /api/session/history/?limit=abc → HTTP {r_lim.status_code}")
    except Exception as e:
        print(f"GET /api/session/history/?limit=abc → CRASH {type(e).__name__}: {e}")

print("\n=== 5. CSRF CROSS-SITE FORM POST + ALLOWED_HOSTS=['*'] ===")
csrf_client = APIClient(enforce_csrf_checks=True)
with patch("cimier.views.cimier_client") as cc_view:
    cc_view.send_command.return_value = "cmd-123"
    r_csrf = csrf_client.post(
        "/api/cimier/open/",
        data={},
        content_type="application/x-www-form-urlencoded",
        HTTP_HOST="evil.rebind.example",
    )
    print(
        f"POST form-urlencoded sans CSRF + Host=evil.rebind.example → HTTP {r_csrf.status_code} {r_csrf.json()}"
    )

print("\n=== 6. UPDATE_CHECKER: GET SUPPRIME UN tmp_obj GIT 0 OCTET ===")
with tempfile.TemporaryDirectory() as td:
    repo = Path(td)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "a.txt").write_text("hi")
    subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    tmp_obj = repo / ".git" / "objects" / "ab" / "tmp_obj_inflight"
    tmp_obj.parent.mkdir(parents=True, exist_ok=True)
    tmp_obj.write_bytes(b"")
    with patch.object(update_checker, "PROJECT_ROOT", repo):
        repaired = update_checker.repair_git_objects()
    print(f"tmp_obj_inflight encore présent={tmp_obj.exists()} | repaired={repaired}")
