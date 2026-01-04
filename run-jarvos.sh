#!/usr/bin/env bash
set -euo pipefail

# ─────────────────────────────────────────────────────────────
# JarvOS — Full Stack Launcher (Experiment / Frankenstein)
# Backend: Lab Server
# Frontend: Vite UI
# ─────────────────────────────────────────────────────────────

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR"
FRONTEND_DIR="$ROOT_DIR/desktop/ui"

API_HOST="127.0.0.1"
API_PORT="8000"
API_URL="http://${API_HOST}:${API_PORT}"
UI_HOST="127.0.0.1"
UI_PORT="5173"
UI_URL="http://${UI_HOST}:${UI_PORT}"

find_pids_on_port() {
  local port="$1"
  local pids=""

  if command -v lsof >/dev/null 2>&1; then
    pids=$(lsof -ti tcp:"$port" 2>/dev/null || true)
  elif command -v ss >/dev/null 2>&1; then
    pids=$(ss -lptn "sport = :$port" 2>/dev/null | sed -n 's/.*pid=\([0-9]\+\).*/\1/p' | tr '\n' ' ')
  else
    echo "   ⚠️  No lsof/ss available to check port $port."
  fi

  echo "$pids"
}

ensure_port_free() {
  local port="$1"
  local label="$2"
  local pids=""

  pids=$(find_pids_on_port "$port")
  if [ -n "$pids" ]; then
    echo "   ⚠️  Port $port ($label) is in use by PID(s): $pids"
    read -r -p "   Kill them? [y/N] " reply
    if [[ "$reply" =~ ^[Yy]$ ]]; then
      kill $pids 2>/dev/null || true
      sleep 0.5
    else
      echo "   Aborting to avoid port conflict."
      exit 1
    fi
  fi
}

echo "🧠 JarvOS launcher"
echo "────────────────────────────────────────"
echo "Root:        $ROOT_DIR"
echo "Experiment:  frankenstein"
echo "API URL:     $API_URL"
echo "UI URL:      $UI_URL"
echo

echo "🔎 Checking ports…"
ensure_port_free "$API_PORT" "backend"
ensure_port_free "$UI_PORT" "frontend"
echo

# ── Backend ────────────────────────────────────────────────
echo "🚀 Starting backend (Lab Server)…"
cd "$BACKEND_DIR"

export OMNISYSTEM_EXPERIMENT=frankenstein

# run backend in background
.venv/bin/python -m omnisystem.tools.lab_server \
  > sandbox/logs/backend.log 2>&1 &

BACKEND_PID=$!
echo "   Backend PID: $BACKEND_PID"

# wait a moment for server to bind
sleep 1.5

# quick health check
if curl -s "$API_URL/health" >/dev/null; then
  echo "   ✅ Backend is up"
else
  echo "   ❌ Backend did not respond. Check sandbox/logs/backend.log"
  exit 1
fi

# ── Frontend ───────────────────────────────────────────────
echo
echo "🎨 Starting frontend (Vite)…"
cd "$FRONTEND_DIR"

export VITE_OMNISYSTEM_API_URL="$API_URL"

# ensure deps
if [ ! -d node_modules ]; then
  echo "   Installing frontend dependencies…"
  npm install
fi

npm run dev -- --host "$UI_HOST" --port "$UI_PORT" \
  > "$ROOT_DIR/sandbox/logs/frontend.log" 2>&1 &

FRONTEND_PID=$!
echo "   Frontend PID: $FRONTEND_PID"

# ── Final ──────────────────────────────────────────────────
echo
echo "🎬 JarvOS is waking up…"
echo "────────────────────────────────────────"
echo "🌐 Open in browser:"
echo "   $UI_URL"
echo "🧪 API:"
echo "   $API_URL"
echo
echo "🧠 Backend logs:   sandbox/logs/backend.log"
echo "🎨 Frontend logs:  sandbox/logs/frontend.log"
echo
echo "Press Ctrl+C to stop everything."

# Wait forever, kill children on exit
trap "echo; echo '🛑 Shutting down JarvOS…'; kill $BACKEND_PID $FRONTEND_PID" INT TERM
wait
