#!/usr/bin/env bash
set -euo pipefail

# Kill the Quote Spreadsheet — Local Startup Script
# Starts both the FastAPI backend and the React + Vite frontend together.
# Usage:
#   ./start.sh                 # Start backend and frontend
#   ./start.sh --backend-only  # Start only the FastAPI backend
#   ./start.sh --frontend-only # Start only the React + Vite frontend
#   ./start.sh --help          # Show usage

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="${HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
RUN_BACKEND=true
RUN_FRONTEND=true

for arg in "$@"; do
  case "$arg" in
    --backend-only)
      RUN_FRONTEND=false
      ;;
    --frontend-only)
      RUN_BACKEND=false
      ;;
    -h|--help)
      sed -n '4,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      echo "Run ./start.sh --help for usage." >&2
      exit 1
      ;;
  esac
done

check_port_free() {
  local port="$1"
  local label="$2"
  if command -v lsof >/dev/null 2>&1; then
    if lsof -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1; then
      echo "Error: $label port $port is already in use." >&2
      echo "Stop the existing process or override the port (e.g. BACKEND_PORT=8001 FRONTEND_PORT=5174 ./start.sh)." >&2
      exit 1
    fi
  fi
}

if $RUN_BACKEND; then
  if [[ ! -f "$ROOT_DIR/.env" ]]; then
    echo "Error: Missing .env file at $ROOT_DIR/.env" >&2
    echo "Copy .env.example to .env and configure PostgreSQL and OPENAI_API_KEY." >&2
    exit 1
  fi
  if [[ ! -x "$ROOT_DIR/.venv/bin/uvicorn" ]]; then
    echo "Error: Python virtualenv not found at $ROOT_DIR/.venv/bin/uvicorn" >&2
    echo "Create .venv and install backend dependencies before running ./start.sh." >&2
    exit 1
  fi
  check_port_free "$BACKEND_PORT" "Backend"
fi

if $RUN_FRONTEND; then
  # Ensure a working Node.js/npm binary is available in non-interactive shells
  if ! command -v node >/dev/null 2>&1 || ! node --version >/dev/null 2>&1; then
    if [[ -x /opt/homebrew/bin/node ]] && /opt/homebrew/bin/node --version >/dev/null 2>&1; then
      export PATH="/opt/homebrew/bin:$PATH"
    fi
  fi
  if ! command -v npm >/dev/null 2>&1 || ! npm --version >/dev/null 2>&1; then
    export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
    if [[ -s "$NVM_DIR/nvm.sh" ]]; then
      # shellcheck source=/dev/null
      . "$NVM_DIR/nvm.sh"
    elif [[ -d "$HOME/.volta/bin" ]]; then
      export PATH="$HOME/.volta/bin:$PATH"
    fi
  fi
  if ! command -v npm >/dev/null 2>&1 || ! npm --version >/dev/null 2>&1; then
    echo "Error: working 'npm' is not installed or not on PATH." >&2
    echo "Install Node.js/npm (e.g. via nvm or 'brew reinstall node@24')," >&2
    echo "or start just the API with: ./start.sh --backend-only" >&2
    exit 1
  fi
  if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
    echo "Error: Frontend dependencies not installed ($ROOT_DIR/frontend/node_modules missing)." >&2
    echo "Run: npm --prefix frontend install" >&2
    exit 1
  fi
  check_port_free "$FRONTEND_PORT" "Frontend"
fi

PIDS=()

cleanup() {
  local exit_code=$?
  trap - INT TERM EXIT
  if [[ ${#PIDS[@]} -gt 0 ]]; then
    echo ""
    echo "Shutting down..."
    for pid in "${PIDS[@]}"; do
      if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
      fi
    done
    wait "${PIDS[@]}" 2>/dev/null || true
  fi
  exit "$exit_code"
}

trap cleanup INT TERM EXIT

cd "$ROOT_DIR"

if $RUN_BACKEND; then
  echo "Starting backend API on http://$HOST:$BACKEND_PORT ..."
  "$ROOT_DIR/.venv/bin/uvicorn" backend.app.main:app --host "$HOST" --port "$BACKEND_PORT" &
  PIDS+=($!)
fi

if $RUN_FRONTEND; then
  echo "Starting frontend UI on http://$HOST:$FRONTEND_PORT ..."
  npm --prefix "$ROOT_DIR/frontend" run dev -- --host "$HOST" --port "$FRONTEND_PORT" &
  PIDS+=($!)
fi

sleep 1
for pid in "${PIDS[@]}"; do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "Error: A service failed to start. See output above." >&2
    exit 1
  fi
done

echo ""
echo "Application is running:"
if $RUN_BACKEND; then
  echo "  Backend API: http://$HOST:$BACKEND_PORT"
  echo "  Health check: http://$HOST:$BACKEND_PORT/api/health"
fi
if $RUN_FRONTEND; then
  echo "  Web UI:      http://$HOST:$FRONTEND_PORT"
fi
echo ""
echo "Press Ctrl+C to stop."

wait
