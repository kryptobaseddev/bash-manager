#!/usr/bin/env python3
"""Bash Manager — local web GUI for managing ~/.bashrc."""

import logging
import os
import signal
import socket
import sys
import traceback
from pathlib import Path

from flask import Flask, jsonify

from routes.aliases import aliases_bp
from routes.backup import backup_bp
from routes.export_import import export_import_bp
from routes.issues import issues_bp
from routes.path import path_bp
from routes.server import server_bp
from routes.variables import variables_bp

STATE_DIR = Path.home() / ".local" / "state" / "bash-manager"
PORT_FILE = STATE_DIR / "port"


def find_open_port(start: int = 5100, end: int = 5200) -> int:
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No open port found in range {start}-{end}")


def write_port_file(port: int) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PORT_FILE.write_text(str(port))


def cleanup_port_file(*_args) -> None:
    if PORT_FILE.exists():
        PORT_FILE.unlink()


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    app.config["BASHRC_PATH"] = os.environ.get(
        "BASHRC_PATH", str(Path.home() / ".bashrc")
    )

    # --- Logging configuration ---
    debug_mode = app.debug or os.environ.get("FLASK_DEBUG", "0") == "1"
    log_level = logging.DEBUG if debug_mode else logging.INFO

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(log_level)
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s: %(message)s"))

    app.logger.handlers.clear()
    app.logger.addHandler(handler)
    app.logger.setLevel(log_level)

    # --- Global error handlers ---
    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(500)
    def internal_error(_error):
        app.logger.error("Internal server error:\n%s", traceback.format_exc())
        return jsonify({"error": "Internal server error"}), 500

    for bp in (variables_bp, aliases_bp, path_bp, issues_bp, backup_bp, server_bp, export_import_bp):
        app.register_blueprint(bp)

    @app.route("/")
    def index():
        from flask import render_template
        return render_template("index.html")

    @app.route("/manifest.json")
    def manifest():
        return jsonify({
            "name": "Bash Manager",
            "short_name": "BashMgr",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#1e1e2e",
            "theme_color": "#1e1e2e",
            "icons": [
                {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        })

    return app


def main() -> None:
    # Reuse port from env var (set by restart), otherwise find a new one
    preferred = os.environ.get("BASH_MANAGER_PORT", "")
    port = int(preferred) if preferred.isdigit() else find_open_port()
    write_port_file(port)

    signal.signal(signal.SIGTERM, lambda *_: (cleanup_port_file(), sys.exit(0)))
    signal.signal(signal.SIGINT, lambda *_: (cleanup_port_file(), sys.exit(0)))

    app = create_app()
    print(f"Bash Manager running at http://127.0.0.1:{port}")
    try:
        app.run(host="127.0.0.1", port=port, debug=False)
    finally:
        cleanup_port_file()


if __name__ == "__main__":
    main()
