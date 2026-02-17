from flask import Blueprint, current_app, jsonify, request

from bashrc_parser import BashrcParser, BashrcWriter
from bashrc_parser.analyzer import BashrcAnalyzer

issues_bp = Blueprint("issues", __name__)
parser = BashrcParser()
writer = BashrcWriter()
analyzer = BashrcAnalyzer()


def _get_doc():
    return parser.parse(current_app.config["BASHRC_PATH"])


@issues_bp.route("/api/issues", methods=["GET"])
def scan_issues():
    doc = _get_doc()
    issues = analyzer.analyze(doc)
    return jsonify({
        "total": len(issues),
        "by_severity": {
            "error": sum(1 for i in issues if i.severity == "error"),
            "warning": sum(1 for i in issues if i.severity == "warning"),
            "info": sum(1 for i in issues if i.severity == "info"),
        },
        "issues": [i.to_dict() for i in issues],
    })


@issues_bp.route("/api/issues/fix", methods=["POST"])
def fix_issues():
    data = request.get_json() or {}
    fix_type = data.get("type", "duplicate_paths")

    doc = _get_doc()

    if fix_type == "duplicate_paths":
        removed = analyzer.auto_fix_duplicate_paths(doc)
        if removed > 0:
            writer.write(doc)
            current_app.logger.info("Auto-fixed duplicate paths, removed %d entries", removed)
        return jsonify({"ok": True, "fix_type": fix_type, "changes": removed})

    if fix_type == "plaintext_secret":
        line = data.get("line")
        if line is None:
            return jsonify({"error": "Missing 'line' parameter for plaintext_secret fix"}), 400
        fixed = analyzer.fix_plaintext_secret(doc, int(line))
        if fixed:
            writer.write(doc)
            current_app.logger.info("Auto-fixed plaintext secret at line %s", line)
        return jsonify({"ok": True, "fix_type": fix_type, "changes": 1 if fixed else 0})

    if fix_type == "duplicate_variable":
        removed = analyzer.fix_duplicate_variables(doc)
        if removed > 0:
            writer.write(doc)
            current_app.logger.info("Auto-fixed duplicate variables, removed %d entries", removed)
        return jsonify({"ok": True, "fix_type": fix_type, "changes": removed})

    return jsonify({"error": f"Unknown fix type: {fix_type}"}), 400
