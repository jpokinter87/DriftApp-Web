"""
Lecteur centralisé pour le démon encodeur EMS22A.

Extrait de moteur.py pour respecter le principe de responsabilité unique.
Ce module gère la communication avec le démon encodeur via fichier JSON partagé.

Date: 24 décembre 2025
"""

import fcntl
import json
import logging
import math
import socket
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional, Protocol

DAEMON_JSON = Path("/dev/shm/ems22_position.json")
# Port TCP local du démon (cf. ems22d_calibrated.TCP_PORT)
DAEMON_TCP = ("127.0.0.1", 5556)


class StaleDataError(RuntimeError):
    """Exception levée quand les données de l'encodeur sont périmées.

    Indique que le démon encodeur n'a pas mis à jour les données
    depuis trop longtemps, suggérant un problème de communication SPI
    ou un blocage du démon.
    """

    pass


def statut_encodeur_valide(status) -> bool:
    """Vrai si le statut publié par ems22d accompagne un angle exploitable.

    `SPI ERROR …` / `SPI OPEN ERROR …` publient angle=0 : jamais valide.
    FROZEN traité comme OK : la détection FROZEN a été supprimée du daemon
    (v5.5), l'ancien format est accepté par rétro-compatibilité.
    """
    return isinstance(status, str) and (status.startswith("OK") or status == "FROZEN")


class DaemonEncoderReader:
    """
    Lecteur centralisé pour le démon encodeur EMS22A.

    Gère la lecture du fichier JSON partagé avec retry, timeout et moyennage.
    Utilisé par MoteurRP2040 et potentiellement d'autres composants.
    """

    def __init__(self, daemon_path: Path = DAEMON_JSON):
        """
        Initialise le lecteur de démon.

        Args:
            daemon_path: Chemin vers le fichier JSON du démon
        """
        self.daemon_path = daemon_path
        self.logger = logging.getLogger(__name__)
        self._read_count = 0
        self._stale_count = 0

    def is_available(self) -> bool:
        """Vérifie si le fichier démon existe."""
        return self.daemon_path.exists()

    def read_raw(self) -> Optional[dict]:
        """
        Lecture brute du fichier JSON sans retry.

        Returns:
            dict: Données complètes du démon ou None si erreur
        """
        try:
            with open(self.daemon_path, "r") as f:
                fcntl.flock(f, fcntl.LOCK_SH)
                text = f.read()
                fcntl.flock(f, fcntl.LOCK_UN)
            return json.loads(text)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None

    # Seuil par défaut pour détecter données périmées (ms)
    DEFAULT_MAX_AGE_MS = 500.0

    def read_angle(self, timeout_ms: int = 200, max_age_ms: Optional[float] = None) -> float:
        """
        Lit l'angle calibré avec retry, timeout et vérification fraîcheur.

        Args:
            timeout_ms: Timeout en millisecondes
            max_age_ms: Âge maximum acceptable des données (ms).
                        Si None, utilise DEFAULT_MAX_AGE_MS (500ms).
                        Si 0, désactive la vérification d'âge.

        Returns:
            float: Angle en degrés (0-360)

        Raises:
            RuntimeError: Si le démon n'est pas accessible dans le timeout
            StaleDataError: Si les données sont trop anciennes
        """
        if max_age_ms is None:
            max_age_ms = self.DEFAULT_MAX_AGE_MS

        t0 = time.time()

        while True:
            elapsed_ms = (time.time() - t0) * 1000.0

            try:
                data = self.read_raw()
                if data is None:
                    if elapsed_ms > timeout_ms:
                        raise RuntimeError(f"Démon encodeur non trouvé ({self.daemon_path})")
                    time.sleep(0.01)
                    continue

                # Vérification de la fraîcheur des données
                if max_age_ms > 0:
                    ts = data.get("ts", 0)
                    age_ms = (time.time() - ts) * 1000.0
                    if age_ms > max_age_ms:
                        self._stale_count += 1
                        self.logger.warning(
                            f"encoder_stale | age_ms={age_ms:.0f} max={max_age_ms:.0f} "
                            f"reads={self._read_count} stale={self._stale_count}"
                        )
                        raise StaleDataError(
                            f"Données encodeur périmées ({age_ms:.0f}ms > {max_age_ms:.0f}ms)"
                        )

                angle = float(data.get("angle", 0.0)) % 360.0
                status = data.get("status", "OK")

                if statut_encodeur_valide(status):
                    self._read_count += 1
                    if self._read_count % 50 == 0:
                        self.logger.debug(
                            f"encoder_health | reads={self._read_count} "
                            f"stale={self._stale_count} angle={angle:.1f}"
                        )
                    return angle

                # Erreur SPI (ems22d publie alors angle=0.0) ou statut inconnu :
                # ce n'est pas une position. On relit jusqu'au délai, sans boucler
                # à vide.
                if elapsed_ms > timeout_ms:
                    self.logger.warning(f"Démon encodeur: {status}")
                    raise RuntimeError(f"Encodeur indisponible (statut {status})")
                time.sleep(0.01)

            except json.JSONDecodeError as e:
                if elapsed_ms > timeout_ms:
                    raise RuntimeError(f"Erreur lecture démon: {e}")
                time.sleep(0.01)

    def read_status(self) -> Optional[dict]:
        """
        Lit le statut complet du démon.

        Returns:
            dict: Statut complet (angle, calibrated, status, etc.) ou None
        """
        return self.read_raw()

    def read_fast(self, num_samples: int = 2, delay_ms: int = 10) -> float:
        """
        Lecture rapide avec moyenne, sans pause de stabilisation.

        Optimisee pour la boucle feedback ou la stabilisation mecanique
        n'est pas necessaire (le moteur vient de s'arreter, encodeur deja stable).

        Args:
            num_samples: Nombre d'echantillons a moyenner
            delay_ms: Delai entre echantillons en ms

        Returns:
            float: Position moyenne en degres

        Raises:
            RuntimeError: Si impossible de lire suffisamment d'echantillons
        """
        positions = []
        for _ in range(num_samples):
            try:
                pos = self.read_angle(timeout_ms=100)
                positions.append(pos)
                if len(positions) < num_samples:
                    time.sleep(delay_ms / 1000.0)
            except RuntimeError as e:
                self.logger.warning(f"Erreur lecture demon: {e}")
                if positions:
                    break
                else:
                    raise

        if not positions:
            raise RuntimeError("Impossible de lire la position du demon")

        # Moyenne circulaire (correcte au passage 0/360)
        sin_sum = sum(math.sin(math.radians(p)) for p in positions)
        cos_sum = sum(math.cos(math.radians(p)) for p in positions)
        return math.degrees(math.atan2(sin_sum, cos_sum)) % 360

    def read_stable(
        self, num_samples: int = 3, delay_ms: int = 10, stabilization_ms: int = 50
    ) -> float:
        """
        Lecture avec moyenne pour stabilité mécanique.

        Args:
            num_samples: Nombre d'échantillons à moyenner
            delay_ms: Délai entre échantillons en ms
            stabilization_ms: Délai initial de stabilisation en ms

        Returns:
            float: Position moyenne en degrés

        Raises:
            RuntimeError: Si impossible de lire suffisamment d'échantillons
        """
        # Pause de stabilisation mécanique
        time.sleep(stabilization_ms / 1000.0)

        positions = []
        for _ in range(num_samples):
            try:
                pos = self.read_angle(timeout_ms=100)
                positions.append(pos)
                time.sleep(delay_ms / 1000.0)
            except RuntimeError as e:
                self.logger.warning(f"Erreur lecture démon: {e}")
                if positions:
                    break
                else:
                    raise

        if not positions:
            raise RuntimeError("Impossible de lire la position du démon")

        # Moyenne circulaire (correcte au passage 0°/360°)
        sin_sum = sum(math.sin(math.radians(p)) for p in positions)
        cos_sum = sum(math.cos(math.radians(p)) for p in positions)
        return math.degrees(math.atan2(sin_sum, cos_sum)) % 360

    def force_calibration(self) -> bool:
        """Demande au démon de se recaler à 45° sans passer par le microswitch.

        Pour l'opérateur qui a placé la coupole à 45° à vue quand le rupteur ne
        détecte plus (v6.20). Retourne True si le démon a acquitté la demande.
        """
        try:
            with socket.create_connection(DAEMON_TCP, timeout=2.0) as conn:
                conn.sendall(b"CALIB\n")
                answer = conn.recv(16)
        except OSError as e:
            self.logger.error(f"force_calibration | démon injoignable: {e}")
            return False
        if answer.strip() != b"OK":
            self.logger.error(f"force_calibration | réponse inattendue du démon: {answer!r}")
            return False
        return True


# =============================================================================
# GESTION INSTANCE GLOBALE
# =============================================================================


class EncoderReader(Protocol):
    """Ce que le code attend d'un lecteur encodeur : `DaemonEncoderReader` en
    production, `SimulatedDaemonReader` (services/simulation.py) en dev."""

    def is_available(self) -> bool: ...
    def read_raw(self) -> Optional[Dict[str, Any]]: ...
    def read_angle(self, timeout_ms: int = 200) -> float: ...
    def read_status(self) -> Optional[Dict[str, Any]]: ...
    def read_fast(self, num_samples: int = 2, delay_ms: int = 10) -> float: ...
    def read_stable(
        self, num_samples: int = 3, delay_ms: int = 10, stabilization_ms: int = 50
    ) -> float: ...
    def force_calibration(self) -> bool: ...


# Instance globale du lecteur daemon (lazy initialization, thread-safe)
_daemon_reader: Optional[EncoderReader] = None
_daemon_reader_lock = threading.Lock()


def get_daemon_reader() -> EncoderReader:
    """
    Retourne l'instance globale du lecteur daemon.

    Utilise lazy initialization thread-safe pour créer l'instance
    à la première utilisation.

    Returns:
        EncoderReader: Instance partagée du lecteur (réel ou simulé)
    """
    global _daemon_reader
    if _daemon_reader is None:
        with _daemon_reader_lock:
            if _daemon_reader is None:
                _daemon_reader = DaemonEncoderReader()
    return _daemon_reader


def set_daemon_reader(reader: EncoderReader) -> None:
    """
    Injecte un lecteur daemon personnalisé.

    Utilisé pour les tests (injection de mock) ou pour
    remplacer le lecteur par défaut.

    Args:
        reader: Lecteur à utiliser (DaemonEncoderReader ou équivalent)
    """
    global _daemon_reader
    _daemon_reader = reader


def reset_daemon_reader():
    """
    Réinitialise le lecteur daemon à None.

    Utilisé dans les tests pour garantir l'isolation.
    """
    global _daemon_reader
    _daemon_reader = None
