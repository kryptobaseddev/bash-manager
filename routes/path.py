from flask import Blueprint, current_app, jsonify, request

from bashrc_parser import BashrcParser, BashrcWriter
from bashrc_parser.analyzer import BashrcAnalyzer

path_bp = Blueprint("path", __name__)
parser = BashrcParser()
writer = BashrcWriter()
analyzer = BashrcAnalyzer()


def _get_doc():
    return parser.parse(current_app.config["BASHRC_PATH"])


@path_bp.route("/api/path", methods=["GET"])
def list_path_entries():
    doc = _get_doc()
    entries = []
    seen: dict[str, int] = {}

    for entry in doc.all_path_entries:
        normalized = analyzer._normalize_path(entry.value or "")
        count = seen.get(normalized, 0) + 1
        seen[normalized] = count

        entries.append({
            "line_number": entry.line_number,
            "value": entry.value,
            "type": entry.entry_type.value,
            "editable": entry.editable,
            "is_duplicate": count > 1,
            "in_block": entry.block_id is not None,
        })

    return jsonify(entries)


@path_bp.route("/api/path", methods=["POST"])
def add_path_entry():
    data = request.get_json()
    path_dir = data.get("path", "").strip()
    prepend = data.get("prepend", True)
    if not path_dir:
        return jsonify({"error": "Path directory is required"}), 400

    if "$PATH" in path_dir:
        current_app.logger.warning("PATH entry rejected (contains $PATH): %s", path_dir)
        return jsonify({"error": "Do not include $PATH in the entry. Use the prepend/append option instead."}), 400

    if not (path_dir.startswith("/") or path_dir.startswith("$") or path_dir.startswith("~")):
        current_app.logger.warning("PATH entry rejected (not absolute): %s", path_dir)
        return jsonify({"error": "PATH entry must be an absolute path starting with /, $, or ~."}), 400

    doc = _get_doc()
    writer.add_path(doc, path_dir, prepend=prepend)
    writer.write(doc)
    current_app.logger.info("PATH entry added: %s (prepend=%s)", path_dir, prepend)
    return jsonify({"ok": True, "path": path_dir}), 201


@path_bp.route("/api/path/<int:line_number>", methods=["DELETE"])
def delete_path_entry(line_number):
    doc = _get_doc()
    try:
        removed = writer.delete_entry(doc, line_number)
        writer.write(doc)
        current_app.logger.info("PATH entry deleted: %s (line %d)", removed.value, line_number)
        return jsonify({"ok": True, "removed_path": removed.value})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@path_bp.route("/api/path/dedup", methods=["POST"])
def deduplicate_paths():
    doc = _get_doc()
    removed_count = analyzer.auto_fix_duplicate_paths(doc)
    if removed_count > 0:
        writer.write(doc)
        current_app.logger.info("Deduplicated PATH entries, removed %d duplicates", removed_count)
    return jsonify({"ok": True, "removed": removed_count})
