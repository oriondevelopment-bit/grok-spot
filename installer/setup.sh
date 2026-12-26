#!/bin/sh
# Grok Spot guided installer (macOS / Linux). Windows: setup.ps1
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
cd "$ROOT"
if [ "${1:-}" = "" ]; then
    exec "$PYTHON" -m grok_spot.installer.cli --dry-run
fi
exec "$PYTHON" -m grok_spot.installer.cli "$@"
