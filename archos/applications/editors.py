"""Interactive terminal text editors (nano, vim, vi, nvim, micro) backed by VFS."""

from __future__ import annotations

from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key
from archos.core.exceptions import FileNotFoundVFSError, PermissionDeniedError
from archos.filesystem.paths import normalize_path

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


class _EditorBuffer:
    def __init__(self, filepath: str | None, ctx: ExecContext) -> None:
        self.filepath = filepath
        self.ctx = ctx
        self.lines: list[str] = [""]
        self.row = 0
        self.col = 0
        self.top_row = 0
        self.modified = False
        self.status_msg = ""
        self.read_only = False
        self._load()

    def _load(self) -> None:
        if not self.filepath:
            self.status_msg = "[ New File ]"
            return
        user = self.ctx.kernel.users.current_user
        gids = self.ctx.kernel.users.get_user_gids(user.username)
        vfs = self.ctx.kernel.vfs
        try:
            content = vfs.read_file(self.filepath, cwd=self.ctx.state.cwd, uid=user.uid, gids=gids)
            self.lines = content.splitlines() or [""]
            self.status_msg = f"[ Read {len(self.lines)} lines ]"
        except FileNotFoundVFSError:
            self.lines = [""]
            self.status_msg = "[ New File ]"
        except PermissionDeniedError:
            self.read_only = True
            self.status_msg = "[ Permission denied ]"
        except Exception as exc:
            self.status_msg = f"[ {exc} ]"

    def save(self, target_path: str | None = None) -> bool:
        path = target_path or self.filepath
        if not path:
            self.status_msg = "No file name"
            return False
        user = self.ctx.kernel.users.current_user
        gids = self.ctx.kernel.users.get_user_gids(user.username)
        text = "\n".join(self.lines) + "\n"
        try:
            self.ctx.kernel.vfs.write_file(
                path, text, cwd=self.ctx.state.cwd, mode=0o644, uid=user.uid, gid=user.gid, gids=gids
            )
            self.filepath = path
            self.modified = False
            self.status_msg = f'"{path}" {len(self.lines)}L, {len(text)}B written'
            return True
        except Exception as exc:
            self.status_msg = f"Error writing '{path}': {str(exc).split(': ', 1)[-1]}"
            return False

    def clamp_cursor(self, view_h: int) -> None:
        self.row = max(0, min(self.row, len(self.lines) - 1))
        self.col = max(0, min(self.col, len(self.lines[self.row])))
        if self.row < self.top_row:
            self.top_row = self.row
        elif self.row >= self.top_row + view_h:
            self.top_row = self.row - view_h + 1

    def insert_char(self, ch: str) -> None:
        line = self.lines[self.row]
        self.lines[self.row] = line[: self.col] + ch + line[self.col :]
        self.col += len(ch)
        self.modified = True

    def insert_newline(self) -> None:
        line = self.lines[self.row]
        self.lines[self.row] = line[: self.col]
        self.lines.insert(self.row + 1, line[self.col :])
        self.row += 1
        self.col = 0
        self.modified = True

    def backspace(self) -> None:
        if self.col > 0:
            line = self.lines[self.row]
            self.lines[self.row] = line[: self.col - 1] + line[self.col :]
            self.col -= 1
            self.modified = True
        elif self.row > 0:
            prev_len = len(self.lines[self.row - 1])
            self.lines[self.row - 1] += self.lines.pop(self.row)
            self.row -= 1
            self.col = prev_len
            self.modified = True

    def delete_char(self) -> None:
        line = self.lines[self.row]
        if self.col < len(line):
            self.lines[self.row] = line[: self.col] + line[self.col + 1 :]
            self.modified = True
        elif self.row + 1 < len(self.lines):
            self.lines[self.row] += self.lines.pop(self.row + 1)
            self.modified = True


def _non_tty_fallback(buf: _EditorBuffer, ctx: ExecContext, name: str) -> int:
    """Line-oriented fallback if editor is invoked without an interactive TTY."""
    ctx.stdout.write(f"{name}: non-interactive fallback for {buf.filepath or '<new>'}\n")
    raw = ctx.stdin.read()
    if raw:
        buf.lines = raw.splitlines()
        buf.save()
    return 0


def run_nano(args: list[str], ctx: ExecContext, prog: str = "nano") -> int:
    filepath = next((a for a in args if not a.startswith("-")), None)
    open_cb = getattr(ctx.kernel, "_xfce_open_editor", None)
    if ctx.is_tty and callable(open_cb):
        return int(open_cb("nano", prog, filepath, ctx) or 0)
    buf = _EditorBuffer(filepath, ctx)
    if not ctx.is_tty or not is_interactive_tty():
        return _non_tty_fallback(buf, ctx, prog)

    cols, rows = get_terminal_size()
    view_h = max(4, rows - 4)
    cut_buffer = ""

    def prompt_bottom(prompt: str, default: str = "") -> str | None:
        val = default
        while True:
            ctx.stdout.write(ANSI.move_to(rows - 1, 1) + ANSI.CLEAR_LINE + colorize(f"{prompt}{val}", ANSI.REVERSE))
            ctx.stdout.flush()
            k = read_key()
            if k in ("ENTER", None):
                return val
            if k in ("CTRL_C", "ESC"):
                return None
            if k == "BACKSPACE":
                val = val[:-1]
            elif len(k) == 1:
                val += k

    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON)
        try:
            while True:
                cols, rows = get_terminal_size()
                view_h = max(4, rows - 4)
                buf.clamp_cursor(view_h)
                ctx.stdout.write(ANSI.CLEAR_SCREEN)

                title = f"  ArchOS {prog} 8.3   File: {buf.filepath or 'New Buffer'}"
                mod = "Modified  " if buf.modified else "          "
                header = (title + " " * max(1, cols - len(title) - len(mod)) + mod)[:cols]
                ctx.stdout.write(ANSI.move_to(1, 1) + colorize(header, ANSI.REVERSE))

                for i in range(view_h):
                    lidx = buf.top_row + i
                    ctx.stdout.write(ANSI.move_to(2 + i, 1) + ANSI.CLEAR_LINE)
                    if lidx < len(buf.lines):
                        ctx.stdout.write(buf.lines[lidx][: cols - 1])

                msg_line = buf.status_msg[:cols].center(cols) if buf.status_msg else ""
                ctx.stdout.write(ANSI.move_to(rows - 2, 1) + ANSI.CLEAR_LINE + (colorize(msg_line, ANSI.REVERSE) if msg_line else ""))
                if prog == "micro":
                    help_bar = "^S Save   ^Q Quit   ^K Cut Line   ^F Find"
                else:
                    help_bar = "^O Write Out   ^X Exit   ^K Cut   ^U Paste   ^W Where Is"
                ctx.stdout.write(ANSI.move_to(rows - 1, 1) + ANSI.CLEAR_LINE + colorize(help_bar[:cols].ljust(cols), ANSI.DIM))
                ctx.stdout.write(ANSI.move_to(rows, 1) + ANSI.CLEAR_LINE + f"Ln {buf.row + 1}/{len(buf.lines)}, Col {buf.col + 1}")
                ctx.stdout.write(ANSI.move_to(2 + (buf.row - buf.top_row), 1 + buf.col))
                ctx.stdout.flush()

                key = read_key()
                buf.status_msg = ""
                if key is None:
                    continue
                if key in ("CTRL_X", "CTRL_Q"):
                    if buf.modified:
                        ans = prompt_bottom("Save modified buffer? (y/n/Ctrl-C): ")
                        if ans is None:
                            continue
                        if ans.strip().lower().startswith("y"):
                            target = buf.filepath or prompt_bottom("File Name to Write: ")
                            if not target or not buf.save(target):
                                continue
                    break
                elif key in ("CTRL_O", "CTRL_S"):
                    target = prompt_bottom("File Name to Write: ", buf.filepath or "")
                    if target:
                        buf.save(target)
                elif key == "CTRL_K":
                    cut_buffer = buf.lines[buf.row]
                    if len(buf.lines) > 1:
                        buf.lines.pop(buf.row)
                    else:
                        buf.lines[0] = ""
                    buf.col = 0
                    buf.modified = True
                elif key == "CTRL_U":
                    if cut_buffer:
                        buf.lines.insert(buf.row, cut_buffer)
                        buf.modified = True
                elif key in ("CTRL_W", "CTRL_F"):
                    term = prompt_bottom("Search: ")
                    if term:
                        for idx in range(buf.row + 1, len(buf.lines)):
                            pos = buf.lines[idx].find(term)
                            if pos != -1:
                                buf.row = idx
                                buf.col = pos
                                break
                        else:
                            buf.status_msg = f'"{term}" not found'
                elif key == "UP":
                    buf.row = max(0, buf.row - 1)
                elif key == "DOWN":
                    buf.row = min(len(buf.lines) - 1, buf.row + 1)
                elif key == "LEFT":
                    buf.col = max(0, buf.col - 1)
                elif key == "RIGHT":
                    buf.col = min(len(buf.lines[buf.row]), buf.col + 1)
                elif key == "HOME":
                    buf.col = 0
                elif key == "END":
                    buf.col = len(buf.lines[buf.row])
                elif key == "ENTER":
                    buf.insert_newline()
                elif key == "BACKSPACE":
                    buf.backspace()
                elif key == "DELETE":
                    buf.delete_char()
                elif key == "TAB":
                    buf.insert_char("    ")
                elif len(key) == 1 and ord(key) >= 32:
                    buf.insert_char(key)
        finally:
            ctx.stdout.write(ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def run_vim(args: list[str], ctx: ExecContext, prog: str = "vim") -> int:
    filepath = next((a for a in args if not a.startswith("-")), None)
    open_cb = getattr(ctx.kernel, "_xfce_open_editor", None)
    if ctx.is_tty and callable(open_cb):
        return int(open_cb("vim", prog, filepath, ctx) or 0)
    buf = _EditorBuffer(filepath, ctx)
    if not ctx.is_tty or not is_interactive_tty():
        return _non_tty_fallback(buf, ctx, prog)

    mode = "NORMAL"
    cmd_buf = ""
    pending_d = False
    pending_g = False
    last_search = ""

    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON)
        try:
            while True:
                cols, rows = get_terminal_size()
                view_h = max(4, rows - 2)
                buf.clamp_cursor(view_h)
                ctx.stdout.write(ANSI.CLEAR_SCREEN)

                for i in range(view_h):
                    lidx = buf.top_row + i
                    ctx.stdout.write(ANSI.move_to(1 + i, 1) + ANSI.CLEAR_LINE)
                    if lidx < len(buf.lines):
                        lno = colorize(f"{lidx + 1:3d} ", ANSI.BRIGHT_BLACK)
                        ctx.stdout.write(lno + buf.lines[lidx][: max(1, cols - 5)])
                    else:
                        ctx.stdout.write(colorize("~", ANSI.BRIGHT_BLUE))

                fname = buf.filepath or "[No Name]"
                mod_flag = " [+]" if buf.modified else ""
                mode_tag = f"-- {mode} --" if mode != "NORMAL" else prog.upper()
                status_l = f" {mode_tag}  {fname}{mod_flag}"
                status_r = f"{buf.row + 1},{buf.col + 1} "
                bar = (status_l + " " * max(1, cols - len(status_l) - len(status_r)) + status_r)[:cols]
                ctx.stdout.write(ANSI.move_to(rows - 1, 1) + colorize(bar, ANSI.REVERSE))

                ctx.stdout.write(ANSI.move_to(rows, 1) + ANSI.CLEAR_LINE)
                if mode == "COMMAND":
                    ctx.stdout.write(":" + cmd_buf)
                    ctx.stdout.write(ANSI.move_to(rows, 2 + len(cmd_buf)))
                elif mode == "SEARCH":
                    ctx.stdout.write("/" + cmd_buf)
                    ctx.stdout.write(ANSI.move_to(rows, 2 + len(cmd_buf)))
                else:
                    ctx.stdout.write(buf.status_msg[:cols])
                    ctx.stdout.write(ANSI.move_to(1 + (buf.row - buf.top_row), 5 + buf.col))
                ctx.stdout.flush()

                key = read_key()
                if key is None:
                    continue

                if mode == "INSERT":
                    if key in ("ESC", "CTRL_C"):
                        mode = "NORMAL"
                        buf.col = max(0, buf.col - 1)
                    elif key == "ENTER":
                        buf.insert_newline()
                    elif key == "BACKSPACE":
                        buf.backspace()
                    elif key == "DELETE":
                        buf.delete_char()
                    elif key == "TAB":
                        buf.insert_char("    ")
                    elif key == "UP":
                        buf.row = max(0, buf.row - 1)
                    elif key == "DOWN":
                        buf.row = min(len(buf.lines) - 1, buf.row + 1)
                    elif key == "LEFT":
                        buf.col = max(0, buf.col - 1)
                    elif key == "RIGHT":
                        buf.col = min(len(buf.lines[buf.row]), buf.col + 1)
                    elif len(key) == 1 and ord(key) >= 32:
                        buf.insert_char(key)
                    continue

                if mode in ("COMMAND", "SEARCH"):
                    if key in ("ESC", "CTRL_C"):
                        mode = "NORMAL"
                        cmd_buf = ""
                    elif key == "BACKSPACE":
                        cmd_buf = cmd_buf[:-1]
                        if not cmd_buf and mode == "COMMAND":
                            pass
                    elif key == "ENTER":
                        if mode == "SEARCH":
                            last_search = cmd_buf
                            for idx in range(buf.row + 1, len(buf.lines)):
                                pos = buf.lines[idx].find(last_search)
                                if pos != -1:
                                    buf.row = idx
                                    buf.col = pos
                                    break
                            mode = "NORMAL"
                            cmd_buf = ""
                            continue

                        cmd = cmd_buf.strip()
                        cmd_buf = ""
                        mode = "NORMAL"
                        if cmd == "q":
                            if buf.modified:
                                buf.status_msg = "E37: No write since last change (add ! to override)"
                            else:
                                break
                        elif cmd == "q!":
                            break
                        elif cmd == "w":
                            buf.save()
                        elif cmd.startswith("w "):
                            buf.save(cmd[2:].strip())
                        elif cmd in ("wq", "x"):
                            if buf.save():
                                break
                        elif cmd == "wq!":
                            buf.save()
                            break
                        elif cmd.isdigit():
                            buf.row = max(0, min(len(buf.lines) - 1, int(cmd) - 1))
                        else:
                            buf.status_msg = f"E492: Not an editor command: {cmd}"
                    elif len(key) == 1 and ord(key) >= 32:
                        cmd_buf += key
                    continue

                # NORMAL mode
                buf.status_msg = ""
                if key == "d":
                    if pending_d:
                        if len(buf.lines) > 1:
                            buf.lines.pop(buf.row)
                        else:
                            buf.lines[0] = ""
                        buf.col = 0
                        buf.modified = True
                        pending_d = False
                    else:
                        pending_d = True
                    continue
                pending_d = False

                if key == "g":
                    if pending_g:
                        buf.row = 0
                        buf.col = 0
                        pending_g = False
                    else:
                        pending_g = True
                    continue
                pending_g = False

                if key == "i":
                    mode = "INSERT"
                elif key == "a":
                    if buf.lines[buf.row]:
                        buf.col = min(len(buf.lines[buf.row]), buf.col + 1)
                    mode = "INSERT"
                elif key == "I":
                    buf.col = 0
                    mode = "INSERT"
                elif key == "A":
                    buf.col = len(buf.lines[buf.row])
                    mode = "INSERT"
                elif key == "o":
                    buf.lines.insert(buf.row + 1, "")
                    buf.row += 1
                    buf.col = 0
                    buf.modified = True
                    mode = "INSERT"
                elif key == "O":
                    buf.lines.insert(buf.row, "")
                    buf.col = 0
                    buf.modified = True
                    mode = "INSERT"
                elif key == "x":
                    buf.delete_char()
                elif key in ("h", "LEFT"):
                    buf.col = max(0, buf.col - 1)
                elif key in ("l", "RIGHT"):
                    buf.col = min(len(buf.lines[buf.row]), buf.col + 1)
                elif key in ("j", "DOWN"):
                    buf.row = min(len(buf.lines) - 1, buf.row + 1)
                elif key in ("k", "UP"):
                    buf.row = max(0, buf.row - 1)
                elif key == "0":
                    buf.col = 0
                elif key == "$":
                    buf.col = max(0, len(buf.lines[buf.row]) - 1)
                elif key == "G":
                    buf.row = len(buf.lines) - 1
                elif key == ":":
                    mode = "COMMAND"
                    cmd_buf = ""
                elif key == "/":
                    mode = "SEARCH"
                    cmd_buf = ""
                elif key == "n" and last_search:
                    for idx in range(buf.row + 1, len(buf.lines)):
                        pos = buf.lines[idx].find(last_search)
                        if pos != -1:
                            buf.row = idx
                            buf.col = pos
                            break
        finally:
            ctx.stdout.write(ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def register_editor_commands(registry: CommandRegistry) -> None:
    registry.register("nano", lambda a, c: run_nano(a, c, "nano"), "Nano text editor", "editors")
    registry.register("micro", lambda a, c: run_nano(a, c, "micro"), "Modern terminal text editor", "editors")
    registry.register("vi", lambda a, c: run_vim(a, c, "vi"), "Screen-oriented text editor", "editors")
    registry.register("vim", lambda a, c: run_vim(a, c, "vim"), "Vi IMproved text editor", "editors")
    registry.register("nvim", lambda a, c: run_vim(a, c, "nvim"), "Neovim hyperextensible Vim-based text editor", "editors")
