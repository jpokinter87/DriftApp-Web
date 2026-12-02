"""Dialogue RPC Gen 2 partagé avec les Shelly (``Input.GetStatus``, ``Voltmeter.GetStatus``,
``Temperature.GetStatus``).

Un seul endroit où vivent la construction d'URL, le timeout, le typage des
erreurs et la validation du payload. Consommé par :

  - ``ShellySwitchReader`` — butées HAUT/BAS du cimier (Shelly Uni+ .84) ;
  - ``ShellyRainWeatherProvider`` — capteur de pluie (Shelly Plus Uni .87) ;
  - ``VoltageMonitor`` — tensions batteries / chargeur (``read_voltage``) ;
  - ``TemperatureMonitor`` — sonde extérieure (``read_temperature``).

L'argument ``urlopen`` permet d'injecter un double dans les tests.
Aucune valeur terrain ici : host, id et timeout viennent de l'appelant.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple


class ShellyRpcError(Exception):
    """Échec de lecture d'une entrée Shelly (réseau, HTTP, payload)."""


def read_input_state(
    host: str,
    input_id: int,
    timeout_s: float = 3.0,
    urlopen: Optional[Any] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Lit ``GET http://<host>/rpc/Input.GetStatus?id=<n>``.

    Returns:
        ``(state, payload)`` — ``state`` est le booléen brut rapporté par le
        Shelly, sans interprétation métier (l'inversion éventuelle appartient
        à l'appelant, qui seul connaît son câblage).

    Raises:
        ShellyRpcError: hôte injoignable, HTTP ≠ 200, JSON invalide, payload
            sans clé ``state``, ou ``state`` non booléen (entrée *stateless*).
    """
    url = "http://" + host + "/rpc/Input.GetStatus?id=" + str(int(input_id))
    payload = _get_json(url, timeout_s, urlopen)
    if not isinstance(payload, dict) or "state" not in payload:
        raise ShellyRpcError("Shelly payload sans 'state': " + repr(payload))
    state = payload["state"]
    if not isinstance(state, bool):
        # `state` vaut null quand l'entrée est *stateless* : type `button`
        # (ou `analog`/`count`), ou entrée désactivée. `bool(None)` valait
        # False, c'est-à-dire « pas de pluie » côté capteur et « butée
        # atteinte » côté microswitches — le sens dangereux dans les deux cas,
        # et sans aucune trace. Une entrée mal typée est un défaut de
        # configuration, pas une mesure : on la traite comme une lecture
        # impossible (fail-safe des appelants).
        raise ShellyRpcError(
            "Shelly 'state' non booléen (" + repr(state) + ") — entrée en type "
            "button/analog ou désactivée ? Vérifier Input.GetConfig?id=" + str(int(input_id))
        )
    return state, payload


def _get_json(url: str, timeout_s: float, urlopen: Optional[Any]) -> Any:
    """GET ``url`` et décode le JSON ; toute défaillance devient ShellyRpcError."""
    opener = urlopen or urllib.request.urlopen
    try:
        with opener(url, timeout=float(timeout_s)) as resp:
            status = getattr(resp, "status", 200)
            raw = resp.read()
    except urllib.error.URLError as exc:
        raise ShellyRpcError("Shelly unreachable: " + str(exc.reason)) from exc
    except OSError as exc:
        raise ShellyRpcError("Shelly socket error: " + str(exc)) from exc
    if status != 200:
        raise ShellyRpcError("Shelly HTTP " + str(status))
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ShellyRpcError("Shelly JSON invalide: " + str(exc)) from exc


def read_voltage(
    host: str,
    voltmeter_id: int,
    timeout_s: float = 3.0,
    urlopen: Optional[Any] = None,
) -> float:
    """Lit ``GET http://<host>/rpc/Voltmeter.GetStatus?id=<n>`` → ``voltage`` en volts.

    Raises:
        ShellyRpcError: hôte injoignable, HTTP ≠ 200, JSON invalide, ou
            ``voltage`` absent / non numérique.
    """
    url = "http://" + host + "/rpc/Voltmeter.GetStatus?id=" + str(int(voltmeter_id))
    return _number_field(_get_json(url, timeout_s, urlopen), "voltage")


def read_temperature(
    host: str,
    sensor_id: int,
    timeout_s: float = 3.0,
    urlopen: Optional[Any] = None,
) -> float:
    """Lit ``GET http://<host>/rpc/Temperature.GetStatus?id=<n>`` → ``tC`` en °C.

    Raises:
        ShellyRpcError: hôte injoignable, HTTP ≠ 200, JSON invalide, ou
            ``tC`` absent / non numérique (sonde débranchée : ``tC`` vaut null).
    """
    url = "http://" + host + "/rpc/Temperature.GetStatus?id=" + str(int(sensor_id))
    return _number_field(_get_json(url, timeout_s, urlopen), "tC")


def _number_field(payload: Any, key: str) -> float:
    """``payload[key]`` en float ; absent, null, booléen ou texte → ShellyRpcError."""
    value = payload.get(key) if isinstance(payload, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ShellyRpcError("Shelly payload sans '" + key + "' numérique: " + repr(payload))
    return float(value)
