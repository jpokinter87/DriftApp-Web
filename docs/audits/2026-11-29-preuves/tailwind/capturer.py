"""Captures des pages DriftApp (dev, http://localhost:8080) pour un thème donné.

Usage : python capturer.py <dossier_sortie>
Kiosque 1280x720 (écran tactile 720p) : capture de l'écran visible + page entière.
Lecture seule : aucune action sur les boutons.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8080"
PAGES = {
    "dashboard": "/",
    "session": "/session/",
    "configuration": "/configuration/",
    "systeme": "/api/health/system/",
}
THEMES = ["day", "dusk", "night"]

sortie = Path(sys.argv[1])
sortie.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    navigateur = p.chromium.launch()
    for theme in THEMES:
        contexte = navigateur.new_context(viewport={"width": 1280, "height": 720})
        contexte.add_init_script(f"localStorage.setItem('driftapp-theme', '{theme}')")
        page = contexte.new_page()
        for nom, chemin in PAGES.items():
            page.goto(BASE + chemin, wait_until="networkidle")
            page.wait_for_timeout(2500)  # polls Alpine (1-2 s) et dessins canvas
            page.screenshot(path=str(sortie / f"{nom}_{theme}_ecran.png"))
            page.screenshot(path=str(sortie / f"{nom}_{theme}_page.png"), full_page=True)
        contexte.close()
    navigateur.close()
print("ok", len(list(sortie.glob("*.png"))))
