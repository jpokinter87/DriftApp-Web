"""
Vues API REST pour le contrôle hardware (moteur, encodeur).
"""

import math

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.hardware.daemon_encoder_reader import statut_encodeur_valide
from web.common.ipc_client import motor_client


def _nombre_fini(valeur) -> float:
    """float(valeur), ValueError si non fini : NaN partait dans l'IPC (audit M10)."""
    nombre = float(valeur)
    if not math.isfinite(nombre):
        raise ValueError(f"valeur non finie : {valeur!r}")
    return nombre


def _vitesse(valeur) -> float:
    """Délai moteur strictement positif (s/pas)."""
    vitesse = _nombre_fini(valeur)
    if vitesse <= 0:
        raise ValueError(f"vitesse non positive : {valeur!r}")
    return vitesse


class GotoView(APIView):
    """
    POST /api/hardware/goto/

    Effectue un GOTO vers une position absolue.

    Body:
        angle: float (0-360)
        speed: float (optionnel, delay en secondes)
    """

    def post(self, request):
        angle = request.data.get("angle")

        if angle is None:
            return Response({"error": "Angle requis"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            angle = _nombre_fini(angle) % 360
        except (TypeError, ValueError):
            return Response({"error": "Angle invalide"}, status=status.HTTP_400_BAD_REQUEST)

        speed = request.data.get("speed")
        params = {"angle": angle}
        if speed is not None:
            try:
                params["speed"] = _vitesse(speed)
            except (TypeError, ValueError):
                return Response({"error": "Vitesse invalide"}, status=status.HTTP_400_BAD_REQUEST)

        success = motor_client.send_command("goto", **params)

        if success:
            return Response({"message": f"GOTO vers {angle:.1f}° lancé", "target": angle})
        else:
            return Response(
                {"error": "Impossible de communiquer avec Motor Service"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class JogView(APIView):
    """
    POST /api/hardware/jog/

    Effectue une rotation relative.

    Body:
        delta: float (degrés, + = horaire)
        speed: float (optionnel)
    """

    def post(self, request):
        delta = request.data.get("delta")

        if delta is None:
            return Response({"error": "Delta requis"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            delta = _nombre_fini(delta)
        except (TypeError, ValueError):
            return Response({"error": "Delta invalide"}, status=status.HTTP_400_BAD_REQUEST)

        speed = request.data.get("speed")
        params = {"delta": delta}
        if speed is not None:
            try:
                params["speed"] = _vitesse(speed)
            except (TypeError, ValueError):
                return Response({"error": "Vitesse invalide"}, status=status.HTTP_400_BAD_REQUEST)

        success = motor_client.send_command("jog", **params)

        if success:
            return Response({"message": f"Rotation de {delta:+.1f}° lancée", "delta": delta})
        else:
            return Response(
                {"error": "Impossible de communiquer avec Motor Service"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class StopView(APIView):
    """
    POST /api/hardware/stop/

    Arrête immédiatement tout mouvement.
    """

    def post(self, request):
        success = motor_client.send_command("stop")

        if success:
            return Response({"message": "Arrêt demandé"})
        else:
            return Response(
                {"error": "Impossible de communiquer avec Motor Service"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class ContinuousView(APIView):
    """
    POST /api/hardware/continuous/

    Démarre un mouvement continu dans une direction.

    Body:
        direction: str ('cw' ou 'ccw')
    """

    def post(self, request):
        direction = request.data.get("direction", "cw")

        if direction not in ("cw", "ccw"):
            return Response(
                {"error": "Direction invalide (cw ou ccw)"}, status=status.HTTP_400_BAD_REQUEST
            )

        success = motor_client.send_command("continuous", direction=direction)

        if success:
            return Response(
                {
                    "message": f"Mouvement continu {direction.upper()} démarré",
                    "direction": direction,
                }
            )
        else:
            return Response(
                {"error": "Impossible de communiquer avec Motor Service"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class EncoderView(APIView):
    """
    GET /api/hardware/encoder/

    Retourne la position de l'encodeur.
    En mode simulation, utilise la position du Motor Service.
    """

    def get(self, request):
        encoder_data = motor_client.get_encoder_status()

        # Si le daemon encodeur n'est pas disponible, essayer d'utiliser
        # la position du Motor Service (mode simulation)
        if "error" in encoder_data:
            motor_status = motor_client.get_motor_status()

            # En mode simulation, utiliser la position du Motor Service
            if motor_status.get("simulation", False):
                return Response(
                    {
                        "angle": motor_status.get("position", 0),
                        "calibrated": True,
                        "status": "simulation",
                        "raw": 0,
                        "last_calibration_at": None,
                        "simulation": True,
                    }
                )

            # Sinon, retourner l'erreur mais avec status 200 pour éviter
            # les erreurs console répétitives
            return Response(
                {
                    "angle": motor_status.get("position", 0),
                    "calibrated": False,
                    "status": "unavailable",
                    "raw": 0,
                    "last_calibration_at": None,
                    "error": encoder_data.get("error", "Daemon encodeur non disponible"),
                }
            )

        # last_calibration_at : timestamp ISO du dernier recalage sur le
        # microswitch 45°. Change à chaque franchissement → le frontend l'utilise
        # pour signaler « switch atteint » lors d'une recherche manuelle (v6.7.1).
        payload = {
            "angle": encoder_data.get("angle", 0),
            "calibrated": encoder_data.get("calibrated", False),
            "status": encoder_data.get("status", "unknown"),
            "raw": encoder_data.get("raw", 0),
            "last_calibration_at": encoder_data.get("last_calibration_at"),
        }
        # Erreur SPI : ems22d publie angle=0 ; « error » fait passer l'UI en
        # ABSENT au lieu d'un encodeur vert à 0,00° (audit M5).
        if not statut_encodeur_valide(payload["status"]):
            payload["error"] = f"Encodeur en erreur : {payload['status']}"
        return Response(payload)


class MotorStatusView(APIView):
    """
    GET /api/hardware/status/

    Retourne l'état complet du Motor Service.
    """

    def get(self, request):
        data = motor_client.get_motor_status()

        # Enrichir avec le temps avant passage au méridien
        tracking_info = data.get("tracking_info")
        if tracking_info and tracking_info.get("ra_deg") is not None:
            from datetime import datetime
            from core.observatoire import AstronomicalCalculations
            from core.config.config import get_site_config

            latitude, longitude, tz_offset, _, _ = get_site_config()
            calc = AstronomicalCalculations(latitude, longitude, tz_offset)
            now = datetime.now()
            dec_deg = tracking_info.get("dec_deg", 0.0) or 0.0
            ha = calc.calculer_angle_horaire(
                tracking_info["ra_deg"], now, deja_jnow=False, declinaison=dec_deg
            )
            tracking_info["meridian_seconds"] = round(-ha * 239.3447)

            passage = calc.calculer_heure_passage_meridien(
                tracking_info["ra_deg"], now, declinaison=dec_deg
            )
            tracking_info["meridian_time"] = passage.strftime("%Hh%M")

        return Response(data)


class ParkView(APIView):
    """POST /api/hardware/park/ — À implémenter."""

    def post(self, request):
        return Response(
            {"error": "Fonction park non implémentée"}, status=status.HTTP_501_NOT_IMPLEMENTED
        )


class CalibrateView(APIView):
    """POST /api/hardware/calibrate/

    Déclenche manuellement la routine de calibration du motor_service
    (équivalent du hook boot v6.4 Phase 2). Synchrone côté motor_service,
    durée typique 5-180 s. Pendant l'exécution, current_status["status"]
    passe à "calibrating" et calibration.status à "running" ; le client
    poll /api/hardware/status/ pour suivre l'avancement.
    """

    def post(self, request):
        success = motor_client.send_command("calibrate")

        if success:
            return Response(
                {"message": "Calibration manuelle déclenchée"}, status=status.HTTP_202_ACCEPTED
            )
        return Response(
            {"error": "Impossible de communiquer avec Motor Service"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ForceCalibrateView(APIView):
    """POST /api/hardware/calibrate/force/

    Calibration forcée (v6.20) : l'opérateur certifie que la coupole est à 45°
    (placée à vue, caméra) quand le microswitch ne détecte plus. Aucun
    mouvement : le démon encodeur est recalé à 45° par le motor_service.
    """

    def post(self, request):
        success = motor_client.send_command("calibrate_force")

        if success:
            return Response(
                {"message": "Calibration forcée à 45° demandée"}, status=status.HTTP_202_ACCEPTED
            )
        return Response(
            {"error": "Impossible de communiquer avec Motor Service"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class EndSessionView(APIView):
    """POST /api/hardware/end-session/ — À implémenter."""

    def post(self, request):
        return Response(
            {"error": "Fonction end-session non implémentée"},
            status=status.HTTP_501_NOT_IMPLEMENTED,
        )
