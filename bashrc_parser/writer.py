from __future__ import annotations

import fcntl
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .models import BashrcDocument, BashrcEntry, EntryType


class FileLock:
    """Exclusive file lock using fcntl.flock() with thread safety.

    Uses a separate lock file (not the target file itself) to avoid
    conflicts with the atomic rename pattern used for writes.

    Thread safety is provided by a threading.Lock that serializes
    access within the same process. The fcntl.flock provides mutual
    exclusion between separate processes.
    """

    def __init__(self, lock_path: str | Path):
        self.lock_path = Path(lock_path)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._thread_lock = threading.Lock()
        self._fd = None

    def acquire(self) -> None:
        """Acquire an exclusive lock (blocks until available).

        First acquires a thread-level lock, then a file-level lock.
        """
        self._thread_lock.acquire()
        try:
            self._fd = open(self.lock_path, "w")  # noqa: SIM115
            fcntl.flock(self._fd, fcntl.LOCK_EX)
        except Exception:
            self._thread_lock.release()
            raise

    def release(self) -> None:
        """Release the exclusive lock."""
        try:
            if self._fd is not None:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                self._fd.close()
                self._fd = None
        finally:
            try:
                self._thread_lock.release()
            except RuntimeError:
                # Thread lock was not acquired (e.g. release called without acquire)
                pass

    @contextmanager
    def locked(self):
        """Context manager for clean acquire/release."""
        self.acquire()
        try:
            yield
        finally:
            self.release()


class BashrcWriter:
    def __init__(
        self,
        backup_dir: str | None = None,
        lock_dir: str | None = None,
        max_backups: int = 50,
        safety_backup_max: int = 10,
    ):
        self.backup_dir = Path(
            backup_dir or Path.home() / ".local" / "state" / "bash-manager" / "backups"
        )
        self.backup_dir.mkdir(parents=True, exist_ok=True)

        lock_dir_path = Path(
            lock_dir or Path.home() / ".local" / "state" / "bash-manager"
        )
        self._lock = FileLock(lock_dir_path / ".bashrc.lock")
        self.max_backups = max_backups
        self.safety_backup_max = safety_backup_max

    def _rotate_backups(self, max_count: int) -> list[Path]:
        """Delete oldest backups if count exceeds max_count.

        Returns a list of paths that were deleted.
        """
        # Sort by name ascending (oldest timestamp first)
        backups = sorted(self.backup_dir.glob("bashrc_*.bak"))
        deleted: list[Path] = []
        while len(backups) > max_count:
            oldest = backups.pop(0)
            oldest.unlink()
            deleted.append(oldest)
        return deleted

    def create_backup(self, source_path: str | Path) -> Path:
        source = Path(source_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"bashrc_{timestamp}.bak"
        backup_path = self.backup_dir / backup_name
        shutil.copy2(source, backup_path)
        self._rotate_backups(self.max_backups)
        return backup_path

    def list_backups(self) -> list[dict]:
        backups = []
        for f in sorted(self.backup_dir.glob("bashrc_*.bak"), reverse=True):
            stat = f.stat()
            backups.append({
                "name": f.name,
                "path": str(f),
                "size": stat.st_size,
                "created": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            })
        return backups

    def restore_backup(self, backup_name: str, target_path: str | Path) -> None:
        backup_path = self.backup_dir / backup_name
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_name}")
        target = Path(target_path)
        with self._lock.locked():
            # Create a safety backup of current state before restoring
            self._create_safety_backup(target)
            shutil.copy2(backup_path, target)

    def _create_safety_backup(self, source_path: str | Path) -> Path:
        """Create a backup before restore, with its own rotation limit.

        Uses safety_backup_max to cap the total number of backups in the
        directory when called during restore operations.
        """
        source = Path(source_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"bashrc_{timestamp}.bak"
        backup_path = self.backup_dir / backup_name
        shutil.copy2(source, backup_path)
        self._rotate_backups(self.safety_backup_max)
        return backup_path

    def get_backup_content(self, backup_name: str) -> str:
        backup_path = self.backup_dir / backup_name
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_name}")
        return backup_path.read_text()

    def write(self, doc: BashrcDocument, path: str | Path | None = None) -> None:
        target = Path(path or doc.source_path)
        if not target.exists():
            raise FileNotFoundError(f"Target file not found: {target}")

        with self._lock.locked():
            # Create backup before writing
            self.create_backup(target)

            # Atomic write via temp file
            tmp = target.with_suffix(".tmp")
            try:
                tmp.write_text(doc.to_text() + "\n")
                tmp.replace(target)
            except Exception:
                if tmp.exists():
                    tmp.unlink()
                raise

    def add_export(self, doc: BashrcDocument, key: str, value: str) -> BashrcEntry:
        raw = f'export {key}="{value}"'
        entry = BashrcEntry(
            line_number=len(doc.entries),
            raw=raw,
            entry_type=EntryType.EXPORT,
            key=key,
            value=value,
        )
        doc.entries.append(entry)
        return entry

    def add_alias(self, doc: BashrcDocument, name: str, command: str) -> BashrcEntry:
        raw = f"alias {name}='{command}'"
        entry = BashrcEntry(
            line_number=len(doc.entries),
            raw=raw,
            entry_type=EntryType.ALIAS,
            key=name,
            value=command,
        )
        doc.entries.append(entry)
        return entry

    def add_path(self, doc: BashrcDocument, path_dir: str, prepend: bool = True) -> BashrcEntry:
        if prepend:
            raw = f'export PATH="{path_dir}:$PATH"'
            entry_type = EntryType.PATH_PREPEND
        else:
            raw = f'export PATH="$PATH:{path_dir}"'
            entry_type = EntryType.PATH_APPEND
        entry = BashrcEntry(
            line_number=len(doc.entries),
            raw=raw,
            entry_type=entry_type,
            key="PATH",
            value=path_dir,
        )
        doc.entries.append(entry)
        return entry

    def update_entry(self, doc: BashrcDocument, line_number: int, new_value: str) -> BashrcEntry:
        for entry in doc.entries:
            if entry.line_number == line_number:
                if not entry.editable:
                    raise ValueError(f"Line {line_number} is not editable (inside a block)")
                if entry.entry_type == EntryType.EXPORT:
                    entry.value = new_value
                    entry.raw = f'export {entry.key}="{new_value}"'
                elif entry.entry_type == EntryType.ALIAS:
                    entry.value = new_value
                    entry.raw = f"alias {entry.key}='{new_value}'"
                else:
                    entry.raw = new_value
                    entry.value = new_value
                return entry
        raise ValueError(f"Line {line_number} not found")

    def delete_entry(self, doc: BashrcDocument, line_number: int) -> BashrcEntry:
        for i, entry in enumerate(doc.entries):
            if entry.line_number == line_number:
                if not entry.editable:
                    raise ValueError(f"Line {line_number} is not editable (inside a block)")
                removed = doc.entries.pop(i)
                # Renumber remaining entries
                for j in range(i, len(doc.entries)):
                    doc.entries[j].line_number = j
                return removed
        raise ValueError(f"Line {line_number} not found")
