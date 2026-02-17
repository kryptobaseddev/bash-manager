#!/usr/bin/env bash
# Stop Bash Manager server
set -euo pipefail

STATE_DIR="$HOME/.local/state/bash-manager"
PID_FILE="$STATE_DIR/pid"
PORT_FILE="$STATE_DIR/port"

if [[ -f "$PID_FILE" ]]; then
    pid=$(cat "$PID_FILE")
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid"
        echo "Bash Manager stopped (PID $pid)"
    else
        echo "Bash Manager not running (stale PID file)"
    fi
    rm -f "$PID_FILE" "$PORT_FILE"
else
    echo "Bash Manager not running"
fi
