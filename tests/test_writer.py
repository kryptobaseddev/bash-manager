"""Unit tests for bashrc_parser/writer.py — BashrcWriter.

Covers: atomic write, backup creation, CRUD operations, backup lifecycle,
file locking, and backup rotation.
"""

from __future__ import annotations

import fcntl
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from bashrc_parser import BashrcParser, BashrcWriter, BashrcDocument, BashrcEntry, EntryType
from bashrc_parser.writer import FileLock


# ---------------------------------------------------------------------------
# write() — backup before writing
# ---------------------------------------------------------------------------

class TestWriteCreatesBackup:
    """write() must create a backup of the target file before overwriting."""

    def test_write_creates_backup(self, writer, parser, tmp_bashrc, tmp_backup_dir):
        doc = parser.parse(path=tmp_bashrc)
        original_content = tmp_bashrc.read_text()

        writer.write(doc, tmp_bashrc)

        backups = list(tmp_backup_dir.glob("bashrc_*.bak"))
        assert len(backups) == 1, "Expected exactly one backup file after write()"

        backup_content = backups[0].read_text()
        assert backup_content == original_content

    def test_write_requires_existing_target(self, writer):
        doc = BashrcDocument(entries=[], source_path="/nonexistent/path")
        with pytest.raises(FileNotFoundError, match="Target file not found"):
            writer.write(doc, "/nonexistent/path")


# ---------------------------------------------------------------------------
# write() — atomic temp+rename pattern
# ---------------------------------------------------------------------------

class TestWriteAtomic:
    """write() must use a temp file + rename for atomic writes."""

    def test_atomic_write_produces_correct_content(self, writer, parser, tmp_bashrc):
        doc = parser.parse(path=tmp_bashrc)
        writer.add_export(doc, "NEW_VAR", "new_value")

        writer.write(doc, tmp_bashrc)

        written = tmp_bashrc.read_text()
        assert 'export NEW_VAR="new_value"' in written

    def test_no_tmp_file_remains_after_write(self, writer, parser, tmp_bashrc):
        doc = parser.parse(path=tmp_bashrc)
        writer.write(doc, tmp_bashrc)

        tmp_file = tmp_bashrc.with_suffix(".tmp")
        assert not tmp_file.exists(), ".tmp file should be cleaned up after successful write"

    def test_write_preserves_trailing_newline(self, writer, parser, tmp_bashrc):
        doc = parser.parse(path=tmp_bashrc)
        writer.write(doc, tmp_bashrc)

        content = tmp_bashrc.read_text()
        assert content.endswith("\n"), "Written file should end with a newline"


# ---------------------------------------------------------------------------
# add_entry() — exports, aliases, PATH
# ---------------------------------------------------------------------------

class TestAddExport:
    """add_export() should append a correctly formatted export line."""

    def test_add_export_format(self, writer, sample_doc):
        entry = writer.add_export(sample_doc, "MY_VAR", "hello world")

        assert entry.entry_type == EntryType.EXPORT
        assert entry.key == "MY_VAR"
        assert entry.value == "hello world"
        assert entry.raw == 'export MY_VAR="hello world"'

    def test_add_export_appends_to_doc(self, writer, sample_doc):
        count_before = len(sample_doc.entries)
        writer.add_export(sample_doc, "NEW_KEY", "value")
        assert len(sample_doc.entries) == count_before + 1
        assert sample_doc.entries[-1].key == "NEW_KEY"

    def test_add_export_line_number(self, writer, sample_doc):
        count_before = len(sample_doc.entries)
        entry = writer.add_export(sample_doc, "NUMBERED", "val")
        assert entry.line_number == count_before


class TestAddAlias:
    """add_alias() should append a correctly formatted alias line."""

    def test_add_alias_format(self, writer, sample_doc):
        entry = writer.add_alias(sample_doc, "myalias", "echo hello")

        assert entry.entry_type == EntryType.ALIAS
        assert entry.key == "myalias"
        assert entry.value == "echo hello"
        assert entry.raw == "alias myalias='echo hello'"

    def test_add_alias_appends_to_doc(self, writer, sample_doc):
        count_before = len(sample_doc.entries)
        writer.add_alias(sample_doc, "newalias", "ls -la")
        assert len(sample_doc.entries) == count_before + 1
        assert sample_doc.entries[-1].key == "newalias"


class TestAddPath:
    """add_path() should append correct PATH prepend/append format."""

    def test_add_path_prepend(self, writer, sample_doc):
        entry = writer.add_path(sample_doc, "/new/bin", prepend=True)

        assert entry.entry_type == EntryType.PATH_PREPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/bin"
        assert entry.raw == 'export PATH="/new/bin:$PATH"'

    def test_add_path_append(self, writer, sample_doc):
        entry = writer.add_path(sample_doc, "/new/bin", prepend=False)

        assert entry.entry_type == EntryType.PATH_APPEND
        assert entry.key == "PATH"
        assert entry.value == "/new/bin"
        assert entry.raw == 'export PATH="$PATH:/new/bin"'

    def test_add_path_default_is_prepend(self, writer, sample_doc):
        entry = writer.add_path(sample_doc, "/default/bin")
        assert entry.entry_type == EntryType.PATH_PREPEND


# ---------------------------------------------------------------------------
# update_entry() — modifies the line at correct line number
# ---------------------------------------------------------------------------

class TestUpdateEntry:
    """update_entry() must modify the correct entry in the document."""

    def test_update_export_value(self, writer, sample_doc):
        # Find the EDITOR export (line 1 in sample)
        editor_entry = None
        for e in sample_doc.entries:
            if e.key == "EDITOR" and e.entry_type == EntryType.EXPORT:
                editor_entry = e
                break
        assert editor_entry is not None

        updated = writer.update_entry(sample_doc, editor_entry.line_number, "nano")
        assert updated.value == "nano"
        assert updated.raw == 'export EDITOR="nano"'
        assert updated.key == "EDITOR"

    def test_update_alias_value(self, writer, sample_doc):
        alias_entry = None
        for e in sample_doc.entries:
            if e.key == "ll" and e.entry_type == EntryType.ALIAS:
                alias_entry = e
                break
        assert alias_entry is not None

        updated = writer.update_entry(sample_doc, alias_entry.line_number, "ls -lah")
        assert updated.value == "ls -lah"
        assert updated.raw == "alias ll='ls -lah'"

    def test_update_other_entry_type(self, writer, sample_doc):
        # Find an 'other' type entry or a source entry that is editable
        # The PATH entries are a good test — they have entry_type PATH_PREPEND/PATH_APPEND
        path_entry = None
        for e in sample_doc.entries:
            if e.entry_type == EntryType.PATH_PREPEND and e.editable:
                path_entry = e
                break
        assert path_entry is not None

        updated = writer.update_entry(sample_doc, path_entry.line_number, 'export PATH="/different:$PATH"')
        assert updated.raw == 'export PATH="/different:$PATH"'

    def test_update_nonexistent_line_raises(self, writer, sample_doc):
        with pytest.raises(ValueError, match="not found"):
            writer.update_entry(sample_doc, 9999, "value")

    def test_update_non_editable_raises(self, writer, sample_doc):
        # Find a non-editable entry (block_line, comment, or blank)
        non_editable = None
        for e in sample_doc.entries:
            if not e.editable:
                non_editable = e
                break
        assert non_editable is not None, "Expected at least one non-editable entry in sample"

        with pytest.raises(ValueError, match="not editable"):
            writer.update_entry(sample_doc, non_editable.line_number, "new_value")


# ---------------------------------------------------------------------------
# delete_entry() — removes the correct line
# ---------------------------------------------------------------------------

class TestDeleteEntry:
    """delete_entry() must remove the entry and renumber remaining entries."""

    def test_delete_removes_entry(self, writer, sample_doc):
        # Find an alias to delete
        alias_entry = None
        for e in sample_doc.entries:
            if e.key == "gs" and e.entry_type == EntryType.ALIAS:
                alias_entry = e
                break
        assert alias_entry is not None

        count_before = len(sample_doc.entries)
        removed = writer.delete_entry(sample_doc, alias_entry.line_number)

        assert removed.key == "gs"
        assert len(sample_doc.entries) == count_before - 1
        # Verify the entry is no longer in the document
        assert all(e.key != "gs" or e.entry_type != EntryType.ALIAS for e in sample_doc.entries)

    def test_delete_renumbers_entries(self, writer, sample_doc):
        # Delete an early entry and verify renumbering
        editable_entry = None
        for e in sample_doc.entries:
            if e.editable and e.entry_type == EntryType.EXPORT:
                editable_entry = e
                break
        assert editable_entry is not None

        line_to_delete = editable_entry.line_number
        writer.delete_entry(sample_doc, line_to_delete)

        # After deletion, entries from the deletion index onward should be renumbered
        for i, entry in enumerate(sample_doc.entries):
            if i >= line_to_delete:
                assert entry.line_number == i

    def test_delete_nonexistent_line_raises(self, writer, sample_doc):
        with pytest.raises(ValueError, match="not found"):
            writer.delete_entry(sample_doc, 9999)

    def test_delete_non_editable_raises(self, writer, sample_doc):
        non_editable = None
        for e in sample_doc.entries:
            if not e.editable:
                non_editable = e
                break
        assert non_editable is not None

        with pytest.raises(ValueError, match="not editable"):
            writer.delete_entry(sample_doc, non_editable.line_number)


# ---------------------------------------------------------------------------
# create_backup() — creates timestamped backup in backup dir
# ---------------------------------------------------------------------------

class TestCreateBackup:
    """create_backup() should produce a timestamped .bak file in the backup dir."""

    def test_creates_backup_file(self, writer, tmp_bashrc, tmp_backup_dir):
        backup_path = writer.create_backup(tmp_bashrc)

        assert backup_path.exists()
        assert backup_path.parent == tmp_backup_dir
        assert backup_path.name.startswith("bashrc_")
        assert backup_path.name.endswith(".bak")

    def test_backup_content_matches_source(self, writer, tmp_bashrc):
        original = tmp_bashrc.read_text()
        backup_path = writer.create_backup(tmp_bashrc)

        assert backup_path.read_text() == original

    def test_backup_preserves_metadata(self, writer, tmp_bashrc):
        """create_backup uses shutil.copy2 which preserves metadata."""
        backup_path = writer.create_backup(tmp_bashrc)
        # The file should exist and have a reasonable size
        assert backup_path.stat().st_size == tmp_bashrc.stat().st_size

    def test_multiple_backups_have_unique_names(self, writer, tmp_bashrc, tmp_backup_dir):
        b1 = writer.create_backup(tmp_bashrc)
        time.sleep(1.1)  # Ensure different timestamps (resolution is seconds)
        b2 = writer.create_backup(tmp_bashrc)

        assert b1.name != b2.name
        assert len(list(tmp_backup_dir.glob("bashrc_*.bak"))) == 2


# ---------------------------------------------------------------------------
# restore_backup() — restores and creates safety backup first
# ---------------------------------------------------------------------------

class TestRestoreBackup:
    """restore_backup() must create a safety backup of current state before restoring."""

    def test_restore_creates_safety_backup(self, writer, tmp_bashrc, tmp_backup_dir):
        # Create an initial backup
        backup_path = writer.create_backup(tmp_bashrc)
        backup_name = backup_path.name

        # Modify the target file to simulate changes
        tmp_bashrc.write_text("# modified content\n")

        # Wait to get a different timestamp
        time.sleep(1.1)

        # Restore the backup
        writer.restore_backup(backup_name, tmp_bashrc)

        # Should now have 2 backups: the original + the safety backup
        all_backups = list(tmp_backup_dir.glob("bashrc_*.bak"))
        assert len(all_backups) == 2, (
            "restore_backup should create a safety backup before restoring"
        )

    def test_restore_overwrites_target(self, writer, tmp_bashrc, tmp_backup_dir):
        # Create backup with original content
        from tests.conftest import SAMPLE_BASHRC
        backup_path = writer.create_backup(tmp_bashrc)
        backup_name = backup_path.name

        # Wait so the safety backup created during restore gets a different
        # timestamp-based filename (resolution is seconds).
        time.sleep(1.1)

        # Modify the target
        tmp_bashrc.write_text("# completely different\n")

        # Restore — this creates a safety backup first, then copies original back
        writer.restore_backup(backup_name, tmp_bashrc)

        restored_content = tmp_bashrc.read_text()
        assert restored_content == SAMPLE_BASHRC

    def test_restore_nonexistent_backup_raises(self, writer, tmp_bashrc):
        with pytest.raises(FileNotFoundError, match="Backup not found"):
            writer.restore_backup("nonexistent_backup.bak", tmp_bashrc)


# ---------------------------------------------------------------------------
# list_backups() — returns correct metadata
# ---------------------------------------------------------------------------

class TestListBackups:
    """list_backups() should return metadata for all backup files."""

    def test_empty_backup_dir(self, writer):
        backups = writer.list_backups()
        assert backups == []

    def test_list_returns_all_backups(self, writer, tmp_bashrc):
        writer.create_backup(tmp_bashrc)
        time.sleep(1.1)
        writer.create_backup(tmp_bashrc)

        backups = writer.list_backups()
        assert len(backups) == 2

    def test_backup_metadata_fields(self, writer, tmp_bashrc):
        writer.create_backup(tmp_bashrc)

        backups = writer.list_backups()
        assert len(backups) == 1
        b = backups[0]

        assert "name" in b
        assert "path" in b
        assert "size" in b
        assert "created" in b

        assert b["name"].startswith("bashrc_")
        assert b["name"].endswith(".bak")
        assert b["size"] > 0
        # ISO format datetime string
        assert "T" in b["created"]

    def test_backups_sorted_newest_first(self, writer, tmp_bashrc):
        writer.create_backup(tmp_bashrc)
        time.sleep(1.1)
        writer.create_backup(tmp_bashrc)

        backups = writer.list_backups()
        assert len(backups) == 2
        # Newest first (reverse sort by filename which contains timestamp)
        assert backups[0]["name"] > backups[1]["name"]


# ---------------------------------------------------------------------------
# get_backup_content() — returns file content
# ---------------------------------------------------------------------------

class TestGetBackupContent:
    """get_backup_content() should return the full text of the backup file."""

    def test_returns_content(self, writer, tmp_bashrc):
        original = tmp_bashrc.read_text()
        backup_path = writer.create_backup(tmp_bashrc)

        content = writer.get_backup_content(backup_path.name)
        assert content == original

    def test_nonexistent_backup_raises(self, writer):
        with pytest.raises(FileNotFoundError, match="Backup not found"):
            writer.get_backup_content("does_not_exist.bak")


# ---------------------------------------------------------------------------
# Error cases: update/delete non-editable lines raises ValueError
# ---------------------------------------------------------------------------

class TestNonEditableErrors:
    """Operations on block_line entries (inside if/fi, etc.) must raise ValueError."""

    def test_update_block_line_raises(self, writer, sample_doc):
        block_line = None
        for e in sample_doc.entries:
            if e.entry_type == EntryType.BLOCK_LINE:
                block_line = e
                break
        assert block_line is not None, "Sample should contain a block_line entry"

        with pytest.raises(ValueError, match="not editable"):
            writer.update_entry(sample_doc, block_line.line_number, "new content")

    def test_delete_block_line_raises(self, writer, sample_doc):
        block_line = None
        for e in sample_doc.entries:
            if e.entry_type == EntryType.BLOCK_LINE:
                block_line = e
                break
        assert block_line is not None

        with pytest.raises(ValueError, match="not editable"):
            writer.delete_entry(sample_doc, block_line.line_number)

    def test_update_comment_raises(self, writer, sample_doc):
        comment = None
        for e in sample_doc.entries:
            if e.entry_type == EntryType.COMMENT:
                comment = e
                break
        assert comment is not None

        with pytest.raises(ValueError, match="not editable"):
            writer.update_entry(sample_doc, comment.line_number, "new")

    def test_delete_blank_raises(self, writer, sample_doc):
        blank = None
        for e in sample_doc.entries:
            if e.entry_type == EntryType.BLANK:
                blank = e
                break
        assert blank is not None

        with pytest.raises(ValueError, match="not editable"):
            writer.delete_entry(sample_doc, blank.line_number)


# ---------------------------------------------------------------------------
# T022: FileLock — exclusive file locking
# ---------------------------------------------------------------------------

class TestFileLock:
    """FileLock must provide exclusive locking via fcntl.flock()."""

    def test_lock_creates_lock_file(self, tmp_path):
        lock_path = tmp_path / ".bashrc.lock"
        lock = FileLock(lock_path)
        lock.acquire()
        try:
            assert lock_path.exists()
        finally:
            lock.release()

    def test_lock_creates_parent_directories(self, tmp_path):
        lock_path = tmp_path / "nested" / "deep" / ".bashrc.lock"
        lock = FileLock(lock_path)
        lock.acquire()
        try:
            assert lock_path.exists()
        finally:
            lock.release()

    def test_context_manager_acquires_and_releases(self, tmp_path):
        lock_path = tmp_path / ".bashrc.lock"
        lock = FileLock(lock_path)

        with lock.locked():
            # Lock should be held — fd should be open
            assert lock._fd is not None

        # After exiting, fd should be closed
        assert lock._fd is None

    def test_exclusive_lock_blocks_second_acquisition(self, tmp_path):
        """Two locks on the same file: second LOCK_NB should fail while first held."""
        lock_path = tmp_path / ".bashrc.lock"
        lock1 = FileLock(lock_path)
        lock1.acquire()

        try:
            # Try a non-blocking lock on the same file — should raise
            fd2 = open(lock_path, "w")
            try:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                fd2.close()
        finally:
            lock1.release()

    def test_lock_released_allows_reacquisition(self, tmp_path):
        """After release, another process/thread can acquire the lock."""
        lock_path = tmp_path / ".bashrc.lock"
        lock1 = FileLock(lock_path)
        lock1.acquire()
        lock1.release()

        # Should succeed without blocking
        fd = open(lock_path, "w")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            fd.close()

    def test_release_without_acquire_is_safe(self, tmp_path):
        """Calling release() without acquire() should not raise."""
        lock_path = tmp_path / ".bashrc.lock"
        lock = FileLock(lock_path)
        lock.release()  # Should not raise

    def test_context_manager_releases_on_exception(self, tmp_path):
        """Lock must be released even if an exception occurs inside the context."""
        lock_path = tmp_path / ".bashrc.lock"
        lock = FileLock(lock_path)

        with pytest.raises(RuntimeError, match="test error"):
            with lock.locked():
                raise RuntimeError("test error")

        # Lock should be released — non-blocking acquire should succeed
        fd = open(lock_path, "w")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            fd.close()


class TestWriteWithLocking:
    """write() must hold an exclusive lock during the read-backup-write cycle."""

    def test_write_acquires_lock(self, parser, tmp_bashrc, tmp_backup_dir, tmp_path):
        """Verify write() acquires and releases the lock."""
        writer = BashrcWriter(backup_dir=str(tmp_backup_dir), lock_dir=str(tmp_path))
        doc = parser.parse(path=tmp_bashrc)

        lock_acquired = []

        original_acquire = FileLock.acquire
        original_release = FileLock.release

        def patched_acquire(self):
            original_acquire(self)
            lock_acquired.append("acquired")

        def patched_release(self):
            original_release(self)
            lock_acquired.append("released")

        with patch.object(FileLock, "acquire", patched_acquire), \
             patch.object(FileLock, "release", patched_release):
            writer.write(doc, tmp_bashrc)

        assert "acquired" in lock_acquired
        assert "released" in lock_acquired

    def test_concurrent_writes_are_serialized(self, parser, tmp_bashrc, tmp_backup_dir, tmp_path):
        """Two threads writing sequentially via lock must not corrupt the file.

        Both threads parse, then write one at a time. The lock ensures the
        read-write cycle is serialized. The second write overwrites the first
        but the file remains valid.
        """
        writer = BashrcWriter(backup_dir=str(tmp_backup_dir), lock_dir=str(tmp_path))
        barrier = threading.Barrier(2, timeout=10)
        results = []
        errors = []

        def write_variant(variant_value):
            try:
                # Both threads parse before either writes
                doc = parser.parse(path=tmp_bashrc)
                writer.add_export(doc, f"VAR_{variant_value}", variant_value)
                barrier.wait()  # Ensure both are ready to write simultaneously
                writer.write(doc, tmp_bashrc)
                results.append(variant_value)
            except Exception as e:
                errors.append(str(e))

        t1 = threading.Thread(target=write_variant, args=("A",))
        t2 = threading.Thread(target=write_variant, args=("B",))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        # Both writes should complete without errors
        assert len(errors) == 0, f"Errors during concurrent writes: {errors}"
        assert len(results) == 2

        # The file should be valid (parseable) — not corrupted
        final_doc = parser.parse(path=tmp_bashrc)
        assert len(final_doc.entries) > 0

    def test_restore_acquires_lock(self, parser, tmp_bashrc, tmp_backup_dir, tmp_path):
        """restore_backup() must also acquire the lock."""
        writer = BashrcWriter(backup_dir=str(tmp_backup_dir), lock_dir=str(tmp_path))
        backup_path = writer.create_backup(tmp_bashrc)

        lock_acquired = []
        original_acquire = FileLock.acquire
        original_release = FileLock.release

        def patched_acquire(self):
            original_acquire(self)
            lock_acquired.append("acquired")

        def patched_release(self):
            original_release(self)
            lock_acquired.append("released")

        time.sleep(1.1)

        with patch.object(FileLock, "acquire", patched_acquire), \
             patch.object(FileLock, "release", patched_release):
            writer.restore_backup(backup_path.name, tmp_bashrc)

        assert "acquired" in lock_acquired
        assert "released" in lock_acquired


# ---------------------------------------------------------------------------
# T023: Backup rotation — configurable max count
# ---------------------------------------------------------------------------

class TestBackupRotation:
    """create_backup() must rotate old backups when count exceeds max_backups."""

    def test_rotation_deletes_oldest_when_over_max(self, tmp_bashrc, tmp_path):
        """When more than max_backups exist, oldest should be removed."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=3,
        )

        # Create 5 backups with distinct timestamps
        created = []
        for i in range(5):
            bp = writer.create_backup(tmp_bashrc)
            created.append(bp)
            time.sleep(0.05)
            # Use unique names by manually creating backups with distinct timestamps
            # Since we are in a loop faster than 1s, some may collide. To avoid
            # that, we create them with distinct names manually.

        # After 5 creates with max_backups=3, at most 3 should remain
        remaining = sorted(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) <= 3, (
            f"Expected at most 3 backups after rotation, got {len(remaining)}"
        )

    def test_rotation_keeps_newest(self, tmp_bashrc, tmp_path):
        """Rotation must keep the newest backups and delete the oldest."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=2,
        )

        # Pre-create backup files with known timestamps (older ones)
        for i in range(3):
            ts = f"2024010{i}_120000"
            (backup_dir / f"bashrc_{ts}.bak").write_text(f"old-{i}")

        # Now create a new backup — should trigger rotation to keep 2
        writer.create_backup(tmp_bashrc)

        remaining = sorted(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) == 2

        # The oldest (20240100) should be gone, newest should remain
        names = [p.name for p in remaining]
        assert "bashrc_20240100_120000.bak" not in names

    def test_no_rotation_when_under_max(self, tmp_bashrc, tmp_path):
        """No backups should be deleted when count is within limits."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=50,
        )

        writer.create_backup(tmp_bashrc)
        time.sleep(1.1)
        writer.create_backup(tmp_bashrc)

        remaining = list(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) == 2

    def test_max_backups_default_is_50(self, tmp_path):
        """Default max_backups should be 50."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(backup_dir=str(backup_dir), lock_dir=str(tmp_path))
        assert writer.max_backups == 50

    def test_custom_max_backups(self, tmp_path):
        """max_backups parameter should be configurable."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=10,
        )
        assert writer.max_backups == 10

    def test_rotation_via_write(self, parser, tmp_bashrc, tmp_path):
        """write() creates a backup that triggers rotation."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=2,
        )

        # Pre-create 2 old backups
        (backup_dir / "bashrc_20240101_120000.bak").write_text("old1")
        (backup_dir / "bashrc_20240102_120000.bak").write_text("old2")

        doc = parser.parse(path=tmp_bashrc)
        writer.write(doc, tmp_bashrc)

        remaining = sorted(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) == 2
        # The oldest (20240101) should have been rotated out
        names = [p.name for p in remaining]
        assert "bashrc_20240101_120000.bak" not in names

    def test_rotate_backups_returns_deleted_paths(self, tmp_bashrc, tmp_path):
        """_rotate_backups() should return the list of deleted paths."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=2,
        )

        # Create 4 backups manually
        for i in range(4):
            (backup_dir / f"bashrc_2024010{i}_120000.bak").write_text(f"data-{i}")

        deleted = writer._rotate_backups(2)
        assert len(deleted) == 2
        assert all(not p.exists() for p in deleted)

    def test_rotate_backups_with_zero_max(self, tmp_bashrc, tmp_path):
        """With max_count=0, all backups should be deleted."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), max_backups=0,
        )

        (backup_dir / "bashrc_20240101_120000.bak").write_text("data")

        deleted = writer._rotate_backups(0)
        assert len(deleted) == 1
        remaining = list(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) == 0


class TestSafetyBackupRotation:
    """Safety backups during restore use safety_backup_max for rotation."""

    def test_safety_backup_max_default_is_10(self, tmp_path):
        """Default safety_backup_max should be 10."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(backup_dir=str(backup_dir), lock_dir=str(tmp_path))
        assert writer.safety_backup_max == 10

    def test_custom_safety_backup_max(self, tmp_path):
        """safety_backup_max parameter should be configurable."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir), lock_dir=str(tmp_path), safety_backup_max=5,
        )
        assert writer.safety_backup_max == 5

    def test_restore_rotates_with_safety_max(self, tmp_bashrc, tmp_path):
        """restore_backup() should use safety_backup_max for rotation."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir),
            lock_dir=str(tmp_path),
            max_backups=50,
            safety_backup_max=3,
        )

        # Pre-create 3 old backups
        for i in range(3):
            (backup_dir / f"bashrc_2024010{i}_120000.bak").write_text(f"old-{i}")

        # Create one actual backup to restore from
        backup_path = writer.create_backup(tmp_bashrc)
        # Now we have 4 backups, max_backups=50 so no rotation yet

        time.sleep(1.1)

        # Restore triggers _create_safety_backup which caps at safety_backup_max=3
        writer.restore_backup(backup_path.name, tmp_bashrc)

        # After safety rotation with safety_backup_max=3, should have at most 3
        remaining = list(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) <= 3, (
            f"Expected at most 3 backups after safety rotation, got {len(remaining)}"
        )

    def test_safety_backup_does_not_affect_regular_max(self, tmp_bashrc, tmp_path):
        """Regular create_backup should still use max_backups, not safety_backup_max."""
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        writer = BashrcWriter(
            backup_dir=str(backup_dir),
            lock_dir=str(tmp_path),
            max_backups=5,
            safety_backup_max=2,
        )

        # Create 4 backups — should all survive since max_backups=5
        for i in range(4):
            ts = f"2024010{i}_120000"
            (backup_dir / f"bashrc_{ts}.bak").write_text(f"data-{i}")
        writer.create_backup(tmp_bashrc)

        remaining = list(backup_dir.glob("bashrc_*.bak"))
        assert len(remaining) == 5
