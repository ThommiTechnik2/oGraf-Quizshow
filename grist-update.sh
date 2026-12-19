#!/bin/bash
# =============================================================================
#  Grist aktualisieren (für den zentralen Grist-Rechner, z. B. AlmaLinux)
#
#  1. neues Image holen – ist es dasselbe wie bisher, passiert nichts
#  2. Grist anhalten und den Datenordner sichern (mit Datum und Uhrzeit)
#  3. Grist mit dem neuen Image starten, gleiche Einstellungen
#  4. warten, bis Grist antwortet – sonst zurück auf das alte Image und die Sicherung
#
#  Läuft mit Docker oder Podman. Gibt es einen systemd-Dienst «grist» (Podman-Quadlet),
#  wird über den Dienst neu gestartet statt den Container von Hand neu anzulegen.
#
#  ./grist-update.sh             aktualisieren, falls es eine neue Version gibt
#  ./grist-update.sh --pruefen   nur nachsehen, ob es eine neue Version gibt
#  ./grist-update.sh --erzwingen auch ohne neue Version neu anlegen (z. B. nach Änderung der Einstellungen)
# =============================================================================

# ---- Einstellungen ----------------------------------------------------------
NAME="grist"                      # Name des Containers (und des systemd-Dienstes, falls vorhanden)
IMAGE="gristlabs/grist:latest"
PORT=8484
DATEN="$HOME/grist"               # Datenordner auf dem Rechner (im Container: /persist)
SICHERUNGEN="$HOME/grist-sicherungen"
BEHALTEN=5                        # so viele Sicherungen bleiben liegen, ältere werden gelöscht
# -----------------------------------------------------------------------------

GRUEN=$'\033[32m'; GELB=$'\033[33m'; ROT=$'\033[31m'; FETT=$'\033[1m'; NORMAL=$'\033[0m'
ok()      { echo "  ${GRUEN}✔${NORMAL} $*"; }
warn()    { echo "  ${GELB}!${NORMAL} $*"; }
abbruch() { echo "  ${ROT}✘ $*${NORMAL}"; exit 1; }

MODUS="${1:-}"
case "$MODUS" in ""|--pruefen|--erzwingen) ;; *) abbruch "Unbekannte Option: $MODUS (--pruefen, --erzwingen)";; esac

echo "${FETT}Grist aktualisieren${NORMAL}"

# ---- Docker oder Podman? ----------------------------------------------------
if command -v docker >/dev/null 2>&1; then C=docker
elif command -v podman >/dev/null 2>&1; then C=podman
else abbruch "Weder docker noch podman gefunden."; fi
$C info >/dev/null 2>&1 || abbruch "$C läuft nicht (oder keine Rechte – Benutzer in der Gruppe «docker»?)."

# systemd-Dienst (Podman-Quadlet)? Erst als Benutzer, dann systemweit suchen
DIENST=""
if systemctl --user cat "$NAME.service" >/dev/null 2>&1; then DIENST="systemctl --user"
elif systemctl cat "$NAME.service" >/dev/null 2>&1; then DIENST="sudo systemctl"; fi

# SELinux aktiv? Dann braucht das Volume die Markierung :Z, sonst darf der Container nicht hinein
VOL_ZUSATZ=""
command -v getenforce >/dev/null 2>&1 && [ "$(getenforce)" = "Enforcing" ] && VOL_ZUSATZ=":Z"

grist_da() { curl -fsS -m 2 "http://localhost:$PORT/status" >/dev/null 2>&1; }
warten()   { for _ in $(seq 1 90); do grist_da && return 0; sleep 1; done; return 1; }

container_anlegen() {   # container_anlegen <Image>
  $C run -d --name "$NAME" --restart unless-stopped \
    -p "$PORT:8484" -v "$DATEN:/persist$VOL_ZUSATZ" "$1" >/dev/null
}

# ---- 1. Neues Image holen ---------------------------------------------------
ALT=$($C container inspect "$NAME" --format '{{.Image}}' 2>/dev/null)
[ -n "$ALT" ] || abbruch "Kein Container «$NAME» gefunden. Erstmals anlegen siehe GRIST.md."
echo "  hole $IMAGE …"
$C pull -q "$IMAGE" >/dev/null || abbruch "Image konnte nicht geholt werden (Netz?)."
NEU=$($C image inspect "$IMAGE" --format '{{.Id}}')
kurz() { echo "${1#sha256:}" | cut -c1-12; }

if [ "$ALT" = "$NEU" ] && [ "$MODUS" != "--erzwingen" ]; then
  ok "Schon die neueste Version ($(kurz "$NEU")) – nichts zu tun."
  exit 0
fi
[ "$ALT" = "$NEU" ] || ok "Neue Version da: $(kurz "$ALT") → $(kurz "$NEU")"
[ "$MODUS" = "--pruefen" ] && { echo "  (nur geprüft, nichts geändert)"; exit 0; }

# ---- 2. Anhalten und sichern ------------------------------------------------
ZIEL="$SICHERUNGEN/grist-$(date +%Y-%m-%d_%H%M%S)"
mkdir -p "$SICHERUNGEN"
[ -e "$ZIEL" ] && abbruch "$ZIEL gibt es schon – eine Sekunde warten und nochmal."

if [ -n "$DIENST" ]; then $DIENST stop "$NAME.service"; else $C stop "$NAME" >/dev/null; fi
ok "Grist angehalten"
cp -a "$DATEN" "$ZIEL" || { warn "Sicherung fehlgeschlagen – starte Grist unverändert wieder";
  if [ -n "$DIENST" ]; then $DIENST start "$NAME.service"; else $C start "$NAME" >/dev/null; fi
  abbruch "Nichts geändert."; }
ok "Sicherung: $ZIEL ($(du -sh "$ZIEL" | cut -f1))"

# ---- 3. Mit neuem Image starten ---------------------------------------------
if [ -n "$DIENST" ]; then
  $DIENST start "$NAME.service"            # Quadlet legt den Container aus dem (neuen) Image neu an
else
  $C rm "$NAME" >/dev/null
  container_anlegen "$IMAGE"
fi

# ---- 4. Prüfen, sonst zurück ------------------------------------------------
if warten; then
  ok "Grist läuft wieder: http://localhost:$PORT  (Image $(kurz "$($C container inspect "$NAME" --format '{{.Image}}')"))"
else
  warn "Grist antwortet nicht – gehe zurück auf die alte Version und die Sicherung"
  if [ -n "$DIENST" ]; then $DIENST stop "$NAME.service"; else $C rm -f "$NAME" >/dev/null; fi
  mv "$DATEN" "$DATEN-fehlgeschlagen-$(date +%H%M%S)" && cp -a "$ZIEL" "$DATEN"
  if [ -n "$DIENST" ]; then
    $C tag "$ALT" "$IMAGE" && $DIENST start "$NAME.service"   # alte Version wieder unter dem Namen
  else
    container_anlegen "$ALT"
  fi
  warten && abbruch "Zurück auf der alten Version ($(kurz "$ALT")). Protokoll: $C logs $NAME" \
         || abbruch "Auch die alte Version antwortet nicht. Protokoll: $C logs $NAME – Sicherung: $ZIEL"
fi

# ---- Alte Sicherungen aufräumen ---------------------------------------------
ALTE=$(ls -1d "$SICHERUNGEN"/grist-* 2>/dev/null | sort | head -n -"$BEHALTEN")
if [ -n "$ALTE" ]; then
  echo "$ALTE" | while read -r d; do rm -rf -- "$d"; done
  ok "Ältere Sicherungen entfernt, die letzten $BEHALTEN bleiben"
fi
echo "  Altes Image aufräumen (optional): $C image prune"
