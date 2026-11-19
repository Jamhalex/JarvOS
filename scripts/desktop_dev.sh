#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_DIR="${OMNISYSTEM_RUNTIME_DIR:-$ROOT_DIR/.runtime}"
PORT="${OMNISYSTEM_PORT:-7811}"
API_URL="${OMNISYSTEM_API_URL:-https://127.0.0.1:${PORT}}"

export OMNISYSTEM_RUNTIME_DIR="$RUNTIME_DIR"
export OMNISYSTEM_PORT="$PORT"
export OMNISYSTEM_API_URL="$API_URL"
export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

python -m jarvos.interfaces.api.dashboard &
BACKEND_PID=$!

npm --prefix "$ROOT_DIR/apps/desktop/ui" run dev &
UI_PID=$!

JARVOS_ELECTRON_MANAGED_BACKEND=0 \
  JARVOS_UI_DEV_URL="http://localhost:5173" \
  npm --prefix "$ROOT_DIR/apps/desktop/electron" run dev &
ELECTRON_PID=$!

cleanup() {
  kill "$ELECTRON_PID" "$UI_PID" "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT

wait
