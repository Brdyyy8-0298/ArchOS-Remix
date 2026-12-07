"""Interactive tmux terminal multiplexer simulation for ArchOS."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty
from archos.core.exceptions import ShellExit

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


@dataclass
class TmuxWindow:
    index: int
    name: str
    history_lines: list[str] = field(default_factory=list)
    cwd: str = "/home/user"


def cmd_tmux(args: list[str], ctx: ExecContext) -> int:
    if args and args[0] in ("-V", "--version"):
        ctx.stdout.write("tmux 3.5a (ArchOS)\n")
        return 0

    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write("tmux 3.5a: session [0] started (non-interactive)\n")
        return 0

    windows = [TmuxWindow(0, "bash", ["ArchOS tmux session [0] — commands: :new, :next, :prev, :list, detach, exit"], ctx.state.cwd)]
    active_idx = 0

    ctx.stdout.write(ANSI.ALT_SCREEN_ON)
    try:
        while True:
            cols, rows = get_terminal_size()
            win = windows[active_idx]
            ctx.stdout.write(ANSI.CLEAR_SCREEN)
            body_h = max(4, rows - 2)
            visible = win.history_lines[-body_h:]
            for idx, line in enumerate(visible):
                ctx.stdout.write(ANSI.move_to(1 + idx, 1) + line[:cols])

            win_tabs = "  ".join(
                f"{w.index}:{w.name}{'*' if i == active_idx else ''}" for i, w in enumerate(windows)
            )
            status = f" [0] {win_tabs} "
            right = f"\"{ctx.kernel.config.get_hostname()}\" {win.cwd} "
            bar = (status + " " * max(1, cols - len(status) - len(right)) + right)[:cols]
            ctx.stdout.write(ANSI.move_to(rows - 1, 1) + colorize(bar, ANSI.BG_GREEN, ANSI.BLACK))
            ctx.stdout.write(ANSI.move_to(rows, 1) + ANSI.CLEAR_LINE)
            ctx.stdout.flush()

            try:
                cmd = input(f"[tmux:{win.index}:{win.name}] {ctx.kernel.shell.get_prompt()}")
            except (EOFError, KeyboardInterrupt):
                break

            stripped = cmd.strip()
            if stripped in ("exit", "detach", ":detach"):
                break
            if stripped == ":new":
                new_idx = len(windows)
                windows.append(TmuxWindow(new_idx, f"bash", [f"Created window {new_idx}"], win.cwd))
                active_idx = new_idx
                continue
            if stripped == ":next":
                active_idx = (active_idx + 1) % len(windows)
                continue
            if stripped == ":prev":
                active_idx = (active_idx - 1) % len(windows)
                continue
            if stripped == ":list":
                win.history_lines.append("Windows: " + ", ".join(f"{w.index}:{w.name}" for w in windows))
                continue

            if stripped:
                out_buf = io.StringIO()
                err_buf = io.StringIO()
                sub_ctx = ctx.with_streams(stdin=io.StringIO(""), stdout=out_buf, stderr=err_buf, is_tty=False)
                win.history_lines.append(f"$ {stripped}")
                try:
                    ctx.executor.execute_source(stripped, sub_ctx)
                except ShellExit:
                    break
                for l in (out_buf.getvalue() + err_buf.getvalue()).splitlines():
                    win.history_lines.append(l)
                win.cwd = ctx.state.cwd
    finally:
        ctx.stdout.write(ANSI.ALT_SCREEN_OFF)
        ctx.stdout.flush()
    return 0


def register_tmux_commands(registry: CommandRegistry) -> None:
    registry.register("tmux", cmd_tmux, "Terminal multiplexer", "system")
    registry.register("screen", cmd_tmux, "Screen manager with VT100/ANSI terminal emulation", "system")
