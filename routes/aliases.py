import re

from flask import Blueprint, current_app, jsonify, request

from bashrc_parser import BashrcParser, BashrcWriter

ALIAS_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")

aliases_bp = Blueprint("aliases", __name__)
parser = BashrcParser()
writer = BashrcWriter()


def _get_doc():
    return parser.parse(current_app.config["BASHRC_PATH"])


@aliases_bp.route("/api/aliases", methods=["GET"])
def list_aliases():
    doc = _get_doc()
    return jsonify([
        {
            "line_number": entry.line_number,
            "key": entry.key,
            "value": entry.value,
            "editable": entry.editable,
        }
        for entry in doc.aliases
    ])


@aliases_bp.route("/api/aliases", methods=["POST"])
def add_alias():
    data = request.get_json()
    name = data.get("name", "").strip()
    command = data.get("command", "").strip()
    if not name or not command:
        return jsonify({"error": "Name and command are required"}), 400

    if not ALIAS_NAME_RE.match(name):
        current_app.logger.warning("Invalid alias name rejected: %s", name)
        return jsonify({"error": "Invalid alias name. Must start with a letter or underscore and contain only letters, digits, underscores, dots, and hyphens."}), 400

    doc = _get_doc()
    for entry in doc.aliases:
        if entry.key == name:
            return jsonify({"error": f"Alias '{name}' already exists"}), 409

    writer.add_alias(doc, name, command)
    writer.write(doc)
    current_app.logger.info("Alias added: %s", name)
    return jsonify({"ok": True, "name": name}), 201


@aliases_bp.route("/api/aliases/<int:line_number>", methods=["PUT"])
def update_alias(line_number):
    data = request.get_json()
    new_command = data.get("command", "").strip()

    doc = _get_doc()
    try:
        writer.update_entry(doc, line_number, new_command)
        writer.write(doc)
        current_app.logger.info("Alias updated at line %d", line_number)
        return jsonify({"ok": True})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@aliases_bp.route("/api/aliases/<int:line_number>", methods=["DELETE"])
def delete_alias(line_number):
    doc = _get_doc()
    try:
        removed = writer.delete_entry(doc, line_number)
        writer.write(doc)
        current_app.logger.info("Alias deleted: %s (line %d)", removed.key, line_number)
        return jsonify({"ok": True, "removed_alias": removed.key})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
