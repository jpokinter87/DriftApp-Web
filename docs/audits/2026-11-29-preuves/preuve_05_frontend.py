"""Preuves Phase 3 — Frontend : Alpine :disabled, ensureCimierOpenForTracking, Journal CSS, Tailwind, GOTO 6.33.2, Nuit rouge, DST frieze."""

import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path.cwd() / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "driftapp_web.settings")
import django  # noqa: E402

django.setup()
from rest_framework.test import APIClient  # noqa: E402

print("=== 1. GARDE-FOU NGC 3675 DÉTRUIT PAR ALPINE :disabled ===")
html = Path("web/templates/dashboard.html").read_text()
alpine_btns = re.findall(
    r'<button[^>]+id="(btn-(?:jog|continuous|goto)[^"]*)"[^>]+:disabled="([^"]+)"', html, re.S
)
print(f"Boutons manuels avec :disabled Alpine : {len(alpine_btns)}")
for bid, expr in alpine_btns:
    print(f'  #{bid} -> :disabled="{expr}"')
# Vérifier ce que fait Alpine quand :disabled vaut false (Ht dans alpinejs-3.17.5.min.js)
alpine_src = Path("web/static/vendor/alpinejs-3.17.5.min.js").read_text()
m_attr = re.search(r"function Ht\([^)]*\)\{[^}]+\}", alpine_src)
print(f"Alpine boolean attribute binder : {m_attr.group(0) if m_attr else 'non trouvé'}")

print("\n=== 2. JOURNAL DASHBOARD SANS COULEUR + ONGLET CONTRÔLE INACTIF ===")
m_log = re.search(r'class="log-entry"[^>]+', html)
print(f"dashboard.html log-entry : {m_log.group(0) if m_log else 'non trouvé'}")
css_all = "\n".join(p.read_text() for p in Path("web/static/css").glob("*.css"))
n_dot = len(re.findall(r"\.log-entry\.error\b", css_all))
n_dash = len(re.findall(r"\.log-entry-error\b", css_all))
print(f"Règles .log-entry.error dans CSS : {n_dot}")
print(f"Règles .log-entry-error dans CSS : {n_dash}")

client = APIClient()
resp_home = client.get("/")
home_html = resp_home.content.decode()
# Vérifier si le lien Contrôle a la classe active bg-accent-amber/15
m_ctrl = re.search(r'<a href="/"[^>]*>', home_html)
print(f"Lien onglet Contrôle sur '/' : {m_ctrl.group(0) if m_ctrl else 'non trouvé'}")
print(
    f"  Contient classe active 'bg-accent-amber/15' : {'bg-accent-amber/15' in (m_ctrl.group(0) if m_ctrl else '')}"
)

print("\n=== 3. CLASSES MANQUANTES DANS tailwind-output.css ===")
tw = Path("web/static/css/tailwind-output.css").read_text()
for cls in [
    "border-accent-amber",
    "border-accent-red",
    "opacity-50",
    "max-w-4xl",
    "py-6",
    "px-2.5",
    "rounded-badge",
    "items-start",
    "mr-3",
    "text-right",
]:
    # Tailwind échappe les points en \.
    pat = re.escape(cls.replace(".", "\\."))
    present = bool(re.search(r"\." + pat + r"[\s\{,:]", tw))
    print(f"  .{cls:20s} présent dans tailwind-output.css = {present}")

print("\n=== 4. MODE NUIT ROUGE (feColorMatrix 1, 0.6, 0.2) : CONTRASTE 1:1 ===")


def night_red(r, g, b):
    r_out = min(255, round(r * 1.0 + g * 0.6 + b * 0.2))
    return (r_out, 0, 0)


def rel_lum(r, g, b):
    def ch(v):
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(c1, c2):
    l1, l2 = rel_lum(*c1), rel_lum(*c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


fg_cfg = night_red(255, 255, 255)  # color: #fff
bg_cfg = night_red(255, 0, 0)  # background: var(--color-accent-red) (#ff0000 en nuit)
print(
    f".cfg-modal-confirm nuit : fg={fg_cfg} bg={bg_cfg} contraste={contrast(fg_cfg, bg_cfg):.2f}:1"
)
fg_flash = night_red(246, 0, 0)  # var(--color-accent-amber) (#f60000 en nuit)
bg_flash = night_red(255, 165, 0)  # #ffa500 du linear-gradient flash-success
print(
    f".btn-primary.flash-success nuit : fg={fg_flash} bg={bg_flash} contraste={contrast(fg_flash, bg_flash):.2f}:1"
)

print(
    "\n=== 5. PREUVES NODE: ensureCimierOpenForTracking, updateGotoModalPosition (6.33.2), night_frieze DST ==="
)
node_script = r"""
// 5a. displayedCimierState() vs ensureCimierOpenForTracking() (dashboard.js:171-188, 1469)
function displayedCimierState(c) {
    if (!c) return 'unknown';
    if (c.state === 'cycle') return c.last_action === 'close' ? 'closing' : 'opening';
    if (c.open_switch === true && c.closed_switch === false) return 'open';
    if (c.closed_switch === true && c.open_switch === false) return 'closed';
    return 'unknown';
}
for (const sample of [
    {state: 'cycle', last_action: 'open'},
    {state: 'cycle', last_action: 'close'},
    {state: 'cooldown', open_switch: false, closed_switch: true},
]) {
    const st = displayedCimierState(sample);
    const guardMatches = (st === 'cycle' || st === 'cooldown');
    console.log(`ensureCimierOpen(${JSON.stringify(sample)}) -> displayed='${st}', guardMatches=${guardMatches} (envoie POST open=${!guardMatches && st !== 'open'})`);
}

// 5b. updateGotoModalPosition (dashboard.js:1121-1154)
function gotoProgress(currentPos, startPos, targetPos) {
    let delta = targetPos - startPos;
    if (delta > 180) delta -= 360;
    if (delta < -180) delta += 360;
    const totalDistance = Math.abs(delta);
    const moved = ((currentPos - startPos) % 360 + 540) % 360 - 180;
    const traveled = Math.min(totalDistance, Math.max(0, delta >= 0 ? moved : -moved));
    return Math.min(100, (traveled / totalDistance) * 100);
}
console.log(`GOTO delta=0 (10→10 @10)             : ${gotoProgress(10, 10, 10).toFixed(1)}%`);
console.log(`GOTO 225°→45° (backend CW +180° @315°): ${gotoProgress(315, 225, 45).toFixed(1)}% (attendu: 50.0%)`);
console.log(`GOTO 0°→179.5° avec overshoot @180.1° : ${gotoProgress(180.1, 0, 179.5).toFixed(1)}% (attendu: 100.0%)`);

// 5c. night_frieze.js:347-364 sur nuits DST (Europe/Paris)
for (const [label, s, e] of [
    ['Hiver (25h)', '2026-10-24T12:00:00', '2026-10-25T12:00:00'],
    ['Été   (23h)', '2026-03-28T12:00:00', '2026-03-29T12:00:00'],
]) {
    const startMs = Date.parse(s), endMs = Date.parse(e);
    let wrong = 0, total = 0;
    const samples = [];
    for (let hour = 0; hour <= 24; hour += 2) {
        const ts = startMs + hour * 3600000;
        if (ts > endMs) break;
        total++;
        const displayedH = (12 + hour) % 24;
        const realH = new Date(ts).getHours();
        if (displayedH !== realH) { wrong++; samples.push(`affiche ${String(displayedH).padStart(2,'0')}h à ${String(realH).padStart(2,'0')}h réelle`); }
    }
    console.log(`night_frieze DST ${label} : ${wrong}/${total} graduations fausses (${samples.slice(0,3).join(', ')})`);
}
"""
res = subprocess.run(
    ["node", "-e", node_script],
    env={**os.environ, "TZ": "Europe/Paris"},
    capture_output=True,
    text=True,
    check=True,
)
print(res.stdout.strip())
