"""Unit tests for bashrc_parser/secrets.py — key patterns, value patterns, masking."""

from __future__ import annotations

import pytest

from bashrc_parser.models import BashrcEntry, EntryType
from bashrc_parser.secrets import SecretDetector


# ===========================================================================
# Helper to build a BashrcEntry quickly
# ===========================================================================


def _entry(key: str | None = None, value: str | None = None) -> BashrcEntry:
    return BashrcEntry(
        line_number=0,
        raw=f'export {key}="{value}"' if key else "",
        entry_type=EntryType.EXPORT,
        key=key,
        value=value,
    )


# ===========================================================================
# Key-based secret detection
# ===========================================================================


class TestSecretKeyPatterns:
    """Keys containing secret-related words should be detected."""

    @pytest.mark.parametrize("key", [
        "MY_TOKEN",
        "AUTH_TOKEN",
        "ACCESS_TOKEN",
        "REFRESH_TOKEN",
        "token_value",
    ])
    def test_token_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "MY_SECRET",
        "APP_SECRET",
        "CLIENT_SECRET",
        "secret_key",
    ])
    def test_secret_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "MY_API_KEY",
        "OPENAI_API_KEY",
        "STRIPE_API_KEY",
    ])
    def test_api_key_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "DATABASE_PASSWORD",
        "ADMIN_PASSWORD",
        "MY_PASSWORD",
    ])
    def test_password_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "AWS_CREDENTIAL",
        "CREDENTIAL_FILE",
        "MY_CREDENTIAL",
    ])
    def test_credential_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "AUTH_KEY",
        "AUTH_KEY_ID",
    ])
    def test_auth_key_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True

    @pytest.mark.parametrize("key", [
        "PRIVATE_KEY",
        "PRIVATE_KEY_PATH",
    ])
    def test_private_key_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is True


# ===========================================================================
# Non-secret keys
# ===========================================================================


class TestNonSecretKeys:
    """Keys that do NOT match secret patterns."""

    @pytest.mark.parametrize("key", [
        "EDITOR",
        "LANG",
        "HOME",
        "HISTSIZE",
        "TERM",
        "PS1",
        "MY_VAR",
        "PATH",
        "SHELL",
        "DISPLAY",
    ])
    def test_non_secret_keys(self, detector: SecretDetector, key: str):
        assert detector.is_secret_key(key) is False


# ===========================================================================
# Value-based secret detection
# ===========================================================================


class TestSecretValuePatterns:
    """Values matching known secret formats."""

    def test_github_pat(self, detector: SecretDetector):
        value = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
        assert detector.is_secret_value(value) is True

    def test_npm_token(self, detector: SecretDetector):
        value = "npm_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
        assert detector.is_secret_value(value) is True

    def test_openai_key(self, detector: SecretDetector):
        value = "sk-abc123def456ghi789jkl012mno"
        assert detector.is_secret_value(value) is True

    def test_tavily_key(self, detector: SecretDetector):
        value = "tvly-abcdefghijklmnopqrstuvwx"
        assert detector.is_secret_value(value) is True

    def test_context7_key(self, detector: SecretDetector):
        value = "ctx7sk-abcdefghijklmnopqrstuvwx"
        assert detector.is_secret_value(value) is True

    def test_uuid_value(self, detector: SecretDetector):
        value = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        assert detector.is_secret_value(value) is True

    def test_sk_with_underscore_dash(self, detector: SecretDetector):
        value = "sk-proj_abc123def456ghi789jkl"
        assert detector.is_secret_value(value) is True

    def test_github_pat_exact_length(self, detector: SecretDetector):
        """GitHub PATs are exactly ghp_ + 36 chars."""
        value = "ghp_" + "a" * 36
        assert detector.is_secret_value(value) is True

    def test_github_pat_too_short(self, detector: SecretDetector):
        value = "ghp_" + "a" * 10
        assert detector.is_secret_value(value) is False

    def test_npm_token_exact_length(self, detector: SecretDetector):
        value = "npm_" + "A" * 36
        assert detector.is_secret_value(value) is True

    def test_npm_token_too_short(self, detector: SecretDetector):
        value = "npm_" + "A" * 10
        assert detector.is_secret_value(value) is False


# ===========================================================================
# Non-secret values
# ===========================================================================


class TestNonSecretValues:
    """Values that do NOT match secret patterns."""

    @pytest.mark.parametrize("value", [
        "vim",
        "en_US.UTF-8",
        "/usr/local/bin",
        "10000",
        "true",
        "hello world",
        "",
        "xterm-256color",
        "$HOME/something",
    ])
    def test_non_secret_values(self, detector: SecretDetector, value: str):
        assert detector.is_secret_value(value) is False


# ===========================================================================
# Combined is_secret (entry-level)
# ===========================================================================


class TestIsSecret:
    """Test the combined is_secret() method on BashrcEntry."""

    def test_secret_by_key(self, detector: SecretDetector):
        entry = _entry(key="MY_API_KEY", value="some_normal_value")
        assert detector.is_secret(entry) is True

    def test_secret_by_value(self, detector: SecretDetector):
        entry = _entry(key="NORMAL_VAR", value="ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij")
        assert detector.is_secret(entry) is True

    def test_secret_by_both(self, detector: SecretDetector):
        entry = _entry(key="GITHUB_TOKEN", value="ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij")
        assert detector.is_secret(entry) is True

    def test_not_secret(self, detector: SecretDetector):
        entry = _entry(key="EDITOR", value="vim")
        assert detector.is_secret(entry) is False

    def test_none_key_and_value(self, detector: SecretDetector):
        entry = _entry(key=None, value=None)
        assert detector.is_secret(entry) is False

    def test_none_key_secret_value(self, detector: SecretDetector):
        entry = _entry(key=None, value="sk-abc123def456ghi789jkl012mno")
        assert detector.is_secret(entry) is True

    def test_secret_key_none_value(self, detector: SecretDetector):
        entry = _entry(key="MY_TOKEN", value=None)
        assert detector.is_secret(entry) is True


# ===========================================================================
# Masking
# ===========================================================================


class TestMasking:
    """Test mask_value and reveal logic."""

    def test_mask_normal_value(self, detector: SecretDetector):
        result = detector.mask_value("abcdefghijklmnop")
        assert result == "abcd************"

    def test_mask_first_4_visible(self, detector: SecretDetector):
        result = detector.mask_value("sk-abc123def456ghi789jkl012mno")
        assert result.startswith("sk-a")
        assert result[4:] == "*" * (len("sk-abc123def456ghi789jkl012mno") - 4)

    def test_mask_short_value(self, detector: SecretDetector):
        """Values <= 4 chars should be fully masked."""
        result = detector.mask_value("abc")
        assert result == "****"

    def test_mask_exactly_4_chars(self, detector: SecretDetector):
        result = detector.mask_value("abcd")
        assert result == "****"

    def test_mask_5_chars(self, detector: SecretDetector):
        result = detector.mask_value("abcde")
        assert result == "abcd*"

    def test_mask_empty_string(self, detector: SecretDetector):
        result = detector.mask_value("")
        assert result == "****"

    def test_mask_custom_reveal_chars(self, detector: SecretDetector):
        result = detector.mask_value("abcdefgh", reveal_chars=2)
        assert result == "ab******"

    def test_mask_reveal_zero(self, detector: SecretDetector):
        result = detector.mask_value("abcdefgh", reveal_chars=0)
        assert result == "********"


# ===========================================================================
# masked_entry
# ===========================================================================


class TestMaskedEntry:
    """Test the masked_entry() convenience method."""

    def test_masked_entry_secret(self, detector: SecretDetector):
        entry = _entry(key="MY_API_KEY", value="super_secret_value_12345")
        result = detector.masked_entry(entry)
        assert result["is_secret"] is True
        assert "masked_value" in result
        assert result["masked_value"].startswith("supe")
        assert result["key"] == "MY_API_KEY"
        assert result["value"] == "super_secret_value_12345"

    def test_masked_entry_non_secret(self, detector: SecretDetector):
        entry = _entry(key="EDITOR", value="vim")
        result = detector.masked_entry(entry)
        assert result["is_secret"] is False
        assert "masked_value" not in result
        assert result["key"] == "EDITOR"
        assert result["value"] == "vim"

    def test_masked_entry_fields(self, detector: SecretDetector):
        entry = _entry(key="NORMAL", value="hello")
        result = detector.masked_entry(entry)
        assert "line_number" in result
        assert "key" in result
        assert "value" in result
        assert "entry_type" in result
        assert "is_secret" in result
        assert "editable" in result

    def test_masked_entry_with_none_value(self, detector: SecretDetector):
        entry = _entry(key="MY_TOKEN", value=None)
        result = detector.masked_entry(entry)
        assert result["is_secret"] is True
        # No masked_value when value is None
        assert "masked_value" not in result


# ===========================================================================
# Integration: parse secrets sample
# ===========================================================================


class TestSecretsIntegration:
    """Parse the secrets sample and verify detection across the document."""

    def test_secrets_sample_detection(
        self, parser, detector, sample_bashrc_with_secrets: str
    ):
        doc = parser.parse(text=sample_bashrc_with_secrets)
        secret_entries = [e for e in doc.entries if detector.is_secret(e)]
        non_secret_exports = [
            e for e in doc.entries
            if e.entry_type == EntryType.EXPORT and not detector.is_secret(e)
        ]

        # EDITOR and NORMAL_VAR should NOT be secrets
        non_secret_keys = {e.key for e in non_secret_exports}
        assert "EDITOR" in non_secret_keys
        assert "NORMAL_VAR" in non_secret_keys

        # All the secret-containing entries should be detected
        secret_keys = {e.key for e in secret_entries}
        assert "MY_API_KEY" in secret_keys
        assert "GITHUB_TOKEN" in secret_keys
        assert "NPM_TOKEN" in secret_keys
        assert "DATABASE_PASSWORD" in secret_keys
        assert "MY_SECRET" in secret_keys
        assert "AUTH_KEY_ID" in secret_keys
        assert "PRIVATE_KEY_PATH" in secret_keys
        assert "CREDENTIAL_FILE" in secret_keys
        assert "TAVILY_API_KEY" in secret_keys
        assert "CONTEXT7_KEY" in secret_keys
        assert "SERVICE_UUID" in secret_keys
