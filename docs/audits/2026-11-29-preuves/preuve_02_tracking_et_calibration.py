"""Preuves Phase 3 — Anticipation méridien, calibration ±3° vs ±7°, feedback, DST, RP2040 simu."""

from datetime import datetime, timedelta, timezone
import sys
from unittest.mock import MagicMock, patch

from core.config.config_loader import ConfigLoader
from core.hardware.feedback_controller import FeedbackController
from core.hardware.moteur_rp2040 import MoteurRP2040
from core.hardware.moteur_simule import get_simulated_position, set_simulated_position
from core.hardware.serial_simulator import SerialSimulator
from core.tracking.meridian_anticipation import FlipInfo, SlewSchedule
from core.tracking.tracker import TrackingSession

sys.modules.setdefault("lgpio", MagicMock())
sys.modules.setdefault("spidev", MagicMock())
import ems22d_calibrated  # noqa: E402

print("=== 1. RE-SCAN ANTICIPATION MÉRIDIEN (re-déclenchement sur même flip + tour 360°) ===")
moteur = MagicMock()
moteur.rotation_absolue = MagicMock()
t0 = datetime(2026, 11, 29, 21, 0, 0, tzinfo=timezone.utc)
t_flip_sec = 600.0
flip = FlipInfo(
    start=t_flip_sec,
    end=t_flip_sec + 10.0,
    duration=10.0,
    amplitude=70.0,
    signed_amplitude=70.0,
    pre_target=330.0,
    post_target=40.0,
)
sched = SlewSchedule(
    t_start=t_flip_sec - 60.0,
    t_start_offset=60.0,
    target=40.0,
    direction=1,
    flip=flip,
)
calc = MagicMock()
calc.latitude, calc.longitude = 44.15, 5.23
calc.calculer_coords_horizontales.return_value = (179.0, 65.0)
abaque = MagicMock()
abaque.get_dome_position.return_value = (330.0, {})

s = TrackingSession(
    moteur=moteur,
    calc=calc,
    logger=MagicMock(),
    seuil=0.5,
    intervalle=30,
    abaque_file="data/Loi_coupole.xlsx",
)
s.abaque_manager = abaque
s.running = True
s.objet = "Test"
s.ra_deg, s.dec_deg = 10.0, 60.0
s.encoder_available = False
s.position_relative = 330.0
s.next_correction_time = t0 + timedelta(hours=1)
s._anticipation_enabled = True
s._anticipation_last_scan_at = t0
s._anticipation_schedule = sched
s._anticipation_anchor_utc = t0
s._anticipation_consumed = False

# Slew exécuté à t0 + 550s (t_start = 540s, flip.start = 600s) → arrive à 40.1° (overshoot 0.1°)
now_1 = t0 + timedelta(seconds=550)
s._compute_anticipation_schedule = MagicMock(
    side_effect=lambda **kw: (
        setattr(
            s,
            "_anticipation_schedule",
            SlewSchedule(t_start=-10.0, t_start_offset=60.0, target=40.0, direction=1, flip=flip),
        ),
        setattr(s, "_anticipation_anchor_utc", now_1 + timedelta(seconds=1)),
        setattr(s, "_anticipation_consumed", False),
        setattr(s, "_anticipation_last_scan_at", now_1 + timedelta(seconds=1)),
    )
)
with (
    patch("core.tracking.tracking_corrections_mixin.datetime") as mdt,
    patch("core.tracking.tracking_meridian_anticipation_mixin.datetime") as mdt2,
):
    mdt.now.return_value = now_1
    mdt2.now.return_value = now_1
    s.check_and_correct()
    s.position_relative = 40.1
    # 1 s plus tard (encore 49 s avant flip.start) : _anticipation_last_scan_at vaut toujours t0 (551s >= 300s) !
    mdt.now.return_value = now_1 + timedelta(seconds=1)
    mdt2.now.return_value = now_1 + timedelta(seconds=1)
    s.check_and_correct()

print(f"Appels moteur.rotation_absolue = {moteur.rotation_absolue.call_count} (attendu: 1)")
for idx, c in enumerate(moteur.rotation_absolue.call_args_list, 1):
    print(f"  Appel {idx}: args={c.args} kwargs={c.kwargs}")
# Montrer ce que calcule rotation_absolue(40.0, 40.1, force_direction=+1) :
diff_tour = (40.0 - 40.1) % 360.0
print(
    f"  Au 2e appel (pos=40.1° → target=40.0°, force_direction=+1) : rotation = +{diff_tour:.1f}° à vitesse={moteur.rotation_absolue.call_args_list[1].kwargs['vitesse'] * 1e6:.0f} µs/pas !"
)

print("\n=== 2. FENÊTRE ±3° ems22d vs CalibrationRoutine (±7°) ===")
d = ems22d_calibrated.EMS22Daemon.__new__(ems22d_calibrated.EMS22Daemon)
d.hchip = object()
d.switch_last_state = 1
d.calibrated = True
d.last_calibration_time = 0.0
d.last_calibration_at = "2026-11-29T20:00:00"
d.total_counts = 10000
d.read_switch = lambda: 0  # front 1→0
before = d.last_calibration_at
res_angle = d.process_switch(41.5)  # dérive -3.5° (< ±7° de CalibrationRoutine)
print(
    f"angle entrée=41.5° (dérive -3.5°), switch=1→0 : angle renvoyé={res_angle}°, last_calibration_at changé={d.last_calibration_at != before}"
)

print("\n=== 3. FEEDBACK: SEUIL 0.3° vs TOLÉRANCE 0.5° + encoder_frozen CONTOURNÉ ===")
fake_moteur = MagicMock()
fake_moteur.stop_requested = False
fake_moteur.config = ConfigLoader().load().motor
reader = MagicMock()
reader.read_fast.return_value = 100.0
fc = FeedbackController(fake_moteur, reader)
res_noop = fc.rotation_avec_feedback(100.35, vitesse=0.00026, tolerance=0.5, max_iterations=10)
print(
    f"Écart +0.35° (seuil 0.3°, tol 0.5°) : success={res_noop['success']} iterations={res_noop['iterations']} appels_moteur={fake_moteur.rotation.call_count}"
)

seq = iter(
    [100.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0, 102.0]
)
reader2 = MagicMock()
reader2.read_fast.side_effect = lambda **kw: next(seq, 102.0)
reader2.read_angle.side_effect = lambda **kw: next(seq, 102.0)
fake_moteur2 = MagicMock()
fake_moteur2.stop_requested = False
fake_moteur2.direction_actuelle = 1
fake_moteur2.steps_per_dome_revolution = 1784000
fc2 = FeedbackController(fake_moteur2, reader2)
res_freeze = fc2.rotation_avec_feedback(115.0, vitesse=0.00026, tolerance=0.5, max_iterations=6)
print(
    f"Coupole bloquée après +2° (cible +15°) : encoder_frozen={res_freeze['encoder_frozen']} iterations={res_freeze['iterations']} appels_moteur={fake_moteur2.rotation.call_count}"
)

print("\n=== 4. SIMULATION RP2040 force_direction=-1 INVERSÉ ===")
set_simulated_position(100.0)
rp = MoteurRP2040(ConfigLoader().load().motor, SerialSimulator())
rp.rotation_absolue(20.0, 100.0, vitesse=0.00026, force_direction=-1)
print(
    f"rotation_absolue(cible=20°, actuelle=100°, force_direction=-1) → position simulée = {get_simulated_position()}° (attendu: 20.0°)"
)

print("\n=== 5. DST HEURE D'HIVER DANS TrackingStateMixin ===")
with patch("core.tracking.tracking_state_mixin.datetime") as dt_mod:
    dt_mod.now.return_value = datetime(2026, 10, 25, 2, 59, 50)
    s._last_position_log_time = datetime(2026, 10, 25, 2, 59, 30)
    s._mode_time_last_update = datetime(2026, 10, 25, 2, 59, 30)
    s._mode_time_counters = {"continuous": 100.0}
    s.position_log = []
    # 30 s plus tard en temps réel, l'horloge locale passe de 02:59:50 à 02:00:20
    dt_mod.now.return_value = datetime(2026, 10, 25, 2, 0, 20)
    s._log_position_sample(180.0, 45.0, 180.0, "continuous")
    s._update_mode_time("continuous")
    print(
        f"Après recul DST 02:59:50→02:00:20 : position_log len={len(s.position_log)} (attendu: 1), mode_time['continuous']={s._mode_time_counters['continuous']:.1f}s (attendu: ~150s)"
    )
