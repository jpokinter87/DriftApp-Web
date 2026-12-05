# Plan : onglet Planification toujours visible (6.42.0)

Spec : `docs/superpowers/specs/2026-12-05-onglet-planification-toujours-visible.md`.

1. Client : test `AstroPlanTropAncien` + `verifier_version()` rend la version → `tests/test_astroplan_client.py`.
2. Vue `EtatView` + URL `etat/` : tests des trois problèmes et du cas ok, délai court → `tests/test_planning_views.py`.
3. Onglet toujours rendu + pastille ⚠️ : test « onglet présent même sans adresse » (remplace `test_onglet_visible_seulement_si_configure`) ; retrait du context processor.
4. `planning.html` / `planning.js` : panneau problème + solution, vérification avant calcul ; essai en dev (adresse vide, AstroPlan arrêté, AstroPlan lancé).
5. ruff, tests planning/astroplan, CHANGELOG, bump 6.42.0, chantiers, commit + push.
