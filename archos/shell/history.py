"""In-memory command history synced with ~/.bash_history in VFS."""

from __future__ import annotations

from archos.filesystem.virtual_fs import VirtualFileSystem


class HistoryManager:
    """Tracks interactive shell history in memory and VFS ~/.bash_history."""

    def __init__(self, vfs: VirtualFileSystem, max_entries: int = 1000) -> None:
        self.vfs = vfs
        self.max_entries = max_entries
        self.entries: list[str] = []

    def add(self, line: str, home_dir: str, uid: int, gid: int) -> None:
        stripped = line.rstrip("\n")
        if not stripped.strip():
            return
        if self.entries and self.entries[-1] == stripped:
            return
        self.entries.append(stripped)
        if len(self.entries) > self.max_entries:
            self.entries = self.entries[-self.max_entries :]
        hist_file = home_dir.rstrip("/") + "/.bash_history"
        try:
            self.vfs.write_file(
                hist_file,
                "\n".join(self.entries) + "\n",
                mode=0o600,
                uid=uid,
                gid=gid,
                bypass_perm=True,
            )
        except Exception:
            pass

    def clear(self) -> None:
        self.entries.clear()
