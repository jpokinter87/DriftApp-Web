# Plan — sonde de température extérieure

Spec : `docs/superpowers/specs/2026-12-02-sonde-temperature-exterieure.md`.

1. `shelly_rpc.read_temperature` + tests (`tests/test_shelly_rpc.py`) → pytest vert.
2. `TemperatureConfig` (config_loader, parse, descriptions config_resilience,
   template `cimier.temperature`) → tests config verts.
3. `TemperatureMonitor` (zone, journal start/change/periodic, describe) + tests
   `tests/test_temperature_monitor.py`.
4. `cimier_service` : instanciation, `tick` au repos, publication `temperature`,
   overrides dev ; simulateur `Temperature.GetStatus` + `/dev/temperature` + tests.
5. Dashboard : pastille Supervision (`temperatureLabel` / `temperatureClass`).
6. Frise Session : ligne de mesure générique, ligne Température, seuils dans
   `night_report` + test vue.
7. Contrôle bout en bout en dev (stack sur 8080, `/dev/temperature`), ruff, pytest
   ciblé puis complet ; CHANGELOG, bump mineur, registre `docs/chantiers.md`, push.
