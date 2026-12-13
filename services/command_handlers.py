"""
Command Handlers - Gestionnaires de commandes moteur.

Ce module contient les handlers pour les différentes commandes:
- GOTO: Déplacement vers une position absolue
- JOG: Déplacement relatif (boutons manuels)
- STOP: Arrêt d'urgence
- CONTINUOUS: Mouvement continu
- TRACKING: Suivi d'objets célestes

Date: Décembre 2025
Version: 4.4 - Optimisation GOTO/JOG sans feedback pour fluidité
"""

import logging
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable, Dict, Any, Tuple

from core.config.config import SINGLE_SPEED_MOTOR_DELAY, motor_delay_for
from core.config.config_loader import AsiairConfig, ConfigLoader
from core.hardware.asiair_watcher import AsiairPierWatcher
from core.hardware.moteur_simule import set_simulated_position, get_simulated_position
from core.tracking.tracker import TrackingSession
from core.tracking.tracking_logger import TrackingLogger
from core.observatoire import AstronomicalCalculations
from core.utils.angle_utils import shortest_angular_distance

logger = logging.getLogger(__name__)

# =============================================================================
# FONCTIONS UTILITAIRES COMMUNES (DRY)
# =============================================================================


def _get_motor_speed(
    config: Any = None, speed: Optional[float] = None, delta: Optional[float] = None
) -> float:
    """
    Retourne la vitesse moteur (v6.18 : selon l'amplitude du déplacement).

    Args:
        config: Conservé pour compat d'appel ; ignoré.
        speed: Vitesse explicite (optionnelle, prioritaire).
        delta: Amplitude de la rotation (°) : ≥ 3° → vitesse rapide.
               Absente → vitesse lente (petits mouvements, boucle de retour).

    Returns:
        Délai moteur en secondes.
    """
    if speed is not None:
        return speed
    if delta is None:
        return SINGLE_SPEED_MOTOR_DELAY
    return motor_delay_for(delta)


def _sync_simulation_position(simulation_mode: bool, current_status: Dict[str, Any]) -> None:
    """
    Synchronise la position simulée avec le status actuel.

    Doit être appelé avant toute commande moteur en mode simulation
    pour que le moteur simulé commence à la bonne position.

    Args:
        simulation_mode: True si en mode simulation
        current_status: Status actuel contenant 'position'
    """
    if simulation_mode:
        current_pos = current_status.get("position", 0)
        set_simulated_position(current_pos)


def _validate_angle(angle: Any) -> Tuple[bool, str]:
    """
    Valide qu'un angle est utilisable pour une commande moteur.

    Args:
        angle: Valeur à valider

    Returns:
        (True, "") si valide, (False, message_erreur) sinon
    """
    if not isinstance(angle, (int, float)):
        return False, f"Angle invalide: type {type(angle).__name__}, attendu int/float"
    if not math.isfinite(angle):
        return False, f"Angle invalide: {angle} (NaN ou infini)"
    return True, ""


class GotoHandler:
    """Handler pour les commandes GOTO (déplacement absolu)."""

    def __init__(
        self,
        moteur: Any,
        daemon_reader: Any,
        feedback_controller: Any,
        config: Any,
        simulation_mode: bool,
        status_callback: Callable[..., Any],
    ) -> None:
        """
        Args:
            moteur: Instance du moteur (réel ou simulé)
            daemon_reader: Lecteur de position encodeur
            feedback_controller: Contrôleur de feedback
            config: Configuration chargée
            simulation_mode: True si en mode simulation
            status_callback: Callback pour mettre à jour le statut
        """
        self.moteur = moteur
        self.daemon_reader = daemon_reader
        self.feedback_controller = feedback_controller
        self.config = config
        self.simulation_mode = simulation_mode
        self.status_callback = status_callback

    def execute(
        self, angle: float, current_status: Dict[str, Any], speed: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Exécute un GOTO vers une position absolue.

        OPTIMISATION v4.4:
        - Grands déplacements (> 3°): Rotation directe FLUIDE, puis correction finale
        - Petits déplacements (≤ 3°): Feedback classique pour précision
        """
        valid, error_msg = _validate_angle(angle)
        if not valid:
            logger.error(f"GOTO rejeté: {error_msg}")
            current_status["status"] = "error"
            current_status["error"] = error_msg
            current_status["error_timestamp"] = time.time()
            self.status_callback(current_status)
            return current_status

        logger.info(f"GOTO vers {angle:.1f}°")

        current_status["status"] = "moving"
        current_status["target"] = angle
        current_status["progress"] = 0
        self.status_callback(current_status)

        try:
            # Synchroniser la position simulée avant toute commande
            _sync_simulation_position(self.simulation_mode, current_status)

            # Lire position actuelle
            if self.daemon_reader.is_available():
                current_pos = self.daemon_reader.read_angle(timeout_ms=200)
            else:
                current_pos = current_status.get("position", 0)

            delta = shortest_angular_distance(current_pos, angle)

            # Seuil depuis config centralisée (feedback_min_deg)
            seuil_feedback = self.config.thresholds.feedback_min_deg

            if abs(delta) > seuil_feedback:
                # GRAND DÉPLACEMENT: Rotation directe + correction finale
                current_status = self._execute_large_goto(angle, delta, speed, current_status)
            else:
                # PETIT DÉPLACEMENT: Feedback classique
                speed = _get_motor_speed(self.config, speed)
                current_status = self._execute_small_goto(angle, delta, speed, current_status)

        except Exception as e:
            logger.error(f"Erreur GOTO: {e}")
            current_status["status"] = "error"
            current_status["error"] = str(e)
            current_status["error_timestamp"] = time.time()

        current_status["target"] = None
        self.status_callback(current_status)
        return current_status

    def _execute_large_goto(
        self, angle: float, delta: float, speed: Optional[float], status: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Exécute un grand déplacement (> 3°).

        `speed` : vitesse explicite de la commande IPC, ou None (vitesse
        rapide pour la rotation directe, lente pour la correction finale).
        """
        vitesse_directe = _get_motor_speed(self.config, speed, delta=delta)
        logger.info(
            f"GOTO optimisé: rotation directe de {delta:+.1f}° "
            f"(vitesse={vitesse_directe * 1e6:.0f} µs/pas)"
        )

        # 1. Rotation directe (fluide)
        self.moteur.clear_stop_request()
        self.moteur.rotation(delta, vitesse=vitesse_directe)

        # 2. Correction finale avec feedback
        tolerance = self.config.thresholds.default_tolerance_deg
        if self.moteur.stop_requested:
            # STOP reçu pendant la rotation : ne pas relancer le moteur
            logger.info("GOTO interrompu par STOP, pas de correction finale")
            if self.daemon_reader.is_available():
                status["position"] = self.daemon_reader.read_angle(timeout_ms=200)
        elif self.daemon_reader.is_available():
            pos_apres_rotation = self.daemon_reader.read_angle(timeout_ms=200)
            erreur = shortest_angular_distance(pos_apres_rotation, angle)

            if abs(erreur) > tolerance:
                logger.info(f"Correction finale: erreur={erreur:+.2f}°")
                # allow_large_movement : si la rotation directe s'est arrêtée loin
                # de la cible (> 20°), la correction finit le trajet au lieu d'abandonner.
                result = self.feedback_controller.rotation_avec_feedback(
                    angle_cible=angle,
                    vitesse=_get_motor_speed(self.config, speed),
                    tolerance=tolerance,
                    max_iterations=3,
                    allow_large_movement=True,
                )
                status["position"] = result["position_finale"]

                if result["success"]:
                    logger.info(f"GOTO terminé: erreur finale={result['erreur_finale']:.2f}°")
                else:
                    logger.warning(
                        f"GOTO: correction imparfaite, erreur={result['erreur_finale']:.2f}°"
                    )
                    status["status"] = "error"
                    status["error"] = f"GOTO inachevé: erreur finale {result['erreur_finale']:.2f}°"
                    status["error_timestamp"] = time.time()
                    status["progress"] = 100
                    return status
            else:
                logger.info(f"GOTO précis du premier coup: erreur={erreur:+.2f}°")
                status["position"] = pos_apres_rotation
        else:
            status["position"] = angle

        status["status"] = "idle"
        status["progress"] = 100
        return status

    def _execute_small_goto(
        self, angle: float, delta: float, speed: float, status: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Exécute un petit déplacement (≤ seuil feedback)."""
        tolerance = self.config.thresholds.default_tolerance_deg
        if self.daemon_reader.is_available():
            result = self.feedback_controller.rotation_avec_feedback(
                angle_cible=angle,
                vitesse=speed,
                tolerance=tolerance,
                max_iterations=10,
                max_correction_par_iteration=180.0,
            )

            status["status"] = "idle" if result["success"] else "error"
            status["position"] = result["position_finale"]
            status["progress"] = 100

            if not result["success"]:
                status["error"] = f"Erreur finale: {result['erreur_finale']:.2f}°"
                status["error_timestamp"] = time.time()

            logger.info(
                f"GOTO terminé: {result['position_initiale']:.1f}° -> "
                f"{result['position_finale']:.1f}° ({result['iterations']} iter)"
            )
        else:
            self.moteur.rotation(delta, speed)
            status["status"] = "idle"
            status["position"] = angle
            status["progress"] = 100
            logger.info(f"GOTO (sans feedback) terminé: delta={delta:.1f}°")

        return status


class JogHandler:
    """Handler pour les commandes JOG (déplacement relatif)."""

    def __init__(
        self,
        moteur: Any,
        daemon_reader: Any,
        config: Any,
        simulation_mode: bool,
        status_callback: Callable[..., Any],
    ) -> None:
        self.moteur = moteur
        self.daemon_reader = daemon_reader
        self.config = config
        self.simulation_mode = simulation_mode
        self.status_callback = status_callback

    def execute(
        self, delta: float, current_status: Dict[str, Any], speed: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Exécute une rotation relative (jog).

        OPTIMISATION v4.4: Rotation directe SANS feedback (fluidité maximale).
        Note v2.3: Petits JOG (≤ 3°) utilisent CRITICAL, grands JOG utilisent CONTINUOUS.
        """
        valid, error_msg = _validate_angle(delta)
        if not valid:
            logger.error(f"JOG rejeté: {error_msg}")
            current_status["status"] = "error"
            current_status["error"] = error_msg
            current_status["error_timestamp"] = time.time()
            self.status_callback(current_status)
            return current_status

        speed = _get_motor_speed(self.config, speed, delta=delta)
        logger.info(f"JOG de {delta:+.1f}° (sans feedback, vitesse={speed * 1e6:.0f} µs/pas)")

        current_status["status"] = "moving"
        self.status_callback(current_status)

        try:
            # Synchroniser la position simulée avant toute commande
            _sync_simulation_position(self.simulation_mode, current_status)

            # Rotation directe (fluide, sans feedback)
            self.moteur.clear_stop_request()
            self.moteur.rotation(delta, vitesse=speed)

            # Lire la position réelle après rotation
            if self.daemon_reader.is_available():
                pos_finale = self.daemon_reader.read_angle(timeout_ms=200)
                current_status["position"] = pos_finale
            else:
                current = current_status.get("position", 0)
                current_status["position"] = (current + delta) % 360

            current_status["status"] = "idle"
            logger.info(f"JOG terminé: position={current_status['position']:.1f}°")

        except Exception as e:
            logger.error(f"Erreur JOG: {e}")
            current_status["status"] = "error"
            current_status["error"] = str(e)
            current_status["error_timestamp"] = time.time()

        self.status_callback(current_status)
        return current_status


class ContinuousHandler:
    """Handler pour les mouvements continus."""

    def __init__(
        self,
        moteur: Any,
        daemon_reader: Any,
        config: Any,
        simulation_mode: bool,
        status_callback: Callable[..., Any],
        status_lock: Optional[threading.Lock] = None,
    ) -> None:
        self.moteur = moteur
        self.daemon_reader = daemon_reader
        self.config = config
        self.simulation_mode = simulation_mode
        self.status_callback = status_callback
        self.status_lock = status_lock or threading.Lock()
        self.thread: Optional[threading.Thread] = None
        self.stop_flag = threading.Event()

    def start(self, direction: str, current_status: Dict[str, Any]) -> None:
        """Démarre un mouvement continu dans une direction."""
        logger.info(f"Mouvement continu {direction.upper()}")

        self.stop()  # Arrêter tout mouvement précédent

        # Vérifier qu'aucun thread précédent n'est encore actif
        if self.thread and self.thread.is_alive():
            logger.error("Thread continu précédent toujours actif, démarrage refusé")
            return

        current_status["status"] = "moving"
        current_status["target"] = None
        self.status_callback(current_status)

        # Synchroniser la position simulée avant toute commande
        _sync_simulation_position(self.simulation_mode, current_status)

        self.stop_flag.clear()
        self.thread = threading.Thread(
            target=self._movement_loop, args=(direction, current_status), daemon=True
        )
        self.thread.start()

    def stop(self) -> None:
        """Arrête le mouvement continu."""
        if self.thread and self.thread.is_alive():
            self.stop_flag.set()
            self.moteur.request_stop()
            self.thread.join(timeout=5.0)

            if self.thread.is_alive():
                logger.warning("ContinuousHandler thread did not stop within timeout (5s)")
                self.moteur.request_stop()

            self.thread = None

    def _movement_loop(self, direction: str, current_status: Dict[str, Any]) -> None:
        """Boucle de mouvement continu (daemon thread)."""
        step_interval = 0.1

        # Pour le RP2040, envoyer un seul MOVE de 360° (tour complet).
        # Le firmware gere STOP en cours de mouvement via check_for_stop().
        # Cela elimine le claquement entre rotations successives.
        is_rp2040 = hasattr(self.moteur, "_serial_lock")

        if direction == "cw":
            delta_per_step = 360.0 if is_rp2040 else 1.0
        else:
            delta_per_step = -360.0 if is_rp2040 else -1.0

        # Bouton maintenu : RP2040 → un MOVE de 360°, donc vitesse rapide.
        speed = _get_motor_speed(self.config, delta=delta_per_step)

        logger.debug(f"Thread mouvement continu démarré: {direction} (delta={delta_per_step}°)")

        while not self.stop_flag.is_set():
            try:
                if self.stop_flag.is_set():
                    self.moteur.request_stop()
                    break

                if self.simulation_mode:
                    current = get_simulated_position()
                    sim_delta = 1.0 if direction == "cw" else -1.0
                    new_pos = (current + sim_delta) % 360
                    set_simulated_position(new_pos)
                    with self.status_lock:
                        current_status["position"] = new_pos
                else:
                    self.moteur.clear_stop_request()
                    self.moteur.rotation(delta_per_step, vitesse=speed)

                    if self.stop_flag.is_set():
                        break

                    pos = self.daemon_reader.read_angle(timeout_ms=100)
                    if pos is not None:
                        with self.status_lock:
                            current_status["position"] = pos

                self.status_callback(current_status)
                time.sleep(step_interval)

            except Exception as e:
                logger.error(f"Erreur mouvement continu: {e}")
                break

        logger.debug("Thread mouvement continu terminé")
        with self.status_lock:
            current_status["status"] = "idle"
        self.status_callback(current_status)


def _lire_config_asiair() -> AsiairConfig:
    """Section `asiair` relue au démarrage de chaque suivi (réglable sur la page
    Configuration sans redémarrer les services, qui recalibreraient la coupole)."""
    return ConfigLoader().load().asiair


class TrackingHandler:
    """Handler pour le suivi d'objets célestes."""

    MAX_CONSECUTIVE_ERRORS = 5
    # Limites pour le trimming des logs de session sérialisés via IPC
    MAX_SESSION_LOG_ENTRIES = 100

    def __init__(
        self,
        moteur: Any,
        feedback_controller: Any,
        config: Any,
        simulation_mode: bool,
        status_callback: Callable[..., Any],
        log_callback: Callable[..., Any],
        rotate_log: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self.moteur = moteur
        self.feedback_controller = feedback_controller
        self.config = config
        self.simulation_mode = simulation_mode
        self.status_callback = status_callback
        self.log_callback = log_callback
        # Fournie par motor_service : un import de services.motor_service ici
        # rechargerait le module (le service tourne en __main__).
        self.rotate_log = rotate_log
        self.session: Optional[TrackingSession] = None
        self.active = False
        self._consecutive_errors = 0
        self._calc: Optional[AstronomicalCalculations] = None
        # AD/Déc JNow du cartouche Suivi (6.38.1) : ((ra, dec) J2000, (ra, dec) JNow).
        self._jnow_cache: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
        self.pier_watcher: Optional[AsiairPierWatcher] = None

    def _jnow(self, ra_deg: float, dec_deg: float, now: datetime) -> Tuple[float, float]:
        """AD/Déc JNow affichées dans le cartouche Suivi, comme l'ASIAIR.
        Calculées une fois par objet : la précession d'une nuit est invisible
        à l'affichage, et la conversion astropy est trop lente pour la boucle."""
        assert self._calc is not None  # appelé seulement une fois _calc créé
        cle = (ra_deg, dec_deg)
        if self._jnow_cache is None or self._jnow_cache[0] != cle:
            ra, dec = self._calc.convertir_j2000_vers_jnow_equinoxe(ra_deg, dec_deg, now)
            self._jnow_cache = (cle, (round(float(ra), 5), round(float(dec), 5)))
        return self._jnow_cache[1]

    def _demarrer_pier_watcher(self) -> float:
        """Lance la surveillance du côté du pied si `asiair.dome_flip_on_pierside`
        et `asiair.host` sont renseignés (v6.24). Renvoie le délai maximal d'attente."""
        try:
            cfg = _lire_config_asiair()
        except Exception as e:
            logger.warning(f"asiair_config_reload_failed | {e}")
            cfg = self.config.asiair
        if cfg.dome_flip_on_pierside and cfg.host:
            logger.info(
                f"asiair_pier_watch | host={cfg.host}:{cfg.port} "
                f"max_wait_min={cfg.max_wait_minutes:g}"
            )
            self.pier_watcher = AsiairPierWatcher(cfg.host, cfg.port, cfg.timeout_s).start()
        return cfg.max_wait_minutes

    def _arreter_pier_watcher(self) -> None:
        if self.pier_watcher is not None:
            self.pier_watcher.stop()
            self.pier_watcher = None

    def start(
        self,
        object_name: str,
        current_status: Dict[str, Any],
        skip_goto: bool = False,
        coords: Optional[Tuple[float, float]] = None,
    ) -> None:
        """
        Démarre le suivi d'un objet céleste.

        Args:
            object_name: Nom de l'objet à suivre
            current_status: Statut actuel du moteur
            skip_goto: Si True, ne pas faire de GOTO initial (conserver position actuelle)
            coords: (RA, DEC) J2000 en degrés saisis à la main (None = catalogue)
        """
        # Rotation du fichier de log pour cette session de suivi
        if self.rotate_log is not None:
            try:
                self.rotate_log(object_name)
            except Exception as e:
                logger.warning(f"Impossible de créer le fichier de log dédié: {e}")

        logger.info(f"Démarrage suivi de: {object_name} (skip_goto={skip_goto})")

        if self.active:
            logger.info(
                f"Session précédente active — arrêt et sauvegarde avant nouvelle cible: {object_name}"
            )
            self.stop(current_status)

        # IMPORTANT: Signaler immédiatement que le tracking est en cours d'initialisation
        # Cela permet à l'UI d'afficher un message pendant le GOTO initial
        current_status["status"] = "initializing"
        current_status["tracking_object"] = object_name
        current_status["tracking_pending"] = True
        current_status["goto_info"] = None  # Sera rempli par le callback
        self.status_callback(current_status)
        self.log_callback(f"Initialisation du suivi de {object_name}...", "info")

        # Callback pour recevoir les infos du GOTO initial
        def on_goto_info(goto_info: Dict[str, Any]) -> None:
            """Callback appelé avec les infos du GOTO initial."""
            current_status["goto_info"] = goto_info
            self.status_callback(current_status)
            self.log_callback(
                f"GOTO: {goto_info['current_position']:.1f}° → "
                f"{goto_info['target_position']:.1f}° (delta={goto_info['delta']:+.1f}°)",
                "info",
            )

        try:
            self._calc = AstronomicalCalculations(
                latitude=self.config.site.latitude,
                longitude=self.config.site.longitude,
                tz_offset=self.config.site.tz_offset,
            )

            tracking_logger = TrackingLogger()
            flip_max_wait_minutes = self._demarrer_pier_watcher()

            self.session = TrackingSession(
                moteur=self.moteur,
                calc=self._calc,
                logger=tracking_logger,
                seuil=self.config.tracking.seuil_correction_deg,
                intervalle=self.config.tracking.intervalle_verification_sec,
                abaque_file=str(Path(__file__).parent.parent / self.config.tracking.abaque_file),
                motor_config=self.config.motor,
                encoder_config=self.config.encoder,
                meridian_anticipation_config=self.config.meridian_anticipation,
                goto_callback=on_goto_info,
                pier_watcher=self.pier_watcher,
                flip_max_wait_minutes=flip_max_wait_minutes,
            )

            success, start_message = self.session.start(
                object_name, skip_goto=skip_goto, coords=coords
            )

            if success:
                self.active = True
                current_status["status"] = "tracking"
                current_status["tracking_object"] = object_name
                current_status["tracking_pending"] = False  # GOTO initial terminé
                current_status["goto_info"] = None  # GOTO terminé
                current_status["mode"] = "normal"

                status = self.session.get_status()
                encoder_offset = status.get("encoder_offset", 0)
                logger.info(f"Suivi démarré - Offset encodeur: {encoder_offset:.2f}°")

                self.log_callback(f"Suivi actif: {object_name}", "success")
            else:
                logger.error(f"Échec démarrage suivi de {object_name}: {start_message}")
                current_status["status"] = "idle"
                current_status["tracking_object"] = None
                current_status["tracking_pending"] = False
                current_status["goto_info"] = None
                current_status["error"] = f"Échec démarrage suivi: {start_message}"
                self._arreter_pier_watcher()

        except Exception as e:
            logger.error(f"Erreur démarrage suivi: {e}")
            self._arreter_pier_watcher()
            current_status["status"] = "error"
            current_status["tracking_object"] = None
            current_status["tracking_pending"] = False
            current_status["goto_info"] = None
            current_status["error"] = str(e)
            current_status["error_timestamp"] = time.time()

        self.status_callback(current_status)

    def stop(self, current_status: Dict[str, Any]) -> None:
        """Arrête le suivi en cours."""
        logger.info("Arrêt du suivi")

        if self.session:
            if self.simulation_mode:
                status = self.session.get_status()
                final_pos = status.get("position_relative", 0) % 360
                set_simulated_position(final_pos)
                current_status["position"] = final_pos

            try:
                self.session.stop()
            except Exception as e:
                logger.error(f"Erreur pendant session.stop(): {e}")
                # Fallback : tenter la sauvegarde même si stop() échoue
                try:
                    self.session._save_session_to_file()
                    logger.info("Session sauvegardée via fallback après erreur stop()")
                except Exception as e2:
                    logger.error(f"Échec sauvegarde fallback: {e2}")
            self.session = None
        self._arreter_pier_watcher()

        self.active = False
        current_status["status"] = "idle"
        current_status["tracking_object"] = None
        current_status["tracking_pending"] = False
        current_status["goto_info"] = None
        current_status["mode"] = "idle"
        self.status_callback(current_status)

    def update(self, current_status: Dict[str, Any]) -> None:
        """Met à jour le suivi (appelé périodiquement)."""
        if not self.active or not self.session:
            return

        try:
            correction_applied, message = self.session.check_and_correct()

            if correction_applied:
                logger.info(message)
                log_msg = message
                if message.startswith("[") and "] " in message:
                    log_msg = message.split("] ", 1)[1]
                self.log_callback(log_msg, "correction")

            status = self.session.get_status()
            if status.get("running"):
                current_status["position"] = status.get("position_relative", 0)
                current_status["mode"] = status.get("adaptive_mode", "normal")

                ra_deg = getattr(self.session, "ra_deg", None)

                tracking_info = {
                    "azimut": status.get("obj_az_raw", 0),
                    "altitude": status.get("obj_alt", 0),
                    "position_cible": status.get("position_cible", 0),
                    "remaining_seconds": status.get("remaining_seconds", 0),
                    "interval_sec": status.get("adaptive_interval", 60),
                    "total_corrections": status.get("total_corrections", 0),
                    "total_correction_degrees": status.get("total_movement", 0.0),
                    "mode_icon": status.get("mode_icon", ""),
                    "encoder_offset": status.get("encoder_offset", 0.0),
                    "ra_deg": ra_deg,
                    "dec_deg": getattr(self.session, "dec_deg", None),
                    "asiair_pier": status.get("asiair_pier"),
                    "flip_wait": status.get("flip_wait"),
                    "flip_early": status.get("flip_early"),
                    "asiair_site_alert": status.get("asiair_site_alert"),
                }

                if ra_deg is not None and self._calc is not None:
                    # Aware (heure locale du jour) : tz_offset de _calc est figé
                    # au démarrage et faux après un changement d'heure.
                    now = datetime.now().astimezone()
                    dec_deg = getattr(self.session, "dec_deg", None) or 0.0
                    ha = self._calc.calculer_angle_horaire(
                        ra_deg, now, deja_jnow=False, declinaison=dec_deg
                    )
                    tracking_info["meridian_seconds"] = round(-ha * 239.3447)
                    passage = self._calc.calculer_heure_passage_meridien(
                        ra_deg, now, declinaison=dec_deg
                    )
                    tracking_info["meridian_time"] = passage.strftime("%Hh%M")
                    tracking_info["ra_jnow"], tracking_info["dec_jnow"] = self._jnow(
                        ra_deg, dec_deg, now
                    )

                current_status["tracking_info"] = tracking_info

                # Données de session pour l'API /api/session/
                # Tronquer les logs pour éviter la fuite mémoire sur sessions longues
                session_data = self.session.get_session_data()
                limit = self.MAX_SESSION_LOG_ENTRIES
                for key in ("corrections_log", "position_log", "goto_log"):
                    if key in session_data and len(session_data[key]) > limit:
                        session_data[key] = session_data[key][-limit:]
                current_status["session_data"] = session_data
            else:
                self.active = False
                self._arreter_pier_watcher()
                current_status["status"] = "idle"
                current_status["tracking_object"] = None

            # Réinitialiser le compteur d'erreurs après un update réussi
            self._consecutive_errors = 0

        except Exception as e:
            self._consecutive_errors += 1
            logger.error(f"Erreur mise à jour suivi: {e}", exc_info=True)

            if self._consecutive_errors >= self.MAX_CONSECUTIVE_ERRORS:
                logger.error(
                    f"Tracking stoppé après {self._consecutive_errors} erreurs consécutives"
                )
                self.stop(current_status)
                current_status["status"] = "error"
                current_status["error"] = (
                    f"Tracking stoppé: {self._consecutive_errors} erreurs consécutives"
                )
                current_status["error_timestamp"] = time.time()
                self.status_callback(current_status)

    @property
    def is_active(self) -> bool:
        """Retourne True si le suivi est actif."""
        return self.active
