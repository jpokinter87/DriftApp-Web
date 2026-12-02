"""Tests du dialogue RPC Shelly partagé (Input.GetStatus)."""

from __future__ import annotations

import json
import urllib.error

import pytest

from core.hardware.shelly_rpc import ShellyRpcError, read_input_state


class FakeResponse:
    """Contexte minimal mimant ce que renvoie urlopen()."""

    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_urlopen(body, status=200, captured=None):
    def _urlopen(url, timeout=None):
        if captured is not None:
            captured.append((url, timeout))
        return FakeResponse(body, status)

    return _urlopen


def test_returns_state_true_and_payload():
    state, payload = read_input_state("1.2.3.4", 0, urlopen=make_urlopen(b'{"id":0,"state":true}'))
    assert state is True
    assert payload == {"id": 0, "state": True}


def test_returns_state_false():
    state, _ = read_input_state("1.2.3.4", 0, urlopen=make_urlopen(b'{"id":0,"state":false}'))
    assert state is False


def test_builds_expected_url_and_passes_timeout():
    captured = []
    read_input_state(
        "1.2.3.4", 2, timeout_s=1.5, urlopen=make_urlopen(b'{"state":true}', captured=captured)
    )
    assert captured == [("http://1.2.3.4/rpc/Input.GetStatus?id=2", 1.5)]


def test_raises_on_network_error():
    def _urlopen(url, timeout=None):
        raise urllib.error.URLError("boom")

    with pytest.raises(ShellyRpcError):
        read_input_state("1.2.3.4", 0, urlopen=_urlopen)


def test_raises_on_http_error_status():
    with pytest.raises(ShellyRpcError):
        read_input_state("1.2.3.4", 0, urlopen=make_urlopen(b"{}", status=500))


def test_raises_on_invalid_json():
    with pytest.raises(ShellyRpcError):
        read_input_state("1.2.3.4", 0, urlopen=make_urlopen(b"pas du json"))


def test_raises_on_payload_without_state():
    with pytest.raises(ShellyRpcError):
        read_input_state("1.2.3.4", 0, urlopen=make_urlopen(json.dumps({"id": 0}).encode()))


def test_raises_on_null_state():
    # Une entrée Shelly configurée en type `button` (ou désactivée) répond
    # `{"id":0,"state":null}` : elle est *stateless*. `bool(None)` valait False,
    # soit « pas de pluie » pour le capteur et « butée atteinte » pour les
    # microswitches — dans les deux cas le sens dangereux, et silencieusement.
    # Un état non booléen est un défaut de configuration, pas une mesure.
    with pytest.raises(ShellyRpcError) as exc:
        read_input_state(
            "1.2.3.4", 0, urlopen=make_urlopen(json.dumps({"id": 0, "state": None}).encode())
        )
    assert "state" in str(exc.value)


def test_raises_on_non_boolean_state():
    with pytest.raises(ShellyRpcError):
        read_input_state(
            "1.2.3.4", 0, urlopen=make_urlopen(json.dumps({"id": 0, "state": 1}).encode())
        )


# --- Voltmeter.GetStatus (cartouche Tensions, 6.31.0) ---

from core.hardware.shelly_rpc import read_voltage  # noqa: E402


def test_read_voltage_returns_volts_and_builds_url():
    captured = []
    volts = read_voltage(
        "1.2.3.4",
        100,
        timeout_s=2.0,
        urlopen=make_urlopen(b'{"id":100,"voltage":12.43}', captured=captured),
    )
    assert volts == pytest.approx(12.43)
    assert captured == [("http://1.2.3.4/rpc/Voltmeter.GetStatus?id=100", 2.0)]


def test_read_voltage_accepts_integer():
    assert read_voltage("h", 100, urlopen=make_urlopen(b'{"voltage":13}')) == 13.0


@pytest.mark.parametrize("body", [b'{"id":100}', b'{"voltage":null}', b'{"voltage":"x"}', b"[]"])
def test_read_voltage_rejects_payload_without_number(body):
    with pytest.raises(ShellyRpcError):
        read_voltage("h", 100, urlopen=make_urlopen(body))


def test_read_voltage_raises_on_network_error():
    def _urlopen(url, timeout=None):
        raise urllib.error.URLError("boom")

    with pytest.raises(ShellyRpcError):
        read_voltage("h", 100, urlopen=_urlopen)


# --- Temperature.GetStatus (sonde extérieure, 6.35.0) ---

from core.hardware.shelly_rpc import read_temperature  # noqa: E402


def test_read_temperature_returns_celsius_and_builds_url():
    captured = []
    celsius = read_temperature(
        "1.2.3.4",
        100,
        timeout_s=2.0,
        urlopen=make_urlopen(b'{"id":100,"tC":-2.8,"tF":27.0}', captured=captured),
    )
    assert celsius == pytest.approx(-2.8)
    assert captured == [("http://1.2.3.4/rpc/Temperature.GetStatus?id=100", 2.0)]


@pytest.mark.parametrize("body", [b'{"id":100}', b'{"tC":null}', b'{"tC":true}', b"[]"])
def test_read_temperature_rejects_payload_without_number(body):
    with pytest.raises(ShellyRpcError):
        read_temperature("h", 100, urlopen=make_urlopen(body))
