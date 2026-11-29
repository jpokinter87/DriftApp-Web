"""Calibration forcée côté démon encodeur (v6.20).

Le démon importe ``lgpio`` au chargement : on le remplace par un stub le temps
du test pour pouvoir instancier ``EMS22Daemon`` hors Raspberry Pi.
"""

import importlib
import sys
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def daemon_module():
    lgpio_stub = MagicMock()
    lgpio_stub.gpio_read.return_value = 1  # switch relâché
    with patch.dict(sys.modules, {"lgpio": lgpio_stub}):
        sys.modules.pop("ems22d_calibrated", None)
        module = importlib.import_module("ems22d_calibrated")
        yield module
        sys.modules.pop("ems22d_calibrated", None)


def test_calib_request_is_acknowledged_without_touching_position(daemon_module):
    """La requête CALIB est acquittée par OK ; le recalage attend la boucle principale."""
    daemon = daemon_module.EMS22Daemon()
    counts_before = daemon.total_counts

    assert daemon.handle_request("CALIB") == b"OK\n"
    assert daemon.total_counts == counts_before
    assert daemon.calibrated is False


def test_forced_recalibration_sets_45_and_publishes_timestamp(daemon_module):
    """Appliqué par la boucle : angle recalé à 45°, calibré, horodaté."""
    daemon = daemon_module.EMS22Daemon()
    daemon.handle_request("CALIB")

    angle = daemon.apply_pending_forced_calibration(123.0)

    assert angle == daemon_module.SWITCH_CALIB_ANGLE
    assert daemon.calibrated is True
    assert daemon.last_calibration_at is not None
    # total_counts cohérent : la lecture suivante sans mouvement redonne 45°.
    daemon.prev_raw = 500
    assert daemon.raw_to_calibrated(500) == pytest.approx(45.0, abs=0.5)


def test_no_pending_request_leaves_angle_untouched(daemon_module):
    daemon = daemon_module.EMS22Daemon()
    assert daemon.apply_pending_forced_calibration(123.0) == 123.0
    assert daemon.calibrated is False


def test_request_is_applied_once(daemon_module):
    daemon = daemon_module.EMS22Daemon()
    daemon.handle_request("CALIB")
    daemon.apply_pending_forced_calibration(123.0)
    assert daemon.apply_pending_forced_calibration(200.0) == 200.0


def test_daemon_survives_without_gpio(daemon_module, monkeypatch):
    """Terrain 21/10 : contrôleur GPIO introuvable → le démon vit, encodeur seul.

    Avant : l'exception tuait le démon, l'encodeur (SPI) était perdu avec le
    microswitch et « Forcer à 45° » trouvait un démon injoignable.
    """

    def introuvable(_lgpio):
        raise RuntimeError("contrôleur GPIO introuvable")

    monkeypatch.setattr(daemon_module, "open_header_gpiochip", introuvable)

    daemon = daemon_module.EMS22Daemon()

    assert daemon.hchip is None
    # Le microswitch est ignoré, l'angle passe tel quel.
    assert daemon.process_switch(123.0) == 123.0
    # Le recalage forcé reste possible.
    daemon.handle_request("CALIB")
    assert daemon.apply_pending_forced_calibration(123.0) == daemon_module.SWITCH_CALIB_ANGLE


def test_recalage_logs_angle_before_and_gap(daemon_module, caplog):
    """Chantier dépassement (23/10) : chaque recalage dit de combien l'encodeur avait dérivé."""
    daemon = daemon_module.EMS22Daemon()
    daemon.handle_request("CALIB")

    with caplog.at_level("INFO", logger=daemon_module.logger.name):
        daemon.apply_pending_forced_calibration(47.5)

    assert "recalage | source=force avant=47.50° ecart=-2.50°" in caplog.text


def test_recalage_gap_is_shortest_across_zero(daemon_module, caplog):
    """L'écart passe par le plus court : 300° → 45° = +105°, pas −255°."""
    daemon = daemon_module.EMS22Daemon()
    daemon.handle_request("CALIB")

    with caplog.at_level("INFO", logger=daemon_module.logger.name):
        daemon.apply_pending_forced_calibration(300.0)

    assert "ecart=+105.00°" in caplog.text


def test_switch_recalage_logs_source_switch(daemon_module, caplog, monkeypatch):
    monkeypatch.setattr(daemon_module, "open_header_gpiochip", lambda _lgpio: (15, 7))
    daemon = daemon_module.EMS22Daemon()
    daemon.switch_last_state = 1
    daemon_module.lgpio.gpio_read.return_value = 0  # front descendant

    with caplog.at_level("INFO", logger=daemon_module.logger.name):
        angle = daemon.process_switch(43.2)

    assert angle == daemon_module.SWITCH_CALIB_ANGLE
    assert "recalage | source=switch avant=43.20° ecart=+1.80°" in caplog.text


# Fenêtre de ±3° autour de 45° (22/11) : une fois calibré, un front loin de 45° est un
# faux positif du capteur optique, pas un passage sur la cible.


@pytest.fixture
def daemon_calibre(daemon_module, monkeypatch):
    monkeypatch.setattr(daemon_module, "open_header_gpiochip", lambda _lgpio: (15, 7))
    daemon = daemon_module.EMS22Daemon()
    daemon.handle_request("CALIB")
    daemon.apply_pending_forced_calibration(45.0)
    daemon.last_calibration_time = 0  # hors anti-rebond
    daemon.switch_last_state = 1
    daemon_module.lgpio.gpio_read.return_value = 0  # front descendant
    return daemon


def test_front_loin_de_45_ignore_une_fois_calibre(daemon_calibre, daemon_module, caplog):
    horodatage = daemon_calibre.last_calibration_at
    with caplog.at_level("INFO", logger=daemon_module.logger.name):
        angle = daemon_calibre.process_switch(120.0)

    assert angle == 120.0
    assert daemon_calibre.last_calibration_at == horodatage
    assert "front ignoré | angle=120.00°" in caplog.text
    assert "recalage | source=switch" not in caplog.text


@pytest.mark.parametrize("angle", [43.2, 47.9])
def test_front_dans_la_fenetre_recale(daemon_calibre, daemon_module, angle):
    assert daemon_calibre.process_switch(angle) == daemon_module.SWITCH_CALIB_ANGLE


def test_front_juste_hors_fenetre_ignore(daemon_calibre):
    assert daemon_calibre.process_switch(48.5) == 48.5


def test_front_accepte_partout_tant_que_non_calibre(daemon_module, monkeypatch):
    monkeypatch.setattr(daemon_module, "open_header_gpiochip", lambda _lgpio: (15, 7))
    daemon = daemon_module.EMS22Daemon()
    daemon.switch_last_state = 1
    daemon_module.lgpio.gpio_read.return_value = 0

    assert daemon.process_switch(200.0) == daemon_module.SWITCH_CALIB_ANGLE
    assert daemon.calibrated is True


def test_forcer_45_hors_fenetre_toujours_possible(daemon_calibre, daemon_module):
    daemon_calibre.handle_request("CALIB")
    assert (
        daemon_calibre.apply_pending_forced_calibration(120.0) == daemon_module.SWITCH_CALIB_ANGLE
    )


# Contrôle du matériel au démarrage (27/11) : le démon dit quel contrôleur GPIO il a ouvert.


def test_publie_le_controleur_gpio(daemon_module, monkeypatch, tmp_path):
    monkeypatch.setattr(daemon_module, "open_header_gpiochip", lambda _lgpio: (15, 7))
    monkeypatch.setattr(daemon_module, "JSON_OUT", tmp_path / "ems22.json")
    monkeypatch.setattr(daemon_module, "WRITE_TMP", tmp_path / "ems22.tmp")
    daemon = daemon_module.EMS22Daemon()

    daemon.publish(45.0, 500)

    import json

    assert json.loads((tmp_path / "ems22.json").read_text())["gpio_chip"] == "gpiochip15"


def test_publie_gpio_null_sans_controleur(daemon_module, monkeypatch, tmp_path):
    def introuvable(_lgpio):
        raise RuntimeError("contrôleur GPIO introuvable")

    monkeypatch.setattr(daemon_module, "open_header_gpiochip", introuvable)
    monkeypatch.setattr(daemon_module, "JSON_OUT", tmp_path / "ems22.json")
    monkeypatch.setattr(daemon_module, "WRITE_TMP", tmp_path / "ems22.tmp")
    daemon = daemon_module.EMS22Daemon()

    daemon.publish(45.0, 500)

    import json

    assert json.loads((tmp_path / "ems22.json").read_text())["gpio_chip"] is None


def test_erreur_gpio_du_capteur_45_n_est_pas_une_erreur_spi(daemon_module, caplog):
    """Audit croisé 29/11, constat m6 : une erreur lgpio sur le capteur 45° était
    traitée comme une erreur SPI (angle publié à 0, SPI réinitialisé)."""
    daemon = daemon_module.EMS22Daemon()
    daemon.hchip = object()
    daemon.read_switch = MagicMock(side_effect=OSError("gpio perdu"))

    assert daemon.lire_capteur_45(123.4) == 123.4
    assert daemon.lire_capteur_45(123.5) == 123.5
    assert sum("capteur 45°" in r.message for r in caplog.records) == 1
