"""
IPC Manager - Gestion des fichiers de communication inter-processus.

Ce module gère la lecture/écriture des fichiers JSON partagés entre
Motor Service et Django.

Fichiers IPC:
- /dev/shm/motor_command.json : Commandes reçues de Django
- /dev/shm/motor_status.json : État publié vers Django
- /dev/shm/ems22_position.json : Position encodeur (daemon externe)

Date: Décembre 2025
Version: 4.5 - Ajout verrous fcntl pour éviter race conditions
"""

import fcntl
import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

# Chemins des fichiers IPC
COMMAND_FILE = Path("/dev/shm/motor_command.json")
STATUS_FILE = Path("/dev/shm/motor_status.json")
ENCODER_FILE = Path("/dev/shm/ems22_position.json")

logger = logging.getLogger(__name__)


class IpcManager:
    """
    Gestionnaire des communications IPC via fichiers JSON.

    Gère la lecture des commandes et l'écriture de l'état
    de manière atomique et thread-safe.
    """

    def __init__(self) -> None:
        """Initialise le gestionnaire IPC."""
        self.last_command_id: Optional[str] = None
        self._ensure_command_file_exists()

    def _ensure_command_file_exists(self) -> None:
        """
        Crée le fichier de commande s'il n'existe pas et assure les permissions.

        Ce fichier doit exister pour que Django puisse y écrire des commandes.
        Sans ce fichier, aucune commande ne peut être envoyée au Motor Service.

        IMPORTANT: Le Motor Service tourne en root, Django en utilisateur normal.
        Le fichier doit être accessible en écriture par tous (mode 666).
        """
        try:
            if not COMMAND_FILE.exists():
                COMMAND_FILE.touch()
                logger.info(f"Fichier de commande IPC créé: {COMMAND_FILE}")

            # Toujours s'assurer que les permissions sont correctes (666)
            # car le fichier peut avoir été créé avec des permissions restrictives
            current_mode = COMMAND_FILE.stat().st_mode & 0o777
            if current_mode != 0o666:
                os.chmod(COMMAND_FILE, 0o666)
                logger.info(f"Permissions IPC corrigées: {oct(current_mode)} -> 0o666")
        except (IOError, OSError) as e:
            logger.error(f"Erreur fichier commande IPC: {e}")

    def _load_command(self) -> Optional[Dict[str, Any]]:
        """
        Lit le contenu du fichier de commande, sans rien consommer.

        Utilise un verrou partagé (LOCK_SH) pour éviter de lire
        pendant une écriture en cours par Django.

        Returns:
            dict: Commande présente dans le fichier, ou None (vide, verrouillé, illisible)
        """
        if not COMMAND_FILE.exists():
            return None

        try:
            with open(COMMAND_FILE, "r") as f:
                # Verrou partagé : plusieurs lecteurs OK, bloque si écriture en cours
                fcntl.flock(f.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                try:
                    text = f.read()
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)

            if not text.strip():
                return None

            data: Dict[str, Any] = json.loads(text)
            return data

        except BlockingIOError:
            # Fichier verrouillé en écriture, réessayer plus tard
            return None
        except (json.JSONDecodeError, IOError, OSError) as e:
            logger.warning(f"Erreur lecture commande: {e}")
            return None

    def read_command(self) -> Optional[Dict[str, Any]]:
        """
        Lit une commande depuis le fichier IPC.

        Returns:
            dict: Commande à exécuter ou None si aucune nouvelle commande
        """
        command = self.peek_command()
        if command is not None:
            self.last_command_id = command["id"]
        return command

    def peek_command(self) -> Optional[Dict[str, Any]]:
        """
        Retourne la commande en attente sans la consommer (veilleur STOP).

        Returns:
            dict: Commande pas encore lue par read_command(), ou None
        """
        command = self._load_command()
        if command is None:
            return None

        # Vérifier si c'est une nouvelle commande
        cmd_id = command.get("id")
        if cmd_id is None:
            logger.warning(f"Commande reçue sans ID, ignorée: {command.get('type', 'unknown')}")
            return None
        if cmd_id == self.last_command_id:
            return None
        return command

    def write_status(self, status: Dict[str, Any]) -> None:
        """
        Écrit l'état actuel dans le fichier IPC.

        Utilise un verrou exclusif (LOCK_EX) pour empêcher les lectures
        pendant l'écriture, puis renomme atomiquement.

        Args:
            status: Dictionnaire d'état à écrire
        """
        status["last_update"] = datetime.now().isoformat()

        try:
            # Un .tmp par thread : le thread du mouvement continu et la boucle
            # principale écrivent tous deux (audit M8 : rename d'un .tmp déjà
            # renommé par l'autre → FileNotFoundError, statut perdu).
            tmp_file = STATUS_FILE.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            content = json.dumps(status, indent=2)

            with open(tmp_file, "w") as f:
                # Verrou exclusif pendant l'écriture
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                try:
                    f.write(content)
                    f.flush()
                    # Pas de fsync() : /dev/shm est un tmpfs en RAM, fsync est un no-op coûteux
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)

            # Renommage atomique (POSIX)
            tmp_file.rename(STATUS_FILE)

        except (IOError, OSError) as e:
            logger.error(f"Erreur écriture status: {e}")

    def ignorer_commande_en_attente(self) -> Optional[Dict[str, Any]]:
        """Marque comme déjà vue la commande présente dans le fichier, et la renvoie.

        Appelée au démarrage du service : la dédup par id est en mémoire, un
        service redémarré pendant un GOTO rejouait la commande en cours (audit
        M8 ; même correctif que cimier_service, terrain 22/10).
        """
        return self.read_command()

    def clear_command(self) -> None:
        """
        Efface le fichier de commande après traitement.

        Une commande arrivée pendant le traitement (STOP pendant un GOTO)
        n'est pas effacée : elle sera lue au tour suivant.

        Vérification et effacement sous le même verrou exclusif : ouvrir en 'w'
        tronquerait avant le verrou une commande écrite après la vérification.
        """
        try:
            if COMMAND_FILE.exists():
                with open(COMMAND_FILE, "r+") as f:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                    try:
                        text = f.read()
                        try:
                            pending = json.loads(text) if text.strip() else None
                        except json.JSONDecodeError:
                            pending = None
                        if isinstance(pending, dict) and pending.get("id") not in (
                            None,
                            self.last_command_id,
                        ):
                            return
                        f.seek(0)
                        f.truncate()
                    finally:
                        fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except (IOError, OSError):
            pass

    def read_encoder_file(self) -> Optional[Dict[str, Any]]:
        """
        Lit le fichier de position encodeur.

        Utilise un verrou partagé pour éviter de lire pendant
        une écriture par le daemon encodeur.

        Returns:
            dict: Données encodeur ou None si non disponible
        """
        if not ENCODER_FILE.exists():
            return None

        try:
            with open(ENCODER_FILE, "r") as f:
                # Verrou partagé non-bloquant
                fcntl.flock(f.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                try:
                    text = f.read()
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)

            if not text.strip():
                return None
            data: Dict[str, Any] = json.loads(text)
            return data

        except BlockingIOError:
            # Fichier verrouillé, réessayer plus tard
            return None
        except (json.JSONDecodeError, IOError, OSError) as e:
            logger.warning(f"Erreur lecture encodeur: {e}")
            return None
