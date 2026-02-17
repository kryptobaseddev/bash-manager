"""Integration tests for all Flask route blueprints.

Uses Flask test client — no actual server needed. Each test uses a temp
bashrc via the flask_app / client fixtures from conftest.py.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest


# ===========================================================================
# Variables blueprint — /api/variables
# ===========================================================================

class TestVariablesGet:
    """GET /api/variables — list all editable exports."""

    def test_list_variables(self, client):
        resp = client.get("/api/variables")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        # Sample bashrc has EDITOR, LANG, DUPLICATE_PATH_TEST and MY_SECRET_TOKEN as exports
        keys = [v["key"] for v in data]
        assert "EDITOR" in keys
        assert "LANG" in keys

    def test_variables_have_required_fields(self, client):
        resp = client.get("/api/variables")
        data = resp.get_json()
        assert len(data) > 0
        for v in data:
            assert "line_number" in v
            assert "key" in v
            assert "value" in v
            assert "is_secret" in v
            assert "editable" in v

    def test_secrets_masked_by_default(self, client):
        resp = client.get("/api/variables")
        data = resp.get_json()
        secret_vars = [v for v in data if v["is_secret"]]
        assert len(secret_vars) > 0, "Sample should contain at least one secret"
        for sv in secret_vars:
            # Masked values contain asterisks
            assert "****" in sv["value"] or "*" in sv["value"]

    def test_secrets_revealed_with_param(self, client):
        resp = client.get("/api/variables?reveal=true")
        data = resp.get_json()
        secret_vars = [v for v in data if v["is_secret"]]
        assert len(secret_vars) > 0
        for sv in secret_vars:
            # When revealed, value should not be masked
            assert "****" not in sv["value"]


class TestVariablesPost:
    """POST /api/variables — add a new export variable."""

    def test_add_variable(self, client):
        resp = client.post(
            "/api/variables",
            json={"key": "NEW_VAR", "value": "new_value"},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["ok"] is True
        assert data["key"] == "NEW_VAR"

        # Verify it appears in listing
        resp2 = client.get("/api/variables")
        keys = [v["key"] for v in resp2.get_json()]
        assert "NEW_VAR" in keys

    def test_add_variable_missing_key(self, client):
        resp = client.post(
            "/api/variables",
            json={"key": "", "value": "val"},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()

    def test_add_duplicate_variable(self, client):
        resp = client.post(
            "/api/variables",
            json={"key": "EDITOR", "value": "nano"},
        )
        assert resp.status_code == 409
        assert "already exists" in resp.get_json()["error"]


class TestVariablesPut:
    """PUT /api/variables/<line> — update an existing export."""

    def test_update_variable(self, client):
        # Get the EDITOR variable line number
        resp = client.get("/api/variables")
        editor = next(v for v in resp.get_json() if v["key"] == "EDITOR")
        line = editor["line_number"]

        resp2 = client.put(
            f"/api/variables/{line}",
            json={"value": "nano"},
        )
        assert resp2.status_code == 200
        assert resp2.get_json()["ok"] is True

        # Verify the update
        resp3 = client.get("/api/variables")
        updated = next(v for v in resp3.get_json() if v["key"] == "EDITOR")
        assert updated["value"] == "nano"

    def test_update_nonexistent_line(self, client):
        resp = client.put(
            "/api/variables/9999",
            json={"value": "something"},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()


class TestVariablesDelete:
    """DELETE /api/variables/<line> — remove an export."""

    def test_delete_variable(self, client):
        # Get the LANG variable
        resp = client.get("/api/variables")
        lang = next(v for v in resp.get_json() if v["key"] == "LANG")
        line = lang["line_number"]

        resp2 = client.delete(f"/api/variables/{line}")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["ok"] is True
        assert data["removed_key"] == "LANG"

        # Verify removal
        resp3 = client.get("/api/variables")
        keys = [v["key"] for v in resp3.get_json()]
        assert "LANG" not in keys

    def test_delete_nonexistent_line(self, client):
        resp = client.delete("/api/variables/9999")
        assert resp.status_code == 400
        assert "error" in resp.get_json()


class TestVariablesReveal:
    """GET /api/variables/<line>/reveal — reveal a specific variable value."""

    def test_reveal_variable(self, client):
        # Get a secret variable
        resp = client.get("/api/variables")
        secret = next(
            (v for v in resp.get_json() if v["is_secret"]),
            None,
        )
        assert secret is not None, "Sample should have a secret variable"

        resp2 = client.get(f"/api/variables/{secret['line_number']}/reveal")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["key"] is not None
        assert "value" in data
        # The revealed value should not contain mask characters (unless value itself has *)
        assert data["line_number"] == secret["line_number"]

    def test_reveal_nonexistent_line(self, client):
        resp = client.get("/api/variables/9999/reveal")
        assert resp.status_code == 404
        assert "error" in resp.get_json()


# ===========================================================================
# Aliases blueprint — /api/aliases
# ===========================================================================

class TestAliasesGet:
    """GET /api/aliases — list all editable aliases."""

    def test_list_aliases(self, client):
        resp = client.get("/api/aliases")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        keys = [a["key"] for a in data]
        assert "ll" in keys
        assert "gs" in keys

    def test_aliases_have_required_fields(self, client):
        resp = client.get("/api/aliases")
        data = resp.get_json()
        for a in data:
            assert "line_number" in a
            assert "key" in a
            assert "value" in a
            assert "editable" in a


class TestAliasesPost:
    """POST /api/aliases — add a new alias."""

    def test_add_alias(self, client):
        resp = client.post(
            "/api/aliases",
            json={"name": "myalias", "command": "echo hello"},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["ok"] is True
        assert data["name"] == "myalias"

        # Verify listing
        resp2 = client.get("/api/aliases")
        keys = [a["key"] for a in resp2.get_json()]
        assert "myalias" in keys

    def test_add_alias_missing_fields(self, client):
        resp = client.post(
            "/api/aliases",
            json={"name": "", "command": ""},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()

    def test_add_alias_missing_command(self, client):
        resp = client.post(
            "/api/aliases",
            json={"name": "myalias", "command": ""},
        )
        assert resp.status_code == 400

    def test_add_duplicate_alias(self, client):
        resp = client.post(
            "/api/aliases",
            json={"name": "ll", "command": "ls -la"},
        )
        assert resp.status_code == 409
        assert "already exists" in resp.get_json()["error"]


class TestAliasesPut:
    """PUT /api/aliases/<line> — update an existing alias."""

    def test_update_alias(self, client):
        resp = client.get("/api/aliases")
        ll_alias = next(a for a in resp.get_json() if a["key"] == "ll")
        line = ll_alias["line_number"]

        resp2 = client.put(
            f"/api/aliases/{line}",
            json={"command": "ls -lah --color"},
        )
        assert resp2.status_code == 200
        assert resp2.get_json()["ok"] is True

        # Verify update
        resp3 = client.get("/api/aliases")
        updated = next(a for a in resp3.get_json() if a["key"] == "ll")
        assert updated["value"] == "ls -lah --color"

    def test_update_alias_nonexistent(self, client):
        resp = client.put(
            "/api/aliases/9999",
            json={"command": "something"},
        )
        assert resp.status_code == 400


class TestAliasesDelete:
    """DELETE /api/aliases/<line> — remove an alias."""

    def test_delete_alias(self, client):
        resp = client.get("/api/aliases")
        gs_alias = next(a for a in resp.get_json() if a["key"] == "gs")
        line = gs_alias["line_number"]

        resp2 = client.delete(f"/api/aliases/{line}")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["ok"] is True
        assert data["removed_alias"] == "gs"

    def test_delete_alias_nonexistent(self, client):
        resp = client.delete("/api/aliases/9999")
        assert resp.status_code == 400


# ===========================================================================
# Path blueprint — /api/path
# ===========================================================================

class TestPathGet:
    """GET /api/path — list all PATH entries."""

    def test_list_path_entries(self, client):
        resp = client.get("/api/path")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        assert len(data) > 0

    def test_path_entries_have_required_fields(self, client):
        resp = client.get("/api/path")
        data = resp.get_json()
        for p in data:
            assert "line_number" in p
            assert "value" in p
            assert "type" in p
            assert "editable" in p
            assert "is_duplicate" in p
            assert "in_block" in p

    def test_duplicate_paths_flagged(self, client):
        resp = client.get("/api/path")
        data = resp.get_json()
        # The sample has /some/path appearing twice as PATH prepend
        duplicates = [p for p in data if p["is_duplicate"]]
        assert len(duplicates) > 0, "Sample should detect duplicate PATH entries"


class TestPathPost:
    """POST /api/path — add a new PATH entry."""

    def test_add_path_prepend(self, client):
        resp = client.post(
            "/api/path",
            json={"path": "/new/test/bin", "prepend": True},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["ok"] is True
        assert data["path"] == "/new/test/bin"

    def test_add_path_append(self, client):
        resp = client.post(
            "/api/path",
            json={"path": "/another/bin", "prepend": False},
        )
        assert resp.status_code == 201

    def test_add_path_missing_value(self, client):
        resp = client.post(
            "/api/path",
            json={"path": ""},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()


class TestPathDelete:
    """DELETE /api/path/<line> — remove a PATH entry."""

    def test_delete_path_entry(self, client):
        resp = client.get("/api/path")
        editable_paths = [p for p in resp.get_json() if p["editable"]]
        assert len(editable_paths) > 0

        target = editable_paths[0]
        line = target["line_number"]

        resp2 = client.delete(f"/api/path/{line}")
        assert resp2.status_code == 200
        assert resp2.get_json()["ok"] is True

    def test_delete_path_nonexistent(self, client):
        resp = client.delete("/api/path/9999")
        assert resp.status_code == 400


class TestPathDedup:
    """POST /api/path/dedup — remove duplicate PATH entries."""

    def test_dedup_removes_duplicates(self, client):
        resp = client.post("/api/path/dedup")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert "removed" in data
        # The sample has duplicate /some/path entries
        assert data["removed"] >= 1

        # After dedup, no duplicates should remain
        resp2 = client.get("/api/path")
        duplicates = [p for p in resp2.get_json() if p["is_duplicate"]]
        assert len(duplicates) == 0

    def test_dedup_idempotent(self, client):
        # First dedup
        client.post("/api/path/dedup")
        # Second dedup should remove nothing
        resp = client.post("/api/path/dedup")
        assert resp.get_json()["removed"] == 0


# ===========================================================================
# Issues blueprint — /api/issues
# ===========================================================================

class TestIssuesGet:
    """GET /api/issues — scan for issues in bashrc."""

    def test_scan_issues(self, client):
        resp = client.get("/api/issues")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "total" in data
        assert "by_severity" in data
        assert "issues" in data
        assert isinstance(data["issues"], list)

    def test_scan_detects_duplicate_paths(self, client):
        resp = client.get("/api/issues")
        data = resp.get_json()
        categories = [i["category"] for i in data["issues"]]
        assert "duplicate_path" in categories

    def test_scan_detects_secrets(self, client):
        resp = client.get("/api/issues")
        data = resp.get_json()
        categories = [i["category"] for i in data["issues"]]
        assert "plaintext_secret" in categories

    def test_scan_detects_commented_exports(self, client):
        resp = client.get("/api/issues")
        data = resp.get_json()
        categories = [i["category"] for i in data["issues"]]
        assert "commented_export" in categories

    def test_issue_fields(self, client):
        resp = client.get("/api/issues")
        data = resp.get_json()
        for issue in data["issues"]:
            assert "severity" in issue
            assert "category" in issue
            assert "message" in issue
            assert "lines" in issue
            assert "fix_action" in issue

    def test_severity_counts(self, client):
        resp = client.get("/api/issues")
        data = resp.get_json()
        by_sev = data["by_severity"]
        assert "error" in by_sev
        assert "warning" in by_sev
        assert "info" in by_sev
        # Total should equal sum of severities
        total = by_sev["error"] + by_sev["warning"] + by_sev["info"]
        assert data["total"] == total


class TestIssuesFix:
    """POST /api/issues/fix — auto-fix issues."""

    def test_fix_duplicate_paths(self, client):
        resp = client.post(
            "/api/issues/fix",
            json={"type": "duplicate_paths"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert data["fix_type"] == "duplicate_paths"
        assert data["changes"] >= 1

    def test_fix_unknown_type(self, client):
        resp = client.post(
            "/api/issues/fix",
            json={"type": "nonexistent_fix"},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()


# ===========================================================================
# Backup blueprint — /api/backup
# ===========================================================================

class TestBackupGet:
    """GET /api/backup — list all backups."""

    def test_list_backups_empty(self, client):
        resp = client.get("/api/backup")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)

    def test_list_backups_after_create(self, client):
        client.post("/api/backup")
        resp = client.get("/api/backup")
        data = resp.get_json()
        assert len(data) >= 1


class TestBackupPost:
    """POST /api/backup — create a new backup."""

    def test_create_backup(self, client):
        resp = client.post("/api/backup")
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["ok"] is True
        assert "backup" in data
        assert data["backup"].startswith("bashrc_")
        assert data["backup"].endswith(".bak")


class TestBackupRestore:
    """POST /api/backup/<name>/restore — restore a backup."""

    def test_restore_backup(self, client, flask_app):
        # Create backup
        resp = client.post("/api/backup")
        backup_name = resp.get_json()["backup"]

        # Modify the bashrc
        bashrc_path = Path(flask_app.config["BASHRC_PATH"])
        bashrc_path.write_text("# modified\n")

        # Restore (this will also trigger creating a safety backup before restore)
        time.sleep(1.1)
        resp2 = client.post(f"/api/backup/{backup_name}/restore")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["ok"] is True
        assert data["restored"] == backup_name

    def test_restore_nonexistent_backup(self, client):
        resp = client.post("/api/backup/nonexistent.bak/restore")
        assert resp.status_code == 404
        assert "error" in resp.get_json()


class TestBackupDiff:
    """GET /api/backup/<name>/diff — unified diff between backup and current."""

    def test_diff_no_changes(self, client):
        # Create backup of current state
        resp = client.post("/api/backup")
        backup_name = resp.get_json()["backup"]

        # Diff should show no changes
        resp2 = client.get(f"/api/backup/{backup_name}/diff")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert "diff" in data
        assert "has_changes" in data
        assert data["has_changes"] is False

    def test_diff_with_changes(self, client, flask_app):
        # Create backup
        resp = client.post("/api/backup")
        backup_name = resp.get_json()["backup"]

        # Modify the bashrc
        bashrc_path = Path(flask_app.config["BASHRC_PATH"])
        bashrc_path.write_text("# different content\n")

        resp2 = client.get(f"/api/backup/{backup_name}/diff")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["has_changes"] is True
        assert len(data["diff"]) > 0

    def test_diff_nonexistent_backup(self, client):
        resp = client.get("/api/backup/nonexistent.bak/diff")
        assert resp.status_code == 404


class TestBackupDelete:
    """DELETE /api/backup/<name> — delete a backup file."""

    def test_delete_backup(self, client):
        # Create backup first
        resp = client.post("/api/backup")
        backup_name = resp.get_json()["backup"]

        resp2 = client.delete(f"/api/backup/{backup_name}")
        assert resp2.status_code == 200
        data = resp2.get_json()
        assert data["ok"] is True
        assert data["deleted"] == backup_name

        # Verify it's gone
        resp3 = client.get("/api/backup")
        names = [b["name"] for b in resp3.get_json()]
        assert backup_name not in names

    def test_delete_nonexistent_backup(self, client):
        resp = client.delete("/api/backup/nonexistent.bak")
        assert resp.status_code == 404
        assert "error" in resp.get_json()


# ===========================================================================
# Server blueprint — /api/server
# ===========================================================================

class TestServerStatus:
    """GET /api/server/status — basic server status."""

    def test_status(self, client):
        resp = client.get("/api/server/status")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "running"
        assert "port" in data
        assert "pid" in data
        assert isinstance(data["pid"], int)


# ===========================================================================
# Error cases: non-editable entries via routes
# ===========================================================================

class TestNonEditableViaRoutes:
    """Attempting to update/delete non-editable lines through routes returns 400."""

    def _get_non_editable_line(self, client):
        """Find a non-editable line number by scanning all variables.

        We need to look at the raw parsed data. Non-editable lines include
        block lines, comments, and blanks. Since the routes only return editable
        entries, we need to look at path entries that may be in blocks.
        """
        # Use the path endpoint which returns in_block info
        resp = client.get("/api/path")
        paths = resp.get_json()
        non_editable = [p for p in paths if not p["editable"]]
        if non_editable:
            return non_editable[0]["line_number"]
        return None

    def test_update_non_editable_via_variables(self, client):
        """Lines inside blocks cannot be updated via the variables endpoint."""
        # The sample has an if block. Its lines (block_line type) are at known
        # positions. Attempt to update one.
        # The if block starts at line 10 in the sample, line 11 is block content.
        # We need to find the actual line number from the parsed document.
        # We can try to update a comment line (non-editable, line 0 in sample).
        resp = client.put(
            "/api/variables/0",
            json={"value": "hacked"},
        )
        # line 0 is the comment "# ~/.bashrc — sample for testing"
        # It should return 400 because it's not editable
        assert resp.status_code == 400

    def test_delete_non_editable_via_aliases(self, client):
        """Non-editable lines cannot be deleted through the alias endpoint."""
        # Line 0 is a comment, non-editable
        resp = client.delete("/api/aliases/0")
        assert resp.status_code == 400
