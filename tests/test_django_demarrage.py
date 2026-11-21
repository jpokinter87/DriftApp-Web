"""Démarrage de Django en production (audit 21/11).

`runserver` avec rechargement automatique lançait deux processus, et
l'initialisation de `config.json` (`CimierAppConfig.ready`) tournait dans les
deux, en parallèle.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT / "web"))

from cimier.apps import doit_initialiser_config  # noqa: E402


def test_service_systemd_sans_rechargement():
    service = (PROJECT_ROOT / "driftapp_web.service").read_text()
    exec_start = next(line for line in service.splitlines() if line.startswith("ExecStart="))
    assert "runserver --noreload" in exec_start


def test_noreload_initialise():
    argv = ["manage.py", "runserver", "--noreload", "0.0.0.0:8000"]
    assert doit_initialiser_config({}, argv) is True


def test_rechargement_parent_n_initialise_pas():
    assert doit_initialiser_config({}, ["manage.py", "runserver", "0.0.0.0:8000"]) is False


def test_rechargement_enfant_initialise():
    argv = ["manage.py", "runserver", "0.0.0.0:8000"]
    assert doit_initialiser_config({"RUN_MAIN": "true"}, argv) is True


def test_hors_runserver_initialise():
    assert doit_initialiser_config({}, ["manage.py", "check"]) is True
