"""Context processors pour DriftApp."""

from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # Python < 3.11 fallback

_version_cache = None

# Reflog git : une ligne horodatée à chaque déplacement de HEAD (MAJ OTA, git pull, commit).
GIT_REFLOG_FILE = Path(__file__).resolve().parent.parent.parent / ".git" / "logs" / "HEAD"


def _get_version():
    """Lit la version depuis pyproject.toml (cachée après premier appel)."""
    global _version_cache
    if _version_cache is None:
        pyproject = Path(__file__).resolve().parent.parent.parent / "pyproject.toml"
        try:
            with open(pyproject, "rb") as f:
                data = tomllib.load(f)
            _version_cache = data.get("project", {}).get("version", "unknown")
        except (FileNotFoundError, KeyError):
            _version_cache = "unknown"
    return _version_cache


def app_version(request):
    """Injecte APP_VERSION dans tous les templates."""
    return {"APP_VERSION": _get_version()}


def last_software_update(request):
    """Date et version de la dernière mise à jour du logiciel (pied de page du dashboard).

    Lue dans le reflog git plutôt que dans le statut OTA (logs/update_status.json) :
    celui-ci restait figé à la dernière OTA quand le code avançait par git pull.
    None si le reflog est absent ou illisible.
    """
    try:
        derniere = GIT_REFLOG_FILE.read_text().splitlines()[-1]
        # "<ancien> <nouveau> <nom> <email> <epoch> <tz>\t<message>"
        epoch = int(derniere.split("\t", 1)[0].split()[-2])
        when = datetime.fromtimestamp(epoch)
    except (OSError, IndexError, ValueError):
        return {"LAST_SOFTWARE_UPDATE": None}
    return {"LAST_SOFTWARE_UPDATE": f"{when.strftime('%d/%m/%Y à %H:%M')} ({_get_version()})"}


def site_coords(request):
    """Injecte les coordonnées du site (calcul solaire du mode nuit, theme.js)."""
    from core.config.config import get_site_config

    lat, lon, *_ = get_site_config()
    return {"SITE_LAT": lat, "SITE_LON": lon}
