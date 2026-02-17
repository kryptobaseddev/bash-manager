"""Shared fixtures for Bash Manager tests."""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest

# Ensure project root is importable
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from bashrc_parser import BashrcParser, BashrcWriter
from bashrc_parser.secrets import SecretDetector


# ---------------------------------------------------------------------------
# Legacy sample (used by existing tests / flask_app fixture)
# ---------------------------------------------------------------------------

SAMPLE_BASHRC = """\
# ~/.bashrc — sample for testing
export EDITOR="vim"
export LANG="en_US.UTF-8"
alias ll='ls -la'
alias gs='git status'
export PATH="/usr/local/bin:$PATH"
export PATH="$PATH:/opt/custom/bin"

# A comment line
if [ -f /etc/bash_completion ]; then
    . /etc/bash_completion
fi

export MY_SECRET_TOKEN="ghp_abc123def456ghi789jkl012mno345pqr678"
# export OLD_VAR="unused"
export DUPLICATE_PATH_TEST="/some/path"
export PATH="/some/path:$PATH"
export PATH="/some/path:$PATH"
"""


# ---------------------------------------------------------------------------
# T012 sample content strings
# ---------------------------------------------------------------------------

SIMPLE_BASHRC = textwrap.dedent("""\
    # Simple bashrc
    export EDITOR="vim"
    export LANG="en_US.UTF-8"
    alias ll='ls -la'
    alias gs='git status'
    export PATH="$PATH:/usr/local/bin"
    export PATH="/home/user/.local/bin:$PATH"
""")

COMPLEX_BASHRC = textwrap.dedent("""\
    # Complex bashrc with blocks
    export TERM="xterm-256color"

    if [ -f /etc/bash_completion ]; then
        . /etc/bash_completion
    fi

    case "$TERM" in
        xterm*|rxvt*)
            PS1="\\u@\\h:\\w\\$ "
            ;;
        *)
            PS1="$ "
            ;;
    esac

    for dir in /opt/bin /usr/games; do
        if [ -d "$dir" ]; then
            PATH="$dir:$PATH"
        fi
    done

    while read -r line; do
        echo "$line"
    done

    alias vi='vim'
    export HISTSIZE=10000
""")

SECRETS_BASHRC = textwrap.dedent("""\
    # Bashrc with secrets
    export EDITOR="vim"
    export MY_API_KEY="sk-abc123def456ghi789jkl012mno"
    export GITHUB_TOKEN="ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
    export NPM_TOKEN="npm_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
    export DATABASE_PASSWORD="super_secret_pass"
    export MY_SECRET="classified_info"
    export AUTH_KEY_ID="auth12345678"
    export PRIVATE_KEY_PATH="/home/user/.ssh/id_rsa"
    export CREDENTIAL_FILE="/etc/creds.json"
    export TAVILY_API_KEY="tvly-abcdefghijklmnopqrstuvwx"
    export CONTEXT7_KEY="ctx7sk-abcdefghijklmnopqrstuvwx"
    export SERVICE_UUID="a1b2c3d4-e5f6-7890-abcd-ef1234567890"
    export NORMAL_VAR="nothing_secret_here"
""")

ISSUES_BASHRC = textwrap.dedent("""\
    # Bashrc with issues
    export PATH="$PATH:/usr/local/bin"
    export PATH="$PATH:/usr/local/bin"
    export PATH="/opt/bin:$PATH"
    export MY_VAR="first"
    export MY_VAR="second"
    export MY_API_KEY="sk-abc123def456ghi789jkl012mno"
    # export OLD_VAR="commented out"
    # export ANOTHER="also commented"
    alias ll='ls -la'
""")


# ---------------------------------------------------------------------------
# Parser / detector instances
# ---------------------------------------------------------------------------

@pytest.fixture
def parser() -> BashrcParser:
    return BashrcParser()


@pytest.fixture
def detector() -> SecretDetector:
    return SecretDetector()


# ---------------------------------------------------------------------------
# Temp bashrc — returns a Path (used by writer tests, etc.)
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_bashrc(tmp_path: Path) -> Path:
    """Create a temporary bashrc file with sample content and return its Path."""
    bashrc = tmp_path / ".bashrc"
    bashrc.write_text(SAMPLE_BASHRC)
    return bashrc


# ---------------------------------------------------------------------------
# Factory fixture for creating temp bashrc files with custom content
# ---------------------------------------------------------------------------

@pytest.fixture
def make_bashrc(tmp_path: Path):
    """Factory fixture: call with content string to get a temp bashrc file."""

    def _make(content: str) -> Path:
        p = tmp_path / ".bashrc"
        p.write_text(content)
        return p

    return _make


@pytest.fixture
def tmp_backup_dir(tmp_path):
    """Create a temporary backup directory."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    return backup_dir


@pytest.fixture
def writer(tmp_backup_dir, tmp_path):
    """Return a BashrcWriter using a temporary backup directory."""
    return BashrcWriter(backup_dir=str(tmp_backup_dir), lock_dir=str(tmp_path))


@pytest.fixture
def sample_doc(parser, tmp_bashrc):
    """Parse the legacy sample bashrc and return the document."""
    return parser.parse(path=tmp_bashrc)


# ---------------------------------------------------------------------------
# T012 named sample fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_bashrc_simple() -> str:
    return SIMPLE_BASHRC


@pytest.fixture
def sample_bashrc_complex() -> str:
    return COMPLEX_BASHRC


@pytest.fixture
def sample_bashrc_with_secrets() -> str:
    return SECRETS_BASHRC


@pytest.fixture
def sample_bashrc_with_issues() -> str:
    return ISSUES_BASHRC


# ---------------------------------------------------------------------------
# Flask test fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def flask_app(tmp_bashrc, tmp_backup_dir, tmp_path):
    """Create a Flask test app pointing at a temp bashrc."""
    bashrc_path = str(tmp_bashrc)
    os.environ["BASHRC_PATH"] = bashrc_path
    app = create_app()
    app.config["BASHRC_PATH"] = bashrc_path
    app.config["TESTING"] = True

    # Patch the writer's backup_dir in each blueprint module so that
    # route-level writers use the temp backup dir instead of ~/.local/...
    import routes.variables as rv
    import routes.aliases as ra
    import routes.path as rp
    import routes.issues as ri
    import routes.backup as rb
    import routes.export_import as rei

    old_writers = {
        "rv": rv.writer,
        "ra": ra.writer,
        "rp": rp.writer,
        "ri": ri.writer,
        "rb": rb.writer,
        "rei": rei.writer,
    }

    temp_writer = BashrcWriter(backup_dir=str(tmp_backup_dir), lock_dir=str(tmp_path))
    rv.writer = temp_writer
    ra.writer = temp_writer
    rp.writer = temp_writer
    ri.writer = temp_writer
    rb.writer = temp_writer
    rei.writer = temp_writer

    yield app

    # Restore original writers
    rv.writer = old_writers["rv"]
    ra.writer = old_writers["ra"]
    rp.writer = old_writers["rp"]
    ri.writer = old_writers["ri"]
    rb.writer = old_writers["rb"]
    rei.writer = old_writers["rei"]


@pytest.fixture
def client(flask_app):
    """Return a Flask test client."""
    return flask_app.test_client()
