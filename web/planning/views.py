"""Onglet « Planification » (6.41.0) : soirée AstroPlan autour de l'objet sélectionné.

POST /api/planning/selection/  {nom, ra_deg, dec_deg}  objet choisi au dashboard (J2000)
GET  /api/planning/selection/                          dernier objet choisi
GET  /api/planning/etat/                               AstroPlan utilisable ? sinon problème + solution
GET  /api/planning/plan/?targets=1..4                  soirée de la nuit en cours
POST /api/planning/save/  {plan, site_id, rig_id, nuit, nom}  enregistrée dans AstroPlan

Le navigateur ne parle jamais à AstroPlan : son adresse (``astroplan.url``) n'est connue
que du serveur. L'objet choisi est gardé dans un fichier, pour que l'onglet le retrouve
ouvert plus tard ou sur un autre écran que le dashboard.
"""

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.astroplan_client import AstroPlanClient, AstroPlanError, AstroPlanTropAncien
from core.config.config_loader import load_config

SELECTION_FILE = Path("/dev/shm/driftapp_selection.json")

# Vérification de l'état (onglet, pastille ⚠️) : jamais plus de quelques secondes.
ETAT_TIMEOUT_S = 3.0


def _astroplan():
    """Client AstroPlan, ou None si l'adresse n'est pas configurée (relue à chaque appel)."""
    cfg = load_config(Path(settings.DRIFTAPP_CONFIG)).astroplan
    return AstroPlanClient(cfg.url, cfg.timeout_s) if cfg.url else None


def nuit_en_cours(maintenant=None) -> date:
    """La nuit porte la date de son début : avant midi, c'est encore celle de la veille."""
    maintenant = maintenant or datetime.now()
    return (maintenant - timedelta(hours=12)).date()


def _lire_selection():
    try:
        return json.loads(SELECTION_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _non_configure():
    return Response(
        {"error": "AstroPlan non configuré (astroplan.url, page Configuration)"},
        status=status.HTTP_400_BAD_REQUEST,
    )


class EtatView(APIView):
    """AstroPlan utilisable ? Sinon le problème et sa solution, en mots d'opérateur (6.42.0)."""

    def get(self, request):
        cfg = load_config(Path(settings.DRIFTAPP_CONFIG)).astroplan
        if not cfg.url:
            return Response(
                {
                    "etat": "non_configure",
                    "probleme": "L'adresse d'AstroPlan n'est pas renseignée.",
                    "solution": (
                        "Dans l'onglet Configuration, section astroplan, renseigner son "
                        "adresse (par exemple http://127.0.0.1:8765 si AstroPlan tourne sur "
                        "ce Pi), enregistrer, puis revenir ici."
                    ),
                }
            )
        client = AstroPlanClient(cfg.url, min(cfg.timeout_s, ETAT_TIMEOUT_S))
        try:
            version = client.verifier_version()
        except AstroPlanTropAncien as exc:
            return Response(
                {
                    "etat": "trop_ancien",
                    "probleme": f"{exc}.",
                    "solution": (
                        "Ouvrir AstroPlan et cliquer sur « ↻ MAJ » en haut à droite. "
                        "Une fois la mise à jour faite, revenir ici et cliquer sur "
                        "« ↻ Recalculer »."
                    ),
                }
            )
        except AstroPlanError as exc:
            return Response(
                {
                    "etat": "injoignable",
                    "probleme": f"{exc}.",
                    "solution": (
                        "Vérifier qu'AstroPlan est lancé en ouvrant sa page dans le "
                        "navigateur. S'il répond, son adresse est fausse : la corriger dans "
                        "l'onglet Configuration, section astroplan. Puis « ↻ Recalculer »."
                    ),
                }
            )
        return Response({"etat": "ok", "version": version})


class SelectionView(APIView):
    def get(self, request):
        return Response({"selection": _lire_selection()})

    def post(self, request):
        nom = str(request.data.get("nom", "")).strip()
        try:
            ra_deg = float(request.data.get("ra_deg"))
            dec_deg = float(request.data.get("dec_deg"))
        except (TypeError, ValueError):
            ra_deg = dec_deg = math.nan
        if not nom or not math.isfinite(ra_deg) or not -90.0 <= dec_deg <= 90.0:
            return Response(
                {"error": "nom, ra_deg et dec_deg (J2000) requis"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        selection = {
            "nom": nom[:80],
            "ra_deg": ra_deg % 360.0,
            "dec_deg": dec_deg,
            "choisi_a": datetime.now().isoformat(timespec="seconds"),
        }
        SELECTION_FILE.write_text(json.dumps(selection), encoding="utf-8")
        return Response({"selection": selection})


class PlanView(APIView):
    def get(self, request):
        client = _astroplan()
        if client is None:
            return _non_configure()
        selection = _lire_selection()
        if selection is None:
            return Response(
                {"error": "aucun objet sélectionné : chercher un objet ou importer l'ASIAIR"},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            nb_cibles = min(4, max(1, int(request.query_params.get("targets", 1))))
        except ValueError:
            nb_cibles = 1
        nuit = nuit_en_cours()
        try:
            resultat = client.planifier(
                selection["nom"], selection["ra_deg"], selection["dec_deg"], nuit, nb_cibles
            )
        except AstroPlanError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        resultat.update({"selection": selection, "nuit": nuit.isoformat(), "targets": nb_cibles})
        return Response(resultat)


class SaveView(APIView):
    def post(self, request):
        client = _astroplan()
        if client is None:
            return _non_configure()
        donnees = request.data
        try:
            nuit = date.fromisoformat(str(donnees["nuit"]))
            plan, site_id, rig_id = donnees["plan"], str(donnees["site_id"]), str(donnees["rig_id"])
            objet = str(donnees["nom"]).strip()
        except (KeyError, ValueError):
            return Response(
                {"error": "plan, site_id, rig_id, nuit et nom requis"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(plan, dict) or not objet:
            return Response({"error": "plan invalide"}, status=status.HTTP_400_BAD_REQUEST)
        nom = f"DriftApp — {objet} — {nuit.strftime('%d/%m')}"
        try:
            session = client.enregistrer(nom, nuit, site_id, rig_id, plan)
        except AstroPlanError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"saved": True, "name": nom, "id": (session or {}).get("id")})
