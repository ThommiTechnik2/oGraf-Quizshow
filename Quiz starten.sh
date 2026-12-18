#!/bin/bash
# =============================================================================
#  Quiz – starten
#
#  Startet den Grafik-Server und, wenn installiert, CasparCG (drei Kanäle:
#  1 Sendebild, 2 Wand, 3 Moderationsmonitor). Stürzt ein Teil ab, startet er
#  von selbst neu. Beenden: Ctrl+C in diesem Fenster.
#
#  Linux: ./"Quiz starten.sh"      macOS: «Quiz starten.command» doppelklicken
#  Einmalig ausführbar machen:     chmod +x "Quiz starten.sh" "Quiz starten.command"
# =============================================================================

# ---- Einstellungen ----------------------------------------------------------
PORT=8798                 # 3000 = oGraf-Ausgabe, 8795–8797 = Wahlen, Rundschau Talk, ecoTalk
HOST="0.0.0.0"            # 0.0.0.0 = im Netz erreichbar (Tablet, Companion), 127.0.0.1 = nur hier
CASPARCG="auto"           # auto = starten, wenn installiert und casparcg.config vorhanden · aus = nie
CASPAR_PORT=5250
WAND="1600x1200"
# -----------------------------------------------------------------------------

cd "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")" || exit 1
PROJEKT="$(pwd)"
SERVER_ORDNER="$PROJEKT/Komponenten/_server"
LOGS="${XDG_STATE_HOME:-$HOME/.local/state}/Quiz"
mkdir -p "$LOGS"

GRUEN=$'\033[32m'; GELB=$'\033[33m'; ROT=$'\033[31m'; FETT=$'\033[1m'; NORMAL=$'\033[0m'
ok()      { echo "  ${GRUEN}✔${NORMAL} $*"; }
warn()    { echo "  ${GELB}!${NORMAL} $*"; }
abbruch() { echo "  ${ROT}✘ $*${NORMAL}"; echo; read -r -p "Enter drücken zum Schliessen … " _; exit 1; }
port_belegt() { (command -v ss >/dev/null && ss -ltn 2>/dev/null | grep -q ":$1 ") \
             || (command -v lsof >/dev/null && lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1); }

echo "${FETT}Quiz${NORMAL}"
command -v python3 >/dev/null 2>&1 || abbruch "python3 fehlt."
python3 "$PROJEKT/Komponenten/_gemeinsam/verteilen.py" --still || warn "gemeinsam.mjs konnte nicht verteilt werden"

# ---- CasparCG ---------------------------------------------------------------
CASPAR_BIN=""
if [ "$CASPARCG" != "aus" ]; then
  for b in casparcg-server-2.6 casparcg-server-2.5 casparcg-server-2.4 casparcg-server casparcg; do
    command -v "$b" >/dev/null 2>&1 && { CASPAR_BIN=$(command -v "$b"); break; }
  done
  if [ -n "$CASPAR_BIN" ] && [ ! -f "$SERVER_ORDNER/casparcg/casparcg.config" ]; then
    warn "CasparCG gefunden, aber Komponenten/_server/casparcg/casparcg.config fehlt noch – ohne CasparCG."
    CASPAR_BIN=""
  fi
  if [ -n "$CASPAR_BIN" ]; then
    CASPAR_ORDNER="$LOGS/casparcg"
    mkdir -p "$CASPAR_ORDNER"/{media,log,data,template}
    cp "$SERVER_ORDNER/casparcg/casparcg.config" "$CASPAR_ORDNER/casparcg.config"
    ok "CasparCG gefunden ($CASPAR_BIN)"
  else
    warn "ohne CasparCG – die Renderer-Seiten laufen trotzdem im Browser."
  fi
fi

for p in $PORT $([ -n "$CASPAR_BIN" ] && echo $CASPAR_PORT); do
  port_belegt $p && abbruch "Port $p ist belegt – läuft das Quiz schon?"
done

# ---- Starten und am Leben halten --------------------------------------------
PIDS=()
beenden() { echo; echo "Beende …"; for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null; done; wait 2>/dev/null; exit 0; }
trap beenden INT TERM HUP   # HUP: Terminalfenster geschlossen
am_leben() {   # am_leben <Name> <Logdatei> <Befehl …>
  local name="$1" log="$2"; shift 2
  # Das Programm läuft im Hintergrund der Schleife, damit die Schleife ein Beenden sofort
  # weitergeben kann – sonst bliebe es nach dem Schliessen des Fensters herrenlos stehen.
  ( kind=""
    trap '[ -n "$kind" ] && kill "$kind" 2>/dev/null; exit 0' TERM HUP INT
    while true; do
      "$@" >>"$log" 2>&1 & kind=$!
      wait "$kind"
      echo "[$(date +%H:%M:%S)] $name beendet, starte neu …" >>"$log"; sleep 2
    done ) &
  PIDS+=($!)
}

if [ -n "$CASPAR_BIN" ]; then
  am_leben "CasparCG" "$LOGS/casparcg.log" bash -c "cd '$CASPAR_ORDNER' && exec '$CASPAR_BIN'"
  ok "CasparCG läuft (Protokoll: $LOGS/casparcg.log)"
fi

am_leben "Grafik-Server" "$LOGS/grafik.log" python3 -u "$SERVER_ORDNER/grafik_server.py" \
  --host "$HOST" --port "$PORT" --wand "$WAND" \
  $([ -n "$CASPAR_BIN" ] && echo --casparcg 127.0.0.1:$CASPAR_PORT)

for _ in $(seq 1 20); do port_belegt $PORT && break; sleep 0.5; done
port_belegt $PORT || abbruch "Grafik-Server startet nicht – siehe $LOGS/grafik.log"
ok "Grafik-Server läuft (Protokoll: $LOGS/grafik.log)"

echo
echo "  ${FETT}Controller:${NORMAL}   http://localhost:$PORT/"
echo "  Sendebild:     http://localhost:$PORT/renderer?ausgang=sendung"
echo "  Wand:          http://localhost:$PORT/renderer?ausgang=wand"
echo "  Moderation:    http://localhost:$PORT/renderer?ausgang=moderator"
echo
echo "  Ctrl+C beendet alles."
(command -v xdg-open >/dev/null && xdg-open "http://localhost:$PORT/" >/dev/null 2>&1) \
  || (command -v open >/dev/null && open "http://localhost:$PORT/" >/dev/null 2>&1) &
wait
