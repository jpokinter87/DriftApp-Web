# Spec — vérification des mises à jour : réparation et échec visible

## Constat (Pi de Serge, 22/11)

Pi bloqué en 6.31.3 du 05/11 au 22/11 : objet git **vide** `a9bd37b…` (6.31.8, téléchargé le
07/11) pointé par `origin/main`, après une coupure brutale. `git fetch` échouait à chaque
vérification. Deux défauts :

1. rien ne répare ce cas, alors que le Pi subit des coupures ;
2. le bouton ↻ MAJ reste muet : un fetch échoué passe pour « à jour » côté serveur
   (`fetch_success=false`, pas d'`error`), et `checkForUpdates` (`dashboard.js`) avale
   les erreurs HTTP, `error` et exceptions en `console.warn`.

## Règle

**Serveur** (`web/health/update_checker.py`) — si `fetch_remote()` échoue :
- `repair_git_objects()` : efface les objets libres vides (`.git/objects/??/*` de taille
  nulle, déjà illisibles), puis si `origin/main` ne se lit plus comme un commit, le ramène sur
  `HEAD` (`git update-ref`). Journalise chaque réparation. Rend la liste des réparations.
- si quelque chose a été réparé, un second `fetch_remote()` ;
- si le fetch échoue encore : `error` = « Vérification des mises à jour impossible : GitHub
  injoignable ou dépôt du Pi illisible ». `update_available` reste faux.

Rien ne change quand le fetch réussit (cas normal : aucun coût).

**Dashboard** : tout échec de vérification (HTTP non OK, `error`, exception) s'écrit dans le
journal du dashboard en `warning`, au lancement comme au bouton. Pas de revérification
périodique (décision JP du 22/11 : la vérification au lancement suffit).

## Tests

- dépôt git réel dans `tmp_path`, objet vide sous `origin/main` : `repair_git_objects` efface
  l'objet, `origin/main` = `HEAD` ; dépôt sain : aucune réparation, rien de modifié ;
- `check_for_updates` : fetch KO puis réparé → second fetch, `fetch_success` vrai ; fetch KO
  sans réparation → un seul fetch, `error` renseigné.
