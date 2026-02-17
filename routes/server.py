import os
import signal
import sys
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify

server_bp = Blueprint("server", __name__)

PORT_FILE = Path.home() / ".local" / "state" / "bash-manager" / "port"


@server_bp.route("/api/server/shutdown", methods=["POST"])
def shutdown():
    """Graceful shutdown -- stops the Flask server process."""
    os.kill(os.getpid(), signal.SIGTERM)
    return jsonify({"ok": True, "message": "Shutting down..."})


@server_bp.route("/api/server/restart", methods=["POST"])
def restart():
    """Restart the server, preserving the current port."""
    def _restart():
        time.sleep(0.5)
        # Pass current port so the restarted process reuses it
        if PORT_FILE.exists():
            os.environ["BASH_MANAGER_PORT"] = PORT_FILE.read_text().strip()
        os.execv(sys.executable, [sys.executable] + sys.argv)

    threading.Thread(target=_restart, daemon=True).start()
    return jsonify({"ok": True, "message": "Restarting..."})


@server_bp.route("/api/server/status", methods=["GET"])
def status():
    port = PORT_FILE.read_text().strip() if PORT_FILE.exists() else "unknown"
    return jsonify({
        "status": "running",
        "port": port,
        "pid": os.getpid(),
    })
