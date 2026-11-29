#!/bin/bash
# =============================================================================
# update_driftapp.sh - Mise à jour DriftApp Web (v5.12.0)
# =============================================================================
# Lancé par Django via `sudo` (NOPASSWD whitelist : setup/driftapp-updater.sudoers).
# S'auto-détache en background et écrit sa progression dans :
#   - logs/update_status.json : état machine-readable (phase, step/total, done)
#   - logs/update.log         : log texte détaillé pour debug
#
# Étapes (5 au total) :
#   1. stop_services : stop motor_service, ems22d, cimier_service, asiair_monitor
#   2. fetch         : stash + pull (préserve les modifs locales de l'utilisateur)
#   3. deps          : uv sync --extra dev --frozen --inexact (n'altère jamais uv.lock)
#   4. services      : install .service + daemon-reload
#   5. restart       : start ems22d, motor_service, cimier_service, asiair_monitor, driftapp_web
#
# Préservation des fichiers utilisateur :
#   stash + pop avec priorité user (comportement v5.8.0). Fichiers trackés
#   modifiés → backup en <file>.user_backup.<ts>, version upstream conflictuelle
#   disponible en <file>.upstream. `data/config.json` est dé-tracké et auto-migré
#   au boot : le pull ne le touche pas, il n'apparaît pas dans le stash.
#
# Usage :
#   sudo ./scripts/update_driftapp.sh                           # mode UI détaché
#   sudo ./scripts/update_driftapp.sh --detached                # mode background
#   sudo ./scripts/update_driftapp.sh --foreground              # mode manuel (debug)
# =============================================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG_DIR="$PROJECT_DIR/logs"
STATUS_FILE="$LOG_DIR/update_status.json"
LOG_FILE="$LOG_DIR/update.log"
SERVICE_DIR="/etc/systemd/system"
TIMESTAMP="$(date '+%Y%m%d_%H%M%S')"
TOTAL=5

mkdir -p "$LOG_DIR"

# =============================================================================
# Parse args : --detached, --foreground
# =============================================================================
RUN_MODE=""
while [ $# -gt 0 ]; do
    case "$1" in
        --detached|--foreground)
            RUN_MODE="$1"
            shift
            ;;
        *)
            shift
            ;;
    esac
done

# =============================================================================
# Détachement automatique (sauf --detached ou --foreground)
# =============================================================================
if [ "$RUN_MODE" != "--detached" ] && [ "$RUN_MODE" != "--foreground" ]; then
    # Une MAJ déjà en cours (double clic) : ne pas vider son journal.
    exec 9>"$LOG_DIR/.update.lock"
    if ! flock -n 9; then
        echo "Une mise à jour est déjà en cours" >&2
        exit 1
    fi
    exec 9>&-
    # Réinitialiser le status + log pour cette session
    : > "$LOG_FILE"
    nohup "$0" --detached >> "$LOG_FILE" 2>&1 &
    echo "UPDATE_STARTED pid=$!"
    exit 0
fi

# =============================================================================
# Helpers
# =============================================================================
now() { date '+%Y-%m-%d %H:%M:%S'; }
log() { echo "[$(now)] $*"; }

# Échappe une string pour JSON (backslash, quotes, newlines)
json_escape() {
    python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))' <<< "$1"
}

write_status() {
    # write_status <phase> <step> <message> [success:null|true|false] [done:true|false] [error:""]
    local phase="$1" step="$2" message="$3"
    local success="${4:-null}" done_flag="${5:-false}" error_raw="${6:-}"
    local message_json error_json
    message_json="$(json_escape "$message")"
    if [ -n "$error_raw" ]; then
        error_json="$(json_escape "$error_raw")"
    else
        error_json="null"
    fi
    cat > "$STATUS_FILE" <<EOF
{
  "phase": "$phase",
  "step": $step,
  "total": $TOTAL,
  "message": $message_json,
  "success": $success,
  "done": $done_flag,
  "error": $error_json,
  "timestamp": "$(now)"
}
EOF
    # Permissions lisibles par Django
    chmod 0644 "$STATUS_FILE" 2>/dev/null || true
}

# Détermine l'utilisateur propriétaire du dépôt (pour git en non-root)
if [ -d "$PROJECT_DIR/.git" ]; then
    REPO_OWNER="$(stat -c '%U' "$PROJECT_DIR/.git" 2>/dev/null || echo 'slenk')"
else
    REPO_OWNER="${SUDO_USER:-slenk}"
fi
run_as_owner() { sudo -u "$REPO_OWNER" "$@"; }

# Une seule MAJ à la fois (double clic sur le bouton MAJ).
exec 9>"$LOG_DIR/.update.lock"
if ! flock -n 9; then
    log "Une mise à jour est déjà en cours — abandon"
    exit 0
fi

# Ce qui a mal tourné sans bloquer la MAJ : rapporté dans le bilan final.
AVERTISSEMENTS=()

start_service() {
    local svc="$1"
    systemctl enable "$svc" 2>/dev/null || true
    systemctl restart "$svc"
    sleep 2
    if systemctl is-active --quiet "$svc"; then
        log "$svc actif"
    else
        log "ERREUR : $svc non actif"
        AVERTISSEMENTS+=("$svc non actif")
        journalctl -u "$svc" -n 10 --no-pager 2>/dev/null >> "$LOG_FILE" || true
    fi
}

# Services arrêtés à l'étape 1 (Django tourne toujours : il porte la requête).
relancer_services() {
    start_service "ems22d.service"
    start_service "motor_service.service"
    start_service "cimier_service.service"
    start_service "asiair_monitor.service"
}

# =============================================================================
# Démarrage
# =============================================================================
write_status "starting" 0 "Démarrage de la mise à jour..."
log "=== Mise à jour DriftApp Web ==="
log "Projet : $PROJECT_DIR | Owner dépôt : $REPO_OWNER | TS : $TIMESTAMP"

# =============================================================================
# ÉTAPE 1/5 : arrêt services moteur/encodeur
# =============================================================================
write_status "stop_services" 1 "Arrêt des services (moteur, encodeur, cimier)..."
log "--- Étape 1/5 : Arrêt services ---"

stop_service() {
    local svc="$1"
    log "Stop $svc"
    systemctl stop "$svc" 2>/dev/null || true
    for _ in 1 2 3 4 5; do
        systemctl is-active --quiet "$svc" 2>/dev/null || return 0
        sleep 1
    done
    log "Forçage kill $svc"
    systemctl kill "$svc" 2>/dev/null || true
    sleep 2
    systemctl is-active --quiet "$svc" && log "WARN : $svc toujours actif" || true
}

stop_service "motor_service.service"
stop_service "ems22d.service"
stop_service "cimier_service.service"
stop_service "asiair_monitor.service"
pkill -f "motor_service.py" 2>/dev/null || true
sleep 1

# =============================================================================
# ÉTAPE 2/5 : fetch (stash + pull avec préservation config user)
# =============================================================================
write_status "fetch" 2 "Téléchargement des mises à jour (git)..."
log "--- Étape 2/5 : stash + pull ---"

cd "$PROJECT_DIR" || { write_status "fetch" 2 "cd échoué" false true "cd $PROJECT_DIR"; exit 1; }
chown -R "$REPO_OWNER:$REPO_OWNER" "$PROJECT_DIR/.git" 2>/dev/null || true

OLD_COMMIT="$(run_as_owner git rev-parse --short HEAD 2>/dev/null || echo 'unknown')"
log "HEAD avant : $OLD_COMMIT"

# uv.lock : fichier de lock généré, jamais une personnalisation utilisateur.
# Le Pi ne doit plus le réécrire (cf. `uv sync --frozen`, étape 3), mais s'il a
# divergé localement (run antérieur sans --frozen, version uv différente), on le
# ramène à l'état du dépôt AVANT le stash/pull, pour qu'il ne soit ni stashé ni
# en collision avec la version upstream. C'est la cause historique des blocages
# OTA (« supprimer uv.lock à la main »).
if run_as_owner git ls-files --error-unmatch uv.lock >/dev/null 2>&1; then
    # tracké : annuler les modifs locales — le pull fast-forward la version upstream
    if run_as_owner git checkout -- uv.lock >> "$LOG_FILE" 2>&1; then
        log "uv.lock : modifs locales annulées (suivra l'upstream)"
    fi
elif [ -f "$PROJECT_DIR/uv.lock" ]; then
    # untracked (détrack passé) : le retirer pour ne pas bloquer le merge ; le pull le recrée
    rm -f "$PROJECT_DIR/uv.lock" && log "uv.lock untracked retiré (sera repris de l'upstream)"
fi

# Liste des fichiers trackés modifiés (staged + unstaged)
MODIFIED_FILES="$(run_as_owner git status --porcelain 2>/dev/null \
    | awk '/^[ MADRCU?][MADRCU]|^[MADRCU][ MADRCU]/ {print $2}' \
    | sort -u)"

# Backup des fichiers modifiés par l'utilisateur
STASH_APPLIED=false
if [ -n "$MODIFIED_FILES" ]; then
    log "Fichiers modifiés localement :"
    while IFS= read -r f; do
        [ -z "$f" ] && continue
        log "  - $f"
        if [ -f "$PROJECT_DIR/$f" ]; then
            cp -p "$PROJECT_DIR/$f" "$PROJECT_DIR/$f.user_backup.$TIMESTAMP" 2>/dev/null || true
        fi
    done <<< "$MODIFIED_FILES"

    # `git stash push` (sans -u/--include-untracked) ne stashe QUE les fichiers
    # trackés modifiés et laisse les untracked en place — exactement l'intention.
    # NE PAS suffixer --include-untracked d'une valeur : c'est un booléen, git
    # refuse la valeur, le stash échoue et le pull se fait sur arbre sale (cause
    # racine du blocage OTA depuis v5.8.0 — retour terrain 2026-06-01).
    log "Création du stash..."
    if run_as_owner git stash push \
        -m "driftapp-auto-$TIMESTAMP" >> "$LOG_FILE" 2>&1; then
        STASH_APPLIED=true
        log "Stash créé"
    else
        log "Stash échoué — on tente le pull avec les modifs en place"
    fi
fi

# Fetch puis pull
log "git fetch origin main..."
run_as_owner git fetch origin main >> "$LOG_FILE" 2>&1 || log "WARN : fetch échoué"

log "git pull --ff-only origin main..."
if run_as_owner git pull --ff-only origin main >> "$LOG_FILE" 2>&1; then
    NEW_COMMIT="$(run_as_owner git rev-parse --short HEAD)"
    log "Pull OK : $OLD_COMMIT → $NEW_COMMIT"
else
    log "ERREUR : pull échoué"
    # Restaurer stash si pull a raté
    if [ "$STASH_APPLIED" = true ]; then
        run_as_owner git stash pop >> "$LOG_FILE" 2>&1 || true
    fi
    # Sans ce redémarrage, l'observatoire reste sans moteur ni protection pluie.
    log "Redémarrage des services sur l'ancien code"
    relancer_services
    write_status "fetch" 2 "Échec du git pull (voir update.log)" false true "git pull failed"
    exit 1
fi

# Pop stash avec stratégie de préservation utilisateur
if [ "$STASH_APPLIED" = true ]; then
    log "Restauration des modifs locales (priorité utilisateur en cas de conflit)..."
    if run_as_owner git stash pop >> "$LOG_FILE" 2>&1; then
        log "Stash restauré sans conflit"
    else
        log "Conflits détectés — résolution avec priorité utilisateur"
        CONFLICTS="$(run_as_owner git diff --name-only --diff-filter=U 2>/dev/null)"
        if [ -n "$CONFLICTS" ]; then
            while IFS= read -r f; do
                [ -z "$f" ] && continue
                log "Conflit : $f → version user gardée, upstream en $f.upstream"
                # Version upstream = celle qui vient d'être pull (stage 2 = HEAD ;
                # le stage 1 est l'ancêtre commun d'avant le pull)
                run_as_owner git show ":2:$f" > "$PROJECT_DIR/$f.upstream" 2>/dev/null \
                    || run_as_owner git show HEAD:"$f" > "$PROJECT_DIR/$f.upstream" 2>/dev/null \
                    || log "WARN : impossible d'extraire la version upstream de $f"
                # Garder la version user (stash = stage 3 = theirs dans un stash pop)
                run_as_owner git checkout --theirs -- "$f" 2>/dev/null || true
                run_as_owner git reset HEAD -- "$f" 2>/dev/null || true
            done <<< "$CONFLICTS"
            run_as_owner git stash drop 2>/dev/null || true
        fi
    fi
fi

# =============================================================================
# ÉTAPE 3/5 : uv sync
# =============================================================================
write_status "deps" 3 "Synchronisation des dépendances Python (uv sync)..."
log "--- Étape 3/5 : uv sync ---"

# Le script tourne en root (sudo, PATH réduit) : uv, installé pour l'utilisateur
# du dépôt dans ~/.local/bin, n'y est pas. Sans cette recherche l'étape était
# sautée à chaque MAJ (« uv non installé », terrain 23/10/2026).
trouver_uv() {
    local cand
    for cand in "$(command -v uv 2>/dev/null)" "$1/.local/bin/uv" "$1/.cargo/bin/uv"; do
        if [ -n "$cand" ] && [ -x "$cand" ]; then
            echo "$cand"
            return 0
        fi
    done
    return 1
}

OWNER_HOME="$(getent passwd "$REPO_OWNER" | cut -d: -f6)"
if UV_BIN="$(trouver_uv "$OWNER_HOME")"; then
    log "uv : $UV_BIN"
    # --frozen : installe strictement depuis uv.lock, sans jamais le réécrire ni
    # re-résoudre. Indispensable pour que uv.lock ne diverge plus localement.
    # --inexact : ne retire rien du .venv (paquet installé à la main sur le Pi).
    if run_as_owner "$UV_BIN" sync --extra dev --frozen --inexact >> "$LOG_FILE" 2>&1; then
        log "Dépendances synchronisées (--frozen, uv.lock inchangé)"
    else
        log "WARN : uv sync --frozen a échoué — uv.lock probablement incohérent avec pyproject (regénérer le lock côté dev)"
        AVERTISSEMENTS+=("uv sync --frozen a échoué")
    fi
else
    log "uv introuvable (ni dans le PATH ni dans ~$REPO_OWNER/.local/bin) — étape sautée"
fi

# =============================================================================
# ÉTAPE 4/5 : install services systemd
# =============================================================================
write_status "services" 4 "Installation des fichiers de service systemd..."
log "--- Étape 4/5 : services systemd ---"

for svc in ems22d.service motor_service.service cimier_service.service asiair_monitor.service driftapp_web.service; do
    if [ -f "$PROJECT_DIR/$svc" ]; then
        if cmp -s "$PROJECT_DIR/$svc" "$SERVICE_DIR/$svc" 2>/dev/null; then
            log "$svc : inchangé"
        else
            cp "$PROJECT_DIR/$svc" "$SERVICE_DIR/" && log "$svc installé"
        fi
    else
        log "WARN : $PROJECT_DIR/$svc non trouvé"
    fi
done

# v6.28.6 : les services attendent time-sync.target (heure remise par NTP après une
# coupure de courant), au plus 90 s. systemd-time-wait-sync ne voit que timesyncd.
WAIT_SYNC_DIR="$SERVICE_DIR/systemd-time-wait-sync.service.d"
if systemctl is-active --quiet systemd-timesyncd; then
    mkdir -p "$WAIT_SYNC_DIR"
    if cmp -s "$PROJECT_DIR/setup/time-wait-sync-timeout.conf" "$WAIT_SYNC_DIR/driftapp.conf" 2>/dev/null; then
        log "Attente de l'heure : inchangée"
    else
        cp "$PROJECT_DIR/setup/time-wait-sync-timeout.conf" "$WAIT_SYNC_DIR/driftapp.conf" \
            && log "Attente de l'heure : délai installé"
    fi
    # Sans le délai, l'attente serait infinie pour un Pi sans internet.
    if [ -f "$WAIT_SYNC_DIR/driftapp.conf" ]; then
        systemctl enable systemd-time-wait-sync.service 2>/dev/null \
            || log "WARN : impossible d'activer systemd-time-wait-sync"
    else
        log "WARN : délai d'attente de l'heure absent, attente non activée"
    fi
else
    log "WARN : systemd-timesyncd inactif, attente de l'heure non activée"
fi
systemctl daemon-reload
log "daemon-reload OK"

# v5.12.0 : redéploiement automatique du sudoers — évite que les MAJ futures
# qui ajoutent des args au script soient bloquées par un sudoers obsolète.
SUDOERS_SRC="$PROJECT_DIR/setup/driftapp-updater.sudoers"
SUDOERS_DST="/etc/sudoers.d/driftapp-updater"
if [ -f "$SUDOERS_SRC" ]; then
    if ! cmp -s "$SUDOERS_SRC" "$SUDOERS_DST" 2>/dev/null; then
        # Vérifier AVANT de copier : un fichier invalide dans sudoers.d casse
        # sudo sur tout le Pi, donc toute MAJ et tout bouton de l'UI.
        if ! visudo -cf "$SUDOERS_SRC" >> "$LOG_FILE" 2>&1; then
            log "WARN : visudo a rejeté le nouveau sudoers — l'ancien est conservé"
            AVERTISSEMENTS+=("sudoers rejeté par visudo")
        elif cp "$SUDOERS_SRC" "$SUDOERS_DST" 2>/dev/null && chmod 0440 "$SUDOERS_DST" 2>/dev/null; then
            log "Sudoers mis à jour : $SUDOERS_DST"
        else
            log "WARN : impossible de copier le sudoers (besoin root ?)"
        fi
    else
        log "Sudoers : inchangé"
    fi
fi

# Réalignement des permissions (logs et data accessibles à l'user Django)
chown -R "$REPO_OWNER:$REPO_OWNER" "$LOG_DIR" 2>/dev/null || true
chown -R "$REPO_OWNER:$REPO_OWNER" "$PROJECT_DIR/data" 2>/dev/null || true

# =============================================================================
# ÉTAPE 5/5 : restart services
# =============================================================================
write_status "restart" 5 "Redémarrage des services..."
log "--- Étape 5/5 : restart ---"

relancer_services

# Marquer done AVANT de redémarrer Django (sinon le status n'est jamais écrit
# si Django crashe au restart)
if [ "${#AVERTISSEMENTS[@]}" -gt 0 ]; then
    BILAN="$(IFS='; '; echo "${AVERTISSEMENTS[*]}")"
    log "Avertissements : $BILAN"
    write_status "done" 5 "Mise à jour terminée avec avertissements (voir update.log)" false true "$BILAN"
else
    write_status "done" 5 "Mise à jour terminée avec succès" true true
fi
log "=== Mise à jour terminée — redémarrage Django ==="

start_service "driftapp_web.service"

exit 0
