#!/usr/bin/env bash
# Bash Manager Launcher — finds open port, starts server, opens browser.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="$HOME/.local/state/bash-manager"
PORT_FILE="$STATE_DIR/port"
PID_FILE="$STATE_DIR/pid"
LOG_FILE="$STATE_DIR/server.log"

mkdir -p "$STATE_DIR"

# Check if already running
if [[ -f "$PID_FILE" ]]; then
    existing_pid=$(cat "$PID_FILE")
    if kill -0 "$existing_pid" 2>/dev/null; then
        port=$(cat "$PORT_FILE" 2>/dev/null || echo "unknown")
        echo "Bash Manager already running (PID $existing_pid, port $port)"
        xdg-open "http://127.0.0.1:$port" 2>/dev/null || true
        exit 0
    fi
    rm -f "$PID_FILE" "$PORT_FILE"
fi

# Start server in background
cd "$APP_DIR"
python3 app.py > "$LOG_FILE" 2>&1 &
server_pid=$!
echo "$server_pid" > "$PID_FILE"

# Wait for port file to appear
for i in $(seq 1 30); do
    if [[ -f "$PORT_FILE" ]]; then
        port=$(cat "$PORT_FILE")
        echo "Bash Manager started on port $port (PID $server_pid)"
        xdg-open "http://127.0.0.1:$port" 2>/dev/null || true
        exit 0
    fi
    sleep 0.2
done

echo "Error: Server failed to start. Check $LOG_FILE"
exit 1
