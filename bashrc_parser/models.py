from __future__ import annotations

import enum
from dataclasses import dataclass, field


class EntryType(enum.Enum):
    EXPORT = "export"
    ALIAS = "alias"
    PATH_APPEND = "path_append"
    PATH_PREPEND = "path_prepend"
    COMMENT = "comment"
    BLANK = "blank"
    SOURCE = "source"
    UNSET = "unset"
    EVAL = "eval"
    BLOCK_LINE = "block_line"
    OTHER = "other"


class BlockType(enum.Enum):
    IF = "if"
    CASE = "case"
    FOR = "for"
    WHILE = "while"
    FUNCTION = "function"


@dataclass
class BashrcEntry:
    line_number: int
    raw: str
    entry_type: EntryType
    key: str | None = None
    value: str | None = None
    block_id: int | None = None
    editable: bool = True
    inline_comment: str | None = None

    @property
    def is_secret(self) -> bool:
        if self.key is None:
            return False
        secret_indicators = [
            "TOKEN", "SECRET", "KEY", "PASSWORD", "PASS",
            "API_KEY", "AUTH", "CREDENTIAL",
        ]
        return any(ind in self.key.upper() for ind in secret_indicators)


@dataclass
class BashrcBlock:
    block_id: int
    block_type: BlockType
    start_line: int
    end_line: int
    lines: list[BashrcEntry] = field(default_factory=list)

    @property
    def raw(self) -> str:
        return "\n".join(e.raw for e in self.lines)


@dataclass
class BashrcDocument:
    entries: list[BashrcEntry] = field(default_factory=list)
    blocks: list[BashrcBlock] = field(default_factory=list)
    source_path: str = ""

    @property
    def variables(self) -> list[BashrcEntry]:
        return [e for e in self.entries if e.entry_type == EntryType.EXPORT and e.editable]

    @property
    def aliases(self) -> list[BashrcEntry]:
        return [e for e in self.entries if e.entry_type == EntryType.ALIAS and e.editable]

    @property
    def path_entries(self) -> list[BashrcEntry]:
        return [
            e for e in self.entries
            if e.entry_type in (EntryType.PATH_APPEND, EntryType.PATH_PREPEND)
            and e.editable
        ]

    @property
    def all_path_entries(self) -> list[BashrcEntry]:
        return [
            e for e in self.entries
            if e.entry_type in (EntryType.PATH_APPEND, EntryType.PATH_PREPEND)
        ]

    def find_by_key(self, key: str) -> BashrcEntry | None:
        for entry in self.entries:
            if entry.key == key:
                return entry
        return None

    def to_text(self) -> str:
        return "\n".join(e.raw for e in self.entries)
