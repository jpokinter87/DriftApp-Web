// Caméras Tapo sous la boussole (v6.34).
// Une image JPEG capturée par Django (/api/cameras/<id>/snapshot.jpg) toutes les
// refresh_s secondes. L'image suivante n'est demandée qu'une fois la précédente
// reçue (pas d'accumulation si le Pi ou le réseau rame) ; en erreur, la dernière
// image reste affichée avec l'heure. Plein écran = calque CSS (le kiosque est
// déjà en plein écran), flux HD ; le même bouton, un tap sur l'image ou Échap
// ramène à la vignette.
(() => {
    const STORAGE_KEY = 'driftapp.camera';
    const panel = document.getElementById('cameras');
    if (!panel) return;
    const img = document.getElementById('cameras-img');
    const status = document.getElementById('cameras-status');
    const fsButton = document.getElementById('cameras-fullscreen');
    const tabs = [...panel.querySelectorAll('.cameras-tab')];

    let current = localStorage.getItem(STORAGE_KEY) || 'ciel';
    let refreshMs = 3000;
    let generation = 0;   // invalide une requête en vol après bascule
    let timer = null;
    let lastOk = null;
    let objectUrl = null;

    const isFull = () => panel.classList.contains('cameras-panel--full');
    const hhmmss = (d) => d.toLocaleTimeString('fr-FR');

    function showStatus(text, isError) {
        status.textContent = text;
        status.classList.toggle('error', isError);
    }

    async function loadNext() {
        clearTimeout(timer);
        if (document.hidden) return;   // repris par visibilitychange
        const gen = ++generation;
        const url = `/api/cameras/${current}/snapshot.jpg${isFull() ? '?hd=1' : ''}`;
        try {
            const resp = await fetch(url, { cache: 'no-store' });
            if (gen !== generation) return;
            if (!resp.ok) {
                const body = await resp.json().catch(() => ({}));
                throw new Error(body.error || `Erreur ${resp.status}`);
            }
            const blob = await resp.blob();
            if (gen !== generation) return;
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            objectUrl = URL.createObjectURL(blob);
            img.src = objectUrl;
            lastOk = new Date();
            showStatus(hhmmss(lastOk), false);
        } catch (err) {
            if (gen !== generation) return;
            const since = lastOk ? ` · dernière image ${hhmmss(lastOk)}` : '';
            showStatus(`${err.message}${since}`, true);
        }
        timer = setTimeout(loadNext, refreshMs);
    }

    function select(cam) {
        current = cam;
        localStorage.setItem(STORAGE_KEY, cam);
        tabs.forEach((t) => t.setAttribute('aria-pressed', String(t.dataset.cam === cam)));
        // Pas d'image de l'autre caméra pendant le chargement.
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        objectUrl = null;
        img.removeAttribute('src');
        lastOk = null;
        showStatus('Connexion…', false);
        loadNext();
    }

    function setFull(full) {
        panel.classList.toggle('cameras-panel--full', full);
        fsButton.setAttribute('aria-pressed', String(full));
        fsButton.setAttribute('aria-label', full ? 'Quitter le plein écran' : 'Plein écran');
        loadNext();   // bascule vignette ↔ HD tout de suite
    }

    async function init() {
        let info;
        try {
            info = await (await fetch('/api/cameras/')).json();
        } catch {
            return;   // cadre laissé masqué
        }
        if (!info.enabled) return;
        refreshMs = Math.max(1, info.refresh_s) * 1000;
        const configured = info.cameras.filter((c) => c.configured).map((c) => c.id);
        if (!configured.length) return;
        tabs.forEach((t) => { t.disabled = !configured.includes(t.dataset.cam); });
        if (!configured.includes(current)) current = configured[0];

        tabs.forEach((t) => t.addEventListener('click', () => {
            if (t.dataset.cam !== current) select(t.dataset.cam);
        }));
        fsButton.addEventListener('click', () => setFull(!isFull()));
        // En plein écran, un tap sur l'image ramène au dashboard (comme l'icône).
        panel.querySelector('.cameras-view').addEventListener('click', () => {
            if (isFull()) setFull(false);
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && isFull()) setFull(false);
        });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) loadNext();
        });

        panel.classList.remove('hidden');
        select(current);
    }

    init();
})();
