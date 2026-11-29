"""Dashboard avec « Activité cimier » ouverte, ancien CSS (intercepté) puis nouveau."""

from pathlib import Path
from playwright.sync_api import sync_playwright

ancien = Path("tailwind-output.avant.css").read_bytes()
with sync_playwright() as p:
    nav = p.chromium.launch()
    for nom, css in (("avant", ancien), ("apres", None)):
        for theme in ("day", "night"):
            ctx = nav.new_context(viewport={"width": 1280, "height": 720})
            ctx.add_init_script(f"localStorage.setItem('driftapp-theme', '{theme}')")
            if css is not None:
                ctx.route(
                    "**/tailwind-output.css*",
                    lambda r, _req=None, c=css: r.fulfill(body=c, content_type="text/css"),
                )
            page = ctx.new_page()
            page.goto("http://localhost:8080/", wait_until="networkidle")
            page.wait_for_timeout(2500)
            page.get_by_text("Activité cimier").click()
            page.wait_for_timeout(800)
            page.screenshot(path=f"frise_{nom}_{theme}.png", full_page=True)
            ctx.close()
    nav.close()
