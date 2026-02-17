"""Export and import bashrc sections."""

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request

from bashrc_parser import BashrcParser, BashrcWriter, EntryType

export_import_bp = Blueprint("export_import", __name__)
parser = BashrcParser()
writer = BashrcWriter()

VALID_SECTIONS = {"variables", "aliases", "path"}


def _get_doc():
    return parser.parse(current_app.config["BASHRC_PATH"])


@export_import_bp.route("/api/export", methods=["GET"])
def export_sections():
    sections_param = request.args.get("sections", "all")
    if sections_param == "all":
        requested = VALID_SECTIONS
    else:
        requested = set(s.strip() for s in sections_param.split(","))
        invalid = requested - VALID_SECTIONS
        if invalid:
            return jsonify({
                "error": f"Invalid sections: {', '.join(sorted(invalid))}. "
                         f"Valid sections: {', '.join(sorted(VALID_SECTIONS))}"
            }), 400

    doc = _get_doc()
    result = {
        "version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "sections": {},
    }

    if "variables" in requested:
        result["sections"]["variables"] = [
            {"key": e.key, "value": e.value}
            for e in doc.variables
            if e.key and e.key != "PATH"
        ]

    if "aliases" in requested:
        result["sections"]["aliases"] = [
            {"name": e.key, "command": e.value}
            for e in doc.aliases
        ]

    if "path" in requested:
        result["sections"]["path"] = [
            {
                "dir": e.value,
                "position": "prepend" if e.entry_type == EntryType.PATH_PREPEND else "append",
            }
            for e in doc.path_entries
        ]

    return jsonify(result)


@export_import_bp.route("/api/import", methods=["POST"])
def import_sections():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body must be JSON"}), 400

    version = data.get("version")
    if version != "1.0":
        return jsonify({"error": f"Unsupported export version: {version}"}), 400

    sections = data.get("sections", {})
    if not sections:
        return jsonify({"error": "No sections to import"}), 400

    invalid = set(sections.keys()) - VALID_SECTIONS
    if invalid:
        return jsonify({
            "error": f"Invalid sections: {', '.join(sorted(invalid))}. "
                     f"Valid sections: {', '.join(sorted(VALID_SECTIONS))}"
        }), 400

    # Create a backup before importing
    bashrc_path = current_app.config["BASHRC_PATH"]
    writer.create_backup(bashrc_path)

    doc = _get_doc()
    summary = {"added": {}, "skipped": {}}
    changed = False

    # Import variables
    if "variables" in sections:
        added = []
        skipped = []
        for item in sections["variables"]:
            key = item.get("key", "").strip()
            value = item.get("value", "")
            if not key:
                continue
            if doc.find_by_key(key):
                skipped.append(key)
            else:
                writer.add_export(doc, key, value)
                added.append(key)
                changed = True
        summary["added"]["variables"] = added
        summary["skipped"]["variables"] = skipped

    # Import aliases
    if "aliases" in sections:
        added = []
        skipped = []
        existing_alias_names = {e.key for e in doc.aliases}
        for item in sections["aliases"]:
            name = item.get("name", "").strip()
            command = item.get("command", "")
            if not name or not command:
                continue
            if name in existing_alias_names:
                skipped.append(name)
            else:
                writer.add_alias(doc, name, command)
                existing_alias_names.add(name)
                added.append(name)
                changed = True
        summary["added"]["aliases"] = added
        summary["skipped"]["aliases"] = skipped

    # Import path entries
    if "path" in sections:
        added = []
        skipped = []
        existing_paths = {e.value for e in doc.all_path_entries if e.value}
        for item in sections["path"]:
            dir_path = item.get("dir", "").strip()
            position = item.get("position", "prepend")
            if not dir_path:
                continue
            if dir_path in existing_paths:
                skipped.append(dir_path)
            else:
                writer.add_path(doc, dir_path, prepend=(position == "prepend"))
                existing_paths.add(dir_path)
                added.append(dir_path)
                changed = True
        summary["added"]["path"] = added
        summary["skipped"]["path"] = skipped

    if changed:
        writer.write(doc)
        current_app.logger.info("Import completed: %s", summary)

    return jsonify({"ok": True, "summary": summary})
