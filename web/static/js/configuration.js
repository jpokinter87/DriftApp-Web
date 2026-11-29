// Page Configuration (chantier B) — formulaire accordéon auto-généré.
// Charge {schema, values} depuis /api/configuration/, édite localement, POST au save.

function getCookie(name) {
  const m = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)');
  return m ? m.pop() : '';
}

function deepGet(obj, path) {
  return path.split('.').reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

function deepSet(obj, path, value) {
  const keys = path.split('.');
  let cur = obj;
  for (let i = 0; i < keys.length - 1; i++) {
    if (typeof cur[keys[i]] !== 'object' || cur[keys[i]] === null) cur[keys[i]] = {};
    cur = cur[keys[i]];
  }
  cur[keys[keys.length - 1]] = value;
}

function configPage() {
  return {
    schema: [],
    values: {},
    open: {},
    dirty: false,
    saving: false,
    loading: true,
    error: '',
    notice: '',

    // Redémarrage des services : une valeur enregistrée ne prend effet
    // qu'après relance des services qui lisent config.json.
    confirmRestart: false,
    restarting: false,
    trackingObject: null,
    restartResult: null,

    get normalSections() { return this.schema.filter((s) => !s.advanced); },
    get advancedSections() { return this.schema.filter((s) => s.advanced); },

    async load() {
      try {
        const resp = await fetch('/api/configuration/');
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        const body = await resp.json();
        this.schema = body.schema;
        this.values = body.values;
        // Toutes les sections fermées par défaut — ouvertes seulement au clic.
        this.schema.forEach((s) => { this.open[s.key] = false; });
        this.open['__advanced__'] = false;
      } catch (e) {
        this.error = 'Impossible de charger la configuration : ' + e.message;
      } finally {
        this.loading = false;
      }
    },

    toggle(key) {
      // Ouverture unique : ouvrir une section ferme celle qu'on quitte.
      const wasOpen = this.open[key];
      Object.keys(this.open).forEach((k) => { this.open[k] = false; });
      this.open[key] = !wasOpen;
    },

    lastGroup(section, field) {
      // Renvoie le group du champ précédent pour n'afficher l'en-tête qu'au changement.
      const idx = section.fields.indexOf(field);
      return idx > 0 ? section.fields[idx - 1].group : null;
    },

    renderField(field) {
      const val = deepGet(this.values, field.path);
      const label = `<span class="cfg-label">${field.label}</span>`;
      const onChange = `onchange="window.__configSet('${field.path}', this, '${field.type}')"`;
      let input;
      if (field.type === 'bool') {
        // Case de 28 px et ligne entière cliquable (<label>) : 22 px se ratait au doigt (audit I3).
        input = `<input type="checkbox" class="cfg-input" style="flex:none;width:28px;height:28px" ${val ? 'checked' : ''} ${onChange}>`;
        const aideCase = field.help ? `<div class="cfg-help-text">${field.help}</div>` : '';
        return `<label class="cfg-row" style="cursor:pointer">${label}${input}</label>${aideCase}`;
      } else if (field.enum) {
        const opts = field.enum
          .map((o) => `<option value="${o}" ${o === val ? 'selected' : ''}>${o}</option>`)
          .join('');
        input = `<select class="cfg-input" ${onChange}>${opts}</select>`;
      } else if (field.type === 'int' || field.type === 'float') {
        const step = field.type === 'int' ? '1' : 'any';
        input = `<input type="number" step="${step}" class="cfg-input" value="${val}" ${onChange}>`;
      } else {
        const safe = (val == null ? '' : String(val)).replace(/"/g, '&quot;');
        input = `<input type="text" class="cfg-input" value="${safe}" ${onChange}>`;
      }
      // Aide toujours visible sous le champ (pas de survol → compatible tactile).
      const help = field.help ? `<div class="cfg-help-text">${field.help}</div>` : '';
      return `<div class="cfg-row">${label}${input}</div>${help}`;
    },

    async save() {
      this.saving = true;
      this.notice = '';
      this.error = '';
      try {
        const resp = await fetch('/api/configuration/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
          body: JSON.stringify(this.values),
        });
        const body = await resp.json();
        if (!resp.ok) {
          this.error = body.path ? `${body.error} (${body.path})` : body.error || 'Erreur';
          return;
        }
        this.notice = body.message || 'Configuration enregistrée — redémarrage requis.';
        this.dirty = false;
      } catch (e) {
        this.error = 'Échec de la sauvegarde : ' + e.message;
      } finally {
        this.saving = false;
      }
    },

    /**
     * Ouvre la confirmation, après avoir cherché si un suivi est en cours :
     * relancer motor_service coupe la session et relance la calibration au
     * boot — la coupole bouge. L'utilisateur doit le savoir avant de valider.
     */
    async askRestart() {
      this.restartResult = null;
      this.trackingObject = null;
      try {
        const resp = await fetch('/api/health/motor/');
        const body = await resp.json();
        this.trackingObject = (body.details || {}).tracking_object || null;
      } catch (e) {
        // Motor Service injoignable : pas de suivi à interrompre.
      }
      this.confirmRestart = true;
    },

    async restart() {
      this.restarting = true;
      this.error = '';
      this.notice = '';
      try {
        const resp = await fetch('/api/health/restart/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
        });
        const body = await resp.json();
        this.restartResult = body.services || [];
        if (!resp.ok || !body.success) {
          this.error = 'Redémarrage échoué : ' + (body.error || 'HTTP ' + resp.status);
        } else {
          this.notice = body.message || 'Services redémarrés';
        }
      } catch (e) {
        this.error = 'Redémarrage échoué : ' + e.message;
      } finally {
        this.restarting = false;
        this.confirmRestart = false;
      }
    },

    init() {
      // Pont pour les inputs rendus via x-html (hors portée Alpine).
      window.__configSet = (path, el, type) => {
        let v;
        if (type === 'bool') v = el.checked;
        else if (type === 'int') v = parseInt(el.value, 10);
        else if (type === 'float') v = parseFloat(el.value);
        else v = el.value;
        if ((type === 'int' || type === 'float') && Number.isNaN(v)) v = el.value; // laisse le backend rejeter
        deepSet(this.values, path, v);
        this.dirty = true;
        this.notice = '';
      };
    },
  };
}
