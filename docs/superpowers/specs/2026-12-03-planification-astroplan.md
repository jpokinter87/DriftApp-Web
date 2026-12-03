# Spec — Planification AstroPlan dans DriftApp

Date : 03/12/2026. Demande de JP : quand un objet est sélectionné dans DriftApp (recherche
ou bouton ASIAIR), demander à AstroPlan la soirée possible autour de cet objet, l'afficher
dans un onglet de DriftApp, et pouvoir l'enregistrer dans AstroPlan.

AstroPlan : dépôt `jpokinter87/AstroPlan` (local `~/PythonProject/AstroPlan`), serveur
FastAPI hors-ligne, port 8765, API sous `/api`.

## Décisions de JP (03/12)

| Sujet | Décision |
|---|---|
| Où tourne AstroPlan | Pas décidé : adresse dans la config DriftApp (`astroplan.url`), vide = fonction masquée |
| Contenu de l'onglet | Une soirée complète, l'objet sélectionné imposé |
| Nombre de cibles | Sélecteur 1 à 4 dans l'onglet, qui relance le calcul |
| Injection dans AstroPlan | Oui, en **soirée enregistrée** (pas le journal) |
| Quand | **Bouton** « Enregistrer dans AstroPlan » dans l'onglet |
| Objets hors catalogue AstroPlan | AstroPlan modifié pour accepter une AD/Déc |

## Côté AstroPlan (à livrer d'abord, version propre)

1. `POST /api/planner/plan` accepte `pinned_free_targets` : liste de
   `{name, ra_deg, dec_deg, object_type?, major_axis_arcmin?}` (J2000). Chacune devient une
   `Target` ad hoc (id `free:<slug>`, type `MIX` et 10′ par défaut) épinglée comme les
   autres. Un `pinned_target_ids` inconnu reste une erreur 400, inchangé.
2. `POST /api/planner/sessions` enregistre un plan contenant une cible libre (la `Target`
   est stockée dans le plan, rien à créer au catalogue).
3. Rien sur le réseau dans le code : ouvrir AstroPlan au réseau local, si besoin, c'est
   le lancer avec `--host 0.0.0.0 --allowed-host <nom ou IP>` (option existante).

## Côté DriftApp

- **Config** `astroplan` : `url` (ex. `http://127.0.0.1:8765`, vide = pas d'onglet),
  `timeout_s` (30 : le calcul d'une nuit prend plusieurs secondes). Site et matériel =
  ceux **par défaut** dans AstroPlan (`GET /api/sites`, `/api/rigs`, `is_default`).
- **Objet sélectionné** : le dashboard le mémorise côté serveur à chaque sélection réussie
  (recherche, saisie de coordonnées, ASIAIR) : nom et AD/Déc J2000. L'onglet le relit,
  même ouvert plus tard ou sur un autre écran.
- **Proxy Django** `/api/planning/…` : le navigateur ne parle jamais à AstroPlan (pas de
  CORS, adresse d'AstroPlan connue du seul serveur).
  - `GET /api/planning/plan/?targets=N` : soirée de la nuit en cours (avant midi = nuit
    de la veille) avec l'objet imposé, toujours envoyé en `pinned_free_targets` (nom +
    AD/Déc) : AstroPlan reprend lui-même sa fiche quand il connaît le nom (« M  31 » →
    M31, Galaxie d'Andromède), sinon il planifie la position. (Prévu au départ : une
    recherche préalable dans son catalogue — inutile, fait côté AstroPlan.)
  - `POST /api/planning/save/` : enregistre la soirée affichée dans AstroPlan, nommée
    « DriftApp — <objet> — <JJ/MM> ». Une seule par nuit et par objet : l'ancienne est
    remplacée.
- **Onglet « Planification »** (nav du haut, page `/planification/`) : objet, nuit,
  sélecteur 1–4 cibles, créneaux de la soirée (heures locales, cible, hauteur max,
  culmination, cadrage, filtres conseillés), courbe d'altitude des cibles (créneaux en
  trait épais) avec la silhouette de l'horizon réel (6.41.1, demande de JP : hauteur de
  l'horizon dans la direction de la cible suivie, jamais sous la hauteur minimale utile du
  site, comme le graphique d'AstroPlan),
  bouton « Enregistrer dans AstroPlan ». AstroPlan injoignable → message clair, le reste
  de DriftApp n'est pas touché. Écran tactile 720p : rien au survol.

## Hors périmètre

Démarrer AstroPlan depuis DriftApp, l'installer sur le Pi, le journal d'AstroPlan.

## Critères de succès

- AstroPlan : tests de `/planner/plan` avec une cible libre seule, avec une cible libre +
  remplissage, et de l'enregistrement d'une soirée qui en contient une.
- DriftApp : tests du proxy avec AstroPlan simulé (objet du catalogue, objet libre,
  AstroPlan injoignable, enregistrement qui remplace) ; vérification en dev, AstroPlan
  lancé sur la machine de dev, onglet affiché pour M31 puis pour une position ASIAIR.
