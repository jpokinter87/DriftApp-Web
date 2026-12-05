"""Client de l'API AstroPlan pour l'onglet « Planification » (6.41.0).

AstroPlan (dépôt jpokinter87/AstroPlan) calcule la soirée possible autour d'un objet :
il est appelé par le serveur Django, jamais par le navigateur. L'objet part toujours
en « cible libre » (nom + AD/Déc J2000, AstroPlan ≥ 0.26.0) : AstroPlan reprend sa
propre fiche quand il connaît le nom, sinon il planifie la position telle quelle.

Toutes les erreurs remontent en ``AstroPlanError``, avec un message lisible.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

Urlopen = Callable[..., Any]

# Première version d'AstroPlan qui accepte une cible libre (pinned_free_targets) ;
# les précédentes l'ignorent sans erreur et proposent une soirée sans l'objet.
VERSION_MINIMALE = (0, 26, 0)


class AstroPlanError(Exception):
    """AstroPlan injoignable ou réponse refusée (message pour l'opérateur)."""


class AstroPlanTropAncien(AstroPlanError):
    """AstroPlan joignable, mais d'une version antérieure à ``VERSION_MINIMALE``."""


class AstroPlanClient:
    def __init__(
        self, url: str, timeout_s: float = 30.0, urlopen: Urlopen = urllib.request.urlopen
    ) -> None:
        self._url = url.rstrip("/")
        self._timeout_s = timeout_s
        self._urlopen = urlopen

    def _appel(self, methode: str, chemin: str, corps: Optional[Dict[str, Any]] = None) -> Any:
        donnees = None if corps is None else json.dumps(corps).encode()
        requete = urllib.request.Request(
            f"{self._url}/api{chemin}",
            data=donnees,
            method=methode,
            # AstroPlan refuse un POST qui n'est pas en application/json (anti-CSRF).
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with self._urlopen(requete, timeout=self._timeout_s) as reponse:
                texte = reponse.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise AstroPlanError(f"AstroPlan a refusé la demande ({exc.code}) : {_detail(exc)}")
        except (urllib.error.URLError, OSError) as exc:
            motif = getattr(exc, "reason", exc)
            raise AstroPlanError(f"AstroPlan injoignable ({self._url}) : {motif}") from None
        if not texte:
            return None
        try:
            return json.loads(texte)
        except ValueError:
            raise AstroPlanError("réponse d'AstroPlan illisible") from None

    def site_et_materiel(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Site et matériel par défaut dans AstroPlan."""
        sites = self._appel("GET", "/sites") or []
        rigs = [r["rig"] for r in (self._appel("GET", "/rigs") or [])]
        if not sites or not rigs:
            raise AstroPlanError("aucun site ou aucun matériel enregistré dans AstroPlan")
        site = next((s for s in sites if s.get("is_default")), sites[0])
        rig = next((r for r in rigs if r.get("is_default")), rigs[0])
        return site, rig

    def planifier(
        self, nom: str, ra_deg: float, dec_deg: float, nuit: date, nb_cibles: int
    ) -> Dict[str, Any]:
        """Soirée de ``nuit`` avec l'objet imposé : réponse de ``/planner/plan`` complétée
        de ``site`` et ``rig``."""
        self.verifier_version()
        site, rig = self.site_et_materiel()
        corps = {
            "site_id": site["id"],
            "rig_id": rig["id"],
            "night_date": nuit.isoformat(),
            "target_count": nb_cibles,
            "pinned_free_targets": [{"name": nom, "ra_deg": ra_deg % 360.0, "dec_deg": dec_deg}],
        }
        resultat = self._appel("POST", "/planner/plan", corps)
        resultat["site"] = site
        resultat["rig"] = rig
        return resultat

    def verifier_version(self) -> str:
        """Version d'AstroPlan ; ``AstroPlanTropAncien`` si elle est trop ancienne."""
        version = str((self._appel("GET", "/health") or {}).get("version", ""))
        try:
            trop_ancienne = tuple(int(x) for x in version.split(".")[:3]) < VERSION_MINIMALE
        except ValueError:
            return version  # version illisible : on laisse AstroPlan répondre
        if trop_ancienne:
            minimale = ".".join(map(str, VERSION_MINIMALE))
            raise AstroPlanTropAncien(
                f"AstroPlan {version} trop ancien : il faut la {minimale} ou plus pour "
                "imposer l'objet choisi (mettre AstroPlan à jour et le relancer)"
            )
        return version

    def enregistrer(
        self,
        nom: str,
        nuit: date,
        site_id: str,
        rig_id: str,
        plan: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Enregistre la soirée sous ``nom`` ; une soirée de même nom est remplacée."""
        existantes: List[Dict[str, Any]] = self._appel("GET", "/planner/sessions") or []
        for session in existantes:
            if session.get("name") == nom:
                self._appel("DELETE", f"/planner/sessions/{session['id']}")
        return self._appel(
            "POST",
            "/planner/sessions",
            {
                "name": nom,
                "night_date": nuit.isoformat(),
                "site_id": site_id,
                "rig_id": rig_id,
                "target_count": max(1, min(4, len(plan.get("slots", [])))),
                "plan": plan,
            },
        )


def _detail(exc: urllib.error.HTTPError) -> str:
    try:
        detail = json.loads(exc.read().decode("utf-8")).get("detail")
    except Exception:  # noqa: BLE001 — corps absent ou non JSON
        detail = None
    if isinstance(detail, list):  # erreurs de validation FastAPI
        detail = "; ".join(str(d.get("msg", d)) for d in detail)
    return str(detail or exc.reason)
