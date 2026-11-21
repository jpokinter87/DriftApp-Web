"""Configuration de l'app Django `cimier` (v6.0 Phase 1).

Le nom de classe `CimierAppConfig` évite toute confusion d'import avec le
dataclass `core.config.config_loader.CimierConfig` qui décrit la section
"cimier" du fichier `data/config.json`.
"""

from django.apps import AppConfig


def doit_initialiser_config(environ, argv) -> bool:
    """Vrai dans le seul processus qui sert les requêtes.

    Sous `runserver` avec rechargement automatique (dev), le processus parent
    ne fait que surveiller les fichiers : seul l'enfant (`RUN_MAIN=true`)
    initialise. Avec `--noreload` (production) ou hors `runserver`, il n'y a
    qu'un processus.
    """
    if "runserver" in argv and "--noreload" not in argv:
        return environ.get("RUN_MAIN") == "true"
    return True


class CimierAppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cimier"

    def ready(self):
        import os
        import sys

        if doit_initialiser_config(os.environ, sys.argv):
            try:
                from core.config.config_resilience import ensure_config_ready
                from core.config.config_status_writer import write_config_status

                write_config_status(ensure_config_ready(force=True))
            except Exception:
                pass
