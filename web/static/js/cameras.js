// Caméras Tapo du dashboard (v6.34). Depuis 6.38.2, deux vues en permanence :
// le ciel en haut, Cimier ou Accès en bas. Chaque vue a sa boucle d'images,
// son état d'erreur et son plein écran ; le serveur garde un cache par caméra.
(() => {
    const panel = document.getElementById('cameras');
    if (!panel) return;
    const hhmmss = (d) => d.toLocaleTimeString('fr-FR');

    function viewer(root, configured, refreshMs) {
        const cams = root.dataset.cams.split(' ').filter((c) => configured.includes(c));
        if (!cams.length) return;
        const storageKey = root.dataset.storage;
        const img = root.querySelector('.cameras-img');
        const status = root.querySelector('.cameras-status');
        const fsButton = root.querySelector('.cameras-fs');
        const tabs = [...root.querySelectorAll('.cameras-tab')];

        let current = (storageKey && localStorage.getItem(storageKey)) || cams[0];
        if (!cams.includes(current)) current = cams[0];
        let generation = 0;   // invalide une requête en vol après bascule
        let timer = null;
        let lastOk = null;
        let objectUrl = null;

        const isFull = () => root.classList.contains('cameras-viewer--full');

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
            if (storageKey) localStorage.setItem(storageKey, cam);
            tabs.forEach((t) => t.setAttribute('aria-pressed', String(t.dataset.cam === cam)));
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            objectUrl = null;
            img.removeAttribute('src');
            lastOk = null;
            showStatus('Connexion…', false);
            loadNext();
        }

        function setFull(full) {
            root.classList.toggle('cameras-viewer--full', full);
            fsButton.setAttribute('aria-pressed', String(full));
            fsButton.setAttribute('aria-label', full ? 'Quitter le plein écran' : 'Plein écran');
            loadNext();   // bascule vignette ↔ HD tout de suite
        }

        tabs.forEach((t) => {
            t.disabled = !cams.includes(t.dataset.cam);
            t.addEventListener('click', () => {
                if (t.dataset.cam !== current) select(t.dataset.cam);
            });
        });
        fsButton.addEventListener('click', () => setFull(!isFull()));
        root.querySelector('.cameras-view').addEventListener('click', () => {
            if (isFull()) setFull(false);
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && isFull()) setFull(false);
        });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) loadNext();
        });

        root.classList.remove('hidden');
        select(current);
        return true;
    }

    async function init() {
        let info;
        try {
            info = await (await fetch('/api/cameras/')).json();
        } catch {
            return;   // cadre laissé masqué
        }
        if (!info.enabled) return;
        const refreshMs = Math.max(1, info.refresh_s) * 1000;
        const configured = info.cameras.filter((c) => c.configured).map((c) => c.id);
        const shown = [...panel.querySelectorAll('.cameras-viewer')]
            .map((root) => viewer(root, configured, refreshMs))
            .filter(Boolean);
        if (shown.length) panel.classList.remove('hidden');
    }

    init();
})();
