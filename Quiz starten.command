#!/bin/bash
# Doppelklick auf dem Mac: startet dasselbe wie unter Linux (ohne CasparCG, zum Prüfen im Browser).
cd "$(dirname "$0")" || exit 1
exec bash "./Quiz starten.sh" "$@"
