from __future__ import annotations

import re

from .models import BashrcEntry

# Patterns that indicate a value is a secret
SECRET_KEY_PATTERNS = [
    re.compile(r'TOKEN', re.IGNORECASE),
    re.compile(r'SECRET', re.IGNORECASE),
    re.compile(r'API_KEY', re.IGNORECASE),
    re.compile(r'PASSWORD', re.IGNORECASE),
    re.compile(r'CREDENTIAL', re.IGNORECASE),
    re.compile(r'AUTH_KEY', re.IGNORECASE),
    re.compile(r'PRIVATE_KEY', re.IGNORECASE),
]

# Value patterns that look like secrets regardless of key name
SECRET_VALUE_PATTERNS = [
    re.compile(r'^ghp_[A-Za-z0-9]{36}$'),        # GitHub PAT
    re.compile(r'^npm_[A-Za-z0-9]{36}$'),         # npm token
    re.compile(r'^sk-[A-Za-z0-9_-]{20,}$'),       # API keys (OpenAI, etc.)
    re.compile(r'^tvly-[A-Za-z0-9_-]{20,}$'),     # Tavily
    re.compile(r'^ctx7sk-[A-Za-z0-9_-]{20,}$'),   # Context7
    re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),  # UUID
]


class SecretDetector:
    def is_secret_key(self, key: str) -> bool:
        return any(p.search(key) for p in SECRET_KEY_PATTERNS)

    def is_secret_value(self, value: str) -> bool:
        return any(p.match(value) for p in SECRET_VALUE_PATTERNS)

    def is_secret(self, entry: BashrcEntry) -> bool:
        return (
            (entry.key is not None and self.is_secret_key(entry.key))
            or (entry.value is not None and self.is_secret_value(entry.value))
        )

    def mask_value(self, value: str, reveal_chars: int = 4) -> str:
        if not value or len(value) <= reveal_chars:
            return "****"
        return value[:reveal_chars] + "*" * (len(value) - reveal_chars)

    def masked_entry(self, entry: BashrcEntry) -> dict:
        secret = self.is_secret(entry)
        result = {
            "line_number": entry.line_number,
            "key": entry.key,
            "value": entry.value,
            "entry_type": entry.entry_type.value,
            "is_secret": secret,
            "editable": entry.editable,
        }
        if secret and entry.value:
            result["masked_value"] = self.mask_value(entry.value)
        return result
