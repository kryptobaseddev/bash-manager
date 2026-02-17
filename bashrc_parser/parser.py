from __future__ import annotations

import re
from pathlib import Path

from .models import (
    BashrcBlock,
    BashrcDocument,
    BashrcEntry,
    BlockType,
    EntryType,
)

# Regex patterns for line classification
RE_EXPORT = re.compile(
    r'^export\s+([A-Za-z_][A-Za-z0-9_]*)=(.*)$'
)
RE_ALIAS = re.compile(
    r"""^alias\s+([A-Za-z_][A-Za-z0-9_-]*)=(.*)$"""
)
RE_PATH_ASSIGN = re.compile(
    r'^PATH=(.+)$'
)
RE_COMMENT = re.compile(r'^\s*#')
RE_BLANK = re.compile(r'^\s*$')
RE_SOURCE = re.compile(r'^(\.|source)\s+')
RE_UNSET = re.compile(r'^unset\s+')
RE_EVAL = re.compile(r'^eval\s+')

# Block delimiters
BLOCK_START = {
    "if ": BlockType.IF,
    "if\t": BlockType.IF,
    "case ": BlockType.CASE,
    "case\t": BlockType.CASE,
    "for ": BlockType.FOR,
    "for\t": BlockType.FOR,
    "while ": BlockType.WHILE,
    "while\t": BlockType.WHILE,
}
BLOCK_END = {
    BlockType.IF: re.compile(r'^\s*fi\s*$'),
    BlockType.CASE: re.compile(r'^\s*esac\s*$'),
    BlockType.FOR: re.compile(r'^\s*done\s*$'),
    BlockType.WHILE: re.compile(r'^\s*done\s*$'),
}

# Function block detection patterns
# Matches: my_func() {  or  my_func ()  {
RE_FUNC_PARENS = re.compile(
    r'^([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{?\s*$'
)
# Matches: function my_func {  or  function my_func () {
RE_FUNC_KEYWORD = re.compile(
    r'^function\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(\s*\))?\s*\{?\s*$'
)


class BashrcParser:
    def parse(self, path: str | Path | None = None, text: str | None = None) -> BashrcDocument:
        if path is not None:
            path = Path(path)
            text = path.read_text()
            source_path = str(path)
        elif text is not None:
            source_path = ""
        else:
            path = Path.home() / ".bashrc"
            text = path.read_text()
            source_path = str(path)

        lines = text.split("\n")
        # Pass 1: detect blocks
        blocks = self._detect_blocks(lines)
        # Pass 2: classify lines
        entries = self._classify_lines(lines, blocks)

        doc = BashrcDocument(entries=entries, blocks=blocks, source_path=source_path)
        return doc

    def _detect_blocks(self, lines: list[str]) -> list[BashrcBlock]:
        blocks: list[BashrcBlock] = []
        block_stack: list[tuple[BlockType, int, int, int]] = []  # (type, start_line, block_id, brace_depth)
        next_id = 0

        for i, line in enumerate(lines):
            stripped = line.strip()

            # Track brace depth for function blocks
            if block_stack and block_stack[-1][0] == BlockType.FUNCTION:
                btype, start, bid, depth = block_stack[-1]
                # Count braces on this line (outside of quotes)
                open_count, close_count = self._count_braces(stripped)
                new_depth = depth + open_count - close_count

                if new_depth <= 0 and depth > 0:
                    # Function block closed
                    block_stack.pop()
                    blocks.append(BashrcBlock(
                        block_id=bid,
                        block_type=btype,
                        start_line=start,
                        end_line=i,
                    ))
                    continue
                else:
                    block_stack[-1] = (btype, start, bid, new_depth)
                    continue

            # Check for function block start (before other block starts)
            func_match = RE_FUNC_PARENS.match(stripped) or RE_FUNC_KEYWORD.match(stripped)
            if func_match:
                # Check if the opening brace is on this line
                has_brace = '{' in stripped
                if has_brace:
                    open_count, close_count = self._count_braces(stripped)
                    initial_depth = open_count - close_count
                    if initial_depth > 0:
                        block_stack.append((BlockType.FUNCTION, i, next_id, initial_depth))
                        next_id += 1
                        continue
                    elif initial_depth == 0 and open_count > 0:
                        # Single-line function like: my_func() { echo hi; }
                        blocks.append(BashrcBlock(
                            block_id=next_id,
                            block_type=BlockType.FUNCTION,
                            start_line=i,
                            end_line=i,
                        ))
                        next_id += 1
                        continue
                else:
                    # No brace yet -- look ahead for opening brace on next line
                    # The brace will be handled when we encounter it
                    block_stack.append((BlockType.FUNCTION, i, next_id, 0))
                    next_id += 1
                    continue

            # If we're inside a function waiting for opening brace
            if block_stack and block_stack[-1][0] == BlockType.FUNCTION and block_stack[-1][3] == 0:
                if '{' in stripped:
                    btype, start, bid, _ = block_stack[-1]
                    open_count, close_count = self._count_braces(stripped)
                    new_depth = open_count - close_count
                    if new_depth > 0:
                        block_stack[-1] = (btype, start, bid, new_depth)
                    elif new_depth == 0 and open_count > 0:
                        block_stack.pop()
                        blocks.append(BashrcBlock(
                            block_id=bid,
                            block_type=btype,
                            start_line=start,
                            end_line=i,
                        ))
                    continue
                elif stripped and not stripped.startswith('#'):
                    # Non-blank, non-comment line without brace -- not a function
                    block_stack.pop()
                    # Fall through to check this line for other block types
                else:
                    continue

            # Check for block start (if/case/for/while)
            for prefix, btype in BLOCK_START.items():
                if stripped.startswith(prefix):
                    block_stack.append((btype, i, next_id, 0))
                    next_id += 1
                    break

            # Check for block end (fi/esac/done)
            if block_stack and block_stack[-1][0] != BlockType.FUNCTION:
                current_type = block_stack[-1][0]
                end_re = BLOCK_END[current_type]
                if end_re.match(stripped):
                    btype, start, bid, _ = block_stack.pop()
                    blocks.append(BashrcBlock(
                        block_id=bid,
                        block_type=btype,
                        start_line=start,
                        end_line=i,
                    ))

        return blocks

    @staticmethod
    def _count_braces(text: str) -> tuple[int, int]:
        """Count opening and closing braces outside of quoted strings."""
        open_count = 0
        close_count = 0
        in_single = False
        in_double = False
        escape = False

        for ch in text:
            if escape:
                escape = False
                continue
            if ch == '\\' and not in_single:
                escape = True
                continue
            if ch == "'" and not in_double:
                in_single = not in_single
                continue
            if ch == '"' and not in_single:
                in_double = not in_double
                continue
            if not in_single and not in_double:
                if ch == '{':
                    open_count += 1
                elif ch == '}':
                    close_count += 1

        return open_count, close_count

    def _build_line_to_block_map(self, blocks: list[BashrcBlock]) -> dict[int, int]:
        """Map each line number to its containing block_id."""
        mapping: dict[int, int] = {}
        for block in blocks:
            for line_num in range(block.start_line, block.end_line + 1):
                mapping[line_num] = block.block_id
        return mapping

    def _classify_lines(
        self, lines: list[str], blocks: list[BashrcBlock]
    ) -> list[BashrcEntry]:
        entries: list[BashrcEntry] = []
        block_map = {b.block_id: b for b in blocks}
        line_to_block = self._build_line_to_block_map(blocks)

        for i, line in enumerate(lines):
            block_id = line_to_block.get(i)
            in_block = block_id is not None

            entry = self._classify_single(i, line, block_id, in_block)
            entries.append(entry)

            if in_block and block_id in block_map:
                block_map[block_id].lines.append(entry)

        return entries

    def _classify_single(
        self, line_num: int, line: str, block_id: int | None, in_block: bool
    ) -> BashrcEntry:
        stripped = line.strip()

        # Blank
        if RE_BLANK.match(line):
            return BashrcEntry(
                line_number=line_num, raw=line,
                entry_type=EntryType.BLANK, editable=False,
            )

        # Comment
        if RE_COMMENT.match(line):
            return BashrcEntry(
                line_number=line_num, raw=line,
                entry_type=EntryType.COMMENT, editable=False,
                block_id=block_id,
            )

        # Inside a block -- mark as block_line, non-editable
        if in_block:
            # Still extract key/value for PATH detection in blocks
            entry_type, key, value, inline_comment = self._extract_type_key_value(stripped)
            return BashrcEntry(
                line_number=line_num, raw=line,
                entry_type=EntryType.BLOCK_LINE,
                key=key, value=value,
                block_id=block_id, editable=False,
                inline_comment=inline_comment,
            )

        entry_type, key, value, inline_comment = self._extract_type_key_value(stripped)
        return BashrcEntry(
            line_number=line_num, raw=line,
            entry_type=entry_type,
            key=key, value=value,
            block_id=block_id, editable=True,
            inline_comment=inline_comment,
        )

    @staticmethod
    def _strip_inline_comment(text: str) -> tuple[str, str | None]:
        """Strip an inline comment from a value string, respecting quotes.

        Returns (value_without_comment, comment_text_or_None).
        The comment_text includes the leading '# '.
        """
        in_single = False
        in_double = False
        escape = False

        for i, ch in enumerate(text):
            if escape:
                escape = False
                continue
            if ch == '\\' and not in_single:
                escape = True
                continue
            if ch == "'" and not in_double:
                in_single = not in_single
                continue
            if ch == '"' and not in_single:
                in_double = not in_double
                continue
            if ch == '#' and not in_single and not in_double:
                # Found an inline comment -- check that it's preceded by whitespace
                if i > 0 and text[i - 1] in (' ', '\t'):
                    value_part = text[:i].rstrip()
                    comment_part = text[i:]
                    return value_part, comment_part
        return text, None

    def _extract_type_key_value(
        self, stripped: str
    ) -> tuple[EntryType, str | None, str | None, str | None]:
        """Classify a stripped line and extract key, value, and inline comment.

        Returns (entry_type, key, value, inline_comment).
        """
        # PATH=... (without export keyword)
        m = RE_PATH_ASSIGN.match(stripped)
        if m:
            raw_val = m.group(1).strip()
            raw_val, inline_comment = self._strip_inline_comment(raw_val)
            val = self._strip_quotes(raw_val)
            etype, key, path_val = self._classify_path(val)
            return etype, key, path_val, inline_comment

        # Regular export (including export PATH=...)
        m = RE_EXPORT.match(stripped)
        if m:
            key = m.group(1)
            raw_val = m.group(2).strip()
            raw_val, inline_comment = self._strip_inline_comment(raw_val)
            value = self._strip_quotes(raw_val)
            if key == "PATH":
                etype, pkey, path_val = self._classify_path(value)
                return etype, pkey, path_val, inline_comment
            return EntryType.EXPORT, key, value, inline_comment

        # Alias
        m = RE_ALIAS.match(stripped)
        if m:
            key = m.group(1)
            raw_val = m.group(2).strip()
            raw_val, inline_comment = self._strip_inline_comment(raw_val)
            value = raw_val
            # Strip outer quotes from alias value
            if (value.startswith("'") and value.endswith("'")) or \
               (value.startswith('"') and value.endswith('"')):
                value = value[1:-1]
            return EntryType.ALIAS, key, value, inline_comment

        # Source
        if RE_SOURCE.match(stripped):
            return EntryType.SOURCE, None, stripped, None

        # Unset
        if RE_UNSET.match(stripped):
            parts = stripped.split()
            key = parts[1] if len(parts) > 1 else None
            return EntryType.UNSET, key, None, None

        # Eval
        if RE_EVAL.match(stripped):
            return EntryType.EVAL, None, stripped, None

        return EntryType.OTHER, None, stripped, None

    @staticmethod
    def _strip_quotes(value: str) -> str:
        """Strip matching outer quotes (single or double) from a value."""
        if len(value) >= 2:
            if (value[0] == '"' and value[-1] == '"') or \
               (value[0] == "'" and value[-1] == "'"):
                return value[1:-1]
        return value

    def _classify_path(self, value: str) -> tuple[EntryType, str | None, str | None]:
        # Determine if PATH is prepended or appended
        # export PATH="$PATH:/new/dir" -> append
        # export PATH="/new/dir:$PATH" -> prepend
        # Extract the non-$PATH portion
        parts = value.split(":")
        non_path = [p for p in parts if p not in ("$PATH", "${PATH}")]
        path_dir = ":".join(non_path) if non_path else value

        if value.startswith("$PATH") or value.startswith("${PATH}"):
            return EntryType.PATH_APPEND, "PATH", path_dir
        else:
            return EntryType.PATH_PREPEND, "PATH", path_dir
