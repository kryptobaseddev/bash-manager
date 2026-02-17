"""Tests for auto-fix functionality: plaintext secrets and duplicate variables.

Covers T024 (fix_plaintext_secret) and T025 (fix_duplicate_variables) at both
the analyzer/unit level and the Flask route/integration level.
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest

from bashrc_parser import BashrcParser, BashrcWriter
from bashrc_parser.analyzer import BashrcAnalyzer


# ---------------------------------------------------------------------------
# Sample bashrc content strings for auto-fix tests
# ---------------------------------------------------------------------------

BASHRC_WITH_SECRET = textwrap.dedent("""\
    # My bashrc
    export EDITOR="vim"
    export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"
    export LANG="en_US.UTF-8"
""")

BASHRC_WITH_TWO_SECRETS = textwrap.dedent("""\
    # My bashrc
    export EDITOR="vim"
    export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"
    export MY_API_KEY="sk-abc123def456ghi789jkl012mno"
    export LANG="en_US.UTF-8"
""")

BASHRC_WITH_EXISTING_SOURCE = textwrap.dedent("""\
    # My bashrc
    export EDITOR="vim"
    source {secrets_path}  # MY_SECRET_TOKEN moved here
    export MY_API_KEY="sk-abc123def456ghi789jkl012mno"
    export LANG="en_US.UTF-8"
""")

BASHRC_WITH_DUPLICATES = textwrap.dedent("""\
    # My bashrc
    export EDITOR="vim"
    export MY_VAR="first"
    export LANG="en_US.UTF-8"
    export MY_VAR="second"
    export MY_VAR="third"
    alias ll='ls -la'
""")

BASHRC_WITH_MULTIPLE_DUPLICATE_KEYS = textwrap.dedent("""\
    # My bashrc
    export FOO="first_foo"
    export BAR="first_bar"
    export FOO="second_foo"
    export BAR="second_bar"
    export BAZ="only_baz"
""")

BASHRC_NO_DUPLICATES = textwrap.dedent("""\
    # My bashrc
    export EDITOR="vim"
    export LANG="en_US.UTF-8"
    alias ll='ls -la'
""")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def parser():
    return BashrcParser()


@pytest.fixture
def analyzer():
    return BashrcAnalyzer()


@pytest.fixture
def make_bashrc(tmp_path):
    """Factory: write content to a temp .bashrc and return its Path."""
    def _make(content: str) -> Path:
        p = tmp_path / ".bashrc"
        p.write_text(content)
        return p
    return _make


@pytest.fixture
def secrets_file(tmp_path):
    """Return a Path for a temp secrets file (not yet created)."""
    return tmp_path / ".env.secrets"


@pytest.fixture
def writer(tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    return BashrcWriter(backup_dir=str(backup_dir), lock_dir=str(tmp_path))


# ===========================================================================
# T024: fix_plaintext_secret — unit tests
# ===========================================================================

class TestFixPlaintextSecretUnit:
    """Unit tests for BashrcAnalyzer.fix_plaintext_secret()."""

    def test_moves_secret_to_env_file(self, parser, analyzer, make_bashrc, secrets_file):
        """Secret export should be written to the secrets file."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        # Find the secret entry line number
        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        line = secret_entry.line_number

        result = analyzer.fix_plaintext_secret(doc, line, secrets_path=str(secrets_file))

        assert result is True
        assert secrets_file.exists()
        secrets_content = secrets_file.read_text()
        assert 'export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"' in secrets_content

    def test_secrets_file_permissions(self, parser, analyzer, make_bashrc, secrets_file):
        """Newly created secrets file must have mode 0600."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        mode = secrets_file.stat().st_mode & 0o777
        assert mode == 0o600

    def test_replaces_line_with_source(self, parser, analyzer, make_bashrc, secrets_file):
        """Original secret line should become a source directive."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        text = doc.to_text()
        assert f"source {secrets_file}" in text
        assert "MY_SECRET_TOKEN moved here" in text
        # The original export line should be gone
        assert 'export MY_SECRET_TOKEN=' not in text

    def test_second_secret_no_duplicate_source(self, parser, analyzer, make_bashrc, secrets_file):
        """When source line already exists, don't add another one."""
        bashrc = make_bashrc(BASHRC_WITH_TWO_SECRETS)
        doc = parser.parse(path=bashrc)

        # Fix first secret
        entry1 = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, entry1.line_number, secrets_path=str(secrets_file))

        # Fix second secret (source line now exists)
        entry2 = next(e for e in doc.entries if e.key == "MY_API_KEY")
        analyzer.fix_plaintext_secret(doc, entry2.line_number, secrets_path=str(secrets_file))

        text = doc.to_text()
        # Should have exactly one source line
        source_count = sum(1 for line in text.splitlines() if f"source {secrets_file}" in line)
        assert source_count == 1

        # Both secrets should be in the secrets file
        secrets_content = secrets_file.read_text()
        assert "MY_SECRET_TOKEN" in secrets_content
        assert "MY_API_KEY" in secrets_content

    def test_existing_secrets_file_appends(self, parser, analyzer, make_bashrc, secrets_file):
        """If secrets file already exists, append to it."""
        # Pre-create secrets file with existing content
        secrets_file.write_text('export EXISTING_SECRET="old_value"\n')
        os.chmod(secrets_file, 0o600)

        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        secrets_content = secrets_file.read_text()
        assert "EXISTING_SECRET" in secrets_content
        assert "MY_SECRET_TOKEN" in secrets_content

    def test_no_duplicate_append_to_secrets_file(self, parser, analyzer, make_bashrc, secrets_file):
        """Don't append a line that already exists in the secrets file."""
        secrets_file.write_text('export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"\n')
        os.chmod(secrets_file, 0o600)

        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        lines = secrets_file.read_text().strip().splitlines()
        secret_lines = [l for l in lines if "MY_SECRET_TOKEN" in l]
        assert len(secret_lines) == 1

    def test_returns_false_for_nonexistent_line(self, parser, analyzer, make_bashrc, secrets_file):
        """Should return False if line number doesn't exist."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        result = analyzer.fix_plaintext_secret(doc, 999, secrets_path=str(secrets_file))
        assert result is False

    def test_returns_false_for_non_secret(self, parser, analyzer, make_bashrc, secrets_file):
        """Should return False for a non-secret export."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        editor_entry = next(e for e in doc.entries if e.key == "EDITOR")
        result = analyzer.fix_plaintext_secret(doc, editor_entry.line_number, secrets_path=str(secrets_file))
        assert result is False

    def test_entries_renumbered_after_fix(self, parser, analyzer, make_bashrc, secrets_file):
        """Line numbers should be sequential after fix."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        for i, entry in enumerate(doc.entries):
            assert entry.line_number == i

    def test_preserves_other_entries(self, parser, analyzer, make_bashrc, secrets_file):
        """Other entries (EDITOR, LANG) should remain unchanged."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        text = doc.to_text()
        assert 'export EDITOR="vim"' in text
        assert 'export LANG="en_US.UTF-8"' in text

    def test_with_existing_source_removes_line(self, parser, analyzer, make_bashrc, secrets_file):
        """When source already exists, remove the secret line entirely."""
        # Create a bashrc that already has the source line
        content = BASHRC_WITH_EXISTING_SOURCE.format(secrets_path=str(secrets_file))
        bashrc = make_bashrc(content)
        doc = parser.parse(path=bashrc)

        # Pre-create secrets file
        secrets_file.write_text('export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"\n')
        os.chmod(secrets_file, 0o600)

        entry = next(e for e in doc.entries if e.key == "MY_API_KEY")
        entry_count_before = len(doc.entries)

        analyzer.fix_plaintext_secret(doc, entry.line_number, secrets_path=str(secrets_file))

        # The entry should be removed (not replaced with another source)
        assert len(doc.entries) == entry_count_before - 1
        text = doc.to_text()
        assert "MY_API_KEY" not in text


# ===========================================================================
# T024: fix_plaintext_secret — integration tests via writer
# ===========================================================================

class TestFixPlaintextSecretIntegration:
    """Integration: fix_plaintext_secret + BashrcWriter creates backup."""

    def test_fix_creates_backup(self, parser, analyzer, writer, make_bashrc, secrets_file, tmp_path):
        """The fix should create a backup when written via BashrcWriter."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        writer.write(doc, bashrc)

        backup_dir = tmp_path / "backups"
        backups = list(backup_dir.glob("bashrc_*.bak"))
        assert len(backups) >= 1

    def test_fix_writes_correct_bashrc(self, parser, analyzer, writer, make_bashrc, secrets_file):
        """After write, bashrc on disk should contain the source line."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))

        writer.write(doc, bashrc)

        content = bashrc.read_text()
        assert f"source {secrets_file}" in content
        assert 'export MY_SECRET_TOKEN=' not in content

    def test_round_trip_after_fix(self, parser, analyzer, writer, make_bashrc, secrets_file):
        """Re-parsing after fix should not show the secret as an issue."""
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)

        secret_entry = next(e for e in doc.entries if e.key == "MY_SECRET_TOKEN")
        analyzer.fix_plaintext_secret(doc, secret_entry.line_number, secrets_path=str(secrets_file))
        writer.write(doc, bashrc)

        # Re-parse and check for plaintext_secret issues
        doc2 = parser.parse(path=bashrc)
        issues = analyzer.analyze(doc2)
        secret_issues = [i for i in issues if i.category == "plaintext_secret"]
        assert len(secret_issues) == 0


# ===========================================================================
# T024: fix_plaintext_secret — Flask route tests
# ===========================================================================

class TestFixPlaintextSecretRoute:
    """Flask route tests for POST /api/issues/fix with type=plaintext_secret."""

    @pytest.fixture
    def client_with_secret(self, tmp_path):
        """Create a Flask test client with a bashrc containing a secret."""
        import routes.issues as ri

        bashrc = tmp_path / ".bashrc"
        bashrc.write_text(BASHRC_WITH_SECRET)

        os.environ["BASHRC_PATH"] = str(bashrc)

        from app import create_app
        app = create_app()
        app.config["BASHRC_PATH"] = str(bashrc)
        app.config["TESTING"] = True

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        temp_writer = BashrcWriter(backup_dir=str(backup_dir), lock_dir=str(tmp_path))

        old_writer = ri.writer
        ri.writer = temp_writer

        # Store secrets path on app config for the analyzer
        self._secrets_path = str(tmp_path / ".env.secrets")
        self._bashrc_path = str(bashrc)

        yield app.test_client()

        ri.writer = old_writer

    def test_fix_plaintext_secret_via_route(self, client_with_secret, tmp_path):
        """POST /api/issues/fix with type=plaintext_secret should succeed."""
        # First, scan for issues to find the line number
        resp = client_with_secret.get("/api/issues")
        data = resp.get_json()
        secret_issue = next(
            i for i in data["issues"] if i["category"] == "plaintext_secret"
        )
        line = secret_issue["lines"][0]

        # Fix it
        resp2 = client_with_secret.post(
            "/api/issues/fix",
            json={"type": "plaintext_secret", "line": line},
        )
        assert resp2.status_code == 200
        result = resp2.get_json()
        assert result["ok"] is True
        assert result["changes"] == 1

        # Verify the secret is gone from bashrc
        bashrc_content = Path(self._bashrc_path).read_text()
        assert 'export MY_SECRET_TOKEN=' not in bashrc_content

    def test_fix_plaintext_secret_missing_line(self, client_with_secret):
        """Missing 'line' parameter should return 400."""
        resp = client_with_secret.post(
            "/api/issues/fix",
            json={"type": "plaintext_secret"},
        )
        assert resp.status_code == 400
        assert "error" in resp.get_json()


# ===========================================================================
# T025: fix_duplicate_variables — unit tests
# ===========================================================================

class TestFixDuplicateVariablesUnit:
    """Unit tests for BashrcAnalyzer.fix_duplicate_variables()."""

    def test_keeps_last_definition(self, parser, analyzer, make_bashrc):
        """Should keep the last definition and remove earlier ones."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        removed = analyzer.fix_duplicate_variables(doc)

        assert removed == 2  # "first" and "second" removed

        text = doc.to_text()
        assert 'export MY_VAR="third"' in text
        assert 'export MY_VAR="first"' not in text
        assert 'export MY_VAR="second"' not in text

    def test_preserves_non_duplicate_entries(self, parser, analyzer, make_bashrc):
        """Non-duplicated entries should remain untouched."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)

        text = doc.to_text()
        assert 'export EDITOR="vim"' in text
        assert 'export LANG="en_US.UTF-8"' in text
        assert "alias ll='ls -la'" in text

    def test_handles_multiple_duplicate_keys(self, parser, analyzer, make_bashrc):
        """Should handle multiple keys each having duplicates."""
        bashrc = make_bashrc(BASHRC_WITH_MULTIPLE_DUPLICATE_KEYS)
        doc = parser.parse(path=bashrc)

        removed = analyzer.fix_duplicate_variables(doc)

        assert removed == 2  # first_foo + first_bar

        text = doc.to_text()
        assert 'export FOO="second_foo"' in text
        assert 'export BAR="second_bar"' in text
        assert 'export BAZ="only_baz"' in text
        assert 'export FOO="first_foo"' not in text
        assert 'export BAR="first_bar"' not in text

    def test_no_duplicates_returns_zero(self, parser, analyzer, make_bashrc):
        """Should return 0 when there are no duplicates."""
        bashrc = make_bashrc(BASHRC_NO_DUPLICATES)
        doc = parser.parse(path=bashrc)

        removed = analyzer.fix_duplicate_variables(doc)
        assert removed == 0

    def test_renumbers_entries(self, parser, analyzer, make_bashrc):
        """Line numbers should be sequential after removal."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)

        for i, entry in enumerate(doc.entries):
            assert entry.line_number == i

    def test_preserves_line_ordering(self, parser, analyzer, make_bashrc):
        """Remaining entries should maintain relative order."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)

        # Expected order: comment, EDITOR, LANG, MY_VAR(third), alias
        keys = [e.key for e in doc.entries if e.key is not None]
        assert "EDITOR" in keys
        assert "LANG" in keys
        assert "MY_VAR" in keys

        # EDITOR should come before LANG
        editor_idx = keys.index("EDITOR")
        lang_idx = keys.index("LANG")
        myvar_idx = keys.index("MY_VAR")
        assert editor_idx < lang_idx
        assert lang_idx < myvar_idx

    def test_does_not_touch_path_entries(self, parser, analyzer):
        """PATH exports should not be de-duplicated by this method."""
        content = textwrap.dedent("""\
            export PATH="/usr/bin:$PATH"
            export PATH="/usr/bin:$PATH"
            export MY_VAR="val"
        """)
        doc = parser.parse(text=content)

        removed = analyzer.fix_duplicate_variables(doc)

        assert removed == 0
        # Both PATH entries should still exist
        path_entries = [e for e in doc.entries if e.key == "PATH"]
        assert len(path_entries) == 2


# ===========================================================================
# T025: fix_duplicate_variables — integration tests via writer
# ===========================================================================

class TestFixDuplicateVariablesIntegration:
    """Integration: fix_duplicate_variables + BashrcWriter."""

    def test_fix_creates_backup(self, parser, analyzer, writer, make_bashrc, tmp_path):
        """The fix should create a backup when written via BashrcWriter."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)
        writer.write(doc, bashrc)

        backup_dir = tmp_path / "backups"
        backups = list(backup_dir.glob("bashrc_*.bak"))
        assert len(backups) >= 1

    def test_fix_writes_correct_bashrc(self, parser, analyzer, writer, make_bashrc):
        """After write, bashrc on disk should have no duplicates."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)
        writer.write(doc, bashrc)

        content = bashrc.read_text()
        assert 'export MY_VAR="third"' in content
        assert 'export MY_VAR="first"' not in content
        assert 'export MY_VAR="second"' not in content

    def test_round_trip_after_fix(self, parser, analyzer, writer, make_bashrc):
        """Re-parsing after fix should not show duplicate_variable issues."""
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)

        analyzer.fix_duplicate_variables(doc)
        writer.write(doc, bashrc)

        doc2 = parser.parse(path=bashrc)
        issues = analyzer.analyze(doc2)
        dup_issues = [i for i in issues if i.category == "duplicate_variable"]
        assert len(dup_issues) == 0


# ===========================================================================
# T025: fix_duplicate_variables — Flask route tests
# ===========================================================================

class TestFixDuplicateVariablesRoute:
    """Flask route tests for POST /api/issues/fix with type=duplicate_variable."""

    @pytest.fixture
    def client_with_dupes(self, tmp_path):
        """Create a Flask test client with a bashrc containing duplicate variables."""
        import routes.issues as ri

        bashrc = tmp_path / ".bashrc"
        bashrc.write_text(BASHRC_WITH_DUPLICATES)

        os.environ["BASHRC_PATH"] = str(bashrc)

        from app import create_app
        app = create_app()
        app.config["BASHRC_PATH"] = str(bashrc)
        app.config["TESTING"] = True

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        temp_writer = BashrcWriter(backup_dir=str(backup_dir), lock_dir=str(tmp_path))

        old_writer = ri.writer
        ri.writer = temp_writer

        self._bashrc_path = str(bashrc)

        yield app.test_client()

        ri.writer = old_writer

    def test_fix_duplicate_variable_via_route(self, client_with_dupes):
        """POST /api/issues/fix with type=duplicate_variable should succeed."""
        resp = client_with_dupes.post(
            "/api/issues/fix",
            json={"type": "duplicate_variable"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert data["fix_type"] == "duplicate_variable"
        assert data["changes"] == 2

        # Verify the bashrc on disk
        content = Path(self._bashrc_path).read_text()
        assert 'export MY_VAR="third"' in content
        assert 'export MY_VAR="first"' not in content

    def test_fix_duplicate_variable_idempotent(self, client_with_dupes):
        """Running fix twice should report 0 changes the second time."""
        client_with_dupes.post(
            "/api/issues/fix",
            json={"type": "duplicate_variable"},
        )
        resp2 = client_with_dupes.post(
            "/api/issues/fix",
            json={"type": "duplicate_variable"},
        )
        data = resp2.get_json()
        assert data["ok"] is True
        assert data["changes"] == 0

    def test_issues_resolved_after_fix(self, client_with_dupes):
        """After fixing, scanning should show no duplicate_variable issues."""
        client_with_dupes.post(
            "/api/issues/fix",
            json={"type": "duplicate_variable"},
        )

        resp = client_with_dupes.get("/api/issues")
        data = resp.get_json()
        dup_issues = [i for i in data["issues"] if i["category"] == "duplicate_variable"]
        assert len(dup_issues) == 0


# ===========================================================================
# Analyzer detection tests — verify fix_action values are correct
# ===========================================================================

class TestAnalyzerFixActions:
    """Verify the analyzer reports correct fix_action values."""

    def test_plaintext_secret_fix_action(self, parser, analyzer, make_bashrc):
        bashrc = make_bashrc(BASHRC_WITH_SECRET)
        doc = parser.parse(path=bashrc)
        issues = analyzer.analyze(doc)
        secret_issues = [i for i in issues if i.category == "plaintext_secret"]
        assert len(secret_issues) > 0
        for issue in secret_issues:
            assert issue.fix_action == "move_to_env_file"

    def test_duplicate_variable_fix_action(self, parser, analyzer, make_bashrc):
        bashrc = make_bashrc(BASHRC_WITH_DUPLICATES)
        doc = parser.parse(path=bashrc)
        issues = analyzer.analyze(doc)
        dup_issues = [i for i in issues if i.category == "duplicate_variable"]
        assert len(dup_issues) > 0
        for issue in dup_issues:
            assert issue.fix_action == "keep_last"
