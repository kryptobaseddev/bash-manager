import difflib
from pathlib import Path

from flask import Blueprint, current_app, jsonify

from bashrc_parser import BashrcWriter

backup_bp = Blueprint("backup", __name__)
writer = BashrcWriter()


@backup_bp.route("/api/backup", methods=["GET"])
def list_backups():
    backups = writer.list_backups()
    return jsonify(backups)


@backup_bp.route("/api/backup", methods=["POST"])
def create_backup():
    bashrc_path = current_app.config["BASHRC_PATH"]
    backup_path = writer.create_backup(bashrc_path)
    current_app.logger.info("Backup created: %s", backup_path.name)
    return jsonify({"ok": True, "backup": backup_path.name}), 201


@backup_bp.route("/api/backup/<name>/restore", methods=["POST"])
def restore_backup(name):
    bashrc_path = current_app.config["BASHRC_PATH"]
    try:
        writer.restore_backup(name, bashrc_path)
        current_app.logger.info("Backup restored: %s", name)
        return jsonify({"ok": True, "restored": name})
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404


@backup_bp.route("/api/backup/<name>/diff", methods=["GET"])
def diff_backup(name):
    bashrc_path = current_app.config["BASHRC_PATH"]
    try:
        backup_content = writer.get_backup_content(name)
        current_content = Path(bashrc_path).read_text()

        diff = list(difflib.unified_diff(
            backup_content.splitlines(keepends=True),
            current_content.splitlines(keepends=True),
            fromfile=f"backup/{name}",
            tofile=".bashrc (current)",
        ))
        return jsonify({
            "backup": name,
            "diff": "".join(diff),
            "has_changes": len(diff) > 0,
        })
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404


@backup_bp.route("/api/backup/<name>", methods=["DELETE"])
def delete_backup(name):
    backup_path = writer.backup_dir / name
    if not backup_path.exists():
        return jsonify({"error": f"Backup not found: {name}"}), 404
    backup_path.unlink()
    current_app.logger.info("Backup deleted: %s", name)
    return jsonify({"ok": True, "deleted": name})
