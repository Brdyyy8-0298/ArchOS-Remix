"""Centralized CommandRegistry linking shell execution to installed packages and VFS binaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from archos.shell.executor import ExecContext


CommandHandler = Callable[[list[str], "ExecContext"], int]


@dataclass
class CommandEntry:
    name: str
    handler: CommandHandler
    summary: str = ""
    category: str = "utilities"
    requires_vfs_binary: bool = True


class CommandRegistry:
    """Central registry for all ArchOS simulated commands."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandEntry] = {}

    def register(
        self,
        name: str,
        handler: CommandHandler,
        summary: str = "",
        category: str = "utilities",
        requires_vfs_binary: bool = True,
    ) -> None:
        self._commands[name] = CommandEntry(
            name=name,
            handler=handler,
            summary=summary,
            category=category,
            requires_vfs_binary=requires_vfs_binary,
        )

    def register_many(
        self,
        names: list[str] | tuple[str, ...],
        handler: CommandHandler,
        summary: str = "",
        category: str = "utilities",
        requires_vfs_binary: bool = True,
    ) -> None:
        for name in names:
            self.register(name, handler, summary, category, requires_vfs_binary)

    def get(self, name: str) -> CommandEntry | None:
        return self._commands.get(name)

    def all_entries(self) -> list[CommandEntry]:
        return [self._commands[k] for k in sorted(self._commands)]
