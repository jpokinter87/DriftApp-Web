/**
 * DriftApp Web - Dashboard JavaScript
 *
 * Gère l'interface utilisateur et la communication avec l'API REST.
 * Alpine.js store pour les modales, logs et visibilité tracking.
 */

// =========================================================================
// Alpine.js Store — Couche réactive (modales, logs, tracking visibility)
// =========================================================================

document.addEventListener('alpine:init', () => {
    // Formulaire de saisie manuelle AD/Déc J2000 (v6.17). Les champs vides ne sont
    // pas signalés en rouge pendant la frappe ; « Confirmer » reste grisé tant
    // que tout n'est pas rempli et dans les bornes.
    Alpine.data('manualCoordsForm', () => ({
        name: '',
        raH: '', raM: '', raS: '',
        decSign: '+', decD: '', decM: '', decS: '',

        digits(v) { return v.replace(/\D/g, ''); },
        decimal(v) {
            const clean = v.replace(',', '.').replace(/[^\d.]/g, '');
            const [int, ...rest] = clean.split('.');
            return rest.length ? `${int}.${rest.join('')}` : int;
        },
        // Un « - » ou « + » tapé dans les degrés bascule le signe (clavier physique).
        signedDegrees(v) {
            const sign = v.match(/[+-]/);
            if (sign) this.decSign = sign[0];
            return this.digits(v);
        },

        // Message d'erreur du champ, ou '' si vide / valide.
        fieldError(field) {
            const v = this[field];
            if (v === '') return '';
            const n = Number(v);
            if (isNaN(n)) return 'Valeur non numérique';
            switch (field) {
                case 'raH': return n <= 23 ? '' : 'Heures : 0 à 23';
                case 'raM': return n <= 59 ? '' : 'Minutes : 0 à 59';
                case 'raS': return n < 60 ? '' : 'Secondes : 0 à 59.9';
                case 'decD': return n <= 90 ? '' : 'Déclinaison : 0 à 90°';
                case 'decM':
                    if (Number(this.decD) === 90 && n > 0) return 'À ±90°, minutes et secondes valent 0';
                    return n <= 59 ? '' : 'Minutes d\'arc : 0 à 59';
                case 'decS':
                    if (Number(this.decD) === 90 && n > 0) return 'À ±90°, minutes et secondes valent 0';
                    return n < 60 ? '' : 'Secondes d\'arc : 0 à 59.9';
            }
            return '';
        },
        bad(field) { return this.fieldError(field) !== ''; },
        fields() { return ['raH', 'raM', 'raS', 'decD', 'decM', 'decS']; },
        errorMessage() {
            for (const f of this.fields()) {
                const err = this.fieldError(f);
                if (err) return err;
            }
            return '';
        },
        isValid() {
            return this.fields().every(f => this[f] !== '' && !this.bad(f));
        },

        pad(v) {
            const [int, dec] = String(v).split('.');
            return int.padStart(2, '0') + (dec ? `.${dec}` : '');
        },
        autoName() {
            if (!this.isValid()) return '';
            return `RA ${this.pad(this.raH)}h${this.pad(this.raM)}m${this.pad(this.raS)}s `
                 + `DEC ${this.decSign}${this.pad(this.decD)}°${this.pad(this.decM)}'${this.pad(this.decS)}"`;
        },

        close() { Alpine.store('dashboard').coordsModalVisible = false; },
        confirm() {
            if (!this.isValid()) return;
            const raDeg = (Number(this.raH) + Number(this.raM) / 60 + Number(this.raS) / 3600) * 15;
            const decAbs = Number(this.decD) + Number(this.decM) / 60 + Number(this.decS) / 3600;
            const decDeg = this.decSign === '-' ? -decAbs : decAbs;
            this.close();
            applyManualCoords(this.name.trim(), this.autoName(), raDeg, decDeg);
        },
    }));

    Alpine.store('dashboard', {
        // GOTO Modal visibility
        gotoModalVisible: false,
        // Update Modal visibility
        updateModalVisible: false,
        // Update Modal state
        updateShowProgress: false,
        updateShowError: false,
        updateButtonsDisabled: false,
        // Tracking panel visibility
        trackingVisible: false,
        // Cimier state (v6.0 Phase 1) — payload brut de /api/cimier/status/
        cimier: null,
        // Erreur cimier gardée par le service jusqu'à acquittement (6.31.8) :
        // { text, firstLabel, lastLabel, count } ou null.
        cimierAlert: null,
        // Cimier close confirmation modal (v6.0 Phase 2 sub-plan 01)
        cimierCloseConfirmVisible: false,
        cimierCloseConfirmObject: null,
        cimierCloseConfirmCountdown: 0,
        // Extinction du Pi (6.29.0) — 'check' | 'refused' | 'confirm' | 'sending' | 'done' | 'error'
        shutdownVisible: false,
        shutdownPhase: 'check',
        shutdownMessage: '',
        // Cimier automation lifecycle (v6.0 Phase 4 sub-plan 04-02)
        automationMode: 'manual',                  // 'manual' | 'semi' | 'full'
        automationRestartHint: '',                 // hint affiché 8s après POST mode
        automationNextOpenAt: null,                // ISO 8601 UTC string ou null
        automationNextCloseAt: null,               // ISO 8601 UTC string ou null
        automationCountdownLabel: '',              // libellé contextualisé pré-calculé
        // Protection pluie (2026-08) — case décochée par défaut. Le capteur
        // est lu et affiché en permanence ; la case n'arme que l'action.
        rainProtection: false,                     // reflet de config.json
        rainProtectionInFlight: false,             // anti-double-clic POST
        antifreezeProtection: false,               // reflet de config.json (6.39.0)
        antifreezeProtectionInFlight: false,
        // Modale coordonnées manuelles (v6.17) — cibles absentes des bases
        coordsModalVisible: false,
        parkingConfirmVisible: false,
        parkingConfirmObject: null,
        parkingConfirmCountdown: 0,
        // Suivi progression parking session (v6.0 Phase 4 sub-plan 04-02 fix UX) —
        // banner permanent dashboard tant que la séquence stop+goto+close n'est pas terminée.
        parkingInProgress: false,
        parkingTargetDeg: 45,
        parkingStepTracking: 'pending',  // 'pending' | 'done'
        parkingStepGoto: 'pending',      // 'pending' | 'in_progress' | 'done'
        parkingStepCimier: 'pending',    // 'pending' | 'cycle' | 'closed' | 'failed'
        parkingStartedAt: null,          // epoch ms
        cimierTimeline: [],                        // FIFO buffer max 50 entrées
        // Pastille « prêt » (6.31.0) : vivacité moteur et encodeur, tenue à jour
        // par la boucle de status (le reste vient de cimier.health).
        motorReady: null,
        encoderReady: null,
        // Calibration coupole (v6.4 Phase 3 Plan 02) — surface IPC motor_status.calibration
        calibration: {
            status: 'unknown',          // 'unknown' | 'running' | 'ok' | 'degraded' | 'simulated' | 'exception'
            method: null,               // 'sweep' | 'live_switch' | 'manual_forced' | 'skipped_simulation' | 'exception' | null
            last_calibration_at: null,  // ISO 8601 UTC ou null
            error_msg: null,
            duration_sec: null,
        },
        calibrationRequestInFlight: false,         // anti-double-clic POST /calibrate/
        forceCalibConfirmVisible: false,           // modale « Forcer la calibration à 45° » (v6.20)
        // Logs (reactive array)
        logs: [],

        addLog(message, type = 'info') {
            this.logs.unshift({
                message,
                type,
                time: new Date().toLocaleTimeString()
            });
            if (this.logs.length > 50) {
                this.logs.length = 50;
            }
        },

        // v6.11.1 — Archi V3 tout-Shelly : `pico_state` est MORT (supprimé au pivot
        // v6.7). L'état physique réel vit dans `open_switch` / `closed_switch`
        // (Shelly Uni+), publiés par cimier_service et forwardés jusqu'au store
        // (cf. /api/cimier/status/). On les dérive ici, en miroir exact de
        // services/cimier_service.py::_derive_current_cimier_state. Avant ce fix,
        // l'UI lisait `pico_state` (undefined) → retombait toujours sur `state`
        // (idle) → n'affichait jamais OUVERT/FERMÉ au repos (bug terrain Serge).
        displayedCimierState() {
            const c = this.cimier;
            if (!c) return null;
            if (c.state === 'disabled') return 'disabled';
            // Cycle actif : mouvement en cours → sens dérivé de la dernière action.
            if (c.state === 'cycle') {
                if (c.last_action === 'open') return 'opening';
                if (c.last_action === 'close') return 'closing';
                return 'cycle';
            }
            // Au repos (idle / cooldown / error service) : vérité = les butées.
            const open = c.open_switch === true;
            const closed = c.closed_switch === true;
            if (open && closed) return 'error';   // anomalie capteur (2 butées actives)
            if (open) return 'open';
            if (closed) return 'closed';
            if (c.state === 'error') return 'error';
            // Aucune butée enfoncée alors qu'elles sont bien lues : cimier entre
            // les deux (retour terrain 07/12, « INCONNU » déroutait).
            if (c.open_switch === false && c.closed_switch === false
                && c.health?.switches === true) return 'ajar';
            return 'unknown';
        },

        // Badge état cimier (v6.11.1) — libellé, pastille et couleur dérivés de
        // displayedCimierState(). Réutilisés par le badge panneau, le cartouche
        // sous boussole et l'icône d'en-tête global.
        cimierStateLabel() {
            return ({
                open: 'OUVERT', closed: 'FERMÉ',
                opening: 'OUVERTURE…', closing: 'FERMETURE…', cycle: 'CYCLE…',
                cooldown: 'STABILISATION', error: 'ERREUR', ajar: 'ENTROUVERT',
                disabled: 'DÉSACTIVÉ', unknown: 'INCONNU',
            })[this.displayedCimierState()] || 'INCONNU';
        },
        cimierStateDot() {
            return ({
                open: '●', closed: '○', opening: '↑', closing: '↓',
                cycle: '◉', error: '⚠', cooldown: '◯', disabled: '⊘', unknown: '?', ajar: '◐',
            })[this.displayedCimierState()] || '○';
        },
        cimierStateClass() {
            const s = this.displayedCimierState();
            if (s === 'open') return 'text-accent-green';
            if (s === 'closed' || s === 'ajar') return 'text-accent-amber-light';
            if (['opening', 'closing', 'cycle'].includes(s)) return 'text-accent-amber-light animate-pulse';
            if (s === 'error') return 'text-accent-red';
            return 'text-obs-text-muted';
        },
        // Boutons contextuels (v6.11.1) : le bouton LUMINEUX = l'action disponible.
        // Jamais désactivé par l'état (sécurité : pouvoir re-fermer si la butée ment) —
        // le verrouillage cycle/cooldown reste géré par setCimierControlsDisabled.
        cimierOpenBtnClass() {
            return this.displayedCimierState() === 'open' ? 'btn-secondary opacity-50' : 'btn-primary';
        },
        cimierCloseBtnClass() {
            const s = this.displayedCimierState();
            if (s === 'closed') return 'btn-secondary opacity-50';
            if (s === 'open') return 'btn-primary';
            return 'btn-secondary';
        },

        // Helpers calibration (v6.4 Phase 3 Plan 02) — Alpine réagit à la lecture
        calibrationBlocked() {
            const s = this.calibration?.status;
            return !['ok', 'simulated'].includes(s);
        },
        calibrationLabel() {
            const labels = {
                unknown: 'Calibration requise',
                running: 'Calibration en cours…',
                ok: 'Calibration validée',
                degraded: 'Calibration dégradée',
                exception: 'Calibration en erreur',
                simulated: 'Mode simulation',
            };
            return labels[this.calibration?.status] || 'État inconnu';
        },
        calibrationBadgeIcon() {
            const s = this.calibration?.status;
            if (s === 'ok') return '✓';
            if (s === 'running') return '⚠';
            if (s === 'simulated') return '◯';
            return '✕';  // unknown / degraded / exception
        },
        calibrationBadgeClass() {
            const s = this.calibration?.status;
            if (s === 'ok') return 'text-accent-green';
            if (s === 'running') return 'text-accent-amber-light animate-pulse';
            if (s === 'simulated') return 'text-obs-text-muted';
            return 'text-accent-red';
        }
    });
});

// Configuration
const API_BASE = '';
const POLL_INTERVAL = 1000; // 1 seconde

// État de l'application
let state = {
    position: 0,
    target: null,
    status: 'unknown',
    trackingObject: null,
    searchedObject: null,
    searchedCoords: null,  // {ra_deg, dec_deg} si saisie manuelle (v6.17), sinon null
    lastObjectName: null,  // dernier objet suivi : resté dans le champ, ce n'est pas un nom tapé
    trackingInfo: {},  // Pour position_cible, etc.
    // Objet choisi (recherche, coordonnées, ASIAIR) : nom et AD/Déc JNow du
    // cartouche Suivi (6.38.1). null si rien n'est choisi.
    selected: null,
    gotoInfo: null,    // Pour la modal GOTO
    encoderFrozenLogged: false,  // Pour éviter de logger l'alerte plusieurs fois
    lastSeenCalibrationAt: undefined,  // Baseline ts recalage switch 45° (v6.7.1)
    forcedCalibrationPending: false    // Recalage attendu = calibration forcée (v6.20)
};

// Countdown timer (Correction 1)
let countdownValue = null;
let countdownInterval = null;
let lastRemainingFromApi = null;

// Cartouche méridien — pattern timestamp cible + tick local 1 s (v6.3.1).
// Calqué sur recomputeAutomationCountdown (v6.0 Phase 4 sub-plan 04-02).
// Permet la décrémentation visible y compris quand le polling /status/ ne renvoie
// plus meridian_seconds (ex. tracking arrêté avec objet conservé).
let meridianTargetTimestamp = null;  // epoch ms cible, ou null si masqué
let meridianTimeStr = '';             // HH:MM affiché, conservé entre ticks

// Logs tracking (Correction 3)
let displayedLogs = new Set();

// Timer widget (Correction 2)
let timerCtx = null;
let timerTotal = 60;  // Valeur par défaut, sera mise à jour selon le mode

// GOTO Modal state
let gotoModalVisible = false;
let gotoStartPosition = null;

// Éléments DOM
const elements = {
    // Status
    serviceStatus: document.getElementById('service-status'),
    statusDot: null,
    statusText: null,

    // Boussole
    compass: document.getElementById('compass'),
    domePosition: document.getElementById('dome-position'),
    domeTarget: document.getElementById('dome-target'),
    encoderCalibrated: document.getElementById('encoder-calibrated'),

    // Tracking
    objectName: document.getElementById('object-name'),
    btnSearch: document.getElementById('btn-search'),
    btnAsiair: document.getElementById('btn-asiair'),
    btnStartTracking: document.getElementById('btn-start-tracking'),
    btnStopTracking: document.getElementById('btn-stop-tracking'),

    // Tracking info
    trackingInfo: document.getElementById('tracking-info'),
    trackingState: document.getElementById('tracking-state'),
    trackingRa: document.getElementById('tracking-ra'),
    trackingDec: document.getElementById('tracking-dec'),
    trackingObject: document.getElementById('tracking-object'),
    trackingAz: document.getElementById('tracking-az'),
    trackingAlt: document.getElementById('tracking-alt'),
    trackingPier: document.getElementById('tracking-pier'),
    trackingSiteAlert: document.getElementById('tracking-site-alert'),
    trackingCorrections: document.getElementById('tracking-corrections'),
    trackingRemaining: document.getElementById('tracking-remaining'),

    // Contrôle manuel
    btnJogCCW10: document.getElementById('btn-jog-ccw-10'),
    btnJogCCW1: document.getElementById('btn-jog-ccw-1'),
    btnStop: document.getElementById('btn-stop'),
    btnGotoStop: document.getElementById('btn-goto-stop'),
    btnJogCW1: document.getElementById('btn-jog-cw-1'),
    btnJogCW10: document.getElementById('btn-jog-cw-10'),
    btnContCCW: document.getElementById('btn-cont-ccw'),
    btnContCW: document.getElementById('btn-cont-cw'),
    gotoAngle: document.getElementById('goto-angle'),
    btnGoto: document.getElementById('btn-goto'),

    // Méridien
    meridianCartouche: document.getElementById('meridian-cartouche'),
    meridianValue: document.getElementById('meridian-value'),

    // Nouveaux cartouches
    correctionsCount: document.getElementById('corrections-count'),
    correctionsTotal: document.getElementById('corrections-total'),
    encItem: document.getElementById('enc-item'),

    // Logs
    logs: document.getElementById('logs'),

    // Update button
    btnCheckUpdate: document.getElementById('btn-check-update'),
    updateBadge: document.getElementById('update-badge'),

    // GOTO Modal
    gotoModal: document.getElementById('goto-modal'),
    gotoModalObjectName: document.getElementById('goto-modal-object-name'),
    gotoModalStart: document.getElementById('goto-modal-start'),
    gotoModalTarget: document.getElementById('goto-modal-target'),
    gotoModalCurrentPos: document.getElementById('goto-modal-current-pos'),
    gotoChevrons: document.getElementById('goto-chevrons'),
    gotoProgressFill: document.getElementById('goto-progress-fill'),
    gotoProgressText: document.getElementById('goto-progress-text'),
    gotoModalDelta: document.getElementById('goto-modal-delta'),

    // Cimier (v6.0 Phase 1)
    btnCimierOpen: document.getElementById('btn-cimier-open'),
    btnCimierClose: document.getElementById('btn-cimier-close'),
    btnCimierStop: document.getElementById('btn-cimier-stop'),
    cimierDetail: document.getElementById('cimier-detail'),
    // Cimier close confirmation modal (v6.0 Phase 2 sub-plan 01)
    btnCimierCloseCancel: document.getElementById('btn-cimier-close-cancel'),
    btnCimierCloseConfirm: document.getElementById('btn-cimier-close-confirm'),
    // Extinction du Pi (6.29.0)
    btnShutdown: document.getElementById('btn-shutdown'),
    btnShutdownCancel: document.getElementById('btn-shutdown-cancel'),
    btnShutdownConfirm: document.getElementById('btn-shutdown-confirm'),
    // Cimier automation + parking session (v6.0 Phase 4 sub-plan 04-02)
    selectAutomationMode: document.getElementById('cimier-automation-mode'),
    btnCimierParking: document.getElementById('btn-cimier-parking'),
    btnParkingCancel: document.getElementById('btn-parking-cancel'),
    btnParkingConfirm: document.getElementById('btn-parking-confirm')
};

// Countdown interval handle for the cimier close confirmation modal.
let cimierCloseConfirmInterval = null;
// Countdown interval handle for the parking confirmation modal (v6.0 Phase 4 sub-plan 04-02).
let parkingConfirmInterval = null;
// Compteur monotonique pour les IDs Alpine x-for de la timeline cimier.
let cimierTimelineSeq = 0;
// Hint « Redémarrage cimier_service requis » timeout handle (v6.0 Phase 4 sub-plan 04-02).
let automationRestartHintTimeout = null;
// Watcher progression parking session (setInterval handle).
let parkingWatcherInterval = null;
// Position tracking pour détection « coupole arrivée à 45° ».
let parkingLastObservedPosition = null;
// Verrou utilisateur sur le mode auto : tant que le service ne rapporte pas le mode
// que l'utilisateur vient de choisir (cimier_service non redémarré), on n'écrase pas
// le sélecteur depuis pollCimierStatus. Reset automatiquement quand le service confirme.
// Fix smoke 2026-05-02 : sans ce verrou, le sélecteur revenait à MANUAL après chaque
// poll car cimier_service garde sa config en mémoire jusqu'au restart.
let lastUserSelectedMode = null;

// État mouvement continu
let continuousMovement = null;

// Flag pour la synchronisation initiale (reconnexion à une session en cours)
let initialSyncDone = false;

// Bannière rapport de résilience config (Chantier A, Task 7).
// Un seul poll au chargement de /api/health/config_status/ : affiche data.message
// sauf si status=unchanged ou message vide. is-error pour corruption_no_backup.
async function refreshConfigBanner() {
    try {
        const resp = await fetch('/api/health/config_status/');
        if (!resp.ok) return;
        const data = await resp.json();
        const banner = document.getElementById('config-banner');
        const msg = document.getElementById('config-banner-msg');
        if (!banner || !msg) return;
        if (data.status === 'unchanged' || !data.message) {
            banner.style.display = 'none';
            return;
        }
        // Signature de l'événement : permet de mémoriser un « fermé » et de ne pas
        // re-nagger au rechargement pour le MÊME événement (un nouvel événement,
        // signature différente, réaffiche).
        const sig = [
            data.status,
            (data.added || []).join(','),
            (data.removed || []).join(','),
            data.backup_timestamp || ''
        ].join('|');
        let dismissed = null;
        try { dismissed = localStorage.getItem('configBannerDismissed'); } catch (e) { /* */ }
        if (dismissed === sig) {
            banner.style.display = 'none';
            return;
        }
        msg.textContent = data.message;
        banner.classList.toggle('is-error', data.status === 'corruption_no_backup');
        banner.style.display = 'flex';
        // La bannière s'affiche après le fetch (post-peinture) : son insertion en
        // haut, avec le header sticky + le scroll-anchoring du navigateur, peut la
        // laisser cachée derrière le header. On ramène la vue en haut pour la
        // rendre visible (cas non-unchanged uniquement, donc sans gêne en nominal).
        window.scrollTo({ top: 0 });
        // Bouton × : ferme et mémorise la signature (fermable pour tous les cas).
        const closeBtn = document.getElementById('config-banner-close');
        if (closeBtn) {
            closeBtn.onclick = () => {
                try { localStorage.setItem('configBannerDismissed', sig); } catch (e) { /* */ }
                banner.style.display = 'none';
            };
        }
    } catch (e) { /* silencieux */ }
}

// Bandeau contrôle du matériel (27/11) : filet après une mise à jour du système du Pi.
// Vérifié au chargement ; en panne, revérifié toutes les 30 s (un démon encore en
// démarrage ne laisse pas un faux rouge). Panne = rouge non fermable ; changement du
// système sans panne = orange, fermable pour cet événement.
let hardwareBannerLogged = '';
async function refreshHardwareBanner() {
    let data;
    try {
        const resp = await fetch('/api/health/hardware_check/');
        data = await resp.json();
    } catch (e) {
        // Réseau ou Django en redémarrage : réessayer, sinon le contrôle ne
        // s'afficherait plus jamais sur cette page (audit m4).
        setTimeout(refreshHardwareBanner, 30000);
        return;
    }
    const banner = document.getElementById('hardware-banner');
    const msg = document.getElementById('hardware-banner-msg');
    const closeBtn = document.getElementById('hardware-banner-close');
    if (!banner || !msg) return;

    if (data.message && data.message !== hardwareBannerLogged) {
        hardwareBannerLogged = data.message;
        log(data.message, data.etat === 'panne' ? 'error' : 'warning');
    }
    // Remonter en haut à l'apparition seulement : toutes les 30 s, cela
    // arrachait la page pendant un diagnostic (audit m4).
    const afficher = () => {
        const dejaVisible = banner.style.display === 'flex';
        banner.style.display = 'flex';
        if (!dejaVisible) window.scrollTo({ top: 0 });
    };
    if (data.etat === 'panne' || data.etat === 'erreur') {
        // « erreur » : le contrôle lui-même a échoué, ce n'est pas « tout va bien ».
        msg.textContent = data.message;
        banner.classList.toggle('is-error', data.etat === 'panne');
        if (closeBtn) closeBtn.style.display = 'none';
        afficher();
        setTimeout(refreshHardwareBanner, 30000);
        return;
    }
    if (data.etat === 'changement') {
        let dismissed = null;
        try { dismissed = localStorage.getItem('hardwareBannerDismissed'); } catch (e) { /* */ }
        if (dismissed !== data.evenement_id) {
            msg.textContent = data.message;
            banner.classList.remove('is-error');
            if (closeBtn) {
                closeBtn.style.display = '';
                closeBtn.onclick = () => {
                    try { localStorage.setItem('hardwareBannerDismissed', data.evenement_id); } catch (e) { /* */ }
                    banner.style.display = 'none';
                };
            }
            afficher();
            return;
        }
    }
    banner.style.display = 'none';
}

// Initialisation
document.addEventListener('DOMContentLoaded', () => {
    try {
        initElements();
        initEventListeners();
        watchModalFocus();
        initCompass();
        startPolling();
        refreshConfigBanner();
        refreshHardwareBanner();
        log('Interface initialisée');
    } catch (e) {
        console.error('Erreur initialisation:', e);
    }
});

function initElements() {
    elements.statusDot = elements.serviceStatus.querySelector('.status-dot');
    elements.statusText = elements.serviceStatus.querySelector('.status-text');
}

function initEventListeners() {
    // Recherche objet
    elements.btnSearch.addEventListener('click', searchObject);
    elements.btnAsiair.addEventListener('click', importAsiair);
    elements.objectName.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') searchObject();
    });

    // Suivi
    // Shift+clic = démarrer sans GOTO (position actuelle conservée)
    elements.btnStartTracking.addEventListener('click', (e) => {
        startTracking(e.shiftKey);
    });
    elements.btnStopTracking.addEventListener('click', stopTracking);

    // Contrôle manuel
    elements.btnJogCCW10.addEventListener('click', () => jog(-10));
    elements.btnJogCCW1.addEventListener('click', () => jog(-1));
    elements.btnStop.addEventListener('click', stopMotor);
    elements.btnGotoStop.addEventListener('click', stopMotor);
    elements.btnJogCW1.addEventListener('click', () => jog(1));
    elements.btnJogCW10.addEventListener('click', () => jog(10));
    elements.btnGoto.addEventListener('click', gotoPosition);
    elements.gotoAngle.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') gotoPosition();
    });

    // Boutons mouvement continu (toggle)
    if (elements.btnContCCW) {
        elements.btnContCCW.addEventListener('click', () => toggleContinuous('ccw'));
    }
    if (elements.btnContCW) {
        elements.btnContCW.addEventListener('click', () => toggleContinuous('cw'));
    }

    // Cimier (v6.0 Phase 1) — pilotage Pico W via Shelly
    if (elements.btnCimierOpen) {
        elements.btnCimierOpen.addEventListener('click', () => sendCimierAction('open'));
    }
    if (elements.btnCimierClose) {
        // Phase 2 sub-plan 01 : intercept conditionnel — modale de confirmation
        // si tracking actif, sinon action immédiate (anti clic-fantôme NGC 3675).
        elements.btnCimierClose.addEventListener('click', confirmCimierClose);
    }
    if (elements.btnCimierStop) {
        elements.btnCimierStop.addEventListener('click', () => sendCimierAction('stop'));
    }

    // Cimier close confirmation modal — handlers Cancel/Confirm (v6.0 Phase 2 sub-plan 01).
    if (elements.btnCimierCloseCancel) {
        elements.btnCimierCloseCancel.addEventListener('click', closeCimierCloseConfirmModal);
    }
    if (elements.btnCimierCloseConfirm) {
        elements.btnCimierCloseConfirm.addEventListener('click', async () => {
            // Double-garde côté code en plus du :disabled du template.
            if (Alpine.store('dashboard').cimierCloseConfirmCountdown > 0) return;
            closeCimierCloseConfirmModal();
            // v6.3.2 fix : la modale promet d'interrompre la session — on
            // doit donc stopper le tracking avant de fermer le cimier.
            // confirmCimierClose ne s'affiche que si tracking actif (cf.
            // ligne 837), donc trackingActive=true à ce point.
            // await : sans lui, le close partait avant que le stop tracking
            // soit enregistré côté backend (race condition).
            await stopTracking();
            sendCimierAction('close');
        });
    }

    // Extinction du Pi (6.29.0)
    if (elements.btnShutdown) {
        elements.btnShutdown.addEventListener('click', openShutdownModal);
        elements.btnShutdownCancel.addEventListener('click', () => {
            Alpine.store('dashboard').shutdownVisible = false;
        });
        elements.btnShutdownConfirm.addEventListener('click', confirmShutdown);
    }

    // Bouton Parking session (v6.0 Phase 4 sub-plan 04-02) — séquence
    // tracking_stop + GOTO 45° + close cimier. Modale conditionnelle si tracking actif.
    if (elements.btnCimierParking) {
        elements.btnCimierParking.addEventListener('click', triggerParkingSession);
    }
    if (elements.btnParkingCancel) {
        elements.btnParkingCancel.addEventListener('click', closeParkingConfirmModal);
    }
    if (elements.btnParkingConfirm) {
        elements.btnParkingConfirm.addEventListener('click', () => {
            if (Alpine.store('dashboard').parkingConfirmCountdown > 0) return;
            closeParkingConfirmModal();
            executeParkingSession();
        });
    }

    // Hydratation initiale du sélecteur mode auto + countdown depuis l'API
    // (avant le 1er pollCimierStatus qui n'arrive qu'à T+1s).
    fetchAutomationState();
}

// =========================================================================
// API Calls
// =========================================================================

async function apiCall(endpoint, method = 'GET', data = null) {
    const options = {
        method,
        headers: {
            'Content-Type': 'application/json',
        }
    };

    if (data) {
        options.body = JSON.stringify(data);
    }

    try {
        const response = await fetch(`${API_BASE}${endpoint}`, options);
        let payload;
        try {
            payload = await response.json();
        } catch (parseError) {
            // Réponse non-JSON (ex. page HTML 502 pendant un restart Django).
            console.error(`API Error: ${endpoint}`, `HTTP ${response.status} non-JSON`);
            return { error: `HTTP ${response.status}` };
        }
        // Statut HTTP d'erreur : garantit que les consommateurs qui testent
        // result.error le voient, sans écraser un body d'erreur déjà détaillé.
        if (!response.ok && payload && payload.error === undefined) {
            payload.error = `HTTP ${response.status}`;
        }
        return payload;
    } catch (error) {
        console.error(`API Error: ${endpoint}`, error);
        return { error: error.message };
    }
}

async function fetchStatus() {
    const [motorStatus, encoderStatus] = await Promise.all([
        apiCall('/api/hardware/status/'),
        apiCall('/api/hardware/encoder/')
    ]);

    return { motor: motorStatus, encoder: encoderStatus };
}

// v6.4 Phase 3 Plan 02 — POST /api/hardware/calibrate/ (202 Accepted attendu).
// Mise à jour optimiste du store : passage en running localement, le polling
// /status/ confirmera dans la seconde.
async function requestCalibration() {
    const store = Alpine.store('dashboard');
    if (store.calibrationRequestInFlight) return;
    if (store.calibration?.status === 'running') return;
    store.calibrationRequestInFlight = true;
    store.calibration = { ...store.calibration, status: 'running', error_msg: null };
    log('Calibration manuelle demandée…', 'info');
    try {
        const response = await fetch('/api/hardware/calibrate/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        if (!response.ok) {
            const txt = await response.text();
            log(`Erreur calibration : ${response.status} ${txt}`, 'error');
            store.calibration = { ...store.calibration, status: 'unknown',
                                   error_msg: `HTTP ${response.status}` };
        } else {
            log('Calibration acceptée (202) — en cours…', 'success');
        }
    } catch (err) {
        log(`Erreur réseau calibration : ${err.message}`, 'error');
        store.calibration = { ...store.calibration, status: 'unknown',
                               error_msg: err.message };
    } finally {
        store.calibrationRequestInFlight = false;
    }
}
window.requestCalibration = requestCalibration;

// v6.20 — calibration forcée : l'opérateur certifie que la coupole est à 45°
// (placée à vue, caméra) quand le microswitch ne détecte plus. Aucun mouvement.
async function requestForcedCalibration() {
    const store = Alpine.store('dashboard');
    store.forceCalibConfirmVisible = false;
    if (store.calibrationRequestInFlight) return;
    store.calibrationRequestInFlight = true;
    state.forcedCalibrationPending = true;
    log('Calibration forcée à 45° demandée…', 'info');
    try {
        const response = await fetch('/api/hardware/calibrate/force/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        if (!response.ok) {
            const txt = await response.text();
            log(`Erreur calibration forcée : ${response.status} ${txt}`, 'error');
            state.forcedCalibrationPending = false;
        }
    } catch (err) {
        log(`Erreur réseau calibration forcée : ${err.message}`, 'error');
        state.forcedCalibrationPending = false;
    } finally {
        store.calibrationRequestInFlight = false;
    }
}
window.requestForcedCalibration = requestForcedCalibration;

// =========================================================================
// Actions
// =========================================================================

async function searchObject() {
    const name = elements.objectName.value.trim();
    if (!name) {
        log('Entrez un nom d\'objet', 'warning');
        return;
    }

    state.searchedCoords = null;  // une recherche catalogue remplace une saisie manuelle
    log(`Recherche de ${name}...`);
    const result = await apiCall(`/api/tracking/search/?q=${encodeURIComponent(name)}`);

    if (result.error) {
        log(`Objet "${name}" introuvable`, 'error');
        elements.btnStartTracking.disabled = true;
        state.searchedObject = null;
        state.selected = null;
        setMeridianFromApi(null);
        renderTrackingCard();
    } else {
        // AD/Déc JNow, comme l'ASIAIR, affichées dans le cartouche Suivi (6.38.1) ;
        // le suivi utilise ra_deg/dec_deg J2000.
        elements.btnStartTracking.disabled = false;
        state.searchedObject = result.nom || name;
        state.selected = { name: state.searchedObject, ra: result.ra_jnow, dec: result.dec_jnow };
        renderTrackingCard();
        rememberSelection(state.searchedObject, result.ra_deg, result.dec_deg);
        log(`Trouvé: ${state.searchedObject}`, 'success');

        // Afficher le cartouche méridien dès la recherche
        setMeridianFromApi(result.meridian_seconds, result.meridian_time);

        // Effet clignotement vert du bouton pendant 5 secondes
        flashButtonSuccess(elements.btnStartTracking, 5000);

        // Focus sur le bouton pour lancer le suivi avec ENTER
        elements.btnStartTracking.focus();
    }
}

// Saisie manuelle AD/Déc J2000 (v6.17) — même effet qu'une recherche réussie.
// Nom : celui tapé dans la fenêtre, sinon l'objet le plus proche retrouvé par le
// serveur (6.41.2, comme l'ASIAIR), sinon les coordonnées.
async function applyManualCoords(typedName, coordsName, raDeg, decDeg) {
    const result = await apiCall(
        `/api/tracking/coords/?ra_deg=${raDeg}&dec_deg=${decDeg}`
    );

    if (result.error) {
        log(`Coordonnées refusées : ${result.error}`, 'error');
        return;
    }
    const name = typedName || result.nom || coordsName;
    armCoords(name, raDeg, decDeg, result);
    const found = !typedName && result.nom
        ? ` (${result.nom_source}, à ${Math.round(result.nom_ecart_arcmin)}′ des coordonnées)`
        : '';
    log(`Coordonnées saisies : ${name}${found}`, 'success');
}

// Import de l'AD/Déc pointée par la monture via l'ASIAIR (20/10/2026) — même
// effet que la saisie manuelle. Nom : ce qui est tapé dans le champ objet et
// n'a pas été trouvé (cible faible), sinon l'objet le plus proche retrouvé par
// le serveur (6.40.0), sinon les coordonnées.
async function importAsiair() {
    elements.btnAsiair.disabled = true;
    log('Lecture ASIAIR...');
    try {
        const result = await apiCall('/api/tracking/asiair/');
        if (result.error) {
            log(`ASIAIR : ${result.error}`, 'error');
            return;
        }
        const typed = elements.objectName.value.trim();
        const typedName = typed && typed !== state.searchedObject && typed !== state.lastObjectName
            ? typed
            : null;
        const name = typedName
            || result.nom
            || `ASIAIR RA ${formatHMS(result.ra_jnow, 1)} DEC ${formatDMS(result.dec_jnow)}`;
        armCoords(name, result.ra_deg, result.dec_deg, result);
        const found = !typedName && result.nom
            ? ` (${result.nom_source}, à ${Math.round(result.nom_ecart_arcmin)}′ de la monture)`
            : '';
        log(`Coordonnées ASIAIR importées : ${name}${found}`, 'success');
    } finally {
        elements.btnAsiair.disabled = false;
    }
}

// Affiche des coordonnées validées par l'API (avec infos méridien) et arme
// « Démarrer le suivi », comme une recherche réussie. AD/Déc JNow dans le
// cartouche Suivi (6.38.1) ; raDeg/decDeg (J2000) partent au suivi.
function armCoords(name, raDeg, decDeg, result) {
    elements.objectName.value = name;
    elements.btnStartTracking.disabled = false;
    state.searchedObject = name;
    state.searchedCoords = { ra_deg: raDeg, dec_deg: decDeg };
    state.selected = { name, ra: result.ra_jnow, dec: result.dec_jnow };
    renderTrackingCard();
    rememberSelection(name, raDeg, decDeg);

    setMeridianFromApi(result.meridian_seconds, result.meridian_time);
    flashButtonSuccess(elements.btnStartTracking, 5000);
    elements.btnStartTracking.focus();
}

// Objet choisi gardé côté serveur pour l'onglet « Planification » (6.41.0) :
// AD/Déc J2000. Sans conséquence si l'onglet n'est pas utilisé.
function rememberSelection(name, raDeg, decDeg) {
    if (raDeg == null || decDeg == null) return;
    apiCall('/api/planning/selection/', 'POST', { nom: name, ra_deg: raDeg, dec_deg: decDeg });
}

// Effet de clignotement vert sur un bouton
function flashButtonSuccess(button, duration = 5000) {
    if (!button) {
        console.warn('flashButtonSuccess: bouton non trouvé');
        return;
    }

    console.log('flashButtonSuccess: démarrage animation sur', button.id);
    button.classList.add('flash-success');

    setTimeout(() => {
        button.classList.remove('flash-success');
        console.log('flashButtonSuccess: fin animation');
    }, duration);
}

async function startTracking(skipGoto = false) {
    const name = state.searchedObject || elements.objectName.value.trim();
    if (!name) {
        log('Aucun objet sélectionné', 'warning');
        return;
    }
    state.lastObjectName = name;

    // Cascade auto cimier (v6.0 Phase 2 sub-plan 01) — ouvre le cimier si fermé,
    // attend state="open" (timeout 30 s). Abort propre sur cycle/cooldown/error.
    const cimierReady = await ensureCimierOpenForTracking();
    if (!cimierReady) return;

    if (skipGoto) {
        log(`Démarrage du suivi de ${name} (position actuelle conservée)...`);
    } else {
        log(`Démarrage du suivi de ${name}...`);
    }

    const result = await apiCall('/api/tracking/start/', 'POST', {
        object: name,
        skip_goto: skipGoto,
        ...(state.searchedCoords || {})
    });

    if (result.error) {
        log(`Erreur: ${result.error}`, 'error');
    } else {
        log(`Suivi de ${name} démarré`, 'success');
        elements.btnStartTracking.disabled = true;
        elements.btnStopTracking.disabled = false;
    }
}

async function stopTracking() {
    log('Arrêt du suivi...');
    const result = await apiCall('/api/tracking/stop/', 'POST');

    if (result.error) {
        log(`Erreur: ${result.error}`, 'error');
    } else {
        log('Suivi arrêté', 'success');
        elements.btnStartTracking.disabled = false;
        elements.btnStopTracking.disabled = true;
        state.searchedObject = null;
        state.searchedCoords = null;
        state.selected = null;
        renderTrackingCard();
        setMeridianFromApi(null);

        // Fermer la modal GOTO si ouverte
        hideGotoModal();
    }
}

async function jog(delta) {
    log(`Rotation ${delta > 0 ? '+' : ''}${delta}°...`);
    const result = await apiCall('/api/hardware/jog/', 'POST', { delta });

    if (result.error) {
        log(`Erreur: ${result.error}`, 'error');
    }
}

async function stopMotor() {
    log('STOP!', 'warning');
    await apiCall('/api/hardware/stop/', 'POST');
    // Arrêter aussi le mouvement continu
    stopContinuousMovement();
    // Fermer la modal GOTO si ouverte
    hideGotoModal();
}

// Mouvement continu (toggle)
async function toggleContinuous(direction) {
    // Si même direction et déjà actif, arrêter
    if (continuousMovement === direction) {
        await stopContinuousMovement();
        return;
    }

    // Arrêter l'autre direction si active
    await stopContinuousMovement();

    // Démarrer le mouvement continu
    continuousMovement = direction;
    const btn = direction === 'ccw' ? elements.btnContCCW : elements.btnContCW;
    if (btn) btn.classList.add('active');

    log(`Mouvement continu ${direction.toUpperCase()} démarré`, 'info');
    await apiCall('/api/hardware/continuous/', 'POST', { direction });
}

async function stopContinuousMovement() {
    if (continuousMovement) {
        log(`Mouvement continu arrêté`, 'info');
        continuousMovement = null;
        // Envoyer commande STOP au backend
        await apiCall('/api/hardware/stop/', 'POST');
    }
    // Désactiver les boutons
    if (elements.btnContCCW) elements.btnContCCW.classList.remove('active');
    if (elements.btnContCW) elements.btnContCW.classList.remove('active');
}

async function gotoPosition() {
    const angle = parseFloat(elements.gotoAngle.value);
    if (isNaN(angle) || angle < 0 || angle > 360) {
        log('Angle invalide (0-360)', 'warning');
        return;
    }

    log(`GOTO ${angle}°...`);
    const result = await apiCall('/api/hardware/goto/', 'POST', { angle });

    if (result.error) {
        log(`Erreur: ${result.error}`, 'error');
    }
}

// =========================================================================
// GOTO Modal Management
// =========================================================================

function showGotoModal(objectName, startPos, targetPos, currentPos, delta) {

    // Mémoriser la position de départ et le timestamp pour le calcul de position estimée
    gotoStartPosition = startPos;

    // Mettre à jour le contenu
    if (elements.gotoModalObjectName) {
        elements.gotoModalObjectName.textContent = objectName || '--';
    }

    // Affichage des positions : toujours dans l'ordre de lecture naturel
    // - Horaire (CW) : Départ >>> Cible (gauche vers droite)
    // - Anti-horaire (CCW) : Cible <<< Départ (les chevrons pointent vers la cible à gauche)
    const labelLeft = document.getElementById('goto-label-left');
    const labelRight = document.getElementById('goto-label-right');

    if (delta >= 0) {
        // Sens horaire : départ à gauche, cible à droite
        if (elements.gotoModalStart) {
            elements.gotoModalStart.textContent = `${startPos.toFixed(1)}°`;
        }
        if (elements.gotoModalTarget) {
            elements.gotoModalTarget.textContent = `${targetPos.toFixed(1)}°`;
        }
        if (labelLeft) labelLeft.textContent = 'Départ';
        if (labelRight) labelRight.textContent = 'Cible';
    } else {
        // Sens anti-horaire : cible à gauche, départ à droite
        // Pour que l'affichage soit "45° <<< 175°" au lieu de "175° <<< 45°"
        if (elements.gotoModalStart) {
            elements.gotoModalStart.textContent = `${targetPos.toFixed(1)}°`;
        }
        if (elements.gotoModalTarget) {
            elements.gotoModalTarget.textContent = `${startPos.toFixed(1)}°`;
        }
        if (labelLeft) labelLeft.textContent = 'Cible';
        if (labelRight) labelRight.textContent = 'Départ';
    }

    if (elements.gotoModalDelta) {
        const deltaStr = delta >= 0 ? `+${delta.toFixed(1)}°` : `${delta.toFixed(1)}°`;
        elements.gotoModalDelta.textContent = deltaStr;
    }

    // Configurer la direction des chevrons
    updateGotoChevrons(delta);

    // Mettre à jour la position actuelle
    updateGotoModalPosition(currentPos, startPos, targetPos, delta);

    // Afficher la modal via Alpine.js store
    Alpine.store('dashboard').gotoModalVisible = true;
    gotoModalVisible = true;
}

// =========================================================================
// Modales au clavier (accès à distance) : Échap déclenche l'annulation
// ([data-modal-cancel] : STOP pour le GOTO), Tab reste dans la modale,
// le focus revient à l'élément d'origine à la fermeture.
// =========================================================================

const MODAL_FOCUSABLE = 'button:not([disabled]), input:not([disabled]), select:not([disabled]), a[href]';
let modalReturnFocus = null;

function visibleModal() {
    return [...document.querySelectorAll('[role="dialog"][aria-modal="true"]')]
        .find((m) => getComputedStyle(m).display !== 'none');
}

function watchModalFocus() {
    const observer = new MutationObserver(() => {
        const modal = visibleModal();
        if (modal && !modal.contains(document.activeElement)) {
            modalReturnFocus = document.activeElement;
            (modal.querySelector('[data-modal-cancel]') || modal.querySelector(MODAL_FOCUSABLE))?.focus();
        } else if (!modal && modalReturnFocus) {
            modalReturnFocus.focus();
            modalReturnFocus = null;
        }
    });
    document.querySelectorAll('[role="dialog"][aria-modal="true"]').forEach((m) => {
        observer.observe(m, { attributes: true, attributeFilter: ['style'] });
    });

    document.addEventListener('keydown', (event) => {
        const modal = visibleModal();
        if (!modal) return;
        if (event.key === 'Escape') {
            const cancel = modal.querySelector('[data-modal-cancel]');
            if (cancel) {
                event.preventDefault();
                cancel.click();
            }
        } else if (event.key === 'Tab') {
            const items = [...modal.querySelectorAll(MODAL_FOCUSABLE)]
                .filter((el) => el.offsetWidth || el.offsetHeight);
            if (!items.length) return;
            const first = items[0];
            const last = items[items.length - 1];
            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
                event.preventDefault();
                first.focus();
            }
        }
    });
}

function hideGotoModal() {
    Alpine.store('dashboard').gotoModalVisible = false;
    gotoModalVisible = false;
    gotoStartPosition = null;
}

function updateGotoChevrons(delta) {
    if (!elements.gotoChevrons) return;

    // Supprimer les classes de direction précédentes
    elements.gotoChevrons.classList.remove('direction-cw', 'direction-ccw');

    // Mettre à jour le contenu des chevrons selon la direction
    if (delta >= 0) {
        // Sens horaire (CW) : ›››
        elements.gotoChevrons.innerHTML = '<span class="chevron">›</span><span class="chevron">›</span><span class="chevron">›</span>';
        elements.gotoChevrons.classList.add('direction-cw');
    } else {
        // Sens anti-horaire (CCW) : ‹‹‹
        elements.gotoChevrons.innerHTML = '<span class="chevron">‹</span><span class="chevron">‹</span><span class="chevron">‹</span>';
        elements.gotoChevrons.classList.add('direction-ccw');
    }
}

function updateGotoModalPosition(currentPos, startPos, targetPos, backendDelta) {
    if (!elements.gotoModalCurrentPos) return;

    // Mettre à jour la position actuelle
    elements.gotoModalCurrentPos.textContent = `${currentPos.toFixed(1)}°`;

    // Sens du mouvement : celui du backend fait foi (à 180° pile, le plus court
    // chemin recalculé ici peut partir dans l'autre sens, audit m4). À défaut,
    // chemin le plus court.
    let delta = Number.isFinite(backendDelta) ? backendDelta : targetPos - startPos;
    if (!Number.isFinite(backendDelta)) {
        if (delta > 180) delta -= 360;
        else if (delta < -180) delta += 360;
    }
    const totalDistance = Math.abs(delta);

    // Chemin parcouru dans le sens du GOTO, dans [0, 360[. Au-delà de la cible,
    // la moitié de l'arc restant est un dépassement (barre pleine), l'autre
    // moitié un léger recul au départ (barre vide).
    const mod360 = (x) => ((x % 360) + 360) % 360;
    const parcouru = delta >= 0 ? mod360(currentPos - startPos) : mod360(startPos - currentPos);
    const recul = parcouru > totalDistance + (360 - totalDistance) / 2;
    const traveled = recul ? 0 : Math.min(totalDistance, parcouru);

    // Distance nulle : déjà arrivé (au lieu de NaN %).
    const progress = totalDistance === 0 ? 100 : (traveled / totalDistance) * 100;

    if (elements.gotoProgressFill) {
        elements.gotoProgressFill.style.width = `${progress}%`;
    }
    if (elements.gotoProgressText) {
        elements.gotoProgressText.textContent = `${Math.round(progress)}%`;
    }
}

// =========================================================================
// Polling & Updates
// =========================================================================

function startPolling() {
    updateStatus();
    pollCimierStatus();
    setInterval(updateStatus, POLL_INTERVAL);
    setInterval(pollCimierStatus, POLL_INTERVAL);
    // Tick local 1s pour décrémenter le countdown automation (v6.0 Phase 4 sub-plan 04-02).
    // Indépendant du polling /status/ pour fluidité visuelle (sinon countdown saute par seconds).
    setInterval(recomputeAutomationCountdown, 1000);
    // Tick local 1s pour décrémenter le countdown cartouche méridien (v6.3.1).
    // Indépendant du polling /status/ : reste vivant après tracking arrêté.
    setInterval(recomputeMeridianCartouche, 1000);
    // Re-hydratation périodique du sélecteur mode depuis /api/cimier/automation/
    // (au cas où le mode est changé depuis un autre onglet/device).
    setInterval(fetchAutomationState, 30_000);
}

// =========================================================================
// Cimier — pilotage cycle ouverture/fermeture (v6.0 Phase 1)
// =========================================================================

// Étiquettes humaines pour les états/phases publiés par cimier_service.
const CIMIER_STATE_LABELS = {
    open: 'Ouvert',
    closed: 'Fermé',
    cycle: 'Cycle en cours',
    cooldown: 'Anti-rebond',
    error: 'Erreur',
    idle: 'Inactif',
    disabled: 'Désactivé',
    unknown: 'Inconnu'
};

const CIMIER_PHASE_LABELS = {
    idle: 'idle',
    power_on: 'Mise sous tension',
    boot_poll: 'Démarrage Pico',
    push_config: 'Config push',
    command_pico: 'Commande Pico',
    cycle_poll: 'Cycle moteur',
    power_off: 'Coupure',
    cooldown: 'Anti-rebond'
};

// Texte d'une erreur cimier : libellé clair si connu, sinon le code brut.
function cimierErrorText(code) {
    if (code === 'cimier_stalled') {
        return 'Bloqué : le moteur tourne mais le cimier n\'a pas quitté sa butée';
    }
    return `Erreur : ${code}`;
}

// Heure d'une alerte cimier ; la date est ajoutée si ce n'est pas aujourd'hui.
function cimierAlertTime(iso) {
    const d = new Date(iso);
    if (!Number.isFinite(d.getTime())) return '';
    const time = d.toLocaleTimeString('fr-FR', { hour12: false });
    if (d.toDateString() === new Date().toDateString()) return time;
    return `${d.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' })} ${time}`;
}

async function acknowledgeCimierAlert() {
    const result = await apiCall('/api/cimier/alert/ack/', 'POST');
    if (result && !result.error) {
        Alpine.store('dashboard').cimierAlert = null;
    }
}
window.acknowledgeCimierAlert = acknowledgeCimierAlert;

// Seuils de vivacité du cimier_service (fraîcheur de status.last_update).
const CIMIER_STALE_MS = 90_000;   // service considéré arrêté (lock boutons, skip parking)
const CIMIER_SILENT_MS = 60_000;  // cascade ouverture tracking bypassée

// True si le status cimier est absent/illisible/trop vieux.
function isCimierStale(lastUpdate, thresholdMs = CIMIER_STALE_MS) {
    return !lastUpdate ||
        !Number.isFinite(Date.parse(lastUpdate)) ||
        (Date.now() - Date.parse(lastUpdate)) > thresholdMs;
}

// Grise/réactive Ouvrir+Fermer pendant un cycle (pattern v5.12.1).
// STOP reste TOUJOURS actif (sécurité — interrompt le cycle en cours).
function setCimierControlsDisabled(disabled) {
    if (elements.btnCimierOpen) elements.btnCimierOpen.disabled = disabled;
    if (elements.btnCimierClose) elements.btnCimierClose.disabled = disabled;
}

async function pollCimierStatus() {
    const status = await apiCall('/api/cimier/status/');
    const store = Alpine.store('dashboard');

    // Couvre : réponse absente, erreur sans state, et state null/non-string
    // (un payload partiel ferait TypeError sur .toLowerCase() plus bas).
    if (!status || typeof status.state !== 'string') {
        // Service Django KO complet — on reset à null sans spammer les logs.
        store.cimier = null;
        setCimierControlsDisabled(true);
        if (elements.cimierDetail) elements.cimierDetail.textContent = '';
        return;
    }

    // Détection changement d'état cimier pour timeline (avant assignation).
    const prevState = store.cimier?.state;
    if (prevState && prevState !== status.state) {
        const from = (CIMIER_STATE_LABELS[prevState] || prevState).toLowerCase();
        const to = (CIMIER_STATE_LABELS[status.state] || status.state).toLowerCase();
        const level = status.state === 'error' ? 'ERROR' : 'INFO';
        // L'erreur ne reste que post_off_quiet_s dans le panneau : la raison
        // doit survivre dans la timeline (nuit du 06/11/2026).
        const reason = status.state === 'error' && status.error_message
            ? ` — ${cimierErrorText(status.error_message)}`
            : '';
        pushCimierTimeline(level, `Cimier : ${from} → ${to}${reason}`);
    }
    // Erreur gardée sur disque par le service jusqu'à acquittement (demande
    // Serge, 07/11) : visible même si le dashboard était éteint à ce moment.
    const alert = status.alert;
    store.cimierAlert = alert ? {
        text: cimierErrorText(alert.error_message),
        firstLabel: cimierAlertTime(alert.first_at),
        lastLabel: cimierAlertTime(alert.last_at),
        count: alert.count || 1,
    } : null;

    // Transitions du capteur de pluie → timeline. Comparé avant assignation,
    // comme l'état cimier juste au-dessus.
    const prevRain = store.cimier?.rain?.state;
    const nextRain = status.rain?.state;
    if (prevRain && nextRain && prevRain !== nextRain) {
        if (nextRain === 'wet') {
            pushCimierTimeline('WARNING', 'Capteur de pluie : PLUIE détectée');
        } else if (nextRain === 'unreachable') {
            pushCimierTimeline('ERROR', 'Capteur de pluie injoignable — protection aveugle');
        } else {
            pushCimierTimeline('INFO', 'Capteur de pluie : retour au sec');
        }
    }
    // Verrou anti-réouverture posé par une fermeture pluie.
    if (!store.cimier?.rain?.latched && status.rain?.latched) {
        pushCimierTimeline('WARNING', 'Fermeture pluie — réouverture auto verrouillée');
    }

    store.cimier = status;

    // Hydratation des `next_*_at` depuis le status (calculés par le scheduler
    // du service, donc seul le status fait foi) — UNIQUEMENT si le service
    // n'est pas stale (sinon on conserve les valeurs venues du fallback Django
    // via fetchAutomationState, qui sont calculées on-demand).
    // NOTE : on n'hydrate **plus** `automationMode` depuis status — il est
    // désormais piloté uniquement par `fetchAutomationState()` qui interroge
    // `/api/cimier/automation/` (source vérité = data/config.json côté backend
    // depuis fix smoke 2026-05-02).
    const statusStale = isCimierStale(status?.last_update);
    if (!statusStale) {
        // Service vivant : ses calculs prennent priorité.
        store.automationNextOpenAt = status.next_open_at || null;
        store.automationNextCloseAt = status.next_close_at || null;
    }
    // Si stale (typiquement dev avec cimier.enabled=false), on ne touche PAS
    // automationNextOpenAt/CloseAt — laisse le fallback Django (fetchAutomationState
    // toutes les 30s) hydrater ces valeurs.
    // Recalcule immédiatement le countdown sans attendre le tick 1s.
    recomputeAutomationCountdown();

    // Disable Ouvrir/Fermer pendant cycle/cooldown/disabled/unknown.
    const lockedStates = ['cycle', 'cooldown', 'disabled', 'unknown'];
    setCimierControlsDisabled(lockedStates.includes(status.state));

    // Ligne détail (v6.11.1) : seulement erreur ou stabilisation en cours —
    // l'état OUVERT/FERMÉ est désormais porté sans ambiguïté par le badge.
    // (« Pico : … » retiré : champ mort en V3 ; « Dernière action » retiré :
    // redondant avec le badge et source de confusion signalée terrain.)
    if (elements.cimierDetail) {
        const parts = [];
        if (status.state === 'error' && status.error_message) {
            parts.push(cimierErrorText(status.error_message));
        } else if (status.remaining_quiet_s !== undefined && status.remaining_quiet_s > 0) {
            parts.push(`Stabilisation ${status.remaining_quiet_s.toFixed(0)} s`);
        }
        elements.cimierDetail.textContent = parts.join('  •  ');
    }
}

async function sendCimierAction(action) {
    const labels = { open: 'Ouverture', close: 'Fermeture', stop: 'Arrêt cycle' };

    // Détection cimier service inactif (status stale > 90 s) : la commande sera
    // écrite dans /dev/shm/cimier_command.json mais jamais consommée. On émet
    // un message timeline clair pour éviter à l'utilisateur de se demander
    // pourquoi ÉTAT/PHASE ne changent pas.
    const cimier = Alpine.store('dashboard').cimier;
    const cimierStale = isCimierStale(cimier?.last_update);

    log(`Cimier : ${labels[action]} demandée`, 'info');
    if (cimierStale) {
        pushCimierTimeline('INFO', `${labels[action]} demandée (service inactif — commande non exécutée)`);
    } else {
        pushCimierTimeline('INFO', `${labels[action]} demandée`);
    }
    const result = await apiCall(`/api/cimier/${action}/`, 'POST');
    if (result && result.error) {
        log(`Cimier : échec (${result.error})`, 'error');
        pushCimierTimeline('ERROR', `${labels[action]} échouée : ${result.error}`);
    }
    // Le polling 1s rafraîchit l'état affiché ; pas besoin de poll immédiat.
}

// Extinction du Pi (6.29.0) : le serveur dit si la session est rangée (suivi
// arrêté, cimier fermé) ; sinon la fenêtre affiche la raison du refus.
async function openShutdownModal() {
    const store = Alpine.store('dashboard');
    store.shutdownPhase = 'check';
    store.shutdownMessage = '';
    store.shutdownVisible = true;
    const result = await apiCall('/api/health/shutdown/');
    if (result.error) {
        store.shutdownPhase = 'error';
        store.shutdownMessage = `Impossible de vérifier l'état : ${result.error}`;
    } else if (result.allowed) {
        store.shutdownPhase = 'confirm';
    } else {
        store.shutdownPhase = 'refused';
        store.shutdownMessage = result.reason;
    }
}

async function confirmShutdown() {
    const store = Alpine.store('dashboard');
    store.shutdownPhase = 'sending';
    const result = await apiCall('/api/health/shutdown/', 'POST');
    if (result.success) {
        store.shutdownPhase = 'done';
        log('Extinction du Pi en cours', 'warning');
    } else {
        store.shutdownPhase = 'error';
        store.shutdownMessage = result.error || 'Erreur inconnue';
    }
}

// Ferme la modale de confirmation et nettoie le compteur (v6.0 Phase 2 sub-plan 01).
function closeCimierCloseConfirmModal() {
    const store = Alpine.store('dashboard');
    store.cimierCloseConfirmVisible = false;
    store.cimierCloseConfirmObject = null;
    store.cimierCloseConfirmCountdown = 0;
    if (cimierCloseConfirmInterval) {
        clearInterval(cimierCloseConfirmInterval);
        cimierCloseConfirmInterval = null;
    }
}

// Intercept conditionnel sur Fermer cimier : si tracking actif, ouvrir la modale
// de confirmation avec compteur anti-double-clic 2 s ; sinon, action immédiate
// (pas de friction inutile). v6.0 Phase 2 sub-plan 01 — pattern incident NGC 3675.
function confirmCimierClose() {
    const trackingActive = ['tracking', 'initializing'].includes(state.status)
                           && state.trackingObject;
    if (!trackingActive) {
        sendCimierAction('close');
        return;
    }

    const store = Alpine.store('dashboard');
    store.cimierCloseConfirmObject = state.trackingObject;
    store.cimierCloseConfirmCountdown = 2;
    store.cimierCloseConfirmVisible = true;

    if (cimierCloseConfirmInterval) clearInterval(cimierCloseConfirmInterval);
    cimierCloseConfirmInterval = setInterval(() => {
        const remaining = Alpine.store('dashboard').cimierCloseConfirmCountdown - 1;
        Alpine.store('dashboard').cimierCloseConfirmCountdown = Math.max(0, remaining);
        if (remaining <= 0) {
            clearInterval(cimierCloseConfirmInterval);
            cimierCloseConfirmInterval = null;
        }
    }, 1000);
}

// Cascade auto avant démarrage du tracking — fire-and-forget (v6.3.2).
// Politique : tout état différent de 'open' déclenche une ouverture en
// parallèle (POST /api/cimier/open/), sauf error qui bloque. Le tracking
// lance immédiatement — son GOTO initial coupole (~10-30 s) laisse le
// temps au cimier de cycler en arrière-plan.
async function ensureCimierOpenForTracking() {
    const store = Alpine.store('dashboard');
    const cimier = store.cimier;
    const cimierState = store.displayedCimierState() ?? 'unknown';

    // Service silencieux (status non rafraîchi > CIMIER_SILENT_MS) : tracking direct.
    if (cimier?.last_update) {
        const lastUpdateMs = Date.parse(cimier.last_update);
        if (Number.isFinite(lastUpdateMs) && (Date.now() - lastUpdateMs) > CIMIER_SILENT_MS) {
            log('Cimier Service inactif — tracking lancé sans cascade ouverture cimier', 'info');
            pushCimierTimeline('INFO', 'Cimier service inactif — tracking sans cascade');
            return true;
        }
    }

    // Erreur explicite : bloquant.
    if (cimierState === 'error') {
        const err = cimier?.error_message || 'inconnue';
        log(`Cimier en erreur : ${err}. Tracking annulé.`, 'error');
        return false;
    }

    // Déjà ouvert : pas d'action nécessaire.
    if (cimierState === 'open') return true;

    // Cycle déjà en cours ou cooldown post-cycle : pas de POST (le service
    // est déjà occupé, un POST supplémentaire serait ignoré ou rejeté).
    // État brut : displayedCimierState() traduit 'cycle' en 'opening'/'closing'
    // et 'cooldown' en état des butées (audit M9).
    if (cimier?.state === 'cycle' || cimier?.state === 'cooldown') {
        log(`Cimier ${cimierState} — tracking lancé en parallèle`, 'info');
        return true;
    }

    // Tous les autres états (closed/idle/unknown/disabled/etc.) : déclenche
    // une ouverture par précaution. Fire-and-forget — le tracking lance
    // immédiatement son GOTO initial pendant que le cimier cycle.
    log('Ouverture cimier déclenchée en parallèle du démarrage du suivi…', 'info');
    pushCimierTimeline('INFO', 'Cimier : ouverture déclenchée (parallèle au tracking)');
    apiCall('/api/cimier/open/', 'POST').then((r) => {
        if (r && r.error) {
            log(`Note : échec ouverture cimier en parallèle (${r.error})`, 'warning');
        }
    });
    return true;
}

// =========================================================================
// Cimier — Automatisation lifecycle session (v6.0 Phase 4 sub-plan 04-02)
// =========================================================================

// Push une entrée dans la timeline notifications cimier (FIFO, max 50).
// level ∈ {'INFO','WARNING','ERROR'}.
function pushCimierTimeline(level, message) {
    const store = Alpine.store('dashboard');
    if (!store.cimierTimeline) store.cimierTimeline = [];
    cimierTimelineSeq += 1;
    const now = new Date();
    store.cimierTimeline.unshift({
        id: cimierTimelineSeq,
        level,
        message,
        timeLabel: now.toLocaleTimeString('fr-FR', { hour12: false })
    });
    if (store.cimierTimeline.length > 50) {
        store.cimierTimeline.length = 50;
    }
}

// Formate une durée en ms restantes en libellé compact « Xh Ymin » ou « Ymin Zs »
// pour les fenêtres < 1 min, identique au pattern countdown méridien dynamique
// adopté en v5.6 P2 (décision session 2026-04-27).
function formatRemainingMs(ms) {
    if (ms == null || ms <= 0) return null;
    const totalSec = Math.floor(ms / 1000);
    const hours = Math.floor(totalSec / 3600);
    const minutes = Math.floor((totalSec % 3600) / 60);
    if (hours > 0) return `${hours}h ${minutes.toString().padStart(2, '0')}min`;
    if (minutes > 0) return `${minutes}min ${(totalSec % 60).toString().padStart(2, '0')}s`;
    return `${totalSec}s`;
}

// Recalcule le libellé contextualisé du countdown selon mode + fenêtre.
// 4 cas : manual, semi (close-only), full (open puis close), hors-fenêtre.
// Référence AC-3 du PLAN-04-02. Comparaisons en epoch ms UTC (Date.now()) —
// pas de mélange UTC / local (rigueur cohérente avec décision v5.9 P2 sur datetime).
function recomputeAutomationCountdown() {
    const store = Alpine.store('dashboard');
    const mode = store.automationMode;

    if (mode === 'manual') {
        store.automationCountdownLabel = 'Mode manuel — auto désactivée';
        return;
    }

    const now = Date.now();
    const openMs = store.automationNextOpenAt ? Date.parse(store.automationNextOpenAt) : NaN;
    const closeMs = store.automationNextCloseAt ? Date.parse(store.automationNextCloseAt) : NaN;
    const openValid = Number.isFinite(openMs) && openMs > now;
    const closeValid = Number.isFinite(closeMs) && closeMs > now;

    if (mode === 'semi') {
        if (closeValid) {
            store.automationCountdownLabel = `Fermeture auto dans ${formatRemainingMs(closeMs - now)}`;
        } else {
            // Fallback rare : le calcul backend n'a pas (encore) abouti.
            store.automationCountdownLabel = 'Calcul des éphémérides…';
        }
        return;
    }

    if (mode === 'full') {
        if (openValid && (!closeValid || openMs < closeMs)) {
            store.automationCountdownLabel = `Ouverture auto dans ${formatRemainingMs(openMs - now)}`;
        } else if (closeValid) {
            store.automationCountdownLabel = `Fermeture auto dans ${formatRemainingMs(closeMs - now)}`;
        } else {
            store.automationCountdownLabel = 'Calcul des éphémérides…';
        }
        return;
    }

    // Mode inconnu (rétro-compat / corruption) — fallback safe.
    store.automationCountdownLabel = '';
}

// Hydratation du sélecteur mode (source vérité = data/config.json côté backend).
// Appelée au boot ET sur intervalle (30 s) pour capter une éventuelle modif
// venue d'un autre onglet/device.
// Utilise la vue 04-01 enrichie post-smoke : retourne {mode, service_mode,
// mode_apply_pending, service_running, next_open_at, next_close_at}.
async function fetchAutomationState() {
    try {
        const data = await apiCall('/api/cimier/automation/');
        if (!data || data.error) return;
        const store = Alpine.store('dashboard');
        if (data.mode && ['manual', 'semi', 'full'].includes(data.mode)) {
            // Si l'user vient de POSTer un mode (verrou actif), on ne contredit
            // pas tant que le backend ne confirme pas le choix.
            if (lastUserSelectedMode === null) {
                store.automationMode = data.mode;
            } else if (lastUserSelectedMode === data.mode) {
                store.automationMode = data.mode;
                lastUserSelectedMode = null;
            }
            // Si data.mode != lastUserSelectedMode : on garde le choix user
            // (verrou — le backend reflète désormais config.json donc ça ne
            // devrait normalement pas arriver, mais belt-and-suspenders).
        }
        if (typeof data.rain_protection === 'boolean' && !store.rainProtectionInFlight) {
            store.rainProtection = data.rain_protection;
        }
        if (typeof data.antifreeze_protection === 'boolean' && !store.antifreezeProtectionInFlight) {
            store.antifreezeProtection = data.antifreeze_protection;
        }
        store.automationNextOpenAt = data.next_open_at || null;
        store.automationNextCloseAt = data.next_close_at || null;
        recomputeAutomationCountdown();
    } catch (_e) {
        // Silencieux : retry au prochain cycle.
    }
}

// Persiste un nouveau mode auto via POST /api/cimier/automation/.
// Sur 200 : timeline INFO + hint « Redémarrage cimier_service requis » 8s.
// Sur erreur : timeline ERROR + restore sélecteur sur valeur précédente.
// Exposée en window.* pour le @change Alpine du <select>.
async function updateAutomationMode(newMode) {
    const store = Alpine.store('dashboard');
    const previousMode = store.cimier?.mode || store.automationMode;

    if (!['manual', 'semi', 'full'].includes(newMode)) {
        pushCimierTimeline('ERROR', `Mode auto invalide : ${newMode}`);
        store.automationMode = previousMode;
        return;
    }

    const result = await apiCall('/api/cimier/automation/', 'POST', { mode: newMode });

    if (result && result.applied) {
        const labels = { manual: 'Manuel', semi: 'Semi-auto', full: 'Full auto' };
        pushCimierTimeline('INFO', `Mode auto → ${labels[newMode]} (prise en compte au prochain tick, max 60s)`);
        log(`Cimier : mode auto changé à ${labels[newMode]}`, 'info');

        // Pose le verrou utilisateur : pollCimierStatus n'écrasera pas le sélecteur
        // tant que le service ne rapporte pas ce mode. Le hot-reload du scheduler
        // (Phase 4 fix UX) propage automatiquement le mode au prochain tick (60s).
        lastUserSelectedMode = newMode;
        store.automationMode = newMode;

        store.automationRestartHint = '⏳ Application au prochain tick (max 60 s)';
        if (automationRestartHintTimeout) clearTimeout(automationRestartHintTimeout);
        automationRestartHintTimeout = setTimeout(() => {
            Alpine.store('dashboard').automationRestartHint = '';
            automationRestartHintTimeout = null;
        }, 8000);
    } else {
        const err = (result && (result.error || result.detail)) || 'erreur inconnue';
        pushCimierTimeline('ERROR', `Changement mode auto échoué : ${err}`);
        log(`Cimier : changement mode auto échoué (${err})`, 'error');
        // Restore le sélecteur sur l'ancienne valeur (le x-model sera réajusté
        // à la prochaine hydratation par pollCimierStatus, mais on remet tout de
        // suite pour éviter un flash visuel).
        store.automationMode = previousMode;
    }
}
window.updateAutomationMode = updateAutomationMode;

// Libellé de la pastille capteur de pluie. Source : cimier_status.json,
// publié par la veille de cimier_service (clé `rain`). Absent = provider noop
// ou service arrêté.
function rainStateLabel() {
    const rain = Alpine.store('dashboard').cimier?.rain;
    if (!rain) return '';
    // Libellés autonomes : hors de la ligne « Protection pluie », un « SEC »
    // seul ne disait plus de quoi il parlait (panneau Supervision, 6.31.3).
    if (rain.state === 'wet') return 'PLUIE';
    if (rain.state === 'dry') return 'Pas de pluie';
    return 'Pluie : capteur ?';
}
window.rainStateLabel = rainStateLabel;

function rainStateClass() {
    const rain = Alpine.store('dashboard').cimier?.rain;
    if (!rain) return '';
    if (rain.state === 'wet') return 'rain-pill rain-pill-wet';
    if (rain.state === 'dry') return 'rain-pill rain-pill-dry';
    return 'rain-pill rain-pill-unknown';
}
window.rainStateClass = rainStateClass;

// Badge alimentation du capteur de pluie (Shelly .78 : résistance chauffante du
// MH-RD en 2026-09, alimentation du Kemo M152K depuis le 26/10). Source : cimier_status.json,
// clé `rain.heater` — absente si aucun Shelly n'est configuré (type=noop).
function heaterStateLabel() {
    const heater = Alpine.store('dashboard').cimier?.rain?.heater;
    if (!heater) return '';
    if (heater.last_command_ok === false) return '⚠ Capteur injoignable';
    if (heater.on === true) return 'Capteur ON';
    if (heater.on === false) return 'Capteur OFF';
    return '';
}
window.heaterStateLabel = heaterStateLabel;

function heaterStateClass() {
    const heater = Alpine.store('dashboard').cimier?.rain?.heater;
    if (!heater) return '';
    if (heater.last_command_ok === false) return 'rain-pill heater-pill-error';
    if (heater.on === true) return 'rain-pill heater-pill-on';
    return 'rain-pill heater-pill-off';
}
window.heaterStateClass = heaterStateClass;

// ── Pastille « prêt » et cartouche Tensions (6.31.0) ──────────────────────

// Moteur : status présent et sans erreur. Pas de critère de fraîcheur :
// au repos, motor_service ne réécrit son status que sur événement (vu en dev
// le 05/11 — un seuil de 30 s criait au loup pendant des minutes).
function updateReadiness(motor, encoder) {
    const store = Alpine.store('dashboard');
    store.motorReady = Boolean(motor) && motor.status !== 'unknown' && motor.status !== 'error';
    store.encoderReady = Boolean(encoder) && !encoder.error && encoder.status !== 'absent' &&
        encoder.frozen !== true && encoder.status !== 'FROZEN';
}

// Liste de ce qui ne répond pas et bloque l'ouverture ; null tant que rien
// n'a encore été vérifié. Le capteur de pluie n'en fait pas partie : muet, il
// n'empêche pas d'ouvrir (Serge, 05/11) — voir rainSensorSilent().
function readinessProblems() {
    const store = Alpine.store('dashboard');
    const cimier = store.cimier;
    const problems = [];
    if (store.motorReady === false) problems.push('Moteur');
    if (store.encoderReady === false) problems.push('Encodeur');
    if (!cimier || isCimierStale(cimier.last_update)) {
        problems.push('Service cimier');
        return problems;
    }
    const health = cimier.health;
    if (!health) return problems.length ? problems : null;
    if (health.switches === false) problems.push('Butées (Shelly Uni+)');
    if (health.power === false) problems.push('Alim 24 V');
    return problems;
}

function rainSensorSilent() {
    return Alpine.store('dashboard').cimier?.health?.rain === false;
}

function readinessLabel() {
    const problems = readinessProblems();
    if (problems === null) return '… vérification';
    if (problems.length > 0) return '✗ Injoignable : ' + problems.join(', ');
    return rainSensorSilent() ? '✓ PRÊT — capteur de pluie muet' : '✓ PRÊT — tout répond';
}
window.readinessLabel = readinessLabel;

// Couleur du texte, comme le badge d'état du cimier (fond teinté par currentColor).
function readinessClass() {
    const problems = readinessProblems();
    if (problems === null) return 'text-accent-amber-light';
    if (problems.length > 0) return 'text-accent-red';
    return rainSensorSilent() ? 'text-accent-amber-light' : 'text-accent-green';
}
window.readinessClass = readinessClass;

function voltageReading(key) {
    return Alpine.store('dashboard').cimier?.voltages?.[key] || null;
}

function voltageLabel(key, name) {
    const reading = voltageReading(key);
    if (!reading) return '';
    if (typeof reading.voltage !== 'number') {
        return key === 'battery' ? `${name} hors tension` : `${name} injoignable`;
    }
    return `${name} ${reading.voltage.toFixed(2).replace('.', ',')} V`;
}
window.voltageLabel = voltageLabel;

// Mêmes seuils pour les deux mesures : une sortie chargeur sous le seuil
// « bon » est aussi anormale qu'une batterie faible.
function voltageClass(key) {
    const voltages = Alpine.store('dashboard').cimier?.voltages;
    const reading = voltageReading(key);
    if (!reading) return '';
    if (typeof reading.voltage !== 'number') {
        // Batteries muettes = boîtier cimier hors tension (normal) ; le Shelly
        // du chargeur est toujours alimenté : muet, c'est une anomalie.
        return key === 'battery' ? 'level-off' : 'level-warn';
    }
    if (reading.voltage >= voltages.battery_good_v) return 'level-ok';
    if (reading.voltage >= voltages.battery_low_v) return 'level-warn';
    return 'level-bad';
}
window.voltageClass = voltageClass;

// Sondes de température (6.35.0 extérieure, 6.36.0 intérieure).
function formatCelsius(t) {
    return `${t.toFixed(1).replace('.', ',').replace('-', '−')} °C`;
}

// Extérieure : la zone vient du service cimier (seuils de cimier.temperature) :
// normal → vert, vigilance « risque de gel » → ambre, gel → rouge avec flocon.
// Le Shelly .87 est toujours alimenté : muet, c'est une anomalie (ambre).
// Sans erreur ni valeur, la sonde n'est pas configurée : pas de pastille.
function temperatureLabel() {
    const reading = Alpine.store('dashboard').cimier?.temperature;
    if (!reading) return '';
    if (typeof reading.t_c !== 'number') return reading.error ? 'Ext. injoignable' : '';
    return `${reading.zone === 'frost' ? '❄ ' : ''}Ext. ${formatCelsius(reading.t_c)}`;
}
window.temperatureLabel = temperatureLabel;

function temperatureClass() {
    const reading = Alpine.store('dashboard').cimier?.temperature;
    if (!reading || (typeof reading.t_c !== 'number' && !reading.error)) return '';
    if (reading.zone === 'normal') return 'level-ok';
    if (reading.zone === 'frost') return 'level-bad';
    return 'level-warn';
}
window.temperatureClass = temperatureClass;

// Intérieure : information seule, pastille neutre. Le Uni+ des butées n'est
// alimenté que coupole sous tension : muet, c'est « hors tension ».
function indoorTemperatureLabel() {
    const indoor = Alpine.store('dashboard').cimier?.temperature?.indoor;
    if (!indoor) return '';
    if (typeof indoor.t_c !== 'number') return 'Int. hors tension';
    return `Int. ${formatCelsius(indoor.t_c)}`;
}
window.indoorTemperatureLabel = indoorTemperatureLabel;

function indoorTemperatureClass() {
    return Alpine.store('dashboard').cimier?.temperature?.indoor ? 'level-off' : '';
}
window.indoorTemperatureClass = indoorTemperatureClass;

// Butées brutes du cimier (open_switch / closed_switch du Shelly Uni+, après
// inversion) : allumée = butée atteinte, grise = au repos, ambre = pas encore lue.
function switchPillClass(key) {
    const value = Alpine.store('dashboard').cimier?.[key];
    if (value === true) return 'rain-pill heater-pill-on';
    if (value === false) return 'rain-pill heater-pill-off';
    return 'rain-pill rain-pill-unknown';
}
window.switchPillClass = switchPillClass;

function switchPillLabel(key, name) {
    const value = Alpine.store('dashboard').cimier?.[key];
    const state = value === true ? 'atteinte' : value === false ? 'repos' : '?';
    return `Butée ${name} : ${state}`;
}
window.switchPillLabel = switchPillLabel;

// Avertissement : décochée, la case n'empêche pas le scheduler d'ouvrir au
// crépuscule. Une campagne d'observation sous orage se mène en manual ou semi.
function rainModeWarning() {
    const store = Alpine.store('dashboard');
    if (store.automationMode === 'full' && !store.rainProtection) {
        return '⚠ Mode full auto : le cimier s\'ouvrira au crépuscule malgré la pluie';
    }
    return '';
}
window.rainModeWarning = rainModeWarning;

// Persiste une case de protection via l'endpoint automation (pas d'URL dédiée).
async function updateProtection(storeKey, field, name, delay, enabled) {
    const store = Alpine.store('dashboard');
    const previous = store[storeKey];
    store[storeKey] = enabled;
    store[storeKey + 'InFlight'] = true;

    const result = await apiCall('/api/cimier/automation/', 'POST', { [field]: enabled });

    store[storeKey + 'InFlight'] = false;
    if (result && result.applied) {
        const label = enabled ? 'armée' : 'désarmée';
        pushCimierTimeline('INFO', `Protection ${name} ${label} (prise en compte ${delay})`);
        log(`Cimier : protection ${name} ${label}`, 'info');
    } else {
        const err = (result && (result.error || result.detail)) || 'erreur inconnue';
        pushCimierTimeline('ERROR', `Protection ${name} : échec (${err})`);
        log(`Cimier : changement protection ${name} échoué (${err})`, 'error');
        store[storeKey] = previous;
    }
}
window.updateRainProtection = (enabled) =>
    updateProtection('rainProtection', 'rain_protection', 'pluie', 'sous 10 s', enabled);
window.updateAntifreezeProtection = (enabled) =>
    updateProtection('antifreezeProtection', 'antifreeze_protection', 'gel',
                     'au prochain créneau', enabled);

// État de l'antigel publié par cimier_service (6.39.0) : vide s'il ne fait rien.
function antifreezeLabel() {
    const af = Alpine.store('dashboard').cimier?.antifreeze;
    if (!af || !af.active) return '';
    const where = af.away ? 'cimier décollé, retour en butée' : 'prochaine impulsion';
    const wait = af.next_move_in_s == null ? '' : ` dans ${Math.ceil(af.next_move_in_s / 60)} min`;
    return `❄ Antigel actif (≤ ${af.threshold_c} °C) : ${where}${wait}`;
}
window.antifreezeLabel = antifreezeLabel;

// Ferme la modale parking et nettoie le compteur (pattern modale fermeture cimier).
function closeParkingConfirmModal() {
    const store = Alpine.store('dashboard');
    store.parkingConfirmVisible = false;
    store.parkingConfirmObject = null;
    store.parkingConfirmCountdown = 0;
    if (parkingConfirmInterval) {
        clearInterval(parkingConfirmInterval);
        parkingConfirmInterval = null;
    }
}

// Bouton Parking session : si tracking actif, ouvre la modale de confirmation
// (countdown 3 s anti-clic-fantôme) ; sinon, action immédiate.
// Pattern incident NGC 3675 (v5.12.1) + modale fermeture cimier (Phase 2 sub-plan 01).
function triggerParkingSession() {
    const trackingActive = ['tracking', 'initializing'].includes(state.status)
                           && state.trackingObject;
    if (!trackingActive) {
        executeParkingSession();
        return;
    }

    const store = Alpine.store('dashboard');
    store.parkingConfirmObject = state.trackingObject;
    store.parkingConfirmCountdown = 3;
    store.parkingConfirmVisible = true;

    if (parkingConfirmInterval) clearInterval(parkingConfirmInterval);
    parkingConfirmInterval = setInterval(() => {
        const remaining = Alpine.store('dashboard').parkingConfirmCountdown - 1;
        Alpine.store('dashboard').parkingConfirmCountdown = Math.max(0, remaining);
        if (remaining <= 0) {
            clearInterval(parkingConfirmInterval);
            parkingConfirmInterval = null;
        }
    }, 1000);
}

// Lance effectivement la séquence parking session via POST /api/cimier/parking-session/
// (backend best-effort 3 IPC : tracking_stop + GOTO 45° + close cimier — v6.0 sub-plan 04-01).
// Démarre un watcher de progression qui surveille motor.status + cimier.state pour
// donner un feedback étape par étape côté UI (banner + timeline).
async function executeParkingSession() {
    log('Parking session : séquence stop + GOTO 45° + close cimier demandée', 'info');
    pushCimierTimeline('INFO', 'Parking session : séquence demandée');

    const store = Alpine.store('dashboard');
    // Reset état banner.
    store.parkingInProgress = true;
    store.parkingStepTracking = 'pending';
    store.parkingStepGoto = 'pending';
    store.parkingStepCimier = 'pending';
    store.parkingStartedAt = Date.now();
    parkingLastObservedPosition = null;

    const result = await apiCall('/api/cimier/parking-session/', 'POST');
    if (result && result.error && !result.applied) {
        const msg = result.error || result.detail || 'erreur';
        log(`Parking session : échec (${msg})`, 'error');
        pushCimierTimeline('ERROR', `Parking session échouée : ${msg}`);
        store.parkingInProgress = false;
        return;
    }

    // Hydrate la cible depuis la réponse backend (peut différer de 45° si
    // override config parking_target_azimuth_deg). Default 45° en fallback.
    if (result && typeof result.parking_target_deg === 'number') {
        store.parkingTargetDeg = result.parking_target_deg;
    } else {
        store.parkingTargetDeg = 45;
    }

    // Étape 1 (immédiate) : tracking_stop OK selon backend.
    if (result && result.tracking_stopped) {
        store.parkingStepTracking = 'done';
        pushCimierTimeline('INFO', '1/3 ✓ Tracking arrêté');
    } else {
        pushCimierTimeline('WARNING', '1/3 ⚠ Tracking_stop IPC échoué');
    }

    // Étape 2 (en cours) : GOTO émis, on attend que motor passe par
    // initializing/idle ET position ≈ target.
    if (result && result.goto_parking_sent) {
        store.parkingStepGoto = 'in_progress';
        pushCimierTimeline('INFO', `2/3 ⏳ GOTO ${store.parkingTargetDeg}° en cours…`);
    } else {
        store.parkingStepGoto = 'failed';
        pushCimierTimeline('WARNING', `2/3 ⚠ GOTO ${store.parkingTargetDeg}° IPC échoué`);
    }

    // Étape 3 (en cours) : close cimier émis, on attend cimier.state == 'closed'.
    // Détection d'un service cimier inactif (status stale > 90s ou absent) :
    // dans ce cas on skip l'attente — le watcher timeoutait sinon à 2 min sans
    // gain (ex: machine dev avec cimier.enabled=false).
    const cimierIsStale = isCimierStale(store.cimier?.last_update);
    if (result && result.cimier_close_sent && !cimierIsStale) {
        store.parkingStepCimier = 'cycle';
        pushCimierTimeline('INFO', '3/3 ⏳ Fermeture cimier en cours…');
    } else if (cimierIsStale) {
        // Cimier service inactif (typiquement dev avec cimier.enabled=false)
        // → la commande a été écrite mais ne sera jamais consommée. On marque
        // l'étape comme « skip » (pas failed) avec un message INFO calme.
        store.parkingStepCimier = 'skipped';
        pushCimierTimeline('INFO', '3/3 ⊘ Cimier service inactif — étape passée');
    } else {
        store.parkingStepCimier = 'failed';
        pushCimierTimeline('ERROR', '3/3 ⚠ Close cimier IPC échoué');
    }

    // Démarre le watcher de progression (1 Hz, max 120 s = 2 min timeout).
    if (parkingWatcherInterval) clearInterval(parkingWatcherInterval);
    parkingWatcherInterval = setInterval(checkParkingProgress, 1000);
}

// Watcher tick : observe motor.status / position + cimier.state pour conclure
// chaque étape du parking. Timeout 120 s (2 min) max.
function checkParkingProgress() {
    const store = Alpine.store('dashboard');
    if (!store.parkingInProgress) {
        clearInterval(parkingWatcherInterval);
        parkingWatcherInterval = null;
        return;
    }

    const elapsedMs = Date.now() - (store.parkingStartedAt || 0);
    const target = store.parkingTargetDeg;

    // Étape 2 : motor a fini son GOTO ? On considère terminé si :
    //   - motor.status est 'idle' (plus de mouvement),
    //   - et la position est proche de la cible (±2°).
    if (store.parkingStepGoto === 'in_progress') {
        const pos = state.position;
        const motorStatus = state.status;
        if (motorStatus === 'idle' && Number.isFinite(pos)) {
            const delta = Math.abs(((pos - target + 540) % 360) - 180);
            if (delta < 2.0) {
                store.parkingStepGoto = 'done';
                pushCimierTimeline('INFO', `2/3 ✓ Coupole à ${pos.toFixed(1)}° (cible ${target}°)`);
            }
        }
    }

    // Étape 3 : cimier fermé ?
    // v6.3.2 fix : utilise displayedCimierState() (dérive pico_state quand
    // service.state=idle) car le service publie state=idle après cycle de
    // fermeture, pas state=closed. Sans cela, le watcher reste en 'cycle'
    // jusqu'au timeout 2 min même quand pico_state=closed.
    if (store.parkingStepCimier === 'cycle') {
        const cimierState = store.displayedCimierState();
        if (cimierState === 'closed') {
            store.parkingStepCimier = 'closed';
            pushCimierTimeline('INFO', '3/3 ✓ Cimier fermé');
        } else if (cimierState === 'error') {
            store.parkingStepCimier = 'failed';
            pushCimierTimeline('ERROR', '3/3 ⚠ Cimier en erreur');
        }
    }

    // Conclusion : toutes les étapes terminales atteintes ?
    // Étape 2 terminale = 'done' | 'failed'.
    // Étape 3 terminale = 'closed' | 'failed' | 'skipped' (service cimier inactif).
    const allDone = store.parkingStepGoto === 'done' || store.parkingStepGoto === 'failed';
    const cimierDone = ['closed', 'failed', 'skipped'].includes(store.parkingStepCimier);

    if (allDone && cimierDone) {
        const elapsedSec = Math.round(elapsedMs / 1000);
        const fullSuccess = store.parkingStepGoto === 'done' && store.parkingStepCimier === 'closed';
        const partialOk = store.parkingStepGoto === 'done' && store.parkingStepCimier === 'skipped';
        if (fullSuccess) {
            pushCimierTimeline('INFO', `✓ Parking terminé en ${elapsedSec}s`);
            log(`Parking session terminé en ${elapsedSec}s`, 'success');
        } else if (partialOk) {
            pushCimierTimeline('INFO', `✓ Parking coupole terminé en ${elapsedSec}s (cimier non vérifié)`);
            log(`Parking : coupole à 45° en ${elapsedSec}s, cimier service inactif`, 'info');
        } else {
            pushCimierTimeline('WARNING', `Parking terminé partiellement (${elapsedSec}s) — vérifier les étapes`);
        }
        store.parkingInProgress = false;
        clearInterval(parkingWatcherInterval);
        parkingWatcherInterval = null;
        return;
    }

    // Timeout 2 min : abandon du watcher (la séquence peut continuer côté backend).
    if (elapsedMs > 120_000) {
        pushCimierTimeline('WARNING', 'Parking : timeout watcher 2 min — état final non vérifié');
        store.parkingInProgress = false;
        clearInterval(parkingWatcherInterval);
        parkingWatcherInterval = null;
    }
}

async function updateStatus() {
    const { motor, encoder } = await fetchStatus();

    // Mettre à jour l'état
    state.status = motor.status || 'unknown';

    // Position de la coupole:
    // - En suivi actif: utiliser motor.position (position LOGIQUE du tracker, compensée par l'offset encodeur)
    // - Sinon: utiliser encoder.angle (lecture brute pour manoeuvres manuelles)
    // Cela garantit que CIMIER ≈ CIBLE pendant le suivi
    if (motor.status === 'tracking' && motor.position !== undefined) {
        state.position = motor.position;
    } else {
        // 0° (nord exact) est un angle valide : pas de `||` (audit I3) ; un encodeur
        // en erreur publie 0 et ne compte pas.
        const encoderOk = encoder && !encoder.error && Number.isFinite(encoder.angle);
        state.position = encoderOk ? encoder.angle : (motor.position ?? 0);
    }

    state.target = motor.target;
    state.trackingObject = motor.tracking_object;
    state.gotoInfo = motor.goto_info || null;

    // v6.4 Phase 3 Plan 02 — propagation sous-dict calibration vers Alpine.store.
    // Si la clé manque (motor_service Phase 1 sans Phase 2), on conserve 'unknown'.
    const calib = motor && motor.calibration;
    if (calib && typeof calib === 'object') {
        Alpine.store('dashboard').calibration = {
            status: calib.status ?? 'unknown',
            method: calib.method ?? null,
            last_calibration_at: calib.last_calibration_at ?? null,
            error_msg: calib.error_msg ?? null,
            duration_sec: calib.duration_sec ?? null,
        };
    }

    // v6.7.1 — signal explicite au franchissement du microswitch 45°.
    // Le daemon republie encoder.last_calibration_at à chaque front du switch ;
    // un changement = recalage frais. Première observation : on enregistre la
    // baseline (ts hérité du boot) sans signaler. Le backend lève la bannière en
    // parallèle (motor.calibration.status → ok) ; ici on donne le feedback humain.
    const recalTs = encoder && encoder.last_calibration_at;
    if (recalTs) {
        if (state.lastSeenCalibrationAt === undefined) {
            state.lastSeenCalibrationAt = recalTs;  // baseline silencieuse
        } else if (recalTs !== state.lastSeenCalibrationAt) {
            state.lastSeenCalibrationAt = recalTs;
            if (state.forcedCalibrationPending) {
                state.forcedCalibrationPending = false;
                log('✓ Calibration forcée — coupole déclarée à 45,00°', 'success');
            } else {
                log('✓ Microswitch 45° atteint — coupole recalée à 45,00°', 'success');
            }
            flashEncoderCartouche();
        }
    }

    // Mettre à jour l'interface
    updateReadiness(motor, encoder);
    updateServiceStatus(motor, encoder);
    updatePositionDisplay(encoder, motor);
    updateTrackingDisplay(motor);
    updateGotoModal(motor, encoder);
    drawCompass();
}

function updateServiceStatus(motor, encoder) {
    const status = motor.status || 'unknown';

    // Icône de statut
    elements.statusDot.className = 'status-dot';
    if (status === 'idle' || status === 'tracking') {
        elements.statusDot.classList.add('connected');
        elements.statusText.textContent = status === 'tracking' ? 'Suivi actif' : 'Connecté';
    } else if (status === 'moving') {
        elements.statusDot.classList.add('moving');
        elements.statusText.textContent = 'En mouvement';
    } else if (status === 'initializing') {
        // Nouveau statut : GOTO initial en cours avant le tracking
        elements.statusDot.classList.add('moving');
        elements.statusText.textContent = 'GOTO initial...';
    } else if (status === 'error') {
        elements.statusDot.classList.add('disconnected');
        elements.statusText.textContent = 'Erreur';
        // L'état error retombe à idle au bout de 10 s : garder le motif au journal.
        if (state.lastMotorStatus !== 'error' && motor.error) {
            log(`Moteur : ${motor.error}`, 'error');
        }
    } else {
        elements.statusText.textContent = 'Déconnecté';
    }
    state.lastMotorStatus = status;
}

// v6.7.1 — flash vert bref du cartouche ENC au franchissement du switch 45°.
function flashEncoderCartouche() {
    const encItem = elements.encItem;
    if (!encItem) return;
    encItem.classList.remove('enc-flash');
    // Reflow pour relancer l'animation si déjà présente.
    void encItem.offsetWidth;
    encItem.classList.add('enc-flash');
    setTimeout(() => encItem.classList.remove('enc-flash'), 2500);
}

function updatePositionDisplay(encoder, motor) {
    elements.domePosition.textContent = `${state.position.toFixed(2)}°`;
    elements.domeTarget.textContent = Number.isFinite(state.target) ? `${state.target.toFixed(2)}°` : '--';

    // Récupérer l'offset encodeur depuis tracking_info (si suivi actif)
    let encoderOffset = 0;
    if (motor && motor.tracking_info && motor.tracking_info.encoder_offset !== undefined) {
        encoderOffset = motor.tracking_info.encoder_offset;
    }

    // Cartouche ENC avec angle encodeur et état coloré
    const encItem = elements.encItem;
    if (encItem) {
        // Supprimer les classes d'état précédentes
        encItem.classList.remove('enc-absent', 'enc-uncalibrated', 'enc-calibrated', 'enc-frozen');

        if (!encoder || encoder.error || encoder.status === 'absent') {
            // Gris = absent (daemon non disponible)
            encItem.classList.add('enc-absent');
            elements.encoderCalibrated.textContent = 'ABSENT';
        } else if (encoder.frozen === true || encoder.status === 'FROZEN') {
            // ROUGE CLIGNOTANT = encodeur figé (dysfonctionnement détecté)
            encItem.classList.add('enc-frozen');
            const duration = encoder.frozen_duration ? encoder.frozen_duration.toFixed(1) : '?';
            elements.encoderCalibrated.textContent = `FIGÉ ${duration}s`;
            // Log l'alerte (une seule fois)
            if (!state.encoderFrozenLogged) {
                addLog(`⚠️ ALERTE: Encodeur figé depuis ${duration}s - vérifier connexion SPI!`, 'error');
                state.encoderFrozenLogged = true;
            }
        } else if (!encoder.calibrated) {
            // Marron = non calibré
            encItem.classList.add('enc-uncalibrated');
            elements.encoderCalibrated.textContent = `${(encoder.angle ?? 0).toFixed(2)}°`;
            state.encoderFrozenLogged = false;  // Reset pour prochaine alerte
        } else {
            // Vert = calibré
            encItem.classList.add('enc-calibrated');
            const angle = (encoder.angle ?? 0).toFixed(2);
            // Afficher l'offset si significatif (> 1°) pendant le suivi
            if (Math.abs(encoderOffset) > 1.0 && motor && motor.status === 'tracking') {
                const sign = encoderOffset >= 0 ? '+' : '';
                elements.encoderCalibrated.textContent = `${angle}° (${sign}${encoderOffset.toFixed(1)}°)`;
            } else {
                elements.encoderCalibrated.textContent = `${angle}°`;
            }
            state.encoderFrozenLogged = false;  // Reset pour prochaine alerte
        }
    }
}

// Mise à jour de la modal GOTO : position réelle lue par l'encodeur (6.33.2).
// L'ancienne estimation à vitesse fixe (51°/min) datait d'avant la haute vitesse
// des grands déplacements (6.18.0) : l'affichage retardait de moitié.
function updateGotoModal(motor, encoder) {
    const isInitializing = motor.status === 'initializing' && motor.tracking_object;
    const gotoInfo = motor.goto_info;

    if (isInitializing && gotoInfo) {
        if (!gotoModalVisible) {
            // Première ouverture de la modal
            showGotoModal(
                motor.tracking_object,
                gotoInfo.current_position,  // Position au moment du démarrage
                gotoInfo.target_position,
                gotoInfo.current_position,  // Position initiale = position de départ
                gotoInfo.delta
            );
        } else {
            const startPos = gotoStartPosition ?? gotoInfo.current_position;
            const encoderOk = encoder && !encoder.error && typeof encoder.angle === 'number';
            updateGotoModalPosition(
                encoderOk ? encoder.angle : startPos,
                startPos,
                gotoInfo.target_position,
                gotoInfo.delta
            );
        }
    } else if (gotoModalVisible) {
        // Le GOTO est terminé, fermer la modal
        hideGotoModal();
    }
}

// Cartouche Suivi sous la boussole (6.38.1, demande de JP) : toujours présent,
// pour que la colonne gauche garde sa disposition. Sans argument : au repos,
// gris, avec l'objet choisi s'il y en a un. Pendant un suivi : vert, AD/Déc
// JNow du service (`tracking_info.ra_jnow`), à défaut celles de l'objet choisi.
function renderTrackingCard(tracking = null) {
    const card = elements.trackingInfo;
    if (!card) return;
    const active = !!tracking;
    const sel = state.selected;
    card.classList.toggle('tracking-active-glow', active);
    card.classList.toggle('tracking-idle', !active);
    elements.trackingState.textContent = active ? 'Suivi en cours' : 'Pas de suivi en cours';

    let ra = sel?.ra ?? null;
    let dec = sel?.dec ?? null;
    if (active) {
        const info = tracking.info || {};
        const mine = sel && sel.name === tracking.object;
        ra = info.ra_jnow ?? (mine ? ra : null);
        dec = info.dec_jnow ?? (mine ? dec : null);
        elements.trackingObject.textContent = tracking.initializing
            ? `${tracking.object} (GOTO...)` : tracking.object;
    } else {
        elements.trackingObject.textContent = sel?.name || 'Aucun objet choisi';
        elements.trackingAz.textContent = '--°';
        elements.trackingAlt.textContent = '--°';
    }
    elements.trackingRa.textContent = formatHMS(ra, 1);
    elements.trackingDec.textContent = formatDMS(dec);
}

// v6.24 : côté du pied ASIAIR et attente du retournement de la monture
// (option asiair.dome_flip_on_pierside). Rien d'affiché si l'option est inactive
// ou l'ASIAIR muet. Journal aux transitions de l'attente.
// v6.26 : monture retournée avant le méridien, coupole tenue côté « après ».
let flipWaitShown = false;
let flipEarlyShown = false;

function updatePierDisplay(info) {
    const el = elements.trackingPier;
    if (!el) return;
    const wait = info.flip_wait;
    const early = info.flip_early;
    if (wait) {
        const elapsedMin = Math.floor(wait.elapsed_s / 60);
        const maxMin = Math.round(wait.max_s / 60);
        el.textContent = `Attente retournement monture — ${elapsedMin} min / ${maxMin}`;
    } else if (early) {
        el.textContent = `Monture retournée en avance — coupole tenue à ${early.target.toFixed(1)}° jusqu'au méridien`;
    } else if (info.asiair_pier) {
        el.textContent = `Monture : côté ${info.asiair_pier === 'east' ? 'Est' : 'Ouest'}`;
    } else {
        el.textContent = '';  // ligne réservée, vide (6.38.1)
    }
    el.classList.toggle('waiting', !!wait);

    if (wait && !flipWaitShown) {
        log('Coupole en attente du retournement de la monture (ASIAIR)', 'warning');
    } else if (!wait && flipWaitShown && Object.keys(info).length > 0) {
        log(info.asiair_pier === 'east'
            ? 'Monture retournée : bascule de la coupole'
            : 'Fin de l\'attente du retournement : bascule de la coupole', 'info');
    }
    flipWaitShown = !!wait;

    if (early && !flipEarlyShown) {
        log(`Monture retournée avant le méridien : bascule de la coupole vers ${early.target.toFixed(1)}°`, 'info');
    } else if (!early && flipEarlyShown && Object.keys(info).length > 0) {
        log(info.asiair_pier === 'west'
            ? 'Monture revenue côté Ouest : fin de la tenue de la coupole'
            : 'Méridien passé : reprise du suivi normal de la coupole', 'info');
    }
    flipEarlyShown = !!early;
    updateSiteAlert(info.asiair_site_alert);
}

// v6.30 : temps sidéral de l'ASIAIR ≠ celui du site de config.json → son
// retournement est décalé d'autant (nuit du 27/10 : site du téléphone, −12 min).
let siteAlertShown = false;

function updateSiteAlert(alert) {
    const el = elements.trackingSiteAlert;
    if (!el) return;
    if (alert) {
        const fmt = (v, d) => v.toFixed(d).replace('.', ',');
        const lon = alert.lon_deg;
        el.textContent = `ASIAIR : méridien décalé de ${alert.offset_min > 0 ? '+' : ''}`
            + `${fmt(alert.offset_min, 1)} min (longitude monture ≈ ${fmt(Math.abs(lon), 2)}° `
            + `${lon >= 0 ? 'E' : 'O'}). Vérifier le site dans l'ASIAIR.`;
        if (!siteAlertShown) log(el.textContent, 'warning');
    }
    el.classList.toggle('hidden', !alert);
    siteAlertShown = !!alert;
}

function updateTrackingDisplay(motor) {
    // Afficher le panneau pendant l'initialisation (GOTO initial) OU pendant le tracking actif
    const isInitializing = motor.status === 'initializing' && motor.tracking_object;
    const isTracking = motor.status === 'tracking' && motor.tracking_object;

    if (isInitializing || isTracking) {
        // === SYNCHRONISATION MULTI-APPAREILS ===
        // Si un suivi est en cours et qu'on vient de se connecter, synchroniser l'état
        if (!initialSyncDone && motor.tracking_object) {
            state.searchedObject = motor.tracking_object;
            state.lastObjectName = motor.tracking_object;
            elements.objectName.value = motor.tracking_object;

            // Log informatif pour l'utilisateur
            const info = motor.tracking_info || {};
            const corrections = info.total_corrections || 0;
            log(`Reconnexion à la session en cours: ${motor.tracking_object}`, 'success');
            if (corrections > 0) {
                log(`Session active: ${corrections} corrections effectuées`, 'info');
            }

            initialSyncDone = true;
        }

        Alpine.store('dashboard').trackingVisible = true;
        elements.btnStartTracking.disabled = true;
        elements.btnStopTracking.disabled = false;

        // Afficher le nom de l'objet (simplifié - la modal gère les détails du GOTO)
        const info = motor.tracking_info || {};
        state.trackingInfo = info;  // Stocker pour drawCompass
        renderTrackingCard({ object: motor.tracking_object, initializing: isInitializing, info });

        // Mettre à jour le cartouche CIBLE avec position_cible pendant le tracking
        if (info.position_cible !== undefined && info.position_cible !== null) {
            elements.domeTarget.textContent = `${info.position_cible.toFixed(2)}°`;
        }

        elements.trackingAz.textContent = info.azimut ? `${info.azimut.toFixed(2)}°` : '--';
        elements.trackingAlt.textContent = info.altitude ? `${info.altitude.toFixed(2)}°` : '--';
        updatePierDisplay(info);

        elements.trackingCorrections.textContent = info.total_corrections || '0';

        // Cartouche CORRECTIONS avec count après label + total calé à droite
        if (elements.correctionsCount) {
            elements.correctionsCount.textContent = info.total_corrections || '0';
        }
        if (elements.correctionsTotal) {
            const totalDeg = info.total_correction_degrees || 0;
            elements.correctionsTotal.textContent = `${Math.abs(totalDeg).toFixed(2)}°`;
        }

        // Correction 1: Countdown client-side
        // Utiliser l'intervalle fourni par le programme principal (via API)
        const newTimerTotal = info.interval_sec || 60;

        // Si l'intervalle change et countdownValue dépasse, le réduire
        if (newTimerTotal !== timerTotal && countdownValue !== null && countdownValue > newTimerTotal) {
            countdownValue = newTimerTotal;
        }
        timerTotal = newTimerTotal;

        // Réinitialiser le countdown quand l'API donne une nouvelle valeur
        const apiRemaining = info.remaining_seconds;
        if (apiRemaining !== undefined && apiRemaining !== lastRemainingFromApi) {
            lastRemainingFromApi = apiRemaining;
            // Clamper la valeur API au maximum de l'intervalle actuel
            countdownValue = Math.min(apiRemaining, timerTotal);
            startCountdown();
        }

        // Afficher la valeur du countdown (pas celle de l'API)
        if (countdownValue !== null) {
            elements.trackingRemaining.textContent = `${countdownValue}s`;
        } else {
            elements.trackingRemaining.textContent = apiRemaining ? `${apiRemaining}s` : '--';
        }

        // Cartouche méridien (ne pas masquer si absent — garder état précédent)
        if (info.meridian_seconds !== undefined) {
            setMeridianFromApi(info.meridian_seconds, info.meridian_time);
        }

        // Timer intégré dans la boussole - redessiner
        drawCompass();

        // Correction 3: Afficher les logs de suivi du Motor Service
        if (motor.tracking_logs && Array.isArray(motor.tracking_logs)) {
            motor.tracking_logs.forEach(logEntry => {
                if (logEntry.time && !displayedLogs.has(logEntry.time)) {
                    log(logEntry.message, logEntry.type || 'info');
                    displayedLogs.add(logEntry.time);
                }
            });
        }
    } else {
        Alpine.store('dashboard').trackingVisible = false;
        renderTrackingCard();
        updatePierDisplay({});
        elements.btnStartTracking.disabled = !state.searchedObject;
        elements.btnStopTracking.disabled = true;

        // Arrêter le countdown quand pas de suivi
        stopCountdown();
        state.trackingInfo = {};

        // Cacher le timer widget
        const timerWidget = document.getElementById('timer-widget');
        if (timerWidget) timerWidget.classList.add('hidden');

        // Réinitialiser les cartouches CORRECTIONS (cartouche MODE retiré v6.3.0).
        if (elements.correctionsCount) {
            elements.correctionsCount.textContent = '0';
        }
        if (elements.correctionsTotal) {
            elements.correctionsTotal.textContent = '0.00°';
        }

        // Masquer le cartouche méridien seulement si aucun objet recherché
        if (!state.searchedObject) {
            setMeridianFromApi(null);
        }

        // Reset du flag de sync pour permettre la reconnexion à une future session
        // (permet de sync si un suivi démarre depuis un autre appareil)
        initialSyncDone = false;
    }
}

// Cartouche méridien — pattern timestamp cible + tick local 1 s (v6.3.1).
//
// setMeridianFromApi : appelée sur retour API (search ok / poll status / resets).
// Ancre le timestamp cible et délègue le rendering immédiat.
function setMeridianFromApi(meridianSeconds, meridianTime) {
    if (meridianSeconds === null || meridianSeconds === undefined) {
        meridianTargetTimestamp = null;
        meridianTimeStr = '';
        renderMeridianCartouche(null, '');
        return;
    }
    meridianTargetTimestamp = Date.now() + meridianSeconds * 1000;
    meridianTimeStr = meridianTime || '';
    renderMeridianCartouche(meridianSeconds, meridianTimeStr);
}

// recomputeMeridianCartouche : appelée par tick setInterval 1 s.
// Recalcule sec depuis le timestamp cible et redessine.
function recomputeMeridianCartouche() {
    if (meridianTargetTimestamp === null) return;
    const sec = Math.round((meridianTargetTimestamp - Date.now()) / 1000);
    renderMeridianCartouche(sec, meridianTimeStr);
}

// renderMeridianCartouche : rendering pur (DOM only).
function renderMeridianCartouche(meridianSeconds, timeStr) {
    const cart = elements.meridianCartouche;
    const val = elements.meridianValue;
    if (!cart || !val) return;

    // Supprimer toutes les classes d'état
    cart.classList.remove('meridian-safe', 'meridian-warning', 'meridian-danger',
                          'meridian-critical', 'meridian-passed', 'hidden');

    // Sans objet : cartouche présent mais vide (6.38.1), la colonne ne bouge plus.
    if (meridianSeconds === null || meridianSeconds === undefined) {
        val.textContent = '--';
        return;
    }

    const sec = meridianSeconds;
    const minutes = sec / 60;

    if (sec <= 0) {
        // Méridien passé
        cart.classList.add('meridian-passed');
        val.textContent = `${timeStr} — PASSÉ`;
    } else if (minutes < 5) {
        cart.classList.add('meridian-critical');
        val.textContent = `${timeStr} (dans ${formatMeridianTime(sec)})`;
    } else if (minutes < 15) {
        cart.classList.add('meridian-danger');
        val.textContent = `${timeStr} (dans ${formatMeridianTime(sec)})`;
    } else if (minutes < 30) {
        cart.classList.add('meridian-warning');
        val.textContent = `${timeStr} (dans ${formatMeridianTime(sec)})`;
    } else {
        cart.classList.add('meridian-safe');
        val.textContent = `${timeStr} (dans ${formatMeridianTime(sec)})`;
    }
}

function formatMeridianTime(totalSeconds) {
    const h = Math.floor(totalSeconds / 3600);
    const m = Math.floor((totalSeconds % 3600) / 60);
    if (h > 0) {
        return `${h}h${String(m).padStart(2, '0')}`;
    }
    return `${m}min`;
}

// Correction 1: Démarrer le countdown local
function startCountdown() {
    if (countdownInterval) clearInterval(countdownInterval);

    countdownInterval = setInterval(() => {
        if (countdownValue !== null && countdownValue > 0) {
            countdownValue--;
            elements.trackingRemaining.textContent = `${countdownValue}s`;
            drawCompass();  // Timer intégré dans la boussole
        } else if (countdownValue === 0) {
            // Réinitialiser pour permettre le redémarrage au prochain cycle
            lastRemainingFromApi = null;
            // Garder l'affichage "0s" en attendant la nouvelle valeur de l'API
            elements.trackingRemaining.textContent = '0s';
            drawCompass();
        }
    }, 1000);
}

function stopCountdown() {
    if (countdownInterval) {
        clearInterval(countdownInterval);
        countdownInterval = null;
    }
    countdownValue = null;
    lastRemainingFromApi = null;
}

// =========================================================================
// Compass Drawing
// =========================================================================

let compassCtx = null;

function initCompass() {
    const canvas = elements.compass;
    if (canvas) {
        compassCtx = canvas.getContext('2d');
        drawCompass();
    }
}

// Couleurs de la boussole : variables --sky-* du thème actif (theme.css), relues
// seulement quand le thème change.
let skyCache = { theme: undefined, colors: null };

function skyColors() {
    const theme = document.documentElement.dataset.theme;
    if (skyCache.theme !== theme) {
        const cs = getComputedStyle(document.documentElement);
        const v = (name) => cs.getPropertyValue('--sky-' + name).trim();
        skyCache = {
            theme,
            colors: {
                bg: v('bg'), timerTrack: v('timer-track'), timerOk: v('timer-ok'),
                timerMid: v('timer-mid'), timerLate: v('timer-late'), graticule: v('graticule'),
                label: v('label'), ringOuter: v('ring-outer'), dome: v('dome'),
                ringInner: v('ring-inner'), star: v('star'), parking: v('parking'),
                parkingText: v('parking-text'), arrow: v('arrow'), center: v('center'),
                countdown: v('countdown'),
            },
        };
    }
    return skyCache.colors;
}

document.addEventListener('driftapp:themechange', () => drawCompass());

function drawCompass() {
    const canvas = elements.compass;
    if (!canvas || !compassCtx) return;

    const ctx = compassCtx;
    const width = canvas.width;
    const height = canvas.height;
    const cx = width / 2;
    const cy = height / 2;

    // Rayons - couronne extérieure au maximum, coupole agrandie
    const outerRadius = Math.min(cx, cy) - 4;   // Couronne extérieure (timer) - au max
    const domeRadius = 95;                       // Couronne de la coupole (agrandie pour marge télescope)
    const sky = skyColors();

    // Clear
    ctx.clearRect(0, 0, width, height);

    // =========================================================================
    // COUCHE 1: Fond général
    // =========================================================================
    ctx.fillStyle = sky.bg;
    ctx.beginPath();
    ctx.arc(cx, cy, outerRadius + 2, 0, 2 * Math.PI);
    ctx.fill();

    // =========================================================================
    // COUCHE 2: Arc Timer sur couronne extérieure
    // =========================================================================
    const isTracking = state.trackingInfo && countdownValue !== null;
    const timerLineWidth = 6;  // Épaisseur réduite

    // Fond de la couronne timer (cercle discret)
    ctx.strokeStyle = sky.timerTrack;
    ctx.lineWidth = timerLineWidth;
    ctx.beginPath();
    ctx.arc(cx, cy, outerRadius - timerLineWidth / 2, 0, 2 * Math.PI);
    ctx.stroke();

    // Arc de progression du timer
    let timerColor = sky.timerOk;  // Couleur par défaut
    if (isTracking && countdownValue !== null && timerTotal > 0) {
        const progress = Math.min(countdownValue / timerTotal, 1.0);

        // Couleurs atténuées pour observatoire
        if (progress > 0.5) {
            timerColor = sky.timerOk;
        } else if (progress > 0.25) {
            timerColor = sky.timerMid;
        } else {
            timerColor = sky.timerLate;
        }

        if (progress > 0) {
            ctx.strokeStyle = timerColor;
            ctx.lineWidth = timerLineWidth;
            ctx.lineCap = 'round';
            ctx.beginPath();
            const startAngle = -Math.PI / 2;
            const endAngle = startAngle + (2 * Math.PI * progress);
            ctx.arc(cx, cy, outerRadius - timerLineWidth / 2, startAngle, endAngle);
            ctx.stroke();
            ctx.lineCap = 'butt';
        }
    }

    // =========================================================================
    // COUCHE 3: Graduations cardinales sur couronne extérieure
    // =========================================================================
    ctx.strokeStyle = sky.graticule;
    for (let deg = 0; deg < 360; deg += 90) {
        const rad = (deg - 90) * Math.PI / 180;
        const x1 = cx + (outerRadius - timerLineWidth - 2) * Math.cos(rad);
        const y1 = cy + (outerRadius - timerLineWidth - 2) * Math.sin(rad);
        const x2 = cx + (outerRadius - timerLineWidth - 10) * Math.cos(rad);
        const y2 = cy + (outerRadius - timerLineWidth - 10) * Math.sin(rad);

        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();
    }

    // =========================================================================
    // COUCHE 4: Ciel étoilé (entre couronne extérieure et coupole)
    // =========================================================================
    drawStarField(ctx, cx, cy, outerRadius - timerLineWidth - 12, domeRadius + 10, sky.star);

    // =========================================================================
    // COUCHE 5: Labels cardinaux (dans le ciel étoilé)
    // =========================================================================
    ctx.font = 'bold 13px Arial';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = sky.label;

    const labelRadius = outerRadius - 25;
    const labels = { 0: 'N', 90: 'E', 180: 'S', 270: 'O' };
    for (const [deg, label] of Object.entries(labels)) {
        const rad = (parseInt(deg) - 90) * Math.PI / 180;
        const lx = cx + labelRadius * Math.cos(rad);
        const ly = cy + labelRadius * Math.sin(rad);
        ctx.fillText(label, lx, ly);
    }

    // =========================================================================
    // COUCHE 6: Arc de la coupole (partie fermée en rouge sombre)
    // =========================================================================
    const OPENING_ANGLE = 40.1;  // degrés (70cm / pi x 200cm x 360)
    const domeAngle = state.position;

    // Calculer les limites de l'ouverture
    const openingStart = domeAngle - OPENING_ANGLE / 2;
    const openingEnd = domeAngle + OPENING_ANGLE / 2;

    // Bordure extérieure de la coupole
    ctx.strokeStyle = sky.ringOuter;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, domeRadius + 7, 0, 2 * Math.PI);
    ctx.stroke();

    // Graduations cardinales sur la coupole
    ctx.strokeStyle = sky.graticule;
    for (let deg = 0; deg < 360; deg += 90) {
        const rad = (deg - 90) * Math.PI / 180;
        const x1 = cx + (domeRadius + 7) * Math.cos(rad);
        const y1 = cy + (domeRadius + 7) * Math.sin(rad);
        const x2 = cx + (domeRadius + 14) * Math.cos(rad);
        const y2 = cy + (domeRadius + 14) * Math.sin(rad);

        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();
    }

    // Arc ambre = partie FERMÉE (de openingEnd à openingStart, en passant par l'opposé)
    // Couleur alignée avec cartouche CIMIER (--accent-amber)
    ctx.strokeStyle = sky.dome;
    ctx.lineWidth = 12;
    ctx.beginPath();
    const closedStartRad = (openingEnd - 90) * Math.PI / 180;
    const closedEndRad = (openingStart - 90 + 360) * Math.PI / 180;
    ctx.arc(cx, cy, domeRadius, closedStartRad, closedEndRad);
    ctx.stroke();

    // Bordure intérieure de la coupole
    ctx.strokeStyle = sky.ringInner;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(cx, cy, domeRadius - 7, 0, 2 * Math.PI);
    ctx.stroke();

    // Marqueur Parking à 45° (parking_target_azimuth_deg dans data/config.json)
    // Cible parking configurable (parking_target_azimuth_deg) — 45° par défaut.
    // window.Alpine?. : drawCompass est aussi appelé au DOMContentLoaded,
    // potentiellement avant l'init d'Alpine.
    const parkingDeg = window.Alpine?.store('dashboard')?.parkingTargetDeg ?? 45;
    drawParkingMarker(ctx, cx, cy, domeRadius + 22, parkingDeg, sky);

    // =========================================================================
    // COUCHE 7: Télescope au centre avec timer
    // =========================================================================
    const telescopeAngle = state.trackingInfo?.position_cible;
    drawTelescope(ctx, cx, cy, telescopeAngle, countdownValue, timerColor, sky);
}

// Dessiner un champ d'étoiles dans une zone annulaire
function drawStarField(ctx, cx, cy, outerR, innerR, color) {
    // Utiliser une seed basée sur les rayons pour avoir un pattern stable
    const starCount = 60;

    ctx.fillStyle = color;

    for (let i = 0; i < starCount; i++) {
        // Pseudo-random basé sur l'index (pattern stable)
        const seed1 = Math.sin(i * 12.9898) * 43758.5453;
        const seed2 = Math.sin(i * 78.233) * 43758.5453;
        const seed3 = Math.sin(i * 45.164) * 43758.5453;

        const angle = (seed1 - Math.floor(seed1)) * 2 * Math.PI;
        const radiusFactor = (seed2 - Math.floor(seed2));
        const r = innerR + (outerR - innerR) * radiusFactor;

        const x = cx + r * Math.cos(angle);
        const y = cy + r * Math.sin(angle);

        // Taille et opacité variables
        const size = 0.5 + (seed3 - Math.floor(seed3)) * 1.5;
        const opacity = 0.3 + (seed3 - Math.floor(seed3)) * 0.7;

        ctx.globalAlpha = opacity;
        ctx.beginPath();
        ctx.arc(x, y, size, 0, 2 * Math.PI);
        ctx.fill();
    }

    ctx.globalAlpha = 1.0;
}

// Marqueur parking : cadre ambre arrondi + "P" sombre, façon icône bouton 🅿 mais aux couleurs du thème.
function drawParkingMarker(ctx, cx, cy, radius, deg, sky) {
    const rad = (deg - 90) * Math.PI / 180;
    const px = cx + radius * Math.cos(rad);
    const py = cy + radius * Math.sin(rad);

    const boxSize = 16;
    const corner = 3;
    const x = px - boxSize / 2;
    const y = py - boxSize / 2;

    ctx.fillStyle = sky.parking;
    ctx.beginPath();
    ctx.moveTo(x + corner, y);
    ctx.lineTo(x + boxSize - corner, y);
    ctx.quadraticCurveTo(x + boxSize, y, x + boxSize, y + corner);
    ctx.lineTo(x + boxSize, y + boxSize - corner);
    ctx.quadraticCurveTo(x + boxSize, y + boxSize, x + boxSize - corner, y + boxSize);
    ctx.lineTo(x + corner, y + boxSize);
    ctx.quadraticCurveTo(x, y + boxSize, x, y + boxSize - corner);
    ctx.lineTo(x, y + corner);
    ctx.quadraticCurveTo(x, y, x + corner, y);
    ctx.closePath();
    ctx.fill();

    ctx.font = 'bold 12px Arial';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = sky.parkingText;
    ctx.fillText('P', px, py + 0.5);
}

// Dessiner la flèche de direction calculée (🎯) avec décompte au-dessus du compass
function drawTelescope(ctx, cx, cy, angle, countdownValue, timerColor, sky) {
    // Si pas d'angle de tracking, utiliser la position coupole
    const teleAngle = (angle !== undefined && angle !== null) ? angle : state.position;
    const teleRad = teleAngle * Math.PI / 180;

    // Dimensions de la flèche
    const arrowLength = 65;
    const arrowHeadSize = 12;
    const arrowWidth = 3;

    // Rayon du centre pour la cible 🎯
    const centerRadius = 28;

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(teleRad);

    // === FLÈCHE ===
    // Tige de la flèche (du cercle central vers l'extérieur)
    ctx.strokeStyle = sky.arrow;
    ctx.lineWidth = arrowWidth;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(0, -centerRadius - 2);
    ctx.lineTo(0, -arrowLength);
    ctx.stroke();

    // Pointe de la flèche (triangle)
    ctx.fillStyle = sky.arrow;
    ctx.beginPath();
    ctx.moveTo(0, -arrowLength - arrowHeadSize);  // Pointe
    ctx.lineTo(-arrowHeadSize/2, -arrowLength + 2);  // Coin gauche
    ctx.lineTo(arrowHeadSize/2, -arrowLength + 2);   // Coin droit
    ctx.closePath();
    ctx.fill();

    // === CERCLE CENTRAL avec 🎯 ===
    // Cercle extérieur
    ctx.fillStyle = sky.center;
    ctx.beginPath();
    ctx.arc(0, 0, centerRadius, 0, 2 * Math.PI);
    ctx.fill();

    // Bordure du cercle
    ctx.strokeStyle = sky.arrow;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.restore();

    // === 🎯 centré, occupant tout le cercle ===
    ctx.save();
    const emojiSize = centerRadius * 1.6;
    ctx.font = `${emojiSize}px serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    ctx.fillText('🎯', cx, cy + emojiSize * 0.35);
    ctx.restore();

    // === Décompte affiché au-dessus du compass (élément HTML) ===
    const countdownEl = document.getElementById('compass-countdown');
    if (countdownEl) {
        const hasTimer = countdownValue !== undefined && countdownValue !== null && countdownValue !== '--';
        if (hasTimer) {
            let timerText;
            if (typeof countdownValue === 'number') {
                timerText = Math.round(countdownValue) + 's';
            } else {
                timerText = String(countdownValue);
            }
            countdownEl.textContent = `⏱ ${timerText}`;
            countdownEl.style.color = timerColor || sky.countdown;
        } else {
            countdownEl.textContent = '';
        }
    }
}

// Dessiner une pointe de flèche triangulaire
function drawArrowHead(ctx, cx, cy, angleRad, length, color) {
    const tipX = cx + length * Math.cos(angleRad);
    const tipY = cy + length * Math.sin(angleRad);

    const arrowSize = 10;
    const arrowAngle = 0.4;

    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(tipX, tipY);
    ctx.lineTo(
        tipX - arrowSize * Math.cos(angleRad - arrowAngle),
        tipY - arrowSize * Math.sin(angleRad - arrowAngle)
    );
    ctx.lineTo(
        tipX - arrowSize * Math.cos(angleRad + arrowAngle),
        tipY - arrowSize * Math.sin(angleRad + arrowAngle)
    );
    ctx.closePath();
    ctx.fill();
}

// Légende de la boussole
function drawCompassLegend(ctx, x, y) {
    ctx.font = '10px Arial';
    ctx.textAlign = 'center';

    // CIBLE (direction calculée) en vert
    ctx.fillStyle = '#4ade80';
    ctx.fillText('● CIBLE (🎯)', x - 45, y);

    // CIMIER en ambre (aligné avec cartouche CSS --accent-amber)
    ctx.fillStyle = '#d4a055';
    ctx.fillText('● CIMIER', x + 45, y);
}

// =========================================================================
// Correction 2: Timer circulaire widget
// =========================================================================

function initTimer() {
    const timerCanvas = document.getElementById('timer-canvas');
    if (timerCanvas) {
        timerCtx = timerCanvas.getContext('2d');
    }
}

function drawTimer() {
    const timerCanvas = document.getElementById('timer-canvas');
    const timerWidget = document.getElementById('timer-widget');
    const timerSeconds = document.getElementById('timer-seconds');

    if (!timerCanvas || !timerWidget) return;

    // Initialiser le contexte si nécessaire
    if (!timerCtx) {
        timerCtx = timerCanvas.getContext('2d');
    }

    // Afficher le widget
    timerWidget.classList.remove('hidden');

    const ctx = timerCtx;
    const cx = timerCanvas.width / 2;
    const cy = timerCanvas.height / 2;
    const radius = Math.min(cx, cy) - 10;

    // Clear
    ctx.clearRect(0, 0, timerCanvas.width, timerCanvas.height);

    // Fond du cercle
    ctx.fillStyle = '#1a1a2e';
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, 2 * Math.PI);
    ctx.fill();

    // Cercle de fond (gris)
    ctx.strokeStyle = '#2d4059';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.arc(cx, cy, radius - 4, 0, 2 * Math.PI);
    ctx.stroke();

    // Calcul de la progression (clampée à 1.0 max pour éviter arc > 100% lors changement de mode)
    const remaining = countdownValue !== null ? countdownValue : 0;
    const progress = Math.min(remaining / timerTotal, 1.0);

    // Couleur selon la progression
    let color;
    if (progress > 0.5) {
        color = '#00d26a';  // Vert
    } else if (progress > 0.25) {
        color = '#ffa502';  // Orange
    } else {
        color = '#ff4757';  // Rouge
    }

    // Arc de progression (sens anti-horaire depuis le haut)
    if (progress > 0) {
        ctx.strokeStyle = color;
        ctx.lineWidth = 8;
        ctx.lineCap = 'round';
        ctx.beginPath();
        const startAngle = -Math.PI / 2;
        const endAngle = startAngle + (2 * Math.PI * progress);
        ctx.arc(cx, cy, radius - 4, startAngle, endAngle);
        ctx.stroke();
    }

    // Texte au centre
    if (timerSeconds) {
        timerSeconds.textContent = remaining > 0 ? `${remaining}s` : '--';
        timerSeconds.style.color = color;
    }
}

// =========================================================================
// Formatage des coordonnées
// =========================================================================

// Découpe sexagésimale arrondie une seule fois, sur les secondes : arrondir les
// secondes seules affichait 60'' / 60.0s au lieu de reporter (audit I3).
function decouperSexagesimal(valeur, precision) {
    const facteur = 10 ** precision;
    const total = Math.round(valeur * 3600 * facteur) / facteur;
    const unites = Math.floor(total / 3600);
    const minutes = Math.floor((total - unites * 3600) / 60);
    const secondes = total - unites * 3600 - minutes * 60;
    return [unites, minutes, secondes.toFixed(precision)];
}

/**
 * Convertit une valeur décimale en format DMS (Degrés, Minutes, Secondes)
 * Ex: -1.59 → "-1°35'24''"
 * @param {number} decimal - Valeur en degrés décimaux
 * @param {number} precision - Nombre de décimales pour les secondes (défaut: 0)
 * @returns {string} Format DMS
 */
function formatDMS(decimal, precision = 0) {
    if (decimal === null || decimal === undefined || isNaN(decimal)) {
        return '--';
    }

    const sign = decimal < 0 ? '-' : '';
    const absVal = Math.abs(decimal);

    const [degrees, minutes, secStr] = decouperSexagesimal(absVal, precision);

    return `${sign}${degrees}°${minutes}'${secStr}''`;
}

/**
 * Convertit une valeur en degrés vers le format horaire HMS (Heures, Minutes, Secondes)
 * Utilisé pour l'Ascension Droite (RA) : 1h = 15°
 * Ex: 45.0° → "3h00m00s"
 * @param {number} degrees - Valeur en degrés
 * @param {number} precision - Nombre de décimales pour les secondes (défaut: 0)
 * @returns {string} Format HMS
 */
function formatHMS(degrees, precision = 0) {
    if (degrees === null || degrees === undefined || isNaN(degrees)) {
        return '--';
    }

    // Convertir degrés en heures (1h = 15°)
    const hours = degrees / 15;
    const absHours = Math.abs(hours);

    const [h, m, secStr] = decouperSexagesimal(absHours, precision);

    return `${h}h${m.toString().padStart(2, '0')}m${secStr.padStart(2, '0')}s`;
}

// =========================================================================
// Logging
// =========================================================================

function log(message, type = 'info') {
    // Utiliser le store Alpine.js pour les logs réactifs
    const store = Alpine.store('dashboard');
    if (store) {
        store.addLog(message, type);
    }
}

// Alias pour les appels legacy (addLog utilisé dans updateTrackingDisplay)
function addLog(message, type = 'info') {
    log(message, type);
}

// =========================================================================
// Update Notification System
// =========================================================================

// Update modal: éléments gérés via Alpine.js store + getElementById ponctuel

// Store update data
let updateData = null;

/**
 * Check for updates.
 * @param {boolean} showUpToDate - If true, show feedback when already up to date
 */
async function checkForUpdates(showUpToDate = false) {
    try {
        const response = await fetch('/api/health/update/check/');
        // Tout échec se voit dans le journal (22/11 : bouton MAJ muet pendant 17 jours)
        const result = await response.json().catch(() => ({}));

        if (!response.ok || result.error) {
            log(result.error || `Vérification des mises à jour impossible (HTTP ${response.status})`, 'warning');
            return;
        }

        if (result.update_available) {
            updateData = result;
            showUpdateBadge();
            showUpdateModal(result);
            log(`Mise a jour disponible: ${result.commits_behind} commit(s)`, 'info');
        } else {
            hideUpdateBadge();
            if (showUpToDate) {
                log('Systeme a jour', 'success');
            }
        }
    } catch (error) {
        log(`Vérification des mises à jour impossible (${error.message})`, 'warning');
    }
}

/**
 * Manual update check triggered by the header button.
 * Shows loading state and feedback.
 */
async function manualCheckForUpdates() {
    const btn = elements.btnCheckUpdate;
    if (!btn) return;

    // Set loading state
    btn.classList.add('checking');
    btn.disabled = true;

    try {
        await checkForUpdates(true);
    } finally {
        // Remove loading state
        btn.classList.remove('checking');
        btn.disabled = false;
    }
}

/**
 * Show the update badge on the header button.
 */
function showUpdateBadge() {
    if (elements.updateBadge) elements.updateBadge.classList.remove('hidden');
    if (elements.btnCheckUpdate) elements.btnCheckUpdate.classList.add('has-update');
}

/**
 * Hide the update badge on the header button.
 */
function hideUpdateBadge() {
    if (elements.updateBadge) elements.updateBadge.classList.add('hidden');
    if (elements.btnCheckUpdate) elements.btnCheckUpdate.classList.remove('has-update');
}

/**
 * Show the update modal with version info.
 * @param {Object} data - Update check result
 */
function showUpdateModal(data) {
    const store = Alpine.store('dashboard');
    const el = (id) => document.getElementById(id);

    // Populate version info
    const currentVersion = el('update-current-version');
    const currentCommit = el('update-current-commit');
    const newVersion = el('update-new-version');
    const commitsBehind = el('update-commits-behind');

    if (currentVersion) currentVersion.textContent = `v${data.local_version}`;
    if (currentCommit) currentCommit.textContent = `(${data.local_commit})`;
    if (newVersion) {
        const ver = data.remote_version && data.remote_version !== 'unknown'
            ? `v${data.remote_version}` : data.remote_commit;
        newVersion.textContent = ver;
    }
    if (commitsBehind) commitsBehind.textContent = `+${data.commits_behind} commit(s)`;

    // Populate commit messages (toujours remplies, affichées seulement après clic "Détails")
    const changesList = el('update-changes-list');
    if (changesList) {
        changesList.innerHTML = '';
        (data.commit_messages || []).forEach(msg => {
            const li = document.createElement('li');
            li.textContent = msg;
            changesList.appendChild(li);
        });
    }

    // Populate files changed
    const filesList = el('update-files-list');
    const filesBlock = el('update-files-changed');
    if (filesList && filesBlock) {
        filesList.innerHTML = '';
        const files = data.files_changed || [];
        if (files.length > 0) {
            files.forEach(f => {
                const li = document.createElement('li');
                li.textContent = f;
                filesList.appendChild(li);
            });
            filesBlock.classList.remove('hidden');
        } else {
            filesBlock.classList.add('hidden');
        }
    }

    // Avertissement config utilisateur impactée
    const configWarning = el('update-config-warning');
    const configList = el('update-config-affected-list');
    const affected = data.config_files_affected || [];
    if (configWarning && configList) {
        configList.innerHTML = '';
        if (affected.length > 0) {
            affected.forEach(f => {
                const li = document.createElement('li');
                li.innerHTML = `<code>${f}</code>`;
                configList.appendChild(li);
            });
            configWarning.classList.remove('hidden');
        } else {
            configWarning.classList.add('hidden');
        }
    }

    // Détails dépliables : cachés par défaut, bouton "Voir les détails" toggle
    const details = el('update-details');
    if (details) details.classList.add('hidden');
    const btnDetails = el('btn-update-details');
    if (btnDetails) btnDetails.textContent = 'Voir les détails';

    // Reset state + show modal
    store.updateShowProgress = false;
    store.updateShowError = false;
    store.updateButtonsDisabled = false;
    store.updateModalVisible = true;
}

/**
 * Toggle the details section (commits + files changed).
 */
function toggleUpdateDetails() {
    const details = document.getElementById('update-details');
    const btn = document.getElementById('btn-update-details');
    if (!details || !btn) return;
    const hidden = details.classList.toggle('hidden');
    btn.textContent = hidden ? 'Voir les détails' : 'Masquer les détails';
}

/**
 * Hide the update modal (dismiss until next page load).
 */
function hideUpdateModal() {
    Alpine.store('dashboard').updateModalVisible = false;
}

/**
 * Apply the update.
 * Lance le script côté serveur (détaché) puis poll /api/health/update/status/
 * jusqu'à done=true. Recharge la page quand Django revient.
 *
 * `data/config.json` est dé-tracké et auto-migré au boot : la MàJ s'applique
 * directement, sans arbitrage de config.
 */
async function applyUpdate() {
    const store = Alpine.store('dashboard');

    store.updateShowProgress = true;
    store.updateShowError = false;
    store.updateButtonsDisabled = true;
    updateProgressUI({phase: 'starting', step: 0, total: 5, message: 'Lancement...'});
    log('Mise a jour lancée', 'info');

    try {
        const response = await fetch('/api/health/update/apply/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({}),
        });

        const result = await response.json();
        if (!result.success) {
            showUpdateError(result.error || 'Erreur inconnue');
            log(`Erreur lancement MàJ : ${result.error}`, 'error');
            return;
        }
        log(`Script détaché : ${result.detach_info}`, 'success');
    } catch (error) {
        // Django ne répond plus = il est peut-être déjà en cours de restart
        // Le script écrit dans un fichier, on va poll quand même.
        log('Réponse API perdue — on poll le status tout de même', 'warning');
    }

    // Polling du status du script (survit aux restarts Django)
    await pollUpdateStatus();
}

/**
 * Poll /api/health/update/status/ toutes les 1s, MAX 4 minutes.
 *
 * Gère trois cas :
 *   - Status success=true, done=true  → reload page
 *   - Status success=false, done=true → afficher erreur
 *   - Fetch échoue (Django down pendant restart) → on continue de poll
 */
async function pollUpdateStatus() {
    const maxAttempts = 240;  // 240 * 1s = 4 min
    let consecutiveFailures = 0;
    let lastStatus = null;

    for (let attempt = 0; attempt < maxAttempts; attempt++) {
        try {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 2000);
            const response = await fetch('/api/health/update/status/', {
                signal: controller.signal
            });
            clearTimeout(timeoutId);

            if (response.ok) {
                const status = await response.json();
                consecutiveFailures = 0;
                lastStatus = status;
                updateProgressUI(status);

                if (status.done) {
                    if (status.success === true) {
                        log('Mise à jour terminée — rechargement...', 'success');
                        await sleep(1500);  // laisse Django finir son restart
                        window.location.reload();
                        return;
                    } else if (status.success === false) {
                        showUpdateError(status.error || status.message || 'Échec de la MàJ');
                        log(`Échec MàJ : ${status.error || status.message}`, 'error');
                        return;
                    }
                    // done=true mais success=null → état bizarre, idle
                    if (status.phase === 'idle') {
                        // Aucune MàJ en cours — cas limite après timeout ancien status
                        // On continue de poll un peu au cas où le script démarre tard
                    }
                }
            } else {
                consecutiveFailures += 1;
            }
        } catch (e) {
            // Django down (probablement restart en cours) — on continue
            consecutiveFailures += 1;
            updateProgressUI({
                phase: lastStatus?.phase || 'restart',
                step: lastStatus?.step || 5,
                total: 5,
                message: 'Redémarrage de Django...'
            });
        }
        await sleep(1000);
    }

    // Timeout : Django n'est pas revenu en 4 min
    showUpdateError('Timeout : Django ne répond plus après 4 minutes. '
        + 'Consultez logs/update.log et rechargez la page manuellement.');
}

const PHASE_LABELS = {
    starting: 'Démarrage',
    stop_services: 'Arrêt services',
    fetch: 'Récupération code',
    deps: 'Dépendances',
    services: 'Installation services',
    restart: 'Redémarrage',
    done: 'Terminé',
    error: 'Erreur',
    idle: 'Inactif',
};

/**
 * Met à jour la barre de progression et les libellés selon le status reçu.
 */
function updateProgressUI(status) {
    const phaseEl = document.getElementById('update-progress-phase');
    const stepEl = document.getElementById('update-progress-step');
    const textEl = document.getElementById('update-progress-text');
    const barEl = document.getElementById('update-progress-bar');

    const total = status.total || 5;
    const step = status.step || 0;
    const percent = Math.min(100, Math.round((step / total) * 100));

    if (phaseEl) phaseEl.textContent = PHASE_LABELS[status.phase] || status.phase || '--';
    if (stepEl) stepEl.textContent = `${step}/${total}`;
    if (textEl) textEl.textContent = status.message || '...';
    if (barEl) barEl.style.width = `${percent}%`;
}

/**
 * Show an error message in the update modal.
 */
function showUpdateError(message) {
    const store = Alpine.store('dashboard');
    store.updateShowProgress = false;
    store.updateShowError = true;
    store.updateButtonsDisabled = false;
    const errorText = document.getElementById('update-error-text');
    if (errorText) errorText.textContent = message;
}

/**
 * Sleep utility function.
 * @param {number} ms - Milliseconds to sleep
 * @returns {Promise} Resolves after the specified time
 */
function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

/**
 * Initialize update event listeners.
 */
function initUpdateListeners() {
    const btnLater = document.getElementById('btn-update-later');
    const btnNow = document.getElementById('btn-update-now');
    const btnDetails = document.getElementById('btn-update-details');
    if (btnLater) btnLater.addEventListener('click', hideUpdateModal);
    if (btnNow) btnNow.addEventListener('click', () => applyUpdate());
    if (btnDetails) btnDetails.addEventListener('click', toggleUpdateDetails);

    // Header update check button
    if (elements.btnCheckUpdate) {
        elements.btnCheckUpdate.addEventListener('click', manualCheckForUpdates);
    }
}

// Initialize update system after page load
document.addEventListener('DOMContentLoaded', () => {
    // Initialize update event listeners
    initUpdateListeners();

    // Check for updates after a short delay (don't block initial load)
    setTimeout(checkForUpdates, 3000);
});
