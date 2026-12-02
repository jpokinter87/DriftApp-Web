"""
Health check endpoints pour DriftApp Web.

Fournit un endpoint /api/health/ qui vérifie l'état de tous les composants :
- Motor Service (processus de contrôle moteur)
- Encoder Daemon (lecture position encodeur)
- Fichiers IPC (communication inter-processus)

Endpoints de mise à jour :
- GET /api/health/update/check/  -> Vérifie si mise à jour disponible
- POST /api/health/update/apply/ -> Applique la mise à jour

Usage:
    GET /api/health/        -> État global de tous les composants
    GET /api/health/motor/  -> État détaillé du Motor Service
    GET /api/health/encoder/ -> État détaillé de l'Encoder Daemon
"""

import json
import logging
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.http import FileResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core.hardware.daemon_encoder_reader import statut_encodeur_valide
from core.utils.log_paths import logs_root
from driftapp_web.context_processors import _get_version
from health.logs_zip import build_logs_zip
from web.common.cimier_client import cimier_client
from web.common.ipc_client import motor_client

logger = logging.getLogger(__name__)


# Seuil en secondes pour considérer un fichier comme "stale"
STALE_THRESHOLD_SEC = 10.0


def _check_file_freshness(file_path: Path) -> dict:
    """
    Vérifie si un fichier IPC existe et est récent.

    Args:
        file_path: Chemin vers le fichier à vérifier

    Returns:
        dict avec 'exists', 'age_sec', 'fresh'
    """
    if not file_path.exists():
        return {"exists": False, "age_sec": None, "fresh": False}

    try:
        mtime = file_path.stat().st_mtime
        age_sec = time.time() - mtime
        return {
            "exists": True,
            "age_sec": round(age_sec, 1),
            "fresh": age_sec < STALE_THRESHOLD_SEC,
        }
    except OSError:
        return {"exists": False, "age_sec": None, "fresh": False}


def _check_motor_service() -> dict:
    """
    Vérifie l'état du Motor Service.

    Returns:
        dict avec 'healthy', 'status', 'details'
    """
    status_file = Path(settings.MOTOR_SERVICE_IPC["STATUS_FILE"])
    file_check = _check_file_freshness(status_file)

    if not file_check["exists"]:
        return {
            "healthy": False,
            "status": "unavailable",
            "details": "Fichier status non trouvé - Motor Service non démarré",
            "file": file_check,
        }

    if not file_check["fresh"]:
        return {
            "healthy": False,
            "status": "stale",
            "details": f"Fichier status trop ancien ({file_check['age_sec']}s)",
            "file": file_check,
        }

    # Lire le contenu du status
    motor_status = motor_client.get_motor_status()

    if motor_status.get("status") == "unknown":
        return {
            "healthy": False,
            "status": "error",
            "details": motor_status.get("error", "Erreur inconnue"),
            "file": file_check,
        }

    return {
        "healthy": True,
        "status": motor_status.get("status", "unknown"),
        "details": {
            "mode": motor_status.get("mode"),
            "position": motor_status.get("position"),
            "simulation": motor_status.get("simulation", False),
            "tracking_object": motor_status.get("tracking_object"),
        },
        "file": file_check,
    }


def _check_encoder_daemon() -> dict:
    """
    Vérifie l'état de l'Encoder Daemon.

    Returns:
        dict avec 'healthy', 'status', 'details'
    """
    encoder_file = Path(settings.MOTOR_SERVICE_IPC["ENCODER_FILE"])
    file_check = _check_file_freshness(encoder_file)

    if not file_check["exists"]:
        return {
            "healthy": False,
            "status": "unavailable",
            "details": "Fichier encodeur non trouvé - Daemon non démarré",
            "file": file_check,
        }

    if not file_check["fresh"]:
        return {
            "healthy": False,
            "status": "stale",
            "details": f"Fichier encodeur trop ancien ({file_check['age_sec']}s)",
            "file": file_check,
        }

    # Lire le contenu
    encoder_status = motor_client.get_encoder_status()

    if encoder_status.get("status") == "unavailable":
        return {
            "healthy": False,
            "status": "error",
            "details": encoder_status.get("error", "Erreur inconnue"),
            "file": file_check,
        }

    statut = encoder_status.get("status", "OK")
    if not statut_encodeur_valide(statut):
        # Erreur SPI publiée par ems22d (angle=0) : pas sain (audit M5).
        return {
            "healthy": False,
            "status": "error",
            "details": f"Encodeur en erreur : {statut}",
            "file": file_check,
        }

    return {
        "healthy": True,
        "status": statut,
        "details": {
            "angle": encoder_status.get("angle"),
            "calibrated": encoder_status.get("calibrated", False),
            "raw": encoder_status.get("raw"),
        },
        "file": file_check,
    }


def _check_ipc_files() -> dict:
    """
    Vérifie l'état des fichiers IPC.

    Returns:
        dict avec l'état de chaque fichier
    """
    return {
        "command_file": _check_file_freshness(Path(settings.MOTOR_SERVICE_IPC["COMMAND_FILE"])),
        "status_file": _check_file_freshness(Path(settings.MOTOR_SERVICE_IPC["STATUS_FILE"])),
        "encoder_file": _check_file_freshness(Path(settings.MOTOR_SERVICE_IPC["ENCODER_FILE"])),
    }


@api_view(["GET"])
def health_check(request):
    """
    Endpoint principal de health check.

    Retourne l'état de tous les composants du système.
    HTTP 200 si tout est sain, HTTP 503 si un composant est défaillant.
    """
    motor = _check_motor_service()
    encoder = _check_encoder_daemon()

    # Le système est healthy si Motor Service ET Encoder sont OK
    overall_healthy = motor["healthy"] and encoder["healthy"]

    response_data = {
        "healthy": overall_healthy,
        "timestamp": datetime.now().isoformat(),
        "components": {"motor_service": motor, "encoder_daemon": encoder},
    }

    status_code = 200 if overall_healthy else 503
    return Response(response_data, status=status_code)


@api_view(["GET"])
def motor_health(request):
    """
    Health check détaillé du Motor Service uniquement.
    """
    motor = _check_motor_service()
    motor["timestamp"] = datetime.now().isoformat()

    status_code = 200 if motor["healthy"] else 503
    return Response(motor, status=status_code)


@api_view(["GET"])
def encoder_health(request):
    """
    Health check détaillé de l'Encoder Daemon uniquement.
    """
    encoder = _check_encoder_daemon()
    encoder["timestamp"] = datetime.now().isoformat()

    status_code = 200 if encoder["healthy"] else 503
    return Response(encoder, status=status_code)


@api_view(["GET"])
def ipc_status(request):
    """
    Statut des fichiers IPC (pour debug).
    """
    return Response({"timestamp": datetime.now().isoformat(), "files": _check_ipc_files()})


def _read_ipc_file_content(file_path: Path) -> dict:
    """
    Lit le contenu brut d'un fichier IPC.

    Returns:
        dict avec 'exists', 'content', 'error', 'empty'
    """
    if not file_path.exists():
        return {"exists": False, "content": None, "error": "Fichier non trouvé", "empty": False}

    try:
        with open(file_path, "r") as f:
            text = f.read().strip()

        # Fichier vide = état normal pour motor_command.json (après traitement)
        if not text:
            return {"exists": True, "content": None, "error": None, "empty": True}

        content = json.loads(text)
        return {"exists": True, "content": content, "error": None, "empty": False}
    except json.JSONDecodeError as e:
        return {"exists": True, "content": None, "error": f"JSON invalide: {e}", "empty": False}
    except (OSError, IOError) as e:
        return {"exists": True, "content": None, "error": str(e), "empty": False}


def _load_config() -> dict:
    """
    Charge la configuration depuis config.json.
    """
    try:
        config_path = settings.DRIFTAPP_CONFIG
        with open(config_path, "r") as f:
            config = json.load(f)

        # Extraire les infos essentielles (sans les commentaires)
        return {
            "site": config.get("site", {}),
            "thresholds": config.get("thresholds", {}),
            "suivi": config.get("suivi", {}),
            "moteur": {
                "steps_per_revolution": config.get("moteur", {}).get("steps_per_revolution"),
                "microsteps": config.get("moteur", {}).get("microsteps"),
                "gear_ratio": config.get("moteur", {}).get("gear_ratio"),
                "motor_delay_base": config.get("moteur", {}).get("motor_delay_base"),
            },
            "encodeur": {
                "enabled": config.get("encodeur", {}).get("enabled"),
                "calibration_factor": config.get("encodeur", {}).get("calibration_factor"),
            },
            "simulation": config.get("simulation", False),
        }
    except (OSError, IOError, json.JSONDecodeError, KeyError) as e:
        return {"error": str(e)}


@api_view(["GET"])
def diagnostic(request):
    """
    Endpoint de diagnostic complet pour la page système.

    Retourne toutes les informations nécessaires à l'affichage :
    - État des composants
    - Contenu brut des fichiers IPC
    - Configuration active
    """
    motor = _check_motor_service()
    encoder = _check_encoder_daemon()

    # Contenu brut des fichiers IPC
    ipc_contents = {
        "motor_status": _read_ipc_file_content(Path(settings.MOTOR_SERVICE_IPC["STATUS_FILE"])),
        "encoder_position": _read_ipc_file_content(
            Path(settings.MOTOR_SERVICE_IPC["ENCODER_FILE"])
        ),
        "motor_command": _read_ipc_file_content(Path(settings.MOTOR_SERVICE_IPC["COMMAND_FILE"])),
    }

    # Fraîcheur des fichiers
    ipc_freshness = _check_ipc_files()

    # Configuration
    config = _load_config()

    return Response(
        {
            "timestamp": datetime.now().isoformat(),
            "overall_healthy": motor["healthy"] and encoder["healthy"],
            "components": {"motor_service": motor, "encoder_daemon": encoder},
            "ipc": {"contents": ipc_contents, "freshness": ipc_freshness},
            "config": config,
        }
    )


# =============================================================================
# Endpoints de mise à jour (refactor v5.8.0)
# =============================================================================
# Architecture :
#   POST /api/health/update/apply/  → lance scripts/update_driftapp.sh en détaché
#   GET  /api/health/update/status/ → lit logs/update_status.json (survit aux
#                                     restarts de Django pendant la MàJ)
#
# Le script écrit sa progression dans logs/update_status.json avant chaque
# étape. Le frontend poll cet endpoint toutes les 1s jusqu'à done=true.

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
UPDATE_SCRIPT = PROJECT_ROOT / "scripts" / "update_driftapp.sh"
UPDATE_STATUS_FILE = PROJECT_ROOT / "logs" / "update_status.json"
UPDATE_LOG_FILE = PROJECT_ROOT / "logs" / "update.log"

# Redémarrage des services backend (2026-08) : une configuration modifiée
# depuis /configuration/ ne s'applique qu'après relance des services qui la
# lisent. Script dédié, whitelisté dans le sudoers.
RESTART_SCRIPT = PROJECT_ROOT / "scripts" / "restart_services.sh"
RESTART_STATUS_FILE = PROJECT_ROOT / "logs" / "restart_status.json"

# Extinction du Pi (6.29.0) : bouton du dashboard, au lieu de couper le courant.
SHUTDOWN_SCRIPT = PROJECT_ROOT / "scripts" / "shutdown_pi.sh"
MOTEUR_EN_ACTIVITE = ("tracking", "moving", "initializing", "calibrating")

# Rapport de résilience config (chantier A) écrit par les entry points dans l'IPC.
CONFIG_STATUS_FILE = Path("/dev/shm/config_status.json")


@api_view(["GET"])
def config_status_view(request):
    """État du noyau de résilience config (chantier A). Lu depuis l'IPC."""
    try:
        with CONFIG_STATUS_FILE.open(encoding="utf-8") as f:
            return Response(json.load(f))
    except (OSError, json.JSONDecodeError):
        return Response(
            {
                "status": "unchanged",
                "added": [],
                "removed": [],
                "backup_timestamp": None,
                "message": "",
            }
        )


@api_view(["GET"])
def hardware_check(request):
    """Contrôle du matériel au démarrage (27/11), affiché par le dashboard.

    Compare l'empreinte du matériel (noyau, contrôleur GPIO, encodeur, capteur 45°,
    Pico) à la dernière connue bonne : filet après une mise à jour du système du Pi.
    Hors Raspberry Pi (dev) : `etat = "inactif"`, rien n'est lu ni écrit.
    """
    import os

    from core.hardware.hardware_detector import HardwareDetector
    from core.hardware.hardware_fingerprint import verifier

    if not HardwareDetector.is_raspberry_pi():
        return Response({"etat": "inactif"})

    try:
        ems22 = json.loads(Path(settings.MOTOR_SERVICE_IPC["ENCODER_FILE"]).read_text())
    except (OSError, ValueError):
        ems22 = None
    try:
        config = json.loads(Path(settings.DRIFTAPP_CONFIG).read_text())
        pico_port = config.get("motor_driver", {}).get("serial", {}).get("port")
    except (OSError, ValueError, AttributeError):
        pico_port = None

    ref_path = Path(settings.DRIFTAPP_CONFIG).parent / "hardware_reference.json"
    try:
        result = verifier(ems22, pico_port, os.uname().release, time.time(), ref_path)
    except OSError as e:
        logger.exception("Contrôle du matériel impossible")
        return Response({"etat": "erreur", "message": f"Contrôle du matériel impossible : {e}"})
    if result["etat"] != "ok":
        logger.warning(f"hardware_check | {result['etat']} | {result['message']}")
    return Response(result)


@api_view(["GET"])
def check_update(request):
    """
    Vérifie si une mise à jour est disponible.

    Compare le HEAD local avec origin/main après un git fetch.

    Returns:
        JSON avec update_available, local_version, commits_behind,
        commit_messages, files_changed, config_files_affected, etc.
    """
    from .update_checker import check_for_updates

    try:
        result = check_for_updates()
        result["timestamp"] = datetime.now().isoformat()
        return Response(result)
    except (subprocess.SubprocessError, OSError, RuntimeError) as e:
        logger.exception("Erreur lors de la vérification des mises à jour")
        return Response(
            {"error": str(e), "update_available": False, "timestamp": datetime.now().isoformat()},
            status=500,
        )


@api_view(["POST"])
def apply_update(request):
    """
    Lance le script de mise à jour en détaché (via sudo NOPASSWD).

    Le script écrit sa progression dans logs/update_status.json que le
    frontend poll via /api/health/update/status/.

    `data/config.json` est dé-tracké et auto-migré au boot : le pull ne le
    touche plus, aucune stratégie de config à arbitrer.
    """
    from .update_checker import get_local_commit

    if not UPDATE_SCRIPT.exists():
        return Response(
            {"success": False, "error": f"Script introuvable : {UPDATE_SCRIPT}"}, status=500
        )

    old_commit = get_local_commit()
    logger.info(f"Lancement script MàJ depuis {old_commit}")

    # Reset du fichier de status (au cas où une ancienne MàJ l'aurait laissé)
    try:
        if UPDATE_STATUS_FILE.exists():
            UPDATE_STATUS_FILE.unlink()
    except OSError:
        pass

    try:
        # Le script s'auto-détache (nohup en background). Retour immédiat
        # avec "UPDATE_STARTED pid=XXX" via stdout.
        cmd = ["sudo", "-n", str(UPDATE_SCRIPT)]
        result = subprocess.run(
            cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=10
        )

        output = (result.stdout or "").strip()
        if result.returncode == 0 and "UPDATE_STARTED" in output:
            logger.info(f"Script MàJ lancé : {output}")
            return Response(
                {
                    "success": True,
                    "message": "Mise à jour lancée",
                    "old_commit": old_commit,
                    "detach_info": output,
                }
            )

        # Échec du lancement
        err = (result.stderr or "").strip() or output or "Erreur inconnue"
        logger.error(f"Lancement script MàJ échoué (rc={result.returncode}) : {err}")
        return Response(
            {
                "success": False,
                "error": f"Lancement du script échoué : {err}",
                "old_commit": old_commit,
            },
            status=500,
        )

    except subprocess.TimeoutExpired:
        logger.warning("Timeout au lancement du script MàJ")
        return Response(
            {
                "success": False,
                "error": "Timeout au lancement du script",
                "old_commit": old_commit,
            },
            status=500,
        )
    except (subprocess.SubprocessError, OSError) as e:
        logger.exception("Erreur au lancement du script MàJ")
        return Response(
            {
                "success": False,
                "error": str(e),
                "old_commit": old_commit,
            },
            status=500,
        )


@api_view(["GET"])
def update_status(request):
    """
    Renvoie l'état courant de la mise à jour en cours (ou la dernière).

    Lit logs/update_status.json écrit par update_driftapp.sh.
    Si le fichier n'existe pas → aucune MàJ n'a jamais été lancée.
    """
    if not UPDATE_STATUS_FILE.exists():
        return Response(
            {
                "phase": "idle",
                "step": 0,
                "total": 5,
                "message": "Aucune mise à jour en cours",
                "success": None,
                "done": True,
                "error": None,
                "timestamp": None,
            }
        )

    try:
        with open(UPDATE_STATUS_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if not content:
            return Response(
                {
                    "phase": "starting",
                    "step": 0,
                    "total": 5,
                    "message": "Initialisation...",
                    "success": None,
                    "done": False,
                    "error": None,
                    "timestamp": None,
                }
            )
        return Response(json.loads(content))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Lecture update_status.json échouée : {e}")
        return Response(
            {
                "phase": "error",
                "step": 0,
                "total": 5,
                "message": "Fichier de status illisible",
                "success": False,
                "done": False,
                "error": str(e),
                "timestamp": None,
            },
            status=500,
        )


@api_view(["POST"])
def restart_services(request):
    """
    Redémarre les services backend (encodeur, moteur, cimier, surveillance ASIAIR) via sudo.

    Une modification enregistrée depuis /configuration/ n'a d'effet qu'après
    relance des services qui lisent data/config.json. Sans cet endpoint, la
    page Configuration exige un accès SSH — impossible à distance.

    Django n'est **pas** redémarré : il porte cette requête, et son cache de
    configuration est déjà invalidé à la sauvegarde.

    Appel synchrone (le script prend quelques secondes) : la réponse porte
    l'état final de chaque service, lu dans logs/restart_status.json.
    """
    if not RESTART_SCRIPT.exists():
        return Response(
            {
                "success": False,
                "error": f"Script introuvable : {RESTART_SCRIPT}",
                "services": [],
            },
            status=500,
        )

    logger.info("Redémarrage des services demandé depuis l'interface")

    # Écarter le rapport du redémarrage précédent : si le script ne démarre
    # pas (sudoers absent), on ne doit pas présenter d'anciens états comme
    # étant le résultat de cette demande.
    try:
        RESTART_STATUS_FILE.unlink()
    except OSError:
        pass

    try:
        result = subprocess.run(
            ["sudo", "-n", str(RESTART_SCRIPT)],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        logger.warning("Timeout au redémarrage des services")
        return Response(
            {
                "success": False,
                "error": "Timeout : le redémarrage a dépassé 60 s",
                "services": [],
            },
            status=500,
        )
    except (subprocess.SubprocessError, OSError) as e:
        logger.exception("Erreur au redémarrage des services")
        return Response({"success": False, "error": str(e), "services": []}, status=500)

    # Le script détaille chaque service ; on s'y fie de préférence au code de
    # retour, qui ne dit pas lequel a échoué.
    report = {}
    try:
        with open(RESTART_STATUS_FILE, "r", encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError):
        report = {}

    services = report.get("services", [])

    if result.returncode == 0:
        logger.info("Services redémarrés : %s", services)
        return Response(
            {
                "success": True,
                "message": report.get("message", "Services redémarrés"),
                "services": services,
            }
        )

    err = (result.stderr or "").strip() or report.get("message") or "Erreur inconnue"
    logger.error("Redémarrage échoué (rc=%s) : %s", result.returncode, err)
    return Response(
        {
            "success": False,
            "error": err,
            "services": services,
        },
        status=500,
    )


def _raison_refus_extinction() -> str:
    """Raison de refuser l'extinction, ou "" si la session est rangée.

    Un moteur muet ne bloque pas. Le cimier, lui, doit être confirmé fermé par
    ses butées (audit C5, décision JP du 29/11) : éteint, le Pi ne protège plus
    de la pluie un cimier bloqué à mi-course. Le bouton du Pi reste la sortie.
    """
    if motor_client.get_motor_status().get("status") in MOTEUR_EN_ACTIVITE:
        return "La coupole suit un objet ou se déplace : arrêtez d'abord le suivi."
    cimier = cimier_client.get_status()
    if cimier.get("state") == "disabled":
        return ""
    if cimier.get("state") == "cycle" or cimier.get("open_switch") is True:
        return "Le cimier est ouvert ou en mouvement : fermez-le d'abord."
    if cimier.get("closed_switch") is not True:
        return (
            "Le cimier n'est pas confirmé fermé (butée « fermé » non lue) : "
            "vérifiez-le, ou éteignez par le bouton du Pi."
        )
    return ""


def logs_zip(request):
    """Télécharge le zip de tout logs/ (bouton « 📦 Logs », 6.37.0).

    Lecture seule : remplace le zip fait à la main, qui a effacé logs/ le
    02/12/2026. Le zip passe par un fichier temporaire (logs/ fait des dizaines
    de Mo) supprimé à la fermeture de la réponse.
    """
    out = tempfile.TemporaryFile()
    skipped = build_logs_zip(logs_root(), out, version=_get_version())
    if skipped:
        logger.warning("Zip des logs : %d fichier(s) illisible(s) : %s", len(skipped), skipped)
    out.seek(0)
    filename = f"driftapp_logs_{datetime.now().strftime('%Y-%m-%d_%H%M')}.zip"
    return FileResponse(out, as_attachment=True, filename=filename, content_type="application/zip")


@api_view(["GET", "POST"])
def shutdown_pi(request):
    """Éteint proprement le Raspberry Pi (bouton du dashboard, 6.29.0).

    GET : dit si l'extinction est permise, et sinon pourquoi.
    POST : revérifie, puis lance scripts/shutdown_pi.sh via sudo ; le script
    programme l'arrêt 3 s plus tard pour que cette réponse parte avant.
    """
    raison = _raison_refus_extinction()
    if request.method == "GET":
        return Response({"allowed": not raison, "reason": raison})

    if raison:
        return Response({"success": False, "error": raison}, status=409)

    logger.info("Extinction du Pi demandée depuis le dashboard")
    try:
        result = subprocess.run(
            ["sudo", "-n", str(SHUTDOWN_SCRIPT)],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (subprocess.SubprocessError, OSError) as e:
        logger.exception("Erreur au lancement de l'extinction")
        return Response({"success": False, "error": str(e)}, status=500)

    if result.returncode == 0:
        return Response({"success": True, "message": "Extinction en cours"})

    err = (result.stderr or "").strip() or (result.stdout or "").strip() or "Erreur inconnue"
    logger.error("Extinction échouée (rc=%s) : %s", result.returncode, err)
    return Response({"success": False, "error": err}, status=500)
