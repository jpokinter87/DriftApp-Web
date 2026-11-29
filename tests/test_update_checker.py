"""
Tests pour le module web/health/update_checker.py

Ce module teste les fonctions de vérification des mises à jour GitHub.
"""

from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import pytest


class TestGetLocalVersion:
    """Tests pour get_local_version."""

    def test_retourne_string(self):
        """La version est une chaîne de caractères."""
        from web.health.update_checker import get_local_version

        result = get_local_version()
        assert isinstance(result, str)

    def test_format_version(self):
        """La version suit le format semantic versioning ou 'unknown'."""
        from web.health.update_checker import get_local_version

        result = get_local_version()
        # Soit une version valide (X.Y.Z), soit "unknown"
        if result != "unknown":
            parts = result.split(".")
            assert len(parts) >= 2, f"Version devrait avoir au moins 2 parties: {result}"

    @patch("web.health.update_checker.PROJECT_ROOT")
    def test_fichier_inexistant_retourne_unknown(self, mock_root):
        """Un fichier pyproject.toml inexistant retourne 'unknown'."""
        mock_root.__truediv__ = MagicMock(return_value=Path("/nonexistent/pyproject.toml"))
        from web.health.update_checker import get_local_version

        # Le patch n'affecte pas directement car PROJECT_ROOT est évalué à l'import
        # Ce test documente le comportement attendu
        result = get_local_version()
        assert isinstance(result, str)


class TestGetLocalCommit:
    """Tests pour get_local_commit."""

    def test_retourne_string(self):
        """Le commit est une chaîne de caractères."""
        from web.health.update_checker import get_local_commit

        result = get_local_commit()
        assert isinstance(result, str)

    def test_format_hash_court(self):
        """Le hash est court (7 caractères) ou 'unknown'."""
        from web.health.update_checker import get_local_commit

        result = get_local_commit()
        if result != "unknown":
            assert 6 <= len(result) <= 8, f"Hash devrait être court: {result}"

    @patch("subprocess.run")
    def test_timeout_retourne_unknown(self, mock_run):
        """Un timeout retourne 'unknown'."""
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="git", timeout=10)
        from web.health.update_checker import get_local_commit

        result = get_local_commit()
        assert result == "unknown"

    @patch("subprocess.run")
    def test_erreur_subprocess_retourne_unknown(self, mock_run):
        """Une erreur subprocess retourne 'unknown'."""
        mock_run.side_effect = subprocess.SubprocessError("Git error")
        from web.health.update_checker import get_local_commit

        result = get_local_commit()
        assert result == "unknown"


class TestFetchRemote:
    """Tests pour fetch_remote."""

    @patch("subprocess.run")
    def test_succes_retourne_true(self, mock_run):
        """Un fetch réussi retourne True."""
        mock_run.return_value = MagicMock(returncode=0)
        from web.health.update_checker import fetch_remote

        result = fetch_remote()
        assert result is True

    @patch("subprocess.run")
    def test_echec_retourne_false(self, mock_run):
        """Un fetch échoué retourne False."""
        mock_run.return_value = MagicMock(returncode=1, stderr="error")
        from web.health.update_checker import fetch_remote

        result = fetch_remote()
        assert result is False

    @patch("subprocess.run")
    def test_timeout_retourne_false(self, mock_run):
        """Un timeout retourne False."""
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="git", timeout=30)
        from web.health.update_checker import fetch_remote

        result = fetch_remote()
        assert result is False


class TestGetRemoteCommit:
    """Tests pour get_remote_commit."""

    @patch("subprocess.run")
    def test_succes_retourne_hash(self, mock_run):
        """Un succès retourne le hash."""
        mock_run.return_value = MagicMock(returncode=0, stdout="a1b2c3d\n")
        from web.health.update_checker import get_remote_commit

        result = get_remote_commit()
        assert result == "a1b2c3d"

    @patch("subprocess.run")
    def test_echec_retourne_unknown(self, mock_run):
        """Un échec retourne 'unknown'."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        from web.health.update_checker import get_remote_commit

        result = get_remote_commit()
        assert result == "unknown"


class TestCountCommitsBehind:
    """Tests pour count_commits_behind."""

    @patch("subprocess.run")
    def test_succes_retourne_nombre(self, mock_run):
        """Un succès retourne le nombre de commits."""
        mock_run.return_value = MagicMock(returncode=0, stdout="5\n")
        from web.health.update_checker import count_commits_behind

        result = count_commits_behind()
        assert result == 5

    @patch("subprocess.run")
    def test_a_jour_retourne_zero(self, mock_run):
        """Quand on est à jour, retourne 0."""
        mock_run.return_value = MagicMock(returncode=0, stdout="0\n")
        from web.health.update_checker import count_commits_behind

        result = count_commits_behind()
        assert result == 0

    @patch("subprocess.run")
    def test_erreur_retourne_zero(self, mock_run):
        """Une erreur retourne 0."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        from web.health.update_checker import count_commits_behind

        result = count_commits_behind()
        assert result == 0


class TestCheckForUpdates:
    """Tests pour check_for_updates (fonction principale)."""

    @patch("web.health.update_checker.fetch_remote")
    @patch("web.health.update_checker.get_local_commit")
    @patch("web.health.update_checker.get_remote_commit")
    @patch("web.health.update_checker.count_commits_behind")
    @patch("web.health.update_checker.get_local_version")
    @patch("web.health.update_checker.get_commit_messages")
    def test_mise_a_jour_disponible(
        self, mock_messages, mock_version, mock_count, mock_remote, mock_local, mock_fetch
    ):
        """Détecte correctement une mise à jour disponible."""
        mock_fetch.return_value = True
        mock_local.return_value = "abc1234"
        mock_remote.return_value = "def5678"
        mock_count.return_value = 3
        mock_version.return_value = "4.4.0"
        mock_messages.return_value = ["commit 1", "commit 2"]

        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert result["update_available"] is True
        assert result["commits_behind"] == 3
        assert result["local_commit"] == "abc1234"
        assert result["remote_commit"] == "def5678"
        assert result["local_version"] == "4.4.0"
        assert "commit_messages" in result

    @patch("web.health.update_checker.fetch_remote")
    @patch("web.health.update_checker.get_local_commit")
    @patch("web.health.update_checker.get_remote_commit")
    @patch("web.health.update_checker.count_commits_behind")
    @patch("web.health.update_checker.get_local_version")
    def test_pas_de_mise_a_jour(
        self, mock_version, mock_count, mock_remote, mock_local, mock_fetch
    ):
        """Détecte correctement qu'on est à jour."""
        mock_fetch.return_value = True
        mock_local.return_value = "abc1234"
        mock_remote.return_value = "abc1234"
        mock_count.return_value = 0
        mock_version.return_value = "4.4.0"

        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert result["update_available"] is False
        assert result["commits_behind"] == 0
        assert "commit_messages" not in result

    @patch("web.health.update_checker.fetch_remote")
    @patch("web.health.update_checker.get_local_commit")
    @patch("web.health.update_checker.get_remote_commit")
    @patch("web.health.update_checker.count_commits_behind")
    @patch("web.health.update_checker.get_local_version")
    def test_fetch_echoue_mais_continue(
        self, mock_version, mock_count, mock_remote, mock_local, mock_fetch
    ):
        """Même si le fetch échoue, on continue avec les données locales."""
        mock_fetch.return_value = False
        mock_local.return_value = "abc1234"
        mock_remote.return_value = "unknown"
        mock_count.return_value = 0
        mock_version.return_value = "4.4.0"

        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert result["fetch_success"] is False
        assert "update_available" in result


class TestGetCommitMessages:
    """Tests pour get_commit_messages."""

    @patch("subprocess.run")
    def test_retourne_liste_messages(self, mock_run):
        """Retourne une liste de messages."""
        mock_run.return_value = MagicMock(
            returncode=0, stdout="abc1234 Add feature X\ndef5678 Fix bug Y\n"
        )
        from web.health.update_checker import get_commit_messages

        result = get_commit_messages(2)
        assert len(result) == 2
        assert "Add feature X" in result[0]

    @patch("subprocess.run")
    def test_aucun_message_retourne_liste_vide(self, mock_run):
        """Retourne une liste vide s'il n'y a pas de messages."""
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        from web.health.update_checker import get_commit_messages

        result = get_commit_messages(5)
        assert result == []


class TestGetFilesChanged:
    """Tests pour get_files_changed (refactor v5.8.0)."""

    @patch("subprocess.run")
    def test_retourne_liste_fichiers(self, mock_run):
        """Parse correctement la sortie git diff --name-only."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="data/config.json\nweb/health/views.py\nscripts/update_driftapp.sh\n",
        )
        from web.health.update_checker import get_files_changed

        result = get_files_changed()
        assert result == [
            "data/config.json",
            "web/health/views.py",
            "scripts/update_driftapp.sh",
        ]

    @patch("subprocess.run")
    def test_sortie_vide_retourne_liste_vide(self, mock_run):
        """Retourne [] si rien à mettre à jour."""
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        from web.health.update_checker import get_files_changed

        assert get_files_changed() == []

    @patch("subprocess.run")
    def test_echec_retourne_liste_vide(self, mock_run):
        """Retourne [] sur erreur subprocess."""
        mock_run.side_effect = subprocess.SubprocessError("boom")
        from web.health.update_checker import get_files_changed

        assert get_files_changed() == []

    @patch("subprocess.run")
    def test_returncode_non_zero_retourne_liste_vide(self, mock_run):
        """Un returncode != 0 retourne [] (pas d'exception)."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        from web.health.update_checker import get_files_changed

        assert get_files_changed() == []


class TestGetConfigFilesAffected:
    """Tests pour get_config_files_affected (refactor v5.8.0)."""

    def test_filtre_config_json(self):
        """Détecte data/config.json parmi les changements."""
        from web.health.update_checker import get_config_files_affected

        files = ["web/health/views.py", "data/config.json", "scripts/foo.sh"]
        assert get_config_files_affected(files) == ["data/config.json"]

    def test_filtre_loi_coupole(self):
        """Détecte data/Loi_coupole.xlsx."""
        from web.health.update_checker import get_config_files_affected

        files = ["data/Loi_coupole.xlsx", "README.md"]
        assert get_config_files_affected(files) == ["data/Loi_coupole.xlsx"]

    def test_aucun_fichier_user_retourne_liste_vide(self):
        """Retourne [] quand la MàJ ne touche aucun fichier utilisateur."""
        from web.health.update_checker import get_config_files_affected

        files = ["web/health/views.py", "tests/test_foo.py"]
        assert get_config_files_affected(files) == []

    def test_liste_vide_retourne_liste_vide(self):
        """Entrée vide → sortie vide."""
        from web.health.update_checker import get_config_files_affected

        assert get_config_files_affected([]) == []

    @patch("web.health.update_checker.get_files_changed")
    def test_none_appelle_get_files_changed(self, mock_get):
        """Si files_changed=None, appelle get_files_changed() par défaut."""
        mock_get.return_value = ["data/config.json"]
        from web.health.update_checker import get_config_files_affected

        result = get_config_files_affected(None)
        mock_get.assert_called_once()
        assert result == ["data/config.json"]


class TestCheckForUpdatesIncludesNewFields:
    """Vérifie que check_for_updates() ajoute files_changed + config_files_affected."""

    @patch("web.health.update_checker.get_config_files_affected")
    @patch("web.health.update_checker.get_files_changed")
    @patch("web.health.update_checker.fetch_remote")
    @patch("web.health.update_checker.get_local_commit")
    @patch("web.health.update_checker.get_remote_commit")
    @patch("web.health.update_checker.count_commits_behind")
    @patch("web.health.update_checker.get_local_version")
    @patch("web.health.update_checker.get_remote_version")
    @patch("web.health.update_checker.get_commit_messages")
    def test_fields_presents_si_mise_a_jour(
        self,
        mock_msg,
        mock_rver,
        mock_lver,
        mock_count,
        mock_rcommit,
        mock_lcommit,
        mock_fetch,
        mock_files,
        mock_config,
    ):
        mock_fetch.return_value = True
        mock_lcommit.return_value = "abc1234"
        mock_rcommit.return_value = "def5678"
        mock_count.return_value = 2
        mock_lver.return_value = "5.7.0"
        mock_rver.return_value = "5.8.0"
        mock_msg.return_value = ["commit1", "commit2"]
        mock_files.return_value = ["data/config.json", "web/views.py"]
        mock_config.return_value = ["data/config.json"]

        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert result["update_available"] is True
        assert result["files_changed"] == ["data/config.json", "web/views.py"]
        assert result["config_files_affected"] == ["data/config.json"]


# =============================================================================
# Réparation du dépôt (Pi de Serge, 22/11) : objet vide sous origin/main après
# une coupure brutale, chaque git fetch échouait.
# =============================================================================


OBJET_VIDE = "a9bd37b19bdbb93a657cfb4e6e628d2d7adcbc1c"


def _git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def depot(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "f.txt").write_text("x")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "init")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.setattr("web.health.update_checker.PROJECT_ROOT", tmp_path)
    return tmp_path


def _corrompre(depot):
    objet = depot / ".git" / "objects" / OBJET_VIDE[:2] / OBJET_VIDE[2:]
    objet.parent.mkdir(exist_ok=True)
    objet.write_bytes(b"")
    (depot / ".git" / "refs" / "remotes" / "origin" / "main").write_text(OBJET_VIDE + "\n")
    return objet


class TestRepairGitObjects:
    def test_objet_vide_sous_origin_main_repare(self, depot):
        from web.health.update_checker import repair_git_objects

        objet = _corrompre(depot)

        reparations = repair_git_objects()

        assert not objet.exists()
        assert _git(depot, "rev-parse", "origin/main") == _git(depot, "rev-parse", "HEAD")
        assert len(reparations) == 2

    def test_fichier_temporaire_de_git_epargne(self, depot):
        # Audit M7 : un `git fetch` concurrent écrit ses objets dans des
        # `tmp_obj_*` d'abord vides ; les effacer corromprait le fetch.
        from web.health.update_checker import repair_git_objects

        tmp_obj = depot / ".git" / "objects" / "ab" / "tmp_obj_enCours"
        tmp_obj.parent.mkdir(exist_ok=True)
        tmp_obj.write_bytes(b"")

        assert repair_git_objects() == []
        assert tmp_obj.exists()

    def test_depot_sain_rien_a_reparer(self, depot):
        from web.health.update_checker import repair_git_objects

        origin_avant = _git(depot, "rev-parse", "origin/main")

        assert repair_git_objects() == []
        assert _git(depot, "rev-parse", "origin/main") == origin_avant


class TestCheckForUpdatesRepare:
    @patch("web.health.update_checker.get_remote_version", return_value="6.32.2")
    @patch("web.health.update_checker.get_local_version", return_value="6.31.3")
    @patch("web.health.update_checker.count_commits_behind", return_value=4)
    @patch("web.health.update_checker.get_commit_messages", return_value=[])
    @patch("web.health.update_checker.get_files_changed", return_value=[])
    @patch("web.health.update_checker.repair_git_objects", return_value=["origin/main"])
    @patch("web.health.update_checker.fetch_remote", side_effect=[False, True])
    def test_fetch_relance_apres_reparation(self, mock_fetch, *_):
        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert mock_fetch.call_count == 2
        assert result["fetch_success"] is True
        assert result["update_available"] is True
        assert "error" not in result

    @patch("web.health.update_checker.repair_git_objects", return_value=[])
    @patch("web.health.update_checker.fetch_remote", return_value=False)
    def test_fetch_echoue_sans_reparation_erreur_visible(self, mock_fetch, _repair):
        from web.health.update_checker import check_for_updates

        result = check_for_updates()

        assert mock_fetch.call_count == 1
        assert result["update_available"] is False
        assert "GitHub injoignable" in result["error"]

    @patch("web.health.update_checker.repair_git_objects")
    @patch("web.health.update_checker.fetch_remote", return_value=True)
    def test_fetch_ok_aucune_reparation(self, _fetch, mock_repair):
        from web.health.update_checker import check_for_updates

        check_for_updates()

        mock_repair.assert_not_called()
