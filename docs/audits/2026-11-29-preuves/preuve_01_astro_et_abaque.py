"""Preuves Phase 3 — Calculs astronomiques (réfraction, CIRS/LMST) et abaque."""

from datetime import datetime, timezone
import math
import statistics
from astropy.coordinates import AltAz, EarthLocation, SkyCoord, TETE
from astropy.time import Time
import astropy.units as u

from core.observatoire.calculations import AstronomicalCalculations
from core.tracking.abaque_manager import AbaqueManager

LAT, LON = 44.15, 5.23
calc = AstronomicalCalculations(LAT, LON, tz_offset=1)

print("=== 1. RÉFRACTION ATMOSPHÉRIQUE (calculations.py:269) ===")
for h in [-0.51, -0.49, 0.0, 0.5, 1.0, 5.0, 15.0, 45.0]:
    obs = AstronomicalCalculations._apply_refraction_correction(h)
    # Formule publiée Sæmundsson (Meeus, Astronomical Algorithms, eq. 16.4)
    if h < -0.5:
        ref = h
    else:
        hm = max(h, 0.0)
        ref = h + 1.02 / (60.0 * math.tan(math.radians(hm + 10.3 / (hm + 5.11))))
    print(
        f"h={h:6.2f}° | code={obs:7.3f}° (d={obs - h:+7.3f}°) | Sæmundsson={ref:7.3f}° (d={ref - h:+6.3f}°) | err={obs - ref:+7.3f}°"
    )

print("\n=== 2. BIAIS CIRS vs LMST (échantillon 50 points vs Astropy TETE/AltAz) ===")
loc = EarthLocation(lat=LAT * u.deg, lon=LON * u.deg, height=800 * u.m)
dt_utc = datetime(2026, 11, 29, 22, 0, 0, tzinfo=timezone.utc)
t_astro = Time(dt_utc)
gast_deg = t_astro.sidereal_time("apparent", longitude=LON * u.deg).deg
ha_errs, az_errs_all, az_errs_high = [], [], []
for dec in [-10.0, 20.0, 43.0, 69.0, 82.0]:
    for ra_offset in range(-45, 50, 10):
        ra = (gast_deg + ra_offset) % 360.0
        ha_code = calc.calculer_angle_horaire(ra, dt_utc, deja_jnow=False, declinaison=dec)
        az_code, alt_code = calc.calculer_coords_horizontales(ra, dec, dt_utc)

        sc = SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
        sc_tete = sc.transform_to(TETE(obstime=t_astro, location=loc))
        ha_ref = (gast_deg - sc_tete.ra.deg + 180.0) % 360.0 - 180.0
        altaz = sc.transform_to(AltAz(obstime=t_astro, location=loc, pressure=0 * u.hPa))
        az_ref, alt_ref = altaz.az.deg, altaz.alt.deg

        d_ha = (ha_code - ha_ref + 180.0) % 360.0 - 180.0
        d_az = (az_code - az_ref + 180.0) % 360.0 - 180.0
        ha_errs.append(d_ha)
        if alt_ref > 10.0:
            az_errs_all.append(abs(d_az))
        if alt_ref > 75.0:
            az_errs_high.append((alt_ref, d_az))

print(
    f"n={len(ha_errs)} | ΔHA médiane={statistics.median(ha_errs):+.4f}° ({statistics.median(ha_errs) * 239.3447:+.1f}s) | max={max(ha_errs, key=abs):+.4f}°"
)
print(
    f"Alt>10° (n={len(az_errs_all)}) : |ΔAz| médiane={statistics.median(az_errs_all):.3f}° | max={max(az_errs_all):.3f}°"
)
print(
    f"Alt>75° (n={len(az_errs_high)}) : max |ΔAz|={max(abs(x[1]) for x in az_errs_high):.3f}° (à Alt={max(az_errs_high, key=lambda x: abs(x[1]))[0]:.1f}°)"
)

print("\n=== 3. ABAQUE Loi_coupole.xlsx & abaque_manager.py ===")
ab = AbaqueManager("data/Loi_coupole.xlsx")
assert ab.load_abaque()
print("-- Ligne 75° (saut prématuré 165°→180°) --")
for alt in [72.0, 73.5, 75.0, 76.5, 78.0]:
    vals = [
        f"az={az}:{ab.get_dome_position(alt, az)[0]:.1f}°" for az in [165, 172.5, 180, 180.1, 182]
    ]
    print(f"  Alt={alt:4.1f}° : " + " | ".join(vals))

print("-- Intervalle [345°, 360°[ (non bouclé → extrapolation) --")
for alt in [45.0, 53.0, 65.0]:
    vals = []
    for az in [330.0, 345.0, 352.5, 359.9, 0.0]:
        pos, info = ab.get_dome_position(alt, az)
        vals.append(f"az={az:5.1f}:{pos:5.1f}°(in={info['in_bounds']})")
    print(f"  Alt={alt:4.1f}° : " + " | ".join(vals))

print("-- Extrapolation altitude, point mesuré (72°,278°) ignoré, NaN --")
print(
    f"  (Alt=10°, Az=15°)  → {ab.get_dome_position(10.0, 15.0)[0]:.1f}° (vs Alt=30° mesuré={ab.get_dome_position(30.0, 15.0)[0]:.1f}°)"
)
print(
    f"  (Alt=72°, Az=278°) → {ab.get_dome_position(72.0, 278.0)[0]:.1f}° (mesuré dans xlsx = 341.0°)"
)
print(f"  (Alt=NaN, Az=180°) → {ab.get_dome_position(float('nan'), 180.0)[0]}")
