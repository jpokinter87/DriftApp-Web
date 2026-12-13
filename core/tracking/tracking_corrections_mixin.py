"""
Mixin pour la logique de correction du suivi.

Ce module contient les méthodes liées à:
- Vérification et application des corrections (check_and_correct)
- Correction avec feedback encodeur
- Correction sans feedback (fallback)
- Gestion des erreurs et mode dégradé

Version: 5.10 — vitesse unique (260 µs) pour toutes les corrections,
suppression du mode adaptatif, du gel méridien GEM et du rattrapage
meridian_catchup.
"""

import time
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

from core.config.config import (
    SINGLE_SPEED_CHECK_INTERVAL_S,
    SINGLE_SPEED_CORRECTION_THRESHOLD_DEG,
    SINGLE_SPEED_CORRECTION_TOLERANCE_DEG,
    SINGLE_SPEED_MOTOR_DELAY,
    motor_delay_for,
)
from core.tracking.dome_flip_wait import (
    COTE_AVANT_MERIDIEN,
    AttenteRetournement,
    instant_meridien,
    monture_en_avance,
)
from core.tracking.tracking_base import TrackingSessionBase
from core.utils.angle_utils import shortest_angular_distance

if TYPE_CHECKING:
    from core.hardware.asiair_watcher import AsiairPierWatcher


class TrackingCorrectionsMixin(TrackingSessionBase):
    """
    Mixin pour la logique de correction.

    Fournit les méthodes de vérification périodique
    et d'application des corrections de dérive.
    """

    # Seuil au-delà duquel on autorise les grands mouvements dans le FeedbackController
    # Doit être INFÉRIEUR à protection_threshold (20°) du FeedbackController
    # pour que les deltas méridien typiques (15-30°) passent allow_large=True
    # au lieu d'être bloqués par la protection anti-mouvement anormal
    LARGE_MOVEMENT_THRESHOLD = 15.0

    # Écart maximal entre la position atteinte et la cible absorbé dans
    # encoder_offset au GOTO initial (au-delà, le mouvement n'est pas allé au
    # bout : firmware, timeout, blocage). Après un grand mouvement de suivi,
    # plus rien n'est absorbé (6.24.1) ; ce seuil y fixe le niveau du log.
    MAX_OFFSET_ABSORBE_DEG = 5.0

    # Seuil d'erreur acceptable même avec timeout (en degrés)
    # Si erreur < ce seuil, ne pas compter comme échec même si timeout atteint
    # Évite l'arrêt automatique lors de grands déplacements post-méridien
    ACCEPTABLE_ERROR_THRESHOLD = 2.0

    # v6.24 : pendant l'attente du retournement de la monture, on revérifie à la
    # cadence de lecture de l'ASIAIR pour partir dès le changement de côté.
    FLIP_WAIT_POLL_S = 5.0

    # v6.26 : monture retournée avant le méridien → abaque lue à cet instant après
    # le méridien DriftApp, pour tomber franchement sur la branche « après ».
    MARGE_APRES_MERIDIEN_S = 30.0

    # Attente du retournement (v6.24) — posés par TrackingSession, absents = inactif.
    pier_watcher: Optional["AsiairPierWatcher"] = None
    _flip_wait: Optional[AttenteRetournement] = None
    # Tenue après un retournement en avance (v6.26) : cible figée et début, ou None.
    _cible_avance = None
    _debut_avance = None
    _avance_hors_fenetre = False

    def check_and_correct(self) -> Tuple[bool, str]:
        """
        Vérifie si une correction est nécessaire et l'applique.

        v5.10 : vitesse unique 260 µs, intervalle et seuil fixes.
        v5.9 P2 : hook d'anticipation méridien en tête de boucle (no-op si flag off).

        Returns:
            Tuple (correction_applied, log_message)
        """
        if not self.running:
            return False, "Suivi non actif"

        # Anticipation méridien (v5.9) — exécutée AVANT la logique abaque standard.
        # Court-circuit silencieux si flag désactivé (schedule=None) ou déjà consommé.
        now_utc = datetime.now(timezone.utc)
        # Re-scan glissant : ré-évalue la fenêtre 1h périodiquement (throttle 5 min)
        # tant qu'aucun schedule n'est armé. No-op si schedule en attente.
        self._maybe_rescan_anticipation(now_utc)
        if self._should_execute_anticipatory_slew(now_utc):
            self._execute_anticipatory_slew()
            # Après un slew massif, consommer l'intervalle avant la prochaine correction.
            self.next_correction_time = now_utc + timedelta(seconds=SINGLE_SPEED_CHECK_INTERVAL_S)
            return True, "meridian_anticipation_slew_executed"

        # Session milestone (toutes les 5 min)
        self._check_session_milestone()

        now = now_utc

        # Vérifier si c'est le moment de faire une correction
        # (respecte l'intervalle configuré, même si appelé plus fréquemment)
        if self.next_correction_time and now < self.next_correction_time:
            return False, ""  # Pas encore le moment

        # Calculer la position actuelle de l'objet (méthode centralisée)
        azimut, altitude = self._calculate_current_coords(now)

        # v6.26 : monture retournée avant le méridien → la coupole la suit tout de suite.
        cible_avance = self._cible_monture_en_avance(azimut, now)

        # v6.24 : monture pas encore retournée → la coupole ne bascule pas.
        if cible_avance is None and self._attendre_retournement(azimut, now):
            self.next_correction_time = now + timedelta(seconds=self.FLIP_WAIT_POLL_S)
            return False, "dome_flip_wait"

        # Calculer la position cible (abaque)
        if cible_avance is not None:
            position_cible = cible_avance
        else:
            position_cible, _ = self._calculate_target_position(azimut, altitude)

        # Chemin le plus court
        delta = shortest_angular_distance(self.position_relative, position_cible)

        # Détection explicite du transit méridien (log informatif)
        if abs(delta) > self.LARGE_MOVEMENT_THRESHOLD:
            self.logger.info(
                f"meridian_transit | delta={delta:+.1f} az={azimut:.1f} alt={altitude:.1f} "
                f"from={self.position_relative:.1f} to={position_cible:.1f}"
            )
            self._log_goto(self.position_relative, position_cible, delta, "meridian_transit")

        # Vérifier si la correction dépasse le seuil (vitesse unique)
        if abs(delta) < SINGLE_SPEED_CORRECTION_THRESHOLD_DEG:
            self.next_correction_time = now + timedelta(seconds=SINGLE_SPEED_CHECK_INTERVAL_S)
            self.logger.debug(
                f"correction_skip | delta={delta:+.2f} "
                f"threshold={SINGLE_SPEED_CORRECTION_THRESHOLD_DEG:.2f} "
                f"next_check={SINGLE_SPEED_CHECK_INTERVAL_S}s"
            )
            return (
                False,
                f"correction_skip | delta={delta:+.2f} "
                f"threshold={SINGLE_SPEED_CORRECTION_THRESHOLD_DEG:.2f}",
            )

        # === APPLIQUER LA CORRECTION (v6.18 : rapide si ≥ 3°, ex. bascule méridien) ===
        self._apply_correction(delta, motor_delay_for(delta))

        mode_str = "continuous"
        log_message = (
            f"correction | delta={delta:+.2f} az={azimut:.1f} alt={altitude:.1f} "
            f"dome={position_cible:.1f} mode={mode_str} "
            f"interval={SINGLE_SPEED_CHECK_INTERVAL_S} "
            f"threshold={SINGLE_SPEED_CORRECTION_THRESHOLD_DEG:.2f}"
        )

        self.logger.info(log_message)

        # === Ajouter à l'historique de dérive ===
        self.drift_tracking["corrections_log"].append(
            {
                "timestamp": datetime.now().isoformat(),
                "azimut": round(azimut, 2),
                "altitude": round(altitude, 2),
                "dome_position": round(position_cible, 2),
                "correction": round(delta, 2),
                "mode": mode_str,
            }
        )

        # === Tracking direction des corrections (CW/CCW) ===
        self._track_correction_direction(delta)

        # === Log position pour graphiques (sampling 30s) ===
        self._log_position_sample(azimut, altitude, position_cible, mode_str)

        # === Mise à jour temps par mode ===
        self._update_mode_time(mode_str)

        # Enregistrer dans l'historique
        self.correction_history.append(delta)

        # Prochaine vérification
        self.next_correction_time = now + timedelta(seconds=SINGLE_SPEED_CHECK_INTERVAL_S)

        return True, log_message

    def _attendre_retournement(self, azimut: float, now: datetime) -> bool:
        """True si la correction doit attendre le retournement de la monture (v6.24)."""
        if self._flip_wait is None or self.pier_watcher is None:
            return False
        etat = self.pier_watcher.etat_frais()
        decision = self._flip_wait.evaluer(etat, azimut, now.timestamp())
        if decision.evenement == "start":
            assert etat is not None  # « start » exige monture_en_retard(etat)
            self.logger.info(
                f"dome_flip_wait_start | pier={etat.pier} delta_h={etat.delta_h:+.3f} "
                f"az={azimut:.1f} max_min={self._flip_wait.max_wait_s / 60:.0f}"
            )
        elif decision.evenement is not None:
            log = self.logger.info if decision.evenement == "pierside" else self.logger.warning
            log(
                f"dome_flip_wait_end | reason={decision.evenement} "
                f"waited_s={decision.attente_s:.0f}"
            )
        return decision.attendre

    def _cible_monture_en_avance(self, azimut: float, now: datetime) -> Optional[float]:
        """Cible tenue tant que la monture, retournée avant le méridien, attend que
        l'objet le passe (v6.26) ; None sinon."""
        if self._flip_wait is None or self.pier_watcher is None:
            return None
        etat = self.pier_watcher.etat_frais()

        if self._cible_avance is not None:
            # ASIAIR muet : la tenue continue, la monture ne revient pas seule.
            if azimut % 360.0 >= 180.0:
                raison = "transit"
            elif etat is not None and etat.pier == COTE_AVANT_MERIDIEN:
                raison = "pierside"
            else:
                return self._cible_avance
            self.logger.info(
                f"dome_flip_early_end | reason={raison} "
                f"held_s={(now - self._debut_avance).total_seconds():.0f}"
            )
            self._cible_avance = None
            return None

        if not monture_en_avance(etat, azimut):
            self._avance_hors_fenetre = False
            return None
        meridien = instant_meridien(
            lambda t: self._calculate_current_coords(t)[0], now, self._flip_wait.max_wait_s
        )
        if meridien is None:
            if not self._avance_hors_fenetre:
                self.logger.warning(
                    f"dome_flip_early_out_of_window | az={azimut:.1f} "
                    f"max_min={self._flip_wait.max_wait_s / 60:.0f}"
                )
                self._avance_hors_fenetre = True
            return None

        assert etat is not None  # garanti par monture_en_avance(etat)
        az_m, alt_m = self._calculate_current_coords(
            meridien + timedelta(seconds=self.MARGE_APRES_MERIDIEN_S)
        )
        self._cible_avance, _ = self._calculate_target_position(az_m, alt_m)
        self._debut_avance = now
        self.logger.info(
            f"dome_flip_early_start | pier={etat.pier} delta_h={etat.delta_h:+.3f} "
            f"az={azimut:.1f} meridien_dans_s={(meridien - now).total_seconds():.0f} "
            f"cible={self._cible_avance:.1f}"
        )
        return self._cible_avance

    def _apply_correction(
        self, delta_deg: float, motor_delay: float = SINGLE_SPEED_MOTOR_DELAY
    ) -> None:
        """
        Applique une correction AVEC FEEDBACK si encodeur disponible.

        VERSION DÉMON : Utilise le démon encodeur pour le feedback.

        Args:
            delta_deg: Correction en degrés (+ = horaire, - = anti-horaire)
            motor_delay: Délai entre les pas (secondes)
        """
        if self.encoder_available:
            self._apply_correction_avec_feedback(delta_deg, motor_delay)
        else:
            self._apply_correction_sans_feedback(delta_deg, motor_delay)

    def _apply_correction_avec_feedback(self, delta_deg: float, motor_delay: float) -> None:
        """Applique une correction avec feedback encodeur."""
        try:
            position_cible_logique, angle_cible_encodeur = self._calculer_cibles(delta_deg)
            # Autoriser les grands mouvements si delta > seuil (ex: traversée méridien près du zénith)
            allow_large = abs(delta_deg) > self.LARGE_MOVEMENT_THRESHOLD

            if allow_large:
                self.is_large_movement_in_progress = True
                self.logger.info(
                    f"Grand mouvement en cours: {delta_deg:+.1f}° "
                    f"(position {self.position_relative:.1f}° → {position_cible_logique:.1f}°)"
                )

            try:
                result, duration = self._executer_rotation_feedback(
                    angle_cible_encodeur, motor_delay, allow_large_movement=allow_large
                )
                # Échec réel : la coupole n'est pas sur la cible, ne pas y avancer
                # la position logique (audit m1) ; la correction suivante repart
                # de l'écart entier. Un timeout à erreur acceptable compte comme atteint.
                atteinte = result["success"] or (
                    result.get("timeout", False)
                    and abs(result.get("erreur_finale", 999)) < self.ACCEPTABLE_ERROR_THRESHOLD
                )
                if atteinte:
                    self._finaliser_correction(delta_deg, position_cible_logique)
                self._traiter_resultat_feedback(result, duration)

                # Re-sync encodeur après grand mouvement pour éviter dérive de l'offset
                if allow_large and self.encoder_available:
                    self._resync_encoder_offset(position_cible_logique)
            finally:
                if allow_large:
                    self.is_large_movement_in_progress = False

        except (RuntimeError, IOError, OSError) as e:
            # Erreurs de communication avec l'encodeur - fallback légitime
            self.logger.warning(f"Encodeur indisponible, fallback sans feedback: {e}")
            self._notify_degraded_mode()
            self._apply_correction_sans_feedback(delta_deg, motor_delay)

        except (KeyboardInterrupt, SystemExit):
            # Ne pas capturer - laisser remonter pour arrêt propre
            raise

        except Exception as e:
            # Erreur inattendue - logger ET remonter (ne pas masquer)
            self.logger.error(f"Erreur critique dans correction feedback: {e}", exc_info=True)
            raise

    def _notify_degraded_mode(self) -> None:
        """Notifie l'utilisateur que le système fonctionne en mode dégradé."""
        if not hasattr(self, "_degraded_mode_notified"):
            self._degraded_mode_notified = False

        if not self._degraded_mode_notified:
            self.logger.warning("Mode dégradé: correction sans feedback encodeur")
            self._degraded_mode_notified = True

    def _calculer_cibles(self, delta_deg: float) -> Tuple[float, float]:
        """Calcule les positions cibles logique et encodeur."""
        position_cible_logique = (self.position_relative + delta_deg) % 360
        angle_cible_encodeur = (position_cible_logique - self.encoder_offset) % 360
        return position_cible_logique, angle_cible_encodeur

    def _executer_rotation_feedback(
        self, angle_cible: float, motor_delay: float, allow_large_movement: bool = False
    ) -> Tuple[Dict[str, Any], float]:
        """
        Exécute la rotation avec feedback et mesure la durée.

        Args:
            angle_cible: Angle cible absolu (0-360°)
            motor_delay: Délai moteur (secondes/pas)
            allow_large_movement: Si True, désactive la protection 20° du FeedbackController.
                                  Nécessaire pour les grands déplacements (traversée méridien).
        """
        start_time = time.time()
        result = self.moteur.rotation_avec_feedback(
            angle_cible=angle_cible,
            vitesse=motor_delay,
            tolerance=SINGLE_SPEED_CORRECTION_TOLERANCE_DEG,
            max_iterations=10,
            allow_large_movement=allow_large_movement,
        )
        duration = time.time() - start_time
        return result, duration

    def _finaliser_correction(self, delta_deg: float, position_cible: float) -> None:
        """Met à jour la position et les statistiques."""
        self.position_relative = position_cible
        self.total_corrections += 1
        self.total_movement += abs(delta_deg)

    def _traiter_resultat_feedback(self, result: Dict[str, Any], duration: float) -> None:
        """
        Traite le résultat de la correction feedback.

        LOGIQUE AMÉLIORÉE (v4.6):
        - Succès complet → réinitialise le compteur d'échecs
        - Timeout MAIS erreur acceptable (< 2°) → avertissement, PAS un échec
          (évite l'arrêt automatique lors de grands déplacements post-méridien)
        - Échec réel (erreur > seuil) → incrémente le compteur
        """
        if result["success"]:
            self._log_feedback_succes(result, duration)
        else:
            erreur_finale = abs(result.get("erreur_finale", 999))
            timeout_occurred = result.get("timeout", False)

            # Cas spécial: timeout mais erreur acceptable
            # La coupole a bien bougé, juste plus lentement que prévu
            if timeout_occurred and erreur_finale < self.ACCEPTABLE_ERROR_THRESHOLD:
                self._log_feedback_timeout_acceptable(result, duration)
                # NE PAS incrémenter failed_feedback_count
            else:
                self._log_feedback_echec(result, duration)
                if self._verifier_echecs_consecutifs():
                    return

        self._log_detail_iterations(result)

    def _log_feedback_succes(self, result: Dict[str, Any], duration: float) -> None:
        """Log une correction feedback réussie."""
        self.failed_feedback_count = 0
        self.logger.info(
            f"Correction feedback réussie: {result['position_initiale']:.1f}° -> "
            f"{result['position_finale']:.1f}° (erreur: {result['erreur_finale']:.2f}°, "
            f"AZCoupole: {result['position_cible']:.1f}°, "
            f"{result['iterations']}/10 iter, {duration:.1f}s)"
        )

    def _log_feedback_timeout_acceptable(self, result: Dict[str, Any], duration: float) -> None:
        """
        Log une correction avec timeout mais erreur acceptable.

        Ce cas se produit lors de grands déplacements (post-méridien)
        qui dépassent le timeout mais atteignent la cible.
        On NE réinitialise PAS le compteur d'échecs mais on NE l'incrémente PAS non plus.
        """
        self.logger.warning(
            f"Correction longue mais acceptable: "
            f"{result['position_initiale']:.1f}° -> {result['position_finale']:.1f}° "
            f"(erreur: {result['erreur_finale']:.2f}° < {self.ACCEPTABLE_ERROR_THRESHOLD}°, "
            f"AZCoupole: {result['position_cible']:.1f}°, "
            f"{result['iterations']}/10 iter, {duration:.1f}s, timeout OK)"
        )

    def _log_feedback_echec(self, result: Dict[str, Any], duration: float) -> None:
        """Log une correction feedback imprécise."""
        self.failed_feedback_count += 1
        self.logger.warning(
            f"Correction feedback imprécise: "
            f"{result['position_initiale']:.1f}° -> {result['position_finale']:.1f}° "
            f"(erreur: {result['erreur_finale']:.2f}°, "
            f"AZCoupole: {result['position_cible']:.1f}°, "
            f"{result['iterations']}/10 iter, {duration:.1f}s) "
            f"[{self.failed_feedback_count}/{self.max_failed_feedback} échecs]"
        )

    def _verifier_echecs_consecutifs(self) -> bool:
        """Vérifie si trop d'échecs consécutifs, arrête le suivi si nécessaire."""
        if self.failed_feedback_count >= self.max_failed_feedback:
            self.logger.error(
                f"SUIVI ARRÊTÉ : {self.max_failed_feedback} corrections consécutives ont échoué."
            )
            self.logger.error(
                "Vérifiez l'encodeur et la calibration. "
                "Consultez BUG_CRITIQUE_ENCODEUR_NON_CALIBRE.md"
            )
            self.stop()
            return True
        return False

    def _log_detail_iterations(self, result: Dict[str, Any]) -> None:
        """Log le détail des itérations en mode debug."""
        if result["iterations"] <= 1:
            return

        self.logger.debug("  Détail corrections:")
        for corr in result["corrections"]:
            correction = corr.get("correction_demandee", corr.get("correction_commandee", 0))
            erreur_avant = corr.get("erreur_avant", corr.get("erreur", 0))
            erreur_apres = corr.get("erreur_apres", 0)
            self.logger.debug(
                f"    Iter {corr['iteration']}: {correction:+.2f}° "
                f"(erreur avant: {erreur_avant:+.2f}°, après: {erreur_apres:+.2f}°)"
            )

    def _resync_encoder_offset(self, position_cible_logique: float) -> None:
        """
        Recale la position logique sur la position atteinte après un grand mouvement.

        L'offset encodeur n'est plus modifié (6.24.1) : encodeur calibré, il ne
        doit bouger que de quelques dixièmes. L'absorber laissait la coupole
        décalée du dépassement pour toute la nuit (terrain 21/10/2026 : slew
        d'anticipation sans feedback 3,8° trop loin, offset 0,4° → 4,2°). La
        position réellement atteinte est retenue : la correction suivante, avec
        feedback, rattrape l'écart restant.
        """
        try:
            from core.hardware.daemon_encoder_reader import get_daemon_reader

            real_position = get_daemon_reader().read_angle()
            atteinte = (real_position + self.encoder_offset) % 360
            ecart = shortest_angular_distance(position_cible_logique, atteinte)
            log = (
                self.logger.error if abs(ecart) > self.MAX_OFFSET_ABSORBE_DEG else self.logger.info
            )
            log(
                f"resync | encodeur={real_position:.1f}° logique={position_cible_logique:.1f}° "
                f"atteinte={atteinte:.1f}° ecart={ecart:+.1f}° offset conservé "
                f"{self.encoder_offset:.1f}°"
            )
            self.position_relative = atteinte
        except Exception as e:
            self.logger.debug(f"Re-sync encodeur non critique: {e}")

    def _apply_correction_sans_feedback(
        self, delta_deg: float, motor_delay: float = SINGLE_SPEED_MOTOR_DELAY
    ) -> None:
        """
        Applique une correction SANS feedback (ancienne méthode).

        Utilisée comme fallback si le démon n'est pas disponible.

        Args:
            delta_deg: Correction en degrés (+ = horaire, - = anti-horaire)
            motor_delay: Délai entre les pas (secondes)
        """
        # === CALCULER LE NOMBRE DE PAS AVEC FACTEUR DE CORRECTION ===
        steps = int((abs(delta_deg) / 360.0) * self.moteur.steps_per_dome_revolution)

        if steps == 0:
            return

        # Définir la direction
        direction = 1 if delta_deg > 0 else -1
        self.moteur.definir_direction(direction)

        # Log
        self.logger.debug(
            f"Déplacement (sans feedback): {steps} pas à {motor_delay}s/pas "
            f"(facteur: {self.steps_correction_factor:.4f}, "
            f"vitesse: {1 / motor_delay:.0f} pas/s)"
            f"DEBUG: steps_per_dome_revolution = {self.moteur.steps_per_dome_revolution}"
        )

        # Appliquer la rotation
        deg_per_step = 360.0 / self.moteur.steps_per_dome_revolution
        angle = steps * deg_per_step * direction
        self.moteur.rotation(angle, vitesse=motor_delay)

        # Mettre à jour la position relative (normalisée dans [0, 360[)
        self.position_relative = (self.position_relative + delta_deg) % 360

        # Statistiques
        self.total_corrections += 1
        self.total_movement += abs(delta_deg)
