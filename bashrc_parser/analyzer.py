from __future__ import annotations

import os
from pathlib import Path

from .models import BashrcDocument, BashrcEntry, EntryType
from .secrets import SecretDetector


class Issue:
    def __init__(
        self,
        severity: str,
        category: str,
        message: str,
        entries: list[BashrcEntry],
        fix_action: str | None = None,
    ):
        self.severity = severity  # "error", "warning", "info"
        self.category = category
        self.message = message
        self.entries = entries
        self.fix_action = fix_action

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "category": self.category,
            "message": self.message,
            "lines": [e.line_number for e in self.entries],
            "fix_action": self.fix_action,
        }


class BashrcAnalyzer:
    def __init__(self):
        self.secret_detector = SecretDetector()

    def analyze(self, doc: BashrcDocument) -> list[Issue]:
        issues: list[Issue] = []
        issues.extend(self._find_duplicate_paths(doc))
        issues.extend(self._find_duplicate_vars(doc))
        issues.extend(self._find_plaintext_secrets(doc))
        issues.extend(self._find_commented_exports(doc))
        return issues

    def _find_duplicate_paths(self, doc: BashrcDocument) -> list[Issue]:
        issues: list[Issue] = []
        path_dirs: dict[str, list[BashrcEntry]] = {}

        for entry in doc.all_path_entries:
            if entry.value:
                # Normalize the path for comparison
                normalized = self._normalize_path(entry.value)
                path_dirs.setdefault(normalized, []).append(entry)

        for path_val, entries in path_dirs.items():
            if len(entries) > 1:
                issues.append(Issue(
                    severity="warning",
                    category="duplicate_path",
                    message=f"Duplicate PATH entry: {path_val} ({len(entries)} occurrences)",
                    entries=entries,
                    fix_action="remove_duplicates",
                ))

        return issues

    def _find_duplicate_vars(self, doc: BashrcDocument) -> list[Issue]:
        issues: list[Issue] = []
        var_map: dict[str, list[BashrcEntry]] = {}

        for entry in doc.entries:
            if entry.entry_type == EntryType.EXPORT and entry.key and entry.key != "PATH":
                var_map.setdefault(entry.key, []).append(entry)

        for key, entries in var_map.items():
            if len(entries) > 1:
                issues.append(Issue(
                    severity="warning",
                    category="duplicate_variable",
                    message=f"Variable '{key}' defined {len(entries)} times",
                    entries=entries,
                    fix_action="keep_last",
                ))

        return issues

    def _find_plaintext_secrets(self, doc: BashrcDocument) -> list[Issue]:
        issues: list[Issue] = []

        for entry in doc.entries:
            if entry.entry_type == EntryType.EXPORT and self.secret_detector.is_secret(entry):
                issues.append(Issue(
                    severity="error",
                    category="plaintext_secret",
                    message=f"Plaintext secret detected: {entry.key}",
                    entries=[entry],
                    fix_action="move_to_env_file",
                ))

        return issues

    def _find_commented_exports(self, doc: BashrcDocument) -> list[Issue]:
        issues: list[Issue] = []

        for entry in doc.entries:
            if entry.entry_type == EntryType.COMMENT:
                stripped = entry.raw.strip().lstrip("# ")
                if stripped.startswith("export ") and "=" in stripped:
                    issues.append(Issue(
                        severity="info",
                        category="commented_export",
                        message=f"Commented-out export: {stripped[:60]}",
                        entries=[entry],
                        fix_action="uncomment_or_remove",
                    ))

        return issues

    def _normalize_path(self, path: str) -> str:
        return (
            path.replace("$HOME", "~")
            .replace("${HOME}", "~")
            .rstrip("/")
        )

    def auto_fix_duplicate_paths(self, doc: BashrcDocument) -> int:
        """Remove duplicate PATH entries, keeping the first occurrence."""
        seen: set[str] = set()
        to_remove: list[int] = []

        for entry in doc.all_path_entries:
            if entry.value:
                normalized = self._normalize_path(entry.value)
                if normalized in seen:
                    if entry.editable:
                        to_remove.append(entry.line_number)
                else:
                    seen.add(normalized)

        # Remove in reverse order to maintain line numbers
        for line_num in sorted(to_remove, reverse=True):
            for i, entry in enumerate(doc.entries):
                if entry.line_number == line_num:
                    doc.entries.pop(i)
                    break

        # Renumber
        for i, entry in enumerate(doc.entries):
            entry.line_number = i

        return len(to_remove)

    def fix_plaintext_secret(
        self, doc: BashrcDocument, line_number: int, secrets_path: str | None = None,
    ) -> bool:
        """Move a plaintext secret from bashrc to ~/.env.secrets.

        - Creates ~/.env.secrets (mode 0600) if it doesn't exist
        - Appends the export line to ~/.env.secrets
        - Replaces the original line in bashrc with ``source ~/.env.secrets``
        - If ``source ~/.env.secrets`` already exists in bashrc, just removes the
          original line without adding another source directive

        Returns True if a fix was applied, False otherwise.
        """
        secrets_file = Path(secrets_path or os.path.join(Path.home(), ".env.secrets"))
        source_line = f"source {secrets_file}  # auto-managed by bash-manager"

        # Find the target entry
        target: BashrcEntry | None = None
        target_idx: int | None = None
        for i, entry in enumerate(doc.entries):
            if entry.line_number == line_number:
                target = entry
                target_idx = i
                break

        if target is None:
            return False

        # Verify it's actually a secret export
        if target.entry_type != EntryType.EXPORT or not self.secret_detector.is_secret(target):
            return False

        # Write the export line to ~/.env.secrets
        export_line = target.raw.strip()
        if not secrets_file.exists():
            secrets_file.write_text(export_line + "\n")
            os.chmod(secrets_file, 0o600)
        else:
            # Append if not already present
            existing = secrets_file.read_text()
            if export_line not in existing.splitlines():
                with open(secrets_file, "a") as f:
                    f.write(export_line + "\n")

        # Check if source ~/.env.secrets already exists in bashrc
        has_source = False
        for entry in doc.entries:
            if entry.entry_type == EntryType.SOURCE:
                raw_stripped = entry.raw.strip()
                # Match both "source ~/.env.secrets" and ". ~/.env.secrets" variants
                if str(secrets_file) in raw_stripped:
                    has_source = True
                    break

        if has_source:
            # Just remove the secret line
            doc.entries.pop(target_idx)
        else:
            # Replace the secret line with a source directive
            comment = f"# {target.key} moved here"
            replacement_raw = f"source {secrets_file}  {comment}"
            target.raw = replacement_raw
            target.entry_type = EntryType.SOURCE
            target.key = None
            target.value = replacement_raw
            target.inline_comment = None

        # Renumber
        for i, entry in enumerate(doc.entries):
            entry.line_number = i

        return True

    def fix_duplicate_variables(self, doc: BashrcDocument) -> int:
        """Remove duplicate variable definitions, keeping the last occurrence.

        Returns the number of removed entries.
        """
        var_map: dict[str, list[int]] = {}

        # Collect indices of all export entries (non-PATH) by key
        for i, entry in enumerate(doc.entries):
            if entry.entry_type == EntryType.EXPORT and entry.key and entry.key != "PATH":
                var_map.setdefault(entry.key, []).append(i)

        # Identify indices to remove: all but the last for each duplicated key
        to_remove: set[int] = set()
        for key, indices in var_map.items():
            if len(indices) > 1:
                # Keep the last, remove the rest
                to_remove.update(indices[:-1])

        if not to_remove:
            return 0

        # Remove in reverse order to preserve indices
        for idx in sorted(to_remove, reverse=True):
            doc.entries.pop(idx)

        # Renumber
        for i, entry in enumerate(doc.entries):
            entry.line_number = i

        return len(to_remove)
