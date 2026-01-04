#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR"
FRONTEND_DIR="$ROOT_DIR/desktop/ui"

KILL_EXISTING=0
for arg in "$@"; do
  case "$arg" in
    --kill-existing)
      KILL_EXISTING=1
      ;;
    -h|--help)
      echo "Usage: ./run-jarvos.sh [--kill-existing]"
      exit 0
      ;;
  esac
done

API_HOST="127.0.0.1"
API_PORT="8000"
API_FALLBACK_PORT="8001"
API_URL="http://${API_HOST}:${API_PORT}"
UI_HOST="localhost"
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

choose_backend_port() {
  local pids=""
  pids=$(find_pids_on_port "$API_PORT")
  if [ -n "$pids" ]; then
    echo "   ⚠️  Port $API_PORT (backend) is in use by PID(s): $pids"
    if [ "$KILL_EXISTING" -eq 1 ]; then
      kill $pids 2>/dev/null || true
      sleep 0.5
    else
      read -r -p "   Kill them? [y/N] " reply
      if [[ "$reply" =~ ^[Yy]$ ]]; then
        kill $pids 2>/dev/null || true
        sleep 0.5
      else
        API_PORT="$API_FALLBACK_PORT"
        pids=$(find_pids_on_port "$API_PORT")
        if [ -n "$pids" ]; then
          echo "   ❌ Port $API_PORT (fallback backend) is in use by PID(s): $pids"
          echo "   Aborting to avoid port conflict."
          exit 1
        fi
        API_URL="http://${API_HOST}:${API_PORT}"
      fi
    fi
  fi
}

wait_for_health() {
  local url="$1"
  local attempts=10
  local delay=0.2
  for _ in $(seq 1 "$attempts"); do
    if curl -s "$url/health" >/dev/null; then
      return 0
    fi
    sleep "$delay"
  done
  return 1
}

write_ui_env() {
  local env_path="$FRONTEND_DIR/.env.development.local"
  printf "VITE_OMNISYSTEM_API_URL=%s\n" "$API_URL" > "$env_path"
}

echo "🧠 JarvOS launcher"
echo "────────────────────────────────────────"

echo "🔎 Checking ports…"
choose_backend_port
ensure_port_free "$UI_PORT" "frontend"
echo

echo "Root:        $ROOT_DIR"
echo "Experiment:  frankenstein"
echo "API URL:     $API_URL"
echo "UI URL:      $UI_URL"
echo

mkdir -p "$ROOT_DIR/sandbox/logs"

echo "🚀 Starting backend (Lab Server)…"
cd "$BACKEND_DIR"

export OMNISYSTEM_EXPERIMENT=frankenstein
export OMNISYSTEM_LAB_HOST="$API_HOST"
export OMNISYSTEM_LAB_PORT="$API_PORT"

.venv/bin/python -m omnisystem.tools.lab_server \
  > sandbox/logs/backend.log 2>&1 &

BACKEND_PID=$!

if wait_for_health "$API_URL"; then
  echo "   ✅ Backend is up"
else
  echo "   ❌ Backend did not respond. Check sandbox/logs/backend.log"
  exit 1
fi

echo
echo "🎨 Starting frontend (Vite)…"
cd "$FRONTEND_DIR"

export VITE_OMNISYSTEM_API_URL="$API_URL"
write_ui_env

if [ ! -d node_modules ]; then
  echo "   Installing frontend dependencies…"
  npm install
fi

npm run dev -- --host "$UI_HOST" --port "$UI_PORT" \
  > "$ROOT_DIR/sandbox/logs/frontend.log" 2>&1 &

FRONTEND_PID=$!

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

trap "echo; echo '🛑 Shutting down JarvOS…'; kill $BACKEND_PID $FRONTEND_PID" INT TERM
wait
