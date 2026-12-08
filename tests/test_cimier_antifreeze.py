"""Protection antigel du cimier (6.39.0).

Cimier ouvert et froid : une impulsion de ``pulse_s`` vers la fermeture, puis au
créneau suivant (``interval_s``) un retour jusqu'à la butée d'ouverture, et ainsi
de suite. Spec : docs/superpowers/specs/2026-12-03-protection-antigel-cimier.md.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import pytest

from core.config.config_loader import (
    AntifreezeConfig,
    CimierConfig,
    ConfigLoader,
    PowerSwitchConfig,
)
from core.hardware.cimier_mechanism_sim import CimierMechanismSim
from core.hardware.sim_motor_shelly import SimMotorShelly
from core.hardware.shelly_switch_reader import SwitchReaderError
from core.hardware.weather_provider import RAIN_WET
from services import cimier_service as cimier_service_module
from services.cimier_service import CimierService
from tests.test_cimier_service import (
    CountingPowerSwitch,
    FakeSwitchReader,
    MechanismDrivingSleep,
    MechanismFakeSwitchReader,
    MockClock,
    RecordingIpcManager,
)

INTERVAL_S = 180.0


class FakeTemperature:
    """Sonde extérieure figée : ``t`` modifiable entre deux ticks."""

    enabled = True

    def __init__(self, t: Optional[float]) -> None:
        self.t = t

    def tick(self, now_mono: float) -> None:
        pass

    def describe(self) -> Dict[str, Any]:
        return {"t_c": self.t}


@pytest.fixture
def journal(monkeypatch) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []

    def _append(event: str, **fields: Any) -> bool:
        events.append({"event": event, **fields})
        return True

    monkeypatch.setattr(cimier_service_module.night_journal, "append_event", _append)
    return events


@pytest.fixture
def ipc_manager(tmp_path) -> RecordingIpcManager:
    return RecordingIpcManager(
        command_file=tmp_path / "cimier_command.json",
        status_file=tmp_path / "cimier_status.json",
    )


def _service(
    ipc_manager,
    tmp_path,
    *,
    initial: str = "open",
    t_c: Optional[float] = -2.0,
    armed: bool = True,
):
    mech = CimierMechanismSim(initial_state=initial, full_travel_s=20.0)
    clock = MockClock()
    ps = CountingPowerSwitch()
    temperature = FakeTemperature(t_c)
    cfg = CimierConfig(
        enabled=True,
        cycle_timeout_s=26.0,
        post_off_quiet_s=10.0,
        shelly_settle_s=0.0,
        dir_settle_s=0.0,
        power_switch=PowerSwitchConfig(type="noop"),
        antifreeze=AntifreezeConfig(
            enabled=armed, threshold_c=3.0, pulse_s=1.5, interval_s=INTERVAL_S
        ),
    )
    service = CimierService(
        cimier_config=cfg,
        power_switch=ps,
        motor_shelly=SimMotorShelly(mech),
        switch_reader=MechanismFakeSwitchReader(mech),
        ipc_manager=ipc_manager,
        temperature_monitor=temperature,
        config_path=tmp_path / "absent.json",
        clock=clock,
        sleep=MechanismDrivingSleep(mech, clock),
        cycle_poll_interval_s=0.25,
    )
    return service, mech, clock, ps, temperature


def _status(service, ipc_manager) -> Dict[str, Any]:
    """Statut publié au tick suivant (repos post-cycle compris)."""
    service.tick()
    return ipc_manager.history[-1]


def _tick_after(service, clock, seconds: float) -> None:
    clock.advance(seconds)
    service.tick()


def test_config_parsing_defaults_and_values() -> None:
    assert ConfigLoader._parse_antifreeze({}) == AntifreezeConfig()
    cfg = ConfigLoader._parse_antifreeze({"enabled": True, "threshold_c": "1.5", "pulse_s": 2})
    assert cfg.enabled is True
    assert cfg.threshold_c == 1.5
    assert cfg.pulse_s == 2.0
    assert cfg.interval_s == 180.0


def test_cold_and_armed_pulses_toward_closing(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service.tick()
    assert not mech.open_switch and not mech.closed_switch
    assert 0.85 < mech.position < 1.0  # ~1,5 s de moteur sur 20 s de course
    assert not mech.motor_on
    assert ps.on_count == 1 and ps.off_count == 1
    assert _status(service, ipc_manager)["antifreeze"]["away"] is True
    assert {"event": "antifreeze", "action": "pulse", "result": "ok", "t_c": -2.0} in journal


def test_return_to_open_at_next_slot_then_pulse_again(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service.tick()
    _tick_after(service, clock, 60.0)
    assert not mech.open_switch  # créneau pas encore atteint
    _tick_after(service, clock, INTERVAL_S)
    assert mech.open_switch
    assert _status(service, ipc_manager)["antifreeze"]["away"] is False
    _tick_after(service, clock, INTERVAL_S)
    assert not mech.open_switch  # nouvelle impulsion
    assert [e["action"] for e in journal if e["event"] == "antifreeze"] == [
        "pulse",
        "return",
        "pulse",
    ]


def test_closed_cimier_is_left_alone(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, initial="closed")
    service.tick()
    _tick_after(service, clock, INTERVAL_S)
    assert mech.closed_switch
    assert ps.on_count == 0


def test_warm_does_nothing(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, t_c=3.1)
    service.tick()
    assert mech.open_switch and ps.on_count == 0


def test_threshold_is_inclusive(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, t_c=3.0)
    service.tick()
    assert not mech.open_switch


def test_silent_sensor_does_nothing(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, t_c=None)
    service.tick()
    assert mech.open_switch and ps.on_count == 0


def test_disarmed_logs_would_pulse_once_per_cold_episode(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, temperature = _service(ipc_manager, tmp_path, armed=False)
    service.tick()
    _tick_after(service, clock, INTERVAL_S)
    assert mech.open_switch and ps.on_count == 0
    would = [e for e in journal if e.get("action") == "would_pulse"]
    assert len(would) == 1
    temperature.t = 8.0
    _tick_after(service, clock, INTERVAL_S)
    temperature.t = -1.0
    _tick_after(service, clock, INTERVAL_S)
    assert len([e for e in journal if e.get("action") == "would_pulse"]) == 2


def test_checkbox_is_hot_reloaded_from_config(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, armed=False)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"cimier": {"antifreeze": {"enabled": True}}}))
    service._config_path = config_path
    service.tick()
    assert not mech.open_switch
    assert _status(service, ipc_manager)["antifreeze"]["enabled"] is True


def test_end_of_cold_returns_at_next_slot_then_stops(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, temperature = _service(ipc_manager, tmp_path)
    service.tick()
    temperature.t = 10.0
    _tick_after(service, clock, 60.0)
    assert not mech.open_switch  # pas avant le créneau
    _tick_after(service, clock, INTERVAL_S)
    assert mech.open_switch
    _tick_after(service, clock, INTERVAL_S)
    assert mech.open_switch
    assert ps.on_count == 2


def test_disarming_while_away_abandons_the_return(ipc_manager, tmp_path, journal) -> None:
    """Terrain 08/12 : Serge décoche la case pour que plus rien ne bouge. Le
    retour en attente est abandonné, le cimier reste entrouvert."""
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service.tick()
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"cimier": {"antifreeze": {"enabled": False}}}))
    service._config_path = config_path
    _tick_after(service, clock, INTERVAL_S)
    _tick_after(service, clock, INTERVAL_S)
    assert not mech.open_switch and ps.on_count == 1
    assert _status(service, ipc_manager)["antifreeze"]["away"] is False
    assert {
        "event": "antifreeze",
        "action": "return_abandoned",
        "reason": "disabled",
        "t_c": -2.0,
    } in journal


def test_no_pulse_while_raining(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service._last_rain_state = RAIN_WET
    service.tick()
    assert mech.open_switch and ps.on_count == 0


def test_normal_command_takes_over(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service.tick()
    clock.advance(20.0)
    service.execute_command({"id": "fermeture", "action": "close"})
    assert mech.closed_switch
    assert _status(service, ipc_manager)["antifreeze"]["away"] is False
    _tick_after(service, clock, INTERVAL_S)
    assert mech.closed_switch  # fermé : l'antigel ne fait plus rien


def test_frozen_cimier_reports_stalled_and_retries(ipc_manager, tmp_path, journal) -> None:
    clock = MockClock()
    ps = CountingPowerSwitch()
    cfg = CimierConfig(
        enabled=True,
        cycle_timeout_s=26.0,
        post_off_quiet_s=10.0,
        shelly_settle_s=0.0,
        dir_settle_s=0.0,
        power_switch=PowerSwitchConfig(type="noop"),
        antifreeze=AntifreezeConfig(enabled=True, interval_s=INTERVAL_S),
    )
    service = CimierService(
        cimier_config=cfg,
        power_switch=ps,
        switch_reader=FakeSwitchReader(script=[(True, False)]),  # butée haute figée
        ipc_manager=ipc_manager,
        temperature_monitor=FakeTemperature(-5.0),
        config_path=tmp_path / "absent.json",
        clock=clock,
        sleep=clock.sleep,
        cycle_poll_interval_s=0.25,
    )
    service.tick()
    assert clock.t < 5.0  # coupé à la fin de l'impulsion, pas au departure_timeout
    assert _status(service, ipc_manager)["error_message"] == "cimier_stalled"
    assert _status(service, ipc_manager)["antifreeze"]["away"] is False
    assert {
        "event": "antifreeze",
        "action": "pulse",
        "result": "cimier_stalled",
        "t_c": -5.0,
    } in journal
    _tick_after(service, clock, INTERVAL_S)
    assert ps.on_count == 2  # nouvelle tentative au créneau suivant


def test_status_publishes_antifreeze(ipc_manager, tmp_path, journal) -> None:
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, t_c=10.0, armed=False)
    service.tick()
    af = _status(service, ipc_manager)["antifreeze"]
    assert af == {
        "enabled": False,
        "active": False,
        "away": False,
        "threshold_c": 3.0,
        "next_move_in_s": None,
    }


def test_pulse_and_interval_are_hot_reloaded_from_config(ipc_manager, tmp_path, journal) -> None:
    """Retour terrain 04/12 : Serge doit pouvoir régler la durée en pleine séance."""
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"cimier": {"antifreeze": {"enabled": True, "pulse_s": 0.5, "interval_s": 60}}})
    )
    service._config_path = config_path
    service.tick()
    assert 0.95 < mech.position < 1.0  # ~0,5 s de moteur au lieu de 1,5 s
    _tick_after(service, clock, 60.0)
    assert mech.open_switch  # retour dès 60 s


def test_return_finding_cimier_back_on_open_stop_pulses_at_once(
    ipc_manager, tmp_path, journal
) -> None:
    """Retour terrain 04/12 : le poids ramène le cimier en butée haute avant le
    retour ; ce créneau ne doit pas être perdu (un mouvement toutes les 6 min)."""
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service.tick()
    assert not mech.open_switch
    mech._position = 1.0  # retombé tout seul sur la butée haute (poids)
    _tick_after(service, clock, INTERVAL_S)
    assert not mech.open_switch  # nouvelle impulsion tout de suite
    assert ps.on_count == 2
    assert [e["action"] for e in journal if e["event"] == "antifreeze"] == [
        "pulse",
        "fell_back",
        "pulse",
    ]


def test_config_parses_start_delay() -> None:
    assert AntifreezeConfig().start_delay_s == 600.0
    assert ConfigLoader._parse_antifreeze({"start_delay_s": "120"}).start_delay_s == 120.0


def test_no_pulse_right_after_a_normal_opening(ipc_manager, tmp_path, journal) -> None:
    """Retour terrain 07/12 : l'impulsion partait 2 s après l'arrivée en butée
    haute d'une ouverture manuelle. Une commande normale laisse ``start_delay_s``
    au cimier avant la première impulsion."""
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path, initial="closed")
    service.execute_command({"id": "ouverture", "action": "open"})
    assert mech.open_switch
    _tick_after(service, clock, 60.0)
    _tick_after(service, clock, INTERVAL_S)
    _tick_after(service, clock, 300.0)
    assert mech.open_switch and ps.on_count == 1  # 9 min après : toujours rien
    _tick_after(service, clock, 60.0)
    assert not mech.open_switch and ps.on_count == 2  # passé 10 min : impulsion


class _SchedulerAttendantLeParking:
    """Fermeture du matin émise, en attente du parking de la coupole."""

    close_pending = True

    def maybe_trigger(self, current_state: str) -> Any:
        return None


def test_no_move_while_morning_close_waits_for_parking(ipc_manager, tmp_path, journal) -> None:
    """Nuit du 06/12 : une impulsion à 07:13:35, pendant les 2 min où la fermeture
    du matin attendait le parking. La fermeture arrive : l'antigel ne bouge plus."""
    service, mech, clock, ps, _ = _service(ipc_manager, tmp_path)
    service._scheduler = _SchedulerAttendantLeParking()
    service.tick()
    _tick_after(service, clock, INTERVAL_S)
    assert mech.open_switch and ps.on_count == 0


class _UniPlusQuiTombe:
    """Butées lues sur le mécanisme, jusqu'à ce que l'Uni+ tombe.

    ``down`` : injoignable tout de suite ; ``brownout`` : s'éteint dès que le
    moteur tourne (chute de tension de la batterie, terrain 08/12).
    """

    def __init__(self, mechanism: CimierMechanismSim) -> None:
        self._mech = mechanism
        self._reader = MechanismFakeSwitchReader(mechanism)
        self.down = False
        self.brownout = False

    def read(self):
        if self.brownout and self._mech.motor_on:
            self.down = True
        if self.down:
            raise SwitchReaderError("Shelly Uni+ : Shelly unreachable: timed out")
        return self._reader.read()


def _service_uni_plus(ipc_manager, tmp_path):
    service, mech, clock, ps, temperature = _service(ipc_manager, tmp_path)
    reader = _UniPlusQuiTombe(mech)
    service._switch_reader = reader
    return service, mech, clock, ps, reader


def test_lost_switches_suspend_antifreeze_until_a_normal_command(
    ipc_manager, tmp_path, journal
) -> None:
    """Terrain 08/12 : Uni+ tombé (batterie à 11,2 V) ; l'antigel retentait son
    retour toutes les 3 min jusqu'au matin, prêt à repartir au retour du Shelly.
    Il se suspend, même une fois les butées revenues, jusqu'à une commande normale."""
    service, mech, clock, ps, reader = _service_uni_plus(ipc_manager, tmp_path)
    service.tick()  # impulsion
    reader.down = True
    _tick_after(service, clock, INTERVAL_S)  # retour refusé au contrôle préalable
    assert {
        "event": "antifreeze",
        "action": "suspended",
        "reason": "precheck_unreachable",
        "t_c": -2.0,
    } in journal
    reader.down = False
    for _ in range(5):
        _tick_after(service, clock, INTERVAL_S)
    assert not mech.open_switch and ps.on_count == 1  # plus rien ne bouge
    af = _status(service, ipc_manager)["antifreeze"]
    assert af["active"] is False and af["away"] is False
    clock.advance(20.0)
    service.execute_command({"id": "ouverture", "action": "open"})
    assert mech.open_switch
    _tick_after(service, clock, 700.0)
    assert not mech.open_switch  # l'opérateur a repris la main : l'antigel repart


def test_switches_lost_during_an_antifreeze_move_suspend_at_once(
    ipc_manager, tmp_path, journal
) -> None:
    """05:50:03 le 08/12 : l'Uni+ tombe 3 s après le démarrage du moteur du retour."""
    service, mech, clock, ps, reader = _service_uni_plus(ipc_manager, tmp_path)
    service.tick()  # impulsion
    reader.brownout = True
    _tick_after(service, clock, INTERVAL_S)
    assert not mech.motor_on and ps.off_count == ps.on_count  # 24 V coupé
    assert {
        "event": "antifreeze",
        "action": "suspended",
        "reason": "switches_unreachable",
        "t_c": -2.0,
    } in journal
    on_count = ps.on_count
    reader.down = reader.brownout = False
    _tick_after(service, clock, INTERVAL_S)
    assert ps.on_count == on_count
