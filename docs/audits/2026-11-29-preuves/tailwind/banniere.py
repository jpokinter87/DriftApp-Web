"""Bannière de calibration forcée côté navigateur (store Alpine), ancien puis nouveau CSS."""

from pathlib import Path
from playwright.sync_api import sync_playwright

ancien = Path("tailwind-output.avant.css").read_bytes()
with sync_playwright() as p:
    nav = p.chromium.launch()
    for nom, css in (("avant", ancien), ("apres", None)):
        for statut in ("unknown", "degraded"):
            ctx = nav.new_context(viewport={"width": 1280, "height": 720})
            ctx.add_init_script("localStorage.setItem('driftapp-theme', 'day')")
            if css is not None:
                ctx.route(
                    "**/tailwind-output.css*",
                    lambda r, _q=None, c=css: r.fulfill(body=c, content_type="text/css"),
                )
            page = ctx.new_page()
            page.goto("http://localhost:8080/", wait_until="networkidle")
            page.wait_for_timeout(1500)
            page.evaluate(
                f"Alpine.store('dashboard').calibration = {{status: '{statut}', error_msg: 'essai'}}"
            )
            page.wait_for_timeout(150)
            page.screenshot(
                path=f"banniere_{nom}_{statut}.png",
                clip={"x": 0, "y": 50, "width": 1280, "height": 160},
            )
            ctx.close()
    nav.close()
