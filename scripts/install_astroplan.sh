#!/usr/bin/env bash
# Installe AstroPlan à demeure sur le Pi (6.43.0) : service systemd « astroplan »,
# lancé au démarrage, joignable depuis le réseau local (PC, tablette) sur le port 8765,
# et relancé tout seul après le bouton « ↻ MAJ » d'AstroPlan.
#
#   bash scripts/install_astroplan.sh                      # installer ou réparer
#   bash scripts/install_astroplan.sh /media/<clé>/data    # idem + reprendre les données
#                                                          # (dossier « data » d'AstroPlan)
# Relançable sans risque : ce qui est déjà fait est sauté.
set -euo pipefail

DEPOT="https://github.com/jpokinter87/AstroPlan.git"
AP="$HOME/AstroPlan"
PORT=8765
DRIFTAPP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DONNEES="${1:-}"

etape() { echo; echo "=== $* ==="; }
stop() { echo; echo "ERREUR : $*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || stop "à lancer sans sudo (le mot de passe sera demandé au besoin)."
if [ -n "$DONNEES" ] && [ ! -f "$DONNEES/astroplan.db" ]; then
    stop "pas de fichier astroplan.db dans $DONNEES (il faut le dossier « data » d'AstroPlan)."
fi

etape "1/6 Outils (git, uv, Node.js 20 ou plus)"
command -v git >/dev/null || sudo apt-get install -y git
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
[ -x "$UV" ] || stop "uv introuvable (c'est lui qui fait tourner DriftApp : vérifier ~/.local/bin/uv)."
node_ok() { command -v node >/dev/null && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]; }
node_ok || stop "Node.js 20 ou plus est nécessaire (trouvé : $(node --version 2>/dev/null || echo aucun)).
Taper ces deux lignes, puis relancer ce script :
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs"
echo "git $(git --version | cut -d' ' -f3), uv $("$UV" --version | cut -d' ' -f2), node $(node --version)"

etape "2/6 Code d'AstroPlan dans $AP"
if [ -d "$AP/.git" ]; then
    echo "Déjà présent (les mises à jour passent par le bouton « ↻ MAJ » d'AstroPlan)."
else
    git clone "$DEPOT" "$AP"
fi
cd "$AP"
"$UV" sync
(cd frontend && npm ci && npm run build)

etape "3/6 Données"
if [ -n "$DONNEES" ]; then
    sudo systemctl stop astroplan 2>/dev/null || true
    if [ -d "$AP/data" ]; then
        rm -rf "$AP/data.avant-import"
        mv "$AP/data" "$AP/data.avant-import"
        echo "Anciennes données gardées dans $AP/data.avant-import"
    fi
    cp -a "$DONNEES" "$AP/data"
    echo "Données reprises depuis $DONNEES"
else
    echo "Rien à reprendre (AstroPlan crée ses données au premier lancement)."
fi

etape "4/6 Service astroplan (démarrage avec le Pi)"
sudo tee /etc/systemd/system/astroplan.service >/dev/null <<UNIT
[Unit]
Description=AstroPlan - planification des soirées (onglet Planification de DriftApp)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$AP
Environment=PATH=$(dirname "$UV"):/usr/local/bin:/usr/bin:/bin
Environment=PYTHONUNBUFFERED=1
# Après « ↻ MAJ », AstroPlan s'arrête de lui-même : Restart=always le relance à jour.
Environment=ASTROPLAN_RESTART_AFTER_UPDATE=1
ExecStart=$UV run astroplan --host 0.0.0.0 --port $PORT --no-browser --data-dir $AP/data
Restart=always
RestartSec=3
Nice=10

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable astroplan
sudo systemctl restart astroplan

etape "5/6 Attente du démarrage d'AstroPlan"
for _ in $(seq 60); do
    if curl -fs "http://127.0.0.1:$PORT/api/health" >/dev/null; then break; fi
    sleep 2
done
VERSION="$(curl -fs "http://127.0.0.1:$PORT/api/health" | python3 -c 'import json,sys;print(json.load(sys.stdin)["version"])')" \
    || stop "AstroPlan ne répond pas. Voir : sudo journalctl -u astroplan -n 50"
echo "AstroPlan $VERSION répond."

etape "6/6 Adresse d'AstroPlan dans DriftApp"
cd "$DRIFTAPP"
"$DRIFTAPP/.venv/bin/python" - "http://127.0.0.1:$PORT" <<'PY'
import json
import sys
from pathlib import Path

from core.config.config_resilience import ecrire_config_et_secours

chemin = Path("data/config.json")
config = json.loads(chemin.read_text(encoding="utf-8"))
config.setdefault("astroplan", {})["url"] = sys.argv[1]
ecrire_config_et_secours(chemin, config)
print(f"astroplan.url = {sys.argv[1]}")
PY

# Même adresse que celle qu'AstroPlan accepte (route par défaut), et son nom .local.
IP="$(ip route get 192.0.2.1 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p')"
echo
echo "Terminé. AstroPlan tourne en permanence sur ce Pi."
echo "  - DriftApp : onglet Planification (recharger le dashboard)"
echo "  - Depuis ce Pi : http://127.0.0.1:$PORT"
echo "  - Depuis le PC ou la tablette : http://${IP:-<adresse du Pi>}:$PORT"
echo "    ou http://$(hostname).local:$PORT"
