"""Tests de TemperatureMonitor (sonde extérieure, indicateur de gel, 6.35.0)."""

from __future__ import annotations

import pytest

from core.config.config_loader import ConfigLoader, TemperatureConfig
from core.hardware.shelly_rpc import ShellyRpcError
from core.hardware.temperature_monitor import TemperatureMonitor


class FakeProbe:
    """Température programmable ; None = Shelly injoignable."""

    def __init__(self, celsius):
        self.celsius = celsius
        self.calls = []

    def __call__(self, host, sensor_id, timeout_s):
        self.calls.append((host, sensor_id, timeout_s))
        if self.celsius is None:
            raise ShellyRpcError("Shelly unreachable: timed out")
        return self.celsius


class Journal:
    def __init__(self):
        self.lines = []

    def __call__(self, event, **fields):
        self.lines.append((event, fields))


def make(celsius, **cfg):
    params = dict(host="uni", sensor_id=100, timeout_s=2.0)
    params.update(cfg)
    probe = FakeProbe(celsius)
    journal = Journal()
    monitor = TemperatureMonitor(TemperatureConfig(**params), reader=probe, journal=journal)
    return monitor, probe, journal


def test_parse_config_defaults_and_values():
    assert ConfigLoader._parse_temperature({}) == TemperatureConfig()
    cfg = ConfigLoader._parse_temperature({"host": "h", "vigilance_c": 4, "frost_c": "-1"})
    assert (cfg.host, cfg.vigilance_c, cfg.frost_c) == ("h", 4.0, -1.0)


def test_disabled_when_no_host():
    monitor, probe, journal = make(2.0, host="")
    assert monitor.enabled is False
    monitor.tick(0.0)
    assert probe.calls == []
    assert journal.lines == []


@pytest.mark.parametrize(
    "celsius, zone",
    [
        (8.0, "normal"),
        (3.1, "normal"),
        (3.04, "vigilance"),
        (3.0, "vigilance"),
        (0.1, "vigilance"),
        (0.0, "frost"),
        (-4.0, "frost"),
        (None, None),
    ],
)
def test_zone_from_thresholds(celsius, zone):
    monitor, _, _ = make(celsius)
    monitor.tick(0.0)
    assert monitor.describe()["zone"] == zone


def test_describe_publishes_reading_and_thresholds():
    monitor, probe, _ = make(-2.84)
    monitor.tick(0.0)
    payload = monitor.describe()
    assert probe.calls == [("uni", 100, 2.0)]
    assert payload["t_c"] == -2.8
    assert payload["error"] == ""
    assert payload["read_at"]
    assert (payload["vigilance_c"], payload["frost_c"]) == (3.0, 0.0)


def test_unreachable_is_published_not_raised():
    monitor, _, journal = make(None)
    monitor.tick(0.0)
    payload = monitor.describe()
    assert payload["t_c"] is None
    assert "unreachable" in payload["error"]
    assert journal.lines == [("temperature", {"t_c": None, "zone": None, "reason": "start"})]


def test_reads_only_every_interval():
    monitor, probe, _ = make(5.0, read_interval_s=60.0)
    monitor.tick(0.0)
    monitor.tick(59.0)
    assert len(probe.calls) == 1
    monitor.tick(60.0)
    assert len(probe.calls) == 2


def test_journal_on_start_zone_change_and_periodic():
    monitor, probe, journal = make(5.0, read_interval_s=60.0, journal_interval_s=300.0)
    monitor.tick(0.0)
    monitor.tick(60.0)  # même zone, intervalle de journal non écoulé : rien
    probe.celsius = 2.5
    monitor.tick(120.0)  # passage en vigilance : ligne immédiate
    probe.celsius = 2.0
    monitor.tick(180.0)
    monitor.tick(420.0)  # 300 s après la dernière ligne : relevé périodique
    assert journal.lines == [
        ("temperature", {"t_c": 5.0, "zone": "normal", "reason": "start"}),
        ("temperature", {"t_c": 2.5, "zone": "vigilance", "reason": "change"}),
        ("temperature", {"t_c": 2.0, "zone": "vigilance", "reason": "periodic"}),
    ]


def test_journal_when_probe_disappears():
    monitor, probe, journal = make(1.0)
    monitor.tick(0.0)
    probe.celsius = None
    monitor.tick(60.0)
    assert journal.lines[-1] == ("temperature", {"t_c": None, "zone": None, "reason": "change"})
