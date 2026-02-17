import re

from flask import Blueprint, current_app, jsonify, request

from bashrc_parser import BashrcParser, BashrcWriter, SecretDetector

VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

variables_bp = Blueprint("variables", __name__)
parser = BashrcParser()
writer = BashrcWriter()
detector = SecretDetector()


def _get_doc():
    return parser.parse(current_app.config["BASHRC_PATH"])


@variables_bp.route("/api/variables", methods=["GET"])
def list_variables():
    doc = _get_doc()
    show_secrets = request.args.get("reveal") == "true"

    def _serialize(entry):
        is_secret = detector.is_secret(entry)
        value = entry.value if (not is_secret or show_secrets) else detector.mask_value(entry.value)
        return {
            "line_number": entry.line_number,
            "key": entry.key,
            "value": value,
            "is_secret": is_secret,
            "editable": entry.editable,
        }

    return jsonify([_serialize(e) for e in doc.variables])


@variables_bp.route("/api/variables", methods=["POST"])
def add_variable():
    data = request.get_json()
    key = data.get("key", "").strip()
    value = data.get("value", "").strip()
    if not key:
        return jsonify({"error": "Key is required"}), 400

    if not VARIABLE_NAME_RE.match(key):
        current_app.logger.warning("Invalid variable name rejected: %s", key)
        return jsonify({"error": "Invalid variable name. Must start with a letter or underscore and contain only letters, digits, and underscores."}), 400

    doc = _get_doc()
    if doc.find_by_key(key):
        return jsonify({"error": f"Variable '{key}' already exists"}), 409

    writer.add_export(doc, key, value)
    writer.write(doc)
    current_app.logger.info("Variable added: %s", key)
    return jsonify({"ok": True, "key": key}), 201


@variables_bp.route("/api/variables/<int:line_number>", methods=["PUT"])
def update_variable(line_number):
    data = request.get_json()
    new_value = data.get("value", "").strip()

    doc = _get_doc()
    try:
        writer.update_entry(doc, line_number, new_value)
        writer.write(doc)
        current_app.logger.info("Variable updated at line %d", line_number)
        return jsonify({"ok": True})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@variables_bp.route("/api/variables/<int:line_number>", methods=["DELETE"])
def delete_variable(line_number):
    doc = _get_doc()
    try:
        removed = writer.delete_entry(doc, line_number)
        writer.write(doc)
        current_app.logger.info("Variable deleted: %s (line %d)", removed.key, line_number)
        return jsonify({"ok": True, "removed_key": removed.key})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@variables_bp.route("/api/variables/<int:line_number>/reveal", methods=["GET"])
def reveal_variable(line_number):
    doc = _get_doc()
    for entry in doc.variables:
        if entry.line_number == line_number:
            return jsonify({
                "line_number": entry.line_number,
                "key": entry.key,
                "value": entry.value,
            })
    return jsonify({"error": "Variable not found"}), 404
