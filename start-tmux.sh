#!/usr/bin/env bash
set -euo pipefail

# Kill the Quote Spreadsheet — Server tmux Startup Script
# Starts backend (bound to 0.0.0.0) and frontend in a detached tmux session
# by delegating to ./start.sh (keeping local ./start.sh unchanged on 127.0.0.1).
#
# Usage:
#   ./start-tmux.sh                     # Start in tmux session "aerchain" (ports 8000/5173)
#   BACKEND_PORT=8001 ./start-tmux.sh   # Override backend port
#   FRONTEND_HOST=0.0.0.0 ./start-tmux.sh # Expose frontend on all interfaces
#   SESSION_NAME=myrun ./start-tmux.sh  # Override tmux session name

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SESSION_NAME="${SESSION_NAME:-aerchain}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"

if ! command -v tmux >/dev/null 2>&1; then
  echo "Error: 'tmux' is not installed." >&2
  echo "Install it (e.g. 'sudo apt-get install -y tmux' or 'brew install tmux') and retry." >&2
  exit 1
fi

if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  echo "tmux session '$SESSION_NAME' is already running."
  echo "Attach with: tmux attach -t $SESSION_NAME"
  echo "Stop with:   tmux kill-session -t $SESSION_NAME"
  exit 1
fi

tmux new-session -d -s "$SESSION_NAME" -n backend -c "$ROOT_DIR" \
  "HOST='$BACKEND_HOST' BACKEND_PORT='$BACKEND_PORT' ./start.sh --backend-only"

tmux new-window -t "$SESSION_NAME" -n frontend -c "$ROOT_DIR" \
  "HOST='$FRONTEND_HOST' FRONTEND_PORT='$FRONTEND_PORT' ./start.sh --frontend-only"

echo "Started tmux session '$SESSION_NAME':"
echo "  Backend API: http://$BACKEND_HOST:$BACKEND_PORT"
echo "  Web UI:      http://$FRONTEND_HOST:$FRONTEND_PORT"
echo ""
echo "Useful commands:"
echo "  Attach: tmux attach -t $SESSION_NAME   (switch windows: Ctrl+B then 0/1; detach: Ctrl+B then D)"
echo "  Stop:   tmux kill-session -t $SESSION_NAME"
