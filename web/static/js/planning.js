/**
 * Onglet « Planification » (6.41.0) : soirée AstroPlan autour de l'objet choisi
 * au dashboard. Toutes les heures sont affichées en heure locale du navigateur.
 */
'use strict';

const planState = {
    nbCibles: Number(localStorage.getItem('planning.nbCibles')) || 2,
    resultat: null,
    chart: null,
};

const FRAMING_FR = {
    OPTIMAL: 'champ unique',
    TIGHT: 'serré',
    TOO_SMALL: 'petit dans le champ',
    MOSAIC_REQUIRED: 'mosaïque',
    MOSAIC_TOO_LARGE: 'trop grand',
};

// Codes de filtres d'AstroPlan (FilterCode) → noms usuels.
const FILTRES_FR = {
    UV_IR_CUT: 'UV/IR Cut', L_PRO: 'L-Pro', CLS_UHC: 'CLS/UHC',
    DUAL_HA_OIII: 'Dual Hα/OIII', DUAL_SII_OIII: 'Dual SII/OIII',
    L: 'L', R: 'R', G: 'G', B: 'B', HA: 'Hα', OIII: 'OIII', SII: 'SII', NONE: 'aucun',
};

function $(id) { return document.getElementById(id); }

function esc(texte) {
    const div = document.createElement('div');
    div.textContent = texte == null ? '' : String(texte);
    return div.innerHTML;
}

function heure(iso) {
    if (!iso) return '--';
    return new Date(iso).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

function duree(minutes) {
    const h = Math.floor(minutes / 60);
    const m = Math.round(minutes % 60);
    return h ? `${h} h ${String(m).padStart(2, '0')}` : `${m} min`;
}

function etat(texte, classe = 'text-obs-text-muted') {
    const el = $('plan-etat');
    el.className = `text-xs font-mono mt-2 min-h-[1rem] ${classe}`;
    el.textContent = texte;
}

async function appel(url, options = {}) {
    const reponse = await fetch(url, {
        headers: { 'Content-Type': 'application/json' },
        ...options,
    });
    let corps = {};
    try { corps = await reponse.json(); } catch (_e) { /* page d'erreur HTML */ }
    if (!reponse.ok) throw new Error(corps.error || `HTTP ${reponse.status}`);
    return corps;
}

function majSelecteur() {
    document.querySelectorAll('#plan-nb-cibles .selector-tab').forEach((b) => {
        b.classList.toggle('active', Number(b.dataset.n) === planState.nbCibles);
    });
}

/** AstroPlan utilisable ? Sinon panneau « problème + solution » et ⚠️ sur l'onglet (6.42.0). */
async function astroplanPret() {
    etat('Vérification d\'AstroPlan…');
    const e = await appel('/api/planning/etat/').catch((err) => ({
        etat: 'erreur', probleme: err.message, solution: 'Recharger la page.',
    }));
    const pret = e.etat === 'ok';
    $('plan-probleme-panel').hidden = pret;
    const alerte = $('planning-alerte');
    if (alerte) alerte.hidden = pret;
    if (!pret) {
        $('plan-probleme').textContent = e.probleme;
        $('plan-solution').textContent = e.solution;
        ['plan-nuit-panel', 'plan-creneaux-panel', 'plan-courbe-panel'].forEach((id) => {
            $(id).hidden = true;
        });
        etat('');
    }
    return pret;
}

async function calculer() {
    $('plan-enregistrer').disabled = true;
    if (!(await astroplanPret())) {
        planState.resultat = null;
        const selection = await appel('/api/planning/selection/').catch(() => ({}));
        afficherObjet(selection.selection, null);
        return;
    }
    etat('Calcul de la soirée par AstroPlan…');
    try {
        const r = await appel(`/api/planning/plan/?targets=${planState.nbCibles}`);
        planState.resultat = r;
        afficher(r);
        etat(`Calculé à ${new Date().toLocaleTimeString('fr-FR')}`);
        $('plan-enregistrer').disabled = !(r.plans && r.plans.length);
    } catch (e) {
        planState.resultat = null;
        etat(e.message, 'text-accent-red');
        ['plan-nuit-panel', 'plan-creneaux-panel', 'plan-courbe-panel'].forEach((id) => {
            $(id).hidden = true;
        });
        const selection = await appel('/api/planning/selection/').catch(() => ({}));
        afficherObjet(selection.selection, null);
    }
}

function afficherObjet(selection, r) {
    $('plan-objet').textContent = selection
        ? `${selection.nom}  —  AD ${selection.ra_deg.toFixed(3)}°  Déc ${selection.dec_deg.toFixed(3)}° (J2000)`
        : 'Aucun objet choisi : chercher un objet ou importer l\'ASIAIR sur le dashboard';
    $('plan-contexte').textContent = r
        ? `Nuit du ${new Date(r.nuit + 'T12:00').toLocaleDateString('fr-FR')} · `
          + `site « ${r.site.name} » · matériel « ${r.rig.name} »`
        : '';
}

function afficher(r) {
    afficherObjet(r.selection, r);
    const nb = r.night_bounds;
    $('plan-nuit').textContent = `Nuit noire de ${heure(nb.night_start_utc)} à ${heure(nb.night_end_utc)}`
        + ` (${duree(nb.duration_minutes)})` + (nb.warning_fr ? ` — ${nb.warning_fr}` : '');
    const lune = r.moon;
    $('plan-lune').textContent = `Lune : ${lune.phase_name_fr}, ${Math.round(lune.illumination_pct)} %`
        + ` · lever ${heure(lune.rise_utc)} · coucher ${heure(lune.set_utc)}`
        + (r.night_summary ? ` · ${r.night_summary.headline_fr}` : '');
    $('plan-nuit-panel').hidden = false;

    const plan = r.plans && r.plans[0];
    const corps = $('plan-creneaux');
    corps.innerHTML = '';
    const avertissements = [...(r.warnings_fr || [])];
    if (!plan) {
        avertissements.unshift('AstroPlan ne propose aucune soirée : objet sous l\'horizon toute la nuit ?');
    } else {
        avertissements.push(...(plan.warnings_fr || []));
        const serie = couleurs().series;
        plan.slots.forEach((s, i) => {
            const t = s.target;
            const tr = document.createElement('tr');
            if (estObjet(t, r.selection)) tr.className = 'objet';
            // liseré de la couleur de sa courbe
            tr.style.setProperty('--serie', serie[i % serie.length]);
            const cadrage = FRAMING_FR[s.framing.status] || s.framing.status;
            const mosaique = s.framing.total_panels > 1 ? ` ${s.framing.rows}×${s.framing.cols}` : '';
            const cellules = [
                `${esc(t.id)}${t.common_name_fr ? `<div class="text-obs-text-muted">${esc(t.common_name_fr)}</div>` : ''}`,
                `${heure(s.start_utc)} → ${heure(s.end_utc)}<div class="text-obs-text-muted">${duree(s.duration_minutes)}</div>`,
                `${Math.round(s.max_altitude_deg)}°`,
                s.transit_utc ? heure(s.transit_utc) : '--',
                `${cadrage}${mosaique}`,
                `${(s.filters.ideal_filters || []).map((f) => FILTRES_FR[f] || f).join(', ') || '--'}`
                    + (s.filters.moon_warning ? `<div class="text-accent-amber-light">${esc(s.filters.moon_warning)}</div>` : ''),
            ];
            tr.innerHTML = cellules.map((c) => `<td>${c}</td>`).join('');
            corps.appendChild(tr);
            (s.warnings_fr || []).forEach((w) => avertissements.push(`${t.id} : ${w}`));
        });
    }
    $('plan-avertissements').innerHTML = avertissements.map((w) => `<li>⚠ ${esc(w)}</li>`).join('');
    $('plan-creneaux-panel').hidden = false;
    dessiner(r, plan);
}

// La cible imposée : même identifiant, ou même position à 0,1° près
// (AstroPlan reprend sa propre fiche quand il connaît le nom).
function estObjet(target, selection) {
    if (!selection) return false;
    return target.id === selection.nom
        || (Math.abs(target.ra_deg - selection.ra_deg) < 0.1
            && Math.abs(target.dec_deg - selection.dec_deg) < 0.1);
}

function couleurs() {
    const cs = getComputedStyle(document.documentElement);
    const v = (name) => cs.getPropertyValue('--chart-' + name).trim();
    return {
        line: v('line'), dot: v('dot'), text: v('text'), grid: v('grid'),
        // une couleur par créneau, comme AstroPlan (6.41.3)
        series: [v('1'), v('2'), v('3'), v('4')],
    };
}

// Hauteur de l'horizon réel du site à un azimut (interpolation circulaire,
// comme rawHorizonAt d'AstroPlan).
function horizonA(site, az) {
    const pts = [...(site.horizon_points || [])].sort((a, b) => a.azimuth_deg - b.azimuth_deg);
    if (!pts.length) return 0;
    const w = ((az % 360) + 360) % 360;
    const ext = [
        { azimuth_deg: pts[pts.length - 1].azimuth_deg - 360, altitude_deg: pts[pts.length - 1].altitude_deg },
        ...pts,
        { azimuth_deg: pts[0].azimuth_deg + 360, altitude_deg: pts[0].altitude_deg },
    ];
    for (let i = 0; i < ext.length - 1; i++) {
        if (w >= ext[i].azimuth_deg && w <= ext[i + 1].azimuth_deg) {
            const span = ext[i + 1].azimuth_deg - ext[i].azimuth_deg || 1;
            return ext[i].altitude_deg
                + ((w - ext[i].azimuth_deg) / span) * (ext[i + 1].altitude_deg - ext[i].altitude_deg);
        }
    }
    return 0;
}

// Cible « suivie » à l'instant t : celle du créneau en cours, sinon le créneau le plus proche.
function creneauA(plan, t) {
    let meilleur = plan.slots[0];
    let ecart = Infinity;
    plan.slots.forEach((s) => {
        const debut = new Date(s.start_utc).getTime();
        const fin = new Date(s.end_utc).getTime();
        const d = t < debut ? debut - t : t > fin ? t - fin : 0;
        if (d < ecart) { ecart = d; meilleur = s; }
    });
    return meilleur;
}

// Silhouette de l'horizon dans la direction de la cible suivie, jamais sous la hauteur
// minimale utile du site ; un segment par cible (pas de faux « mur » au changement).
function horizonDatasets(r, plan, c) {
    const site = r.site || {};
    const plancher = site.min_useful_altitude_deg || 0;
    const ref = r.curves_by_target[plan.slots[0].target.id];
    if (!ref) return [];
    const segments = [];
    let courant = null;
    ref.sample_times_utc.forEach((iso, k) => {
        const t = new Date(iso).getTime();
        const slot = creneauA(plan, t);
        const courbe = r.curves_by_target[slot.target.id] || ref;
        const az = courbe.sample_azimuths_deg[k];
        if (az == null) return;
        const point = { x: t, y: Math.max(horizonA(site, az), plancher) };
        if (!courant || courant.id !== slot.target.id) {
            const precedent = courant && courant.data[courant.data.length - 1];
            courant = { id: slot.target.id, data: [] };
            segments.push(courant);
            // Raccord : le segment démarre à l'instant du précédent (pas d'encoche vide).
            const azAvant = courbe.sample_azimuths_deg[k - 1];
            if (precedent && azAvant != null) {
                courant.data.push({ x: precedent.x, y: Math.max(horizonA(site, azAvant), plancher) });
            }
        }
        courant.data.push(point);
    });
    const fond = avecAlpha(c.text, 0.16);
    const trait = avecAlpha(c.text, 0.55);
    return segments.map((seg, i) => ({
        label: i === 0 ? 'Horizon' : 'Horizon (suite)',
        data: seg.data, fill: 'origin', backgroundColor: fond, borderColor: trait,
        borderWidth: 1, pointRadius: 0, order: 10,
    }));
}

// Couleur CSS quelconque du thème → rgba avec l'opacité voulue.
function avecAlpha(couleur, alpha) {
    const ctx = document.createElement('canvas').getContext('2d');
    ctx.fillStyle = couleur || '#888';
    const hex = ctx.fillStyle;
    if (hex.startsWith('#')) {
        const n = parseInt(hex.slice(1), 16);
        return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
    }
    return hex.replace(/rgba?\(([^)]+)\)/, (_m, v) => `rgba(${v.split(',').slice(0, 3).join(',')}, ${alpha})`);
}

function dessiner(r, plan) {
    const panel = $('plan-courbe-panel');
    if (!plan || !plan.slots.length) { panel.hidden = true; return; }
    panel.hidden = false;
    const c = couleurs();
    const pointilles = [[], [6, 4], [2, 3], [10, 3, 2, 3]];
    const datasets = [];
    const heureMs = 3600000;
    let xMin = Infinity;
    let xMax = -Infinity;
    plan.slots.forEach((s, i) => {
        const courbe = r.curves_by_target[s.target.id];
        if (!courbe) return;
        const couleur = c.series[i % c.series.length];
        const points = courbe.sample_times_utc.map((t, k) => ({
            x: new Date(t).getTime(), y: courbe.sample_altitudes_deg[k],
        }));
        points.forEach((p) => { xMin = Math.min(xMin, p.x); xMax = Math.max(xMax, p.x); });
        const debut = new Date(s.start_utc).getTime();
        const fin = new Date(s.end_utc).getTime();
        datasets.push({
            label: s.target.id, data: points, borderColor: couleur, borderWidth: 1,
            borderDash: pointilles[i % 4], pointRadius: 0,
        });
        datasets.push({
            label: `${s.target.id} (créneau)`, borderColor: couleur, borderWidth: 4,
            pointRadius: 0, spanGaps: false,
            data: points.map((p) => ({ x: p.x, y: p.x >= debut && p.x <= fin ? p.y : null })),
        });
    });
    datasets.push(...horizonDatasets(r, plan, c));
    const echelle = (titre) => ({
        ticks: { color: c.text }, grid: { color: c.grid },
        title: { display: true, text: titre, color: c.text },
    });
    const options = {
        responsive: true, maintainAspectRatio: false, animation: false,
        events: [],  // écran tactile : aucune info-bulle au survol
        plugins: {
            legend: {
                labels: {
                    color: c.text, usePointStyle: true, pointStyle: 'line',
                    filter: (item) => !item.text.endsWith('(créneau)') && !item.text.endsWith('(suite)'),
                },
            },
        },
        scales: {
            x: {
                type: 'linear', ...echelle('Heure locale'),
                // Heures pleines (heure locale entière tant que le fuseau est à l'heure près).
                min: Math.floor(xMin / heureMs) * heureMs,
                max: Math.ceil(xMax / heureMs) * heureMs,
                ticks: {
                    color: c.text, stepSize: heureMs,
                    callback: (v) => heure(new Date(v).toISOString()),
                },
            },
            y: { ...echelle('Hauteur (°)'), min: 0, max: 90 },
        },
    };
    if (planState.chart) planState.chart.destroy();
    planState.chart = new Chart($('plan-chart'), { type: 'line', data: { datasets }, options });
}

async function enregistrer() {
    const r = planState.resultat;
    if (!r || !r.plans || !r.plans.length) return;
    const bouton = $('plan-enregistrer');
    bouton.disabled = true;
    etat('Enregistrement dans AstroPlan…');
    try {
        const res = await appel('/api/planning/save/', {
            method: 'POST',
            body: JSON.stringify({
                plan: r.plans[0], site_id: r.site.id, rig_id: r.rig.id,
                nuit: r.nuit, nom: r.selection.nom,
            }),
        });
        etat(`✅ Enregistrée dans AstroPlan : « ${res.name} »`, 'text-accent-green');
    } catch (e) {
        etat(`Enregistrement impossible : ${e.message}`, 'text-accent-red');
    } finally {
        bouton.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    majSelecteur();
    document.querySelectorAll('#plan-nb-cibles .selector-tab').forEach((b) => {
        b.addEventListener('click', () => {
            planState.nbCibles = Number(b.dataset.n);
            localStorage.setItem('planning.nbCibles', String(planState.nbCibles));
            majSelecteur();
            calculer();
        });
    });
    $('plan-recalculer').addEventListener('click', calculer);
    $('plan-enregistrer').addEventListener('click', enregistrer);
    document.addEventListener('driftapp:themechange', () => {
        if (planState.resultat) dessiner(planState.resultat, planState.resultat.plans[0]);
    });
    calculer();
});
