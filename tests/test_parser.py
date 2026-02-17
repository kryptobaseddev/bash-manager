"""Unit tests for bashrc_parser/parser.py -- regex, block detection, entry classification."""

from __future__ import annotations

import textwrap

import pytest

from bashrc_parser.models import BlockType, EntryType
from bashrc_parser.parser import BashrcParser


# ===========================================================================
# Basic exports
# ===========================================================================


class TestExportParsing:
    """Test export line classification."""

    def test_export_simple(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO=bar')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "bar"
        assert entry.editable is True

    def test_export_quoted_double(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO="hello world"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "hello world"

    def test_export_quoted_single(self, parser: BashrcParser):
        doc = parser.parse(text="export FOO='hello world'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "hello world"

    def test_export_with_equals_in_value(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO="key=value"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        # The regex captures everything after the first =
        assert "key=value" in entry.value

    def test_export_empty_value(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO=""')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == ""

    def test_export_numeric_value(self, parser: BashrcParser):
        doc = parser.parse(text='export HISTSIZE=10000')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "HISTSIZE"
        assert entry.value == "10000"

    def test_export_with_variable_reference(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO="$HOME/something"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert "$HOME/something" in entry.value


# ===========================================================================
# Alias parsing
# ===========================================================================


class TestAliasParsing:
    """Test alias line classification."""

    def test_alias_single_quotes(self, parser: BashrcParser):
        doc = parser.parse(text="alias ll='ls -la'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "ll"
        assert entry.value == "ls -la"
        assert entry.editable is True

    def test_alias_double_quotes(self, parser: BashrcParser):
        doc = parser.parse(text='alias ll="ls -la"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "ll"
        assert entry.value == "ls -la"

    def test_alias_with_special_chars(self, parser: BashrcParser):
        doc = parser.parse(text="alias grep='grep --color=auto'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "grep"
        assert entry.value == "grep --color=auto"

    def test_alias_with_pipe(self, parser: BashrcParser):
        doc = parser.parse(text="alias psaux='ps aux | head -20'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "psaux"
        assert entry.value == "ps aux | head -20"

    def test_alias_with_hyphen_in_name(self, parser: BashrcParser):
        doc = parser.parse(text="alias git-log='git log --oneline'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "git-log"
        assert entry.value == "git log --oneline"

    def test_alias_with_semicolons(self, parser: BashrcParser):
        doc = parser.parse(text="alias update='sudo apt update; sudo apt upgrade'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "update"
        assert "sudo apt update; sudo apt upgrade" in entry.value


# ===========================================================================
# PATH entries
# ===========================================================================


class TestPathParsing:
    """Test PATH append / prepend classification."""

    def test_path_append_with_export(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="$PATH:/usr/local/bin"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"

    def test_path_prepend_with_export(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="/home/user/bin:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/home/user/bin"

    def test_path_append_without_export(self, parser: BashrcParser):
        doc = parser.parse(text='PATH="$PATH:/opt/bin"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_path_prepend_without_export(self, parser: BashrcParser):
        doc = parser.parse(text='PATH="/opt/bin:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_path_with_braces_syntax(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="${PATH}:/new/dir"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/dir"

    def test_path_prepend_with_braces(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="/new/dir:${PATH}"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/dir"


# ===========================================================================
# Comments, blanks, source, unset, other
# ===========================================================================


class TestMiscLineTypes:
    """Test comment, blank, source, unset, and other classification."""

    def test_comment(self, parser: BashrcParser):
        doc = parser.parse(text='# This is a comment')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.COMMENT
        assert entry.editable is False

    def test_comment_with_leading_spaces(self, parser: BashrcParser):
        doc = parser.parse(text='  # Indented comment')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.COMMENT
        assert entry.editable is False

    def test_blank_line(self, parser: BashrcParser):
        doc = parser.parse(text='')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.BLANK
        assert entry.editable is False

    def test_blank_line_with_spaces(self, parser: BashrcParser):
        doc = parser.parse(text='   ')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.BLANK
        assert entry.editable is False

    def test_source_dot(self, parser: BashrcParser):
        doc = parser.parse(text='. /etc/bash_completion')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.SOURCE
        assert entry.value == ". /etc/bash_completion"

    def test_source_keyword(self, parser: BashrcParser):
        doc = parser.parse(text='source ~/.bash_aliases')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.SOURCE
        assert entry.value == "source ~/.bash_aliases"

    def test_unset(self, parser: BashrcParser):
        doc = parser.parse(text='unset HISTFILE')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.UNSET
        assert entry.key == "HISTFILE"

    def test_eval_line(self, parser: BashrcParser):
        text = 'eval "$(dircolors -b)"'
        doc = parser.parse(text=text)
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EVAL
        assert entry.value == text

    def test_other_line(self, parser: BashrcParser):
        doc = parser.parse(text='echo "Hello World"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.OTHER


# ===========================================================================
# Block detection
# ===========================================================================


class TestBlockDetection:
    """Test if/fi, case/esac, for/done, while/done block detection."""

    def test_if_fi_block(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            if [ -f ~/.bash_aliases ]; then
                . ~/.bash_aliases
            fi""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.IF
        assert block.start_line == 0
        assert block.end_line == 2

    def test_case_esac_block(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            case "$TERM" in
                xterm*)
                    PS1="prompt"
                    ;;
            esac""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.CASE
        assert block.start_line == 0
        assert block.end_line == 4

    def test_for_done_block(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            for dir in /opt /usr; do
                echo "$dir"
            done""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.FOR
        assert block.start_line == 0
        assert block.end_line == 2

    def test_while_done_block(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            while read -r line; do
                echo "$line"
            done""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.WHILE
        assert block.start_line == 0
        assert block.end_line == 2

    def test_while_done_with_redirect_not_detected(self, parser: BashrcParser):
        """The end-of-block regex requires 'done' alone on the line.
        A redirect like 'done < /dev/null' does NOT close the block."""
        text = textwrap.dedent("""\
            while read -r line; do
                echo "$line"
            done < /dev/null""")
        doc = parser.parse(text=text)
        # Block is opened but never closed because 'done < /dev/null' doesn't match
        assert len(doc.blocks) == 0

    def test_nested_blocks(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            for dir in /opt /usr; do
                if [ -d "$dir" ]; then
                    PATH="$dir:$PATH"
                fi
            done""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 2
        block_types = {b.block_type for b in doc.blocks}
        assert BlockType.FOR in block_types
        assert BlockType.IF in block_types

    def test_multiple_sequential_blocks(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            if [ -f /foo ]; then
                echo "foo"
            fi
            if [ -f /bar ]; then
                echo "bar"
            fi""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 2
        assert doc.blocks[0].block_type == BlockType.IF
        assert doc.blocks[1].block_type == BlockType.IF


# ===========================================================================
# Block lines marked non-editable
# ===========================================================================


class TestBlockLineEditable:
    """Lines inside blocks must be BLOCK_LINE with editable=False."""

    def test_block_lines_non_editable(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            if [ -f /foo ]; then
                export BAR="baz"
            fi""")
        doc = parser.parse(text=text)
        # All three lines are in the block
        for entry in doc.entries:
            assert entry.editable is False
            if entry.entry_type not in (EntryType.COMMENT, EntryType.BLANK):
                assert entry.entry_type == EntryType.BLOCK_LINE

    def test_block_line_preserves_key_value(self, parser: BashrcParser):
        """Even though block lines are non-editable, key/value should be extracted."""
        text = textwrap.dedent("""\
            if [ -f /foo ]; then
                export MY_VAR="inside_block"
            fi""")
        doc = parser.parse(text=text)
        # Line 1 is the export inside the block
        entry = doc.entries[1]
        assert entry.entry_type == EntryType.BLOCK_LINE
        assert entry.editable is False
        assert entry.key == "MY_VAR"
        assert entry.value == "inside_block"

    def test_lines_outside_blocks_are_editable(self, parser: BashrcParser):
        text = textwrap.dedent("""\
            export BEFORE="yes"
            if [ -f /foo ]; then
                echo "in block"
            fi
            export AFTER="yes" """)
        doc = parser.parse(text=text)
        # First line (export BEFORE) should be editable
        assert doc.entries[0].editable is True
        assert doc.entries[0].entry_type == EntryType.EXPORT
        # Last line (export AFTER) should be editable
        after_entry = [e for e in doc.entries if e.key == "AFTER"]
        assert len(after_entry) == 1
        assert after_entry[0].editable is True


# ===========================================================================
# Entry type classification accuracy
# ===========================================================================


class TestEntryTypeClassification:
    """Comprehensive classification accuracy across a mixed document."""

    def test_simple_sample_classification(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        types = [e.entry_type for e in doc.entries]
        assert types[0] == EntryType.COMMENT        # # Simple bashrc
        assert types[1] == EntryType.EXPORT          # export EDITOR="vim"
        assert types[2] == EntryType.EXPORT          # export LANG="en_US.UTF-8"
        assert types[3] == EntryType.ALIAS           # alias ll='ls -la'
        assert types[4] == EntryType.ALIAS           # alias gs='git status'
        assert types[5] == EntryType.PATH_APPEND     # export PATH="$PATH:/usr/local/bin"
        assert types[6] == EntryType.PATH_PREPEND    # export PATH="/home/user/.local/bin:$PATH"

    def test_complex_sample_has_blocks(self, parser: BashrcParser, sample_bashrc_complex: str):
        doc = parser.parse(text=sample_bashrc_complex)
        assert len(doc.blocks) >= 4  # if, case, for, while

        block_types = {b.block_type for b in doc.blocks}
        assert BlockType.IF in block_types
        assert BlockType.CASE in block_types
        assert BlockType.FOR in block_types
        assert BlockType.WHILE in block_types

    def test_complex_sample_exports(self, parser: BashrcParser, sample_bashrc_complex: str):
        doc = parser.parse(text=sample_bashrc_complex)
        # TERM and HISTSIZE are outside blocks, should be editable exports
        variables = doc.variables
        var_keys = [v.key for v in variables]
        assert "TERM" in var_keys
        assert "HISTSIZE" in var_keys

    def test_complex_sample_aliases(self, parser: BashrcParser, sample_bashrc_complex: str):
        doc = parser.parse(text=sample_bashrc_complex)
        aliases = doc.aliases
        alias_keys = [a.key for a in aliases]
        assert "vi" in alias_keys

    def test_document_variables_property(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        # variables property only returns editable EXPORT entries (not PATH)
        variables = doc.variables
        assert len(variables) == 2
        keys = {v.key for v in variables}
        assert "EDITOR" in keys
        assert "LANG" in keys

    def test_document_aliases_property(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        aliases = doc.aliases
        assert len(aliases) == 2
        keys = {a.key for a in aliases}
        assert "ll" in keys
        assert "gs" in keys

    def test_document_path_entries_property(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        paths = doc.path_entries
        assert len(paths) == 2

    def test_find_by_key(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        entry = doc.find_by_key("EDITOR")
        assert entry is not None
        assert entry.value == "vim"

    def test_find_by_key_not_found(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        entry = doc.find_by_key("NONEXISTENT")
        assert entry is None


# ===========================================================================
# Round-trip: parse -> to_text -> parse
# ===========================================================================


class TestRoundTrip:
    """Parse text, serialize via to_text(), parse again -- same result."""

    def test_round_trip_simple(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc1 = parser.parse(text=sample_bashrc_simple)
        text1 = doc1.to_text()
        doc2 = parser.parse(text=text1)

        assert len(doc1.entries) == len(doc2.entries)
        for e1, e2 in zip(doc1.entries, doc2.entries):
            assert e1.entry_type == e2.entry_type
            assert e1.key == e2.key
            assert e1.value == e2.value
            assert e1.raw == e2.raw

    def test_round_trip_complex(self, parser: BashrcParser, sample_bashrc_complex: str):
        doc1 = parser.parse(text=sample_bashrc_complex)
        text1 = doc1.to_text()
        doc2 = parser.parse(text=text1)

        assert len(doc1.entries) == len(doc2.entries)
        assert len(doc1.blocks) == len(doc2.blocks)
        for e1, e2 in zip(doc1.entries, doc2.entries):
            assert e1.entry_type == e2.entry_type
            assert e1.key == e2.key
            assert e1.value == e2.value
            assert e1.raw == e2.raw

    def test_round_trip_preserves_raw_text(self, parser: BashrcParser):
        """to_text() joins entry.raw values with newlines — no trailing newline."""
        text = "# comment\nexport FOO=bar\nalias ll='ls -la'"
        doc = parser.parse(text=text)
        assert doc.to_text() == text


# ===========================================================================
# File-based parsing
# ===========================================================================


class TestFileParsing:
    """Parse from a file path."""

    def test_parse_from_file(self, parser: BashrcParser, make_bashrc, sample_bashrc_simple: str):
        path = make_bashrc(sample_bashrc_simple)
        doc = parser.parse(path=path)
        assert doc.source_path == str(path)
        assert len(doc.entries) > 0
        # Should have same classification as text-based
        assert doc.entries[0].entry_type == EntryType.COMMENT

    def test_parse_text_source_path_empty(self, parser: BashrcParser, sample_bashrc_simple: str):
        doc = parser.parse(text=sample_bashrc_simple)
        assert doc.source_path == ""


# ===========================================================================
# Edge cases
# ===========================================================================


class TestEdgeCases:
    """Edge cases and unusual inputs."""

    def test_empty_file(self, parser: BashrcParser):
        doc = parser.parse(text="")
        assert len(doc.entries) == 1
        assert doc.entries[0].entry_type == EntryType.BLANK

    def test_only_comments(self, parser: BashrcParser):
        text = "# comment 1\n# comment 2\n# comment 3"
        doc = parser.parse(text=text)
        assert all(e.entry_type == EntryType.COMMENT for e in doc.entries)

    def test_only_blank_lines(self, parser: BashrcParser):
        text = "\n\n\n"
        doc = parser.parse(text=text)
        assert all(e.entry_type == EntryType.BLANK for e in doc.entries)

    def test_export_path_standalone(self, parser: BashrcParser):
        """PATH= without $PATH reference is classified as PATH_PREPEND."""
        doc = parser.parse(text='export PATH="/only/this"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"

    def test_unset_without_variable(self, parser: BashrcParser):
        """'unset' alone (no space + var) doesn't match RE_UNSET, falls to OTHER."""
        doc = parser.parse(text='unset')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.OTHER

    def test_unset_with_variable(self, parser: BashrcParser):
        doc = parser.parse(text='unset MYVAR')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.UNSET
        assert entry.key == "MYVAR"

    def test_tab_separated_block_start(self, parser: BashrcParser):
        """Block detection works with tab-separated keywords."""
        text = "if\t[ -f /foo ]; then\n\techo hi\nfi"
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        assert doc.blocks[0].block_type == BlockType.IF


# ===========================================================================
# T019: Inline comment stripping on export/alias lines
# ===========================================================================


class TestInlineComments:
    """Inline comments on export/alias lines should be stripped from values."""

    def test_export_with_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO="bar"  # this is a comment')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "bar"
        assert entry.inline_comment == "# this is a comment"

    def test_alias_with_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text="alias ll='ls -la'  # list all")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "ll"
        assert entry.value == "ls -la"
        assert entry.inline_comment == "# list all"

    def test_export_no_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO="bar"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.value == "bar"
        assert entry.inline_comment is None

    def test_alias_no_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text="alias ll='ls -la'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.value == "ls -la"
        assert entry.inline_comment is None

    def test_hash_inside_double_quotes_not_stripped(self, parser: BashrcParser):
        """A # inside double quotes is NOT a comment."""
        doc = parser.parse(text='export FOO="bar # baz"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "bar # baz"
        assert entry.inline_comment is None

    def test_hash_inside_single_quotes_not_stripped(self, parser: BashrcParser):
        """A # inside single quotes is NOT a comment."""
        doc = parser.parse(text="export FOO='bar # baz'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "bar # baz"
        assert entry.inline_comment is None

    def test_hash_in_alias_quoted_value_preserved(self, parser: BashrcParser):
        """A # inside alias quotes is NOT a comment."""
        doc = parser.parse(text="alias color='grep --color=auto #test'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.value == "grep --color=auto #test"
        assert entry.inline_comment is None

    def test_export_unquoted_with_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text='export FOO=bar  # a comment')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "FOO"
        assert entry.value == "bar"
        assert entry.inline_comment == "# a comment"

    def test_export_quoted_value_then_comment(self, parser: BashrcParser):
        doc = parser.parse(text='export EDITOR="vim" # default editor')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "EDITOR"
        assert entry.value == "vim"
        assert entry.inline_comment == "# default editor"

    def test_alias_double_quoted_with_comment(self, parser: BashrcParser):
        doc = parser.parse(text='alias gs="git status" # git shortcut')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "gs"
        assert entry.value == "git status"
        assert entry.inline_comment == "# git shortcut"

    def test_raw_preserved_with_inline_comment(self, parser: BashrcParser):
        """The raw line must be preserved even when inline comment is stripped."""
        text = 'export FOO="bar"  # comment'
        doc = parser.parse(text=text)
        entry = doc.entries[0]
        assert entry.raw == text

    def test_path_with_inline_comment(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="$PATH:/usr/local/bin" # add local bin')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"
        assert entry.inline_comment == "# add local bin"

    def test_comment_only_line_not_affected(self, parser: BashrcParser):
        """Lines that are pure comments remain EntryType.COMMENT."""
        doc = parser.parse(text='# This is a full comment')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.COMMENT
        assert entry.inline_comment is None


# ===========================================================================
# T020: Function block detection
# ===========================================================================


class TestFunctionBlockDetection:
    """Function blocks should be detected and lines marked as block_line."""

    def test_function_parens_brace_same_line(self, parser: BashrcParser):
        """my_func() { ... } style function."""
        text = textwrap.dedent("""\
            my_func() {
                echo "hello"
            }""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.FUNCTION
        assert block.start_line == 0
        assert block.end_line == 2

    def test_function_keyword_brace_same_line(self, parser: BashrcParser):
        """function my_func { ... } style function."""
        text = textwrap.dedent("""\
            function my_func {
                echo "hello"
            }""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.FUNCTION
        assert block.start_line == 0
        assert block.end_line == 2

    def test_function_keyword_with_parens(self, parser: BashrcParser):
        """function my_func() { ... } style function."""
        text = textwrap.dedent("""\
            function my_func() {
                echo "hello"
            }""")
        doc = parser.parse(text=text)
        assert len(doc.blocks) == 1
        block = doc.blocks[0]
        assert block.block_type == BlockType.FUNCTION
        assert block.start_line == 0
        assert block.end_line == 2

    def test_function_lines_non_editable(self, parser: BashrcParser):
        """Lines inside function blocks should be non-editable BLOCK_LINE."""
        text = textwrap.dedent("""\
            my_func() {
                export INNER="value"
            }""")
        doc = parser.parse(text=text)
        for entry in doc.entries:
            assert entry.editable is False
            if entry.entry_type not in (EntryType.COMMENT, EntryType.BLANK):
                assert entry.entry_type == EntryType.BLOCK_LINE

    def test_function_preserves_inner_key_value(self, parser: BashrcParser):
        """Key/value should be extracted even in function blocks."""
        text = textwrap.dedent("""\
            my_func() {
                export MY_VAR="inside_func"
            }""")
        doc = parser.parse(text=text)
        inner = doc.entries[1]
        assert inner.entry_type == EntryType.BLOCK_LINE
        assert inner.key == "MY_VAR"
        assert inner.value == "inside_func"

    def test_function_with_nested_braces(self, parser: BashrcParser):
        """Function containing if/then with nested braces."""
        text = textwrap.dedent("""\
            my_func() {
                if [ -f /foo ]; then
                    echo "found"
                fi
            }""")
        doc = parser.parse(text=text)
        # The function block should contain all lines
        func_blocks = [b for b in doc.blocks if b.block_type == BlockType.FUNCTION]
        assert len(func_blocks) == 1
        assert func_blocks[0].start_line == 0
        assert func_blocks[0].end_line == 4

    def test_function_with_inner_braces_in_strings(self, parser: BashrcParser):
        """Braces inside strings should not affect block detection."""
        text = textwrap.dedent("""\
            my_func() {
                echo "{ not a block }"
            }""")
        doc = parser.parse(text=text)
        func_blocks = [b for b in doc.blocks if b.block_type == BlockType.FUNCTION]
        assert len(func_blocks) == 1
        assert func_blocks[0].start_line == 0
        assert func_blocks[0].end_line == 2

    def test_multiple_functions(self, parser: BashrcParser):
        """Multiple function definitions should each be detected."""
        text = textwrap.dedent("""\
            func_a() {
                echo "a"
            }
            func_b() {
                echo "b"
            }""")
        doc = parser.parse(text=text)
        func_blocks = [b for b in doc.blocks if b.block_type == BlockType.FUNCTION]
        assert len(func_blocks) == 2
        assert func_blocks[0].start_line == 0
        assert func_blocks[0].end_line == 2
        assert func_blocks[1].start_line == 3
        assert func_blocks[1].end_line == 5

    def test_function_brace_on_next_line(self, parser: BashrcParser):
        """Function where opening brace is on the next line."""
        text = textwrap.dedent("""\
            my_func()
            {
                echo "hello"
            }""")
        doc = parser.parse(text=text)
        func_blocks = [b for b in doc.blocks if b.block_type == BlockType.FUNCTION]
        assert len(func_blocks) == 1
        assert func_blocks[0].start_line == 0
        assert func_blocks[0].end_line == 3

    def test_lines_outside_function_still_editable(self, parser: BashrcParser):
        """Lines outside function blocks remain editable."""
        text = textwrap.dedent("""\
            export BEFORE="yes"
            my_func() {
                echo "inside"
            }
            export AFTER="yes" """)
        doc = parser.parse(text=text)
        before = doc.entries[0]
        assert before.editable is True
        assert before.entry_type == EntryType.EXPORT
        assert before.key == "BEFORE"

        after = [e for e in doc.entries if e.key == "AFTER"]
        assert len(after) == 1
        assert after[0].editable is True

    def test_function_in_complex_sample(self, parser: BashrcParser):
        """Function mixed with other block types."""
        text = textwrap.dedent("""\
            export TERM="xterm"

            if [ -f /foo ]; then
                echo "foo"
            fi

            my_func() {
                echo "hello"
            }

            alias ll='ls -la'""")
        doc = parser.parse(text=text)
        func_blocks = [b for b in doc.blocks if b.block_type == BlockType.FUNCTION]
        assert len(func_blocks) == 1
        if_blocks = [b for b in doc.blocks if b.block_type == BlockType.IF]
        assert len(if_blocks) == 1

        # Verify TERM and ll are still editable
        term = doc.find_by_key("TERM")
        assert term is not None
        assert term.editable is True

        aliases = doc.aliases
        assert len(aliases) == 1
        assert aliases[0].key == "ll"


# ===========================================================================
# T021: Quoted PATH classification
# ===========================================================================


class TestQuotedPathClassification:
    """PATH entries with quoted values should be correctly classified."""

    def test_quoted_path_append_with_export(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="$PATH:/usr/local/bin"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"

    def test_quoted_path_prepend_with_export(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="/usr/local/bin:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"

    def test_single_quoted_path_append(self, parser: BashrcParser):
        doc = parser.parse(text="export PATH='$PATH:/opt/bin'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_single_quoted_path_prepend(self, parser: BashrcParser):
        doc = parser.parse(text="export PATH='/opt/bin:$PATH'")
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_quoted_path_without_export_append(self, parser: BashrcParser):
        doc = parser.parse(text='PATH="$PATH:/opt/bin"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_quoted_path_without_export_prepend(self, parser: BashrcParser):
        doc = parser.parse(text='PATH="/opt/bin:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/opt/bin"

    def test_braces_quoted_path_append(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="${PATH}:/new/dir"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/dir"

    def test_braces_quoted_path_prepend(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="/new/dir:${PATH}"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/dir"

    def test_unquoted_path_append(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH=$PATH:/usr/local/bin')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"

    def test_unquoted_path_prepend(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH=/usr/local/bin:$PATH')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin"

    def test_path_standalone_quoted(self, parser: BashrcParser):
        """PATH with only a directory, no $PATH reference, should be path_prepend."""
        doc = parser.parse(text='export PATH="/only/this"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/only/this"

    def test_path_with_multiple_dirs_append(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="$PATH:/usr/local/bin:/opt/bin"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin:/opt/bin"

    def test_path_with_multiple_dirs_prepend(self, parser: BashrcParser):
        doc = parser.parse(text='export PATH="/usr/local/bin:/opt/bin:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/usr/local/bin:/opt/bin"

    def test_path_assign_quoted_append(self, parser: BashrcParser):
        """PATH=... (no export keyword) with quotes."""
        doc = parser.parse(text='PATH="$PATH:/new/path"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/path"

    def test_path_assign_quoted_prepend(self, parser: BashrcParser):
        """PATH=... (no export keyword) with quotes."""
        doc = parser.parse(text='PATH="/new/path:$PATH"')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/path"

    def test_path_with_inline_comment(self, parser: BashrcParser):
        """PATH with inline comment should strip comment correctly."""
        doc = parser.parse(text='export PATH="$PATH:/opt/bin" # optional path')
        entry = doc.entries[0]
        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.value == "/opt/bin"
        assert entry.inline_comment == "# optional path"
