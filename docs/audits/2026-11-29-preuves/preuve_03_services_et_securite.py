"""Preuves Phase 3 — Services, sécurité matérielle, cimier, moteur, hardware_fingerprint, asiair."""

import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import MagicMock

sys.modules.setdefault("lgpio", MagicMock())
sys.modules.setdefault("spidev", MagicMock())

from core.config.config_loader import CimierConfig, WeatherProviderConfig  # noqa: E402
from core.hardware.hardware_fingerprint import verifier  # noqa: E402
from core.hardware.power_switch import NoopPowerSwitch  # noqa: E402
from core.hardware.shelly_switch_reader import SwitchReaderError, SwitchState  # noqa: E402
from core.hardware.weather_provider import RAIN_WET, RainProtection  # noqa: E402
from services.asiair_monitor import Etat, ID_INFO  # noqa: E402
from services.cimier_ipc_manager import CimierIpcManager  # noqa: E402
from services.cimier_service import CimierService  # noqa: E402
from services.command_handlers import JogHandler  # noqa: E402
from services.motor_service import MotorService  # noqa: E402


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def sleep(self, dt):
        self.t += dt

    def advance(self, dt):
        self.t += dt


class RecordingMotorShelly:
    def __init__(self):
        self.on_calls = 0
        self.off_calls = 0
        self.dirs = []

    def set_direction(self, open_direction=True):
        self.dirs.append(open_direction)

    def turn_on(self, **kw):
        self.on_calls += 1

    def turn_off(self):
        self.off_calls += 1


class CountingPower(NoopPowerSwitch):
    def __init__(self):
        self.on_calls = 0

    def turn_on(self):
        self.on_calls += 1


class StalledSwitches:
    def read(self):
        return SwitchState(open_switch=True, closed_switch=False, both_switches=False, raw={})


class FailingSwitches:
    def read(self):
        raise SwitchReaderError("Shelly Uni+ injoignable")


class AlwaysWetProvider:
    def read_now(self):
        return RAIN_WET

    def is_safe_to_keep_open(self):
        return False

    def describe(self):
        return {"state": RAIN_WET}


print("=== 1. VEILLE PLUIE SUR CIMIER BLOQUÉ (GEL / cimier_stalled) ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    clk = FakeClock(1000.0)
    ipc = CimierIpcManager(command_file=tdp / "cmd.json", status_file=tdp / "st.json")
    pwr = CountingPower()
    mot = RecordingMotorShelly()
    cfg = CimierConfig(
        enabled=True,
        departure_timeout_s=5.0,
        cycle_timeout_s=26.0,
        post_off_quiet_s=10.0,
        shelly_settle_s=2.0,
        cycle_poll_interval_s=0.5,
        weather_provider=WeatherProviderConfig(
            type="shelly_rain", protection_enabled=True, watch_interval_s=5.0, confirm_reads=1
        ),
    )
    rp = RainProtection(provider=AlwaysWetProvider(), armed=True)
    svc = CimierService(
        cimier_config=cfg,
        power_switch=pwr,
        motor_shelly=mot,
        switch_reader=StalledSwitches(),
        ipc_manager=ipc,
        weather_provider=rp,
        clock=clk,
        sleep=clk.sleep,
        alert_file=tdp / "alert.json",
    )
    svc._close_session_fn = lambda reason: ipc.write_command(
        {"id": f"rain-{clk()}", "action": "close"}
    )
    t_end = clk() + 300.0  # 5 minutes simulées
    while clk() < t_end:
        svc.tick()
        clk.advance(0.5)
    print(
        f"En 5 min de pluie avec cimier bloqué : power.turn_on={pwr.on_calls}, motor.turn_on={mot.on_calls} (~{mot.on_calls * 12} cycles/heure !)"
    )

print("\n=== 2. CIMIER PRÉFLIGHT ERROR ÉCRASÉ PAR IDLE AU TICK SUIVANT ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    clk = FakeClock(2000.0)
    st_file = tdp / "st.json"
    ipc = CimierIpcManager(command_file=tdp / "cmd.json", status_file=st_file)
    svc = CimierService(
        cimier_config=CimierConfig(enabled=True),
        power_switch=NoopPowerSwitch(),
        motor_shelly=RecordingMotorShelly(),
        switch_reader=FailingSwitches(),
        ipc_manager=ipc,
        clock=clk,
        sleep=clk.sleep,
        alert_file=tdp / "alert.json",
    )
    ipc.write_command({"id": "c1", "action": "open"})
    svc.tick()
    st1 = json.loads(st_file.read_text())
    clk.advance(0.5)
    svc.tick()
    st2 = json.loads(st_file.read_text())
    print(f"Après tick 1 : state={st1['state']!r} error={st1['error_message']!r}")
    print(f"Après tick 2 (+0.5s) : state={st2['state']!r} error={st2['error_message']!r}")

print("\n=== 3. STOP ENVOYÉ PENDANT PHASE_SETTLE NE STOPPE PAS motor_on ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    clk = FakeClock(3000.0)
    ipc = CimierIpcManager(command_file=tdp / "cmd.json", status_file=tdp / "st.json")
    mot = RecordingMotorShelly()
    stop_sent = {"done": False}

    def sleep_injecting_stop(dt):
        clk.advance(dt)
        if not stop_sent["done"] and dt >= 1.5:
            stop_sent["done"] = True
            ipc.write_command({"id": "stop-during-settle", "action": "stop"})

    class ClosedSwitches:
        def read(self):
            return SwitchState(open_switch=False, closed_switch=True, both_switches=False, raw={})

    svc = CimierService(
        cimier_config=CimierConfig(enabled=True, shelly_settle_s=2.0, cycle_poll_interval_s=0.5),
        power_switch=NoopPowerSwitch(),
        motor_shelly=mot,
        switch_reader=ClosedSwitches(),
        ipc_manager=ipc,
        clock=clk,
        sleep=sleep_injecting_stop,
        alert_file=tdp / "alert.json",
    )
    ipc.write_command({"id": "open-1", "action": "open"})
    svc.tick()
    print(
        f"STOP injecté pendant PHASE_SETTLE : motor.turn_on appelé = {mot.on_calls} fois (attendu: 0)"
    )

print("\n=== 4. HARDWARE_FINGERPRINT (6.33.0) — 3 FAILLES ===")
with tempfile.TemporaryDirectory() as td:
    ref = Path(td) / "hw_ref.json"
    now = 1_700_000_000.0
    r1 = verifier(
        {"ts": now, "status": "OK", "gpio_chip": "gpiochip4"}, "/nonexistent_pico", "6.12", now, ref
    )
    r2 = verifier(
        {"ts": now + 10, "status": "OK", "gpio_chip": "gpiochip4"},
        "/nonexistent_pico",
        "6.12",
        now + 10,
        ref,
    )
    print(
        f"4a (1er boot Pico absent): r1={r1['etat']} ref_pico={r1['empreinte']['pico']} | r2={r2['etat']}"
    )

    ref2 = Path(td) / "hw_ref2.json"
    verifier({"ts": now, "status": "OK", "gpio_chip": "gpiochip4"}, "/dev/null", "6.12", now, ref2)
    r_stale = verifier(
        {"ts": now - 120, "status": "OK", "gpio_chip": "gpiochip4"}, "/dev/null", "6.12", now, ref2
    )
    print(
        f"4b (ems22d mort 120s): encodeur={r_stale['empreinte']['encodeur']} capteur_45={r_stale['empreinte']['capteur_45']} pannes={r_stale['pannes']}"
    )

    r_none = verifier(
        {"ts": now, "status": "OK", "gpio_chip": "gpiochip4"}, None, "6.12", now, ref2
    )
    r_after = verifier(
        {"ts": now + 5, "status": "OK", "gpio_chip": "gpiochip4"},
        "/nonexistent_pico",
        "6.12",
        now + 5,
        ref2,
    )
    print(
        f"4c (pico_port=None puis débranché): apres_None={r_none['etat']} | apres_debranche={r_after['etat']} pannes={r_after['pannes']}"
    )

print("\n=== 5. ASIAIR_MONITOR: FAUX PASSAGE MÉRIDIEN SUR CHANGEMENT DE CIBLE ===")
etat = Etat()
etat.traiter({"id": ID_INFO, "result": {"RA": 10.2, "dec": 40.0, "sidereal_time": 10.0}})
m2 = etat.traiter({"id": ID_INFO, "result": {"RA": 5.0, "dec": 40.0, "sidereal_time": 10.01}})
print(f"Cible A (RA=10.2h) → Cible B (RA=5.0h) : événements={m2}")

print("\n=== 6. JOG PENDANT SUIVI ACTIF → status='idle' ALORS QUE SUIVI TOURNE ===")
ms = MotorService.__new__(MotorService)
ms.ipc = MagicMock()
ms.tracking_handler = MagicMock()
ms.tracking_handler.is_active = True
from core.config.config_loader import ConfigLoader  # noqa: E402

_m = MagicMock()
_m.rotation = MagicMock()
_dr = MagicMock()
_dr.is_available.return_value = False
ms.jog_handler = JogHandler(_m, _dr, ConfigLoader().load(), True, lambda s: None)
ms.current_status = {"status": "tracking", "position": 100.0, "tracking_object": "M42"}
ms.process_command({"id": "j1", "command": "jog", "delta": 1.0})
print(
    f"Après jog pendant tracking : tracking_handler.stop appelé={ms.tracking_handler.stop.call_count}, status={ms.current_status['status']!r}"
)
