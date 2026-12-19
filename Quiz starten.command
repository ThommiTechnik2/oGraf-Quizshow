#!/bin/bash
# Doppelklick auf dem Mac: startet dasselbe wie unter Linux (ohne CasparCG, zum Prüfen im Browser).
# Vorher, wenn Grist hier lokal in OrbStack läuft: OrbStack und den Grist-Container starten.
cd "$(dirname "$0")" || exit 1

# ---- Grist in OrbStack (nur macOS) ------------------------------------------
GRIST_CONTAINER="grist"          # fester Name, damit nicht bei jedem Start ein neuer Container entsteht
GRIST_DATEN="$HOME/grist"        # Datenordner auf dem Mac (im Container: /persist)
GRIST_IMAGE="gristlabs/grist"
# -----------------------------------------------------------------------------

# Grist-Adresse aus der Quiz-Konfiguration (wie grist_quiz.py: Umgebungsvariable vor Datei)
GRIST_URL="${QUIZ_GRIST_URL:-$(python3 -c '
import json, os
p = os.path.expanduser(os.environ.get("QUIZ_GRIST_CONFIG", "~/.quiz-grist.json"))
try: print(json.load(open(p)).get("url", ""))
except Exception: pass' 2>/dev/null)}"

grist_da() { curl -fsS -m 2 "$GRIST_URL/status" >/dev/null 2>&1; }

case "$GRIST_URL" in
  http://localhost:*|http://127.0.0.1:*)
    if command -v orb >/dev/null 2>&1 && ! grist_da; then
      echo "Grist ($GRIST_URL) läuft nicht – starte OrbStack und Grist …"
      orb start >/dev/null 2>&1
      for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
      PORT_GRIST="${GRIST_URL##*:}"; PORT_GRIST="${PORT_GRIST%%/*}"
      if docker container inspect "$GRIST_CONTAINER" >/dev/null 2>&1; then
        docker start "$GRIST_CONTAINER" >/dev/null
      else
        echo "  lege Container «$GRIST_CONTAINER» an (Daten: $GRIST_DATEN)"
        docker run -d --name "$GRIST_CONTAINER" --restart unless-stopped \
          -p "$PORT_GRIST:8484" -v "$GRIST_DATEN:/persist" "$GRIST_IMAGE" >/dev/null
      fi
      for _ in $(seq 1 60); do grist_da && break; sleep 1; done
      if grist_da; then echo "  ✔ Grist läuft"; else echo "  ! Grist antwortet nicht – das Quiz startet mit den zuletzt geholten Daten"; fi
      echo
    fi
    ;;
esac

exec bash "./Quiz starten.sh" "$@"
