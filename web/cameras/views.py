"""Caméras Tapo du dashboard (v6.34) : liste et image JPEG à la demande.

GET /api/cameras/                          → {enabled, refresh_s, cameras: [...]}
GET /api/cameras/<ciel|cimier|acces>/snapshot.jpg[?hd=1] → image/jpeg (404 inconnue, 503 indisponible)
"""

from pathlib import Path

from django.conf import settings
from django.http import HttpResponse, JsonResponse

from core.config.config_loader import load_config
from core.hardware.camera_snapshot import CAMERAS, CameraError, CameraSnapshots
from core.hardware.hardware_detector import HardwareDetector

_snapshots = CameraSnapshots()


def _config():
    """Relu à chaque requête : un changement de la page Configuration s'applique sans redémarrer."""
    cfg = load_config(Path(settings.DRIFTAPP_CONFIG))
    simulated = cfg.simulation or not HardwareDetector.is_raspberry_pi()
    return cfg.cameras, simulated


def cameras_view(request):
    cams, simulated = _config()
    return JsonResponse(
        {
            "enabled": cams.enabled or simulated,
            "simulated": simulated,
            "refresh_s": cams.refresh_s,
            "cameras": [
                {
                    "id": cam_id,
                    "label": label,
                    "configured": simulated or bool(getattr(cams, f"{cam_id}_host")),
                }
                for cam_id, label in CAMERAS.items()
            ],
        }
    )


def snapshot_view(request, cam_id):
    if cam_id not in CAMERAS:
        return JsonResponse({"error": f"Caméra inconnue : {cam_id}"}, status=404)
    cams, simulated = _config()
    hd = request.GET.get("hd") == "1"
    try:
        jpeg = _snapshots.get(cams, cam_id, hd=hd, simulated=simulated)
    except CameraError as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    response = HttpResponse(jpeg, content_type="image/jpeg")
    response["Cache-Control"] = "no-store"
    return response
