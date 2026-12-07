"""Interactive terminal file managers (Midnight Commander `mc`, `ranger`, `lf`, `yazi`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key
from archos.filesystem.paths import dirname, normalize_path

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def _list_pane(vfs, path: str, uid: int, gids: set[int]) -> list[tuple[str, bool, int]]:
    items: list[tuple[str, bool, int]] = []
    if path != "/":
        items.append(("..", True, 0))
    try:
        names = vfs.listdir(path, uid=uid, gids=gids)
    except Exception:
        return items
    dirs = []
    files = []
    for n in names:
        full = normalize_path(n, path)
        node = vfs.stat(full, follow_symlinks=False, bypass_perm=True)
        if node.is_dir:
            dirs.append((n, True, node.size))
        else:
            files.append((n, False, node.size))
    return items + dirs + files


def cmd_mc(args: list[str], ctx: ExecContext) -> int:
    vfs = ctx.kernel.vfs
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    start_dir = normalize_path(args[0], ctx.state.cwd) if args else ctx.state.cwd
    if not vfs.isdir(start_dir):
        start_dir = ctx.state.cwd

    if not ctx.is_tty or not is_interactive_tty():
        for name, is_d, sz in _list_pane(vfs, start_dir, user.uid, gids):
            ctx.stdout.write(f"{'[DIR]' if is_d else f'{sz}B':>8}  {name}\n")
        return 0

    panes = [
        {"path": start_dir, "cursor": 0, "top": 0},
        {"path": user.home, "cursor": 0, "top": 0},
    ]
    active = 0
    status = "Midnight Commander (ArchOS)"

    def prompt_text(msg: str) -> str | None:
        cols, rows = get_terminal_size()
        val = ""
        while True:
            ctx.stdout.write(ANSI.move_to(rows - 1, 1) + ANSI.CLEAR_LINE + colorize(f"{msg}{val}", ANSI.REVERSE))
            ctx.stdout.flush()
            k = read_key()
            if k in ("ENTER", None):
                return val
            if k in ("ESC", "CTRL_C"):
                return None
            if k == "BACKSPACE":
                val = val[:-1]
            elif len(k) == 1:
                val += k

    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            while True:
                cols, rows = get_terminal_size()
                half = max(20, cols // 2)
                view_h = max(4, rows - 5)
                ctx.stdout.write(ANSI.CLEAR_SCREEN)

                lists = [_list_pane(vfs, p["path"], user.uid, gids) for p in panes]
                for idx, p in enumerate(panes):
                    items = lists[idx]
                    p["cursor"] = max(0, min(p["cursor"], max(0, len(items) - 1)))
                    if p["cursor"] < p["top"]:
                        p["top"] = p["cursor"]
                    elif p["cursor"] >= p["top"] + view_h:
                        p["top"] = p["cursor"] - view_h + 1

                # Headers
                for idx, p in enumerate(panes):
                    x_off = 1 if idx == 0 else half + 1
                    w = half if idx == 0 else cols - half
                    title = f" {p['path']} "[:w].ljust(w)
                    style = (ANSI.BRIGHT_CYAN, ANSI.REVERSE) if idx == active else (ANSI.DIM,)
                    ctx.stdout.write(ANSI.move_to(1, x_off) + colorize(title, *style))

                # Rows
                for r in range(view_h):
                    for idx, p in enumerate(panes):
                        x_off = 1 if idx == 0 else half + 1
                        w = half if idx == 0 else cols - half
                        items = lists[idx]
                        pos = p["top"] + r
                        ctx.stdout.write(ANSI.move_to(2 + r, x_off))
                        if pos < len(items):
                            name, is_d, sz = items[pos]
                            disp = ("/" + name if is_d and name != ".." else name)[: max(4, w - 10)]
                            sz_s = "<DIR>" if is_d else f"{sz}B"
                            cell = f" {disp:<{max(4, w - 9)}}{sz_s:>7} "[:w]
                            if idx == active and pos == p["cursor"]:
                                ctx.stdout.write(colorize(cell, ANSI.REVERSE))
                            elif is_d:
                                ctx.stdout.write(colorize(cell, ANSI.BRIGHT_BLUE))
                            else:
                                ctx.stdout.write(cell)
                        else:
                            ctx.stdout.write(" " * w)

                ctx.stdout.write(ANSI.move_to(rows - 1, 1) + ANSI.CLEAR_LINE + status[:cols])
                bar = " TAB:Switch  Enter:Open  F5:Copy  F6:Move  F7:Mkdir  F8:Delete  q/F10:Quit "
                ctx.stdout.write(ANSI.move_to(rows, 1) + colorize(bar[:cols].ljust(cols), ANSI.REVERSE))
                ctx.stdout.flush()

                key = read_key()
                if key in ("q", "Q", "F10", "CTRL_C"):
                    break
                cur_pane = panes[active]
                other_pane = panes[1 - active]
                cur_items = lists[active]

                if key == "TAB":
                    active = 1 - active
                elif key in ("UP", "k"):
                    cur_pane["cursor"] = max(0, cur_pane["cursor"] - 1)
                elif key in ("DOWN", "j"):
                    cur_pane["cursor"] = min(len(cur_items) - 1, cur_pane["cursor"] + 1)
                elif key == "ENTER" and cur_items:
                    name, is_d, _ = cur_items[cur_pane["cursor"]]
                    if name == "..":
                        cur_pane["path"] = dirname(cur_pane["path"])
                        cur_pane["cursor"] = 0
                    elif is_d:
                        cur_pane["path"] = normalize_path(name, cur_pane["path"])
                        cur_pane["cursor"] = 0
                    else:
                        full = normalize_path(name, cur_pane["path"])
                        try:
                            preview = vfs.read_file(full, uid=user.uid, gids=gids)[:120].replace("\n", " ")
                            status = f"{name}: {preview}"
                        except Exception as exc:
                            status = str(exc)
                elif key == "F7":
                    dname = prompt_text("Create directory: ")
                    if dname:
                        try:
                            vfs.mkdir(dname, cwd=cur_pane["path"], uid=user.uid, gid=user.gid, gids=gids)
                            status = f"Created {dname}"
                        except Exception as exc:
                            status = str(exc)
                elif key == "F5" and cur_items:
                    name, is_d, _ = cur_items[cur_pane["cursor"]]
                    if name != "..":
                        src = normalize_path(name, cur_pane["path"])
                        try:
                            vfs.copy(src, other_pane["path"], uid=user.uid, gid=user.gid, gids=gids, recursive=is_d)
                            status = f"Copied {name} -> {other_pane['path']}"
                        except Exception as exc:
                            status = str(exc)
                elif key == "F6" and cur_items:
                    name, _, _ = cur_items[cur_pane["cursor"]]
                    if name != "..":
                        src = normalize_path(name, cur_pane["path"])
                        try:
                            vfs.move(src, other_pane["path"], uid=user.uid, gids=gids)
                            status = f"Moved {name} -> {other_pane['path']}"
                        except Exception as exc:
                            status = str(exc)
                elif key == "F8" and cur_items:
                    name, is_d, _ = cur_items[cur_pane["cursor"]]
                    if name != "..":
                        ans = prompt_text(f"Delete '{name}'? [y/N]: ")
                        if ans and ans.lower().startswith("y"):
                            target = normalize_path(name, cur_pane["path"])
                            try:
                                if is_d:
                                    vfs.rm_recursive(target, uid=user.uid, gids=gids)
                                else:
                                    vfs.unlink(target, uid=user.uid, gids=gids)
                                status = f"Deleted {name}"
                            except Exception as exc:
                                status = str(exc)
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def cmd_ranger(args: list[str], ctx: ExecContext, prog: str = "ranger") -> int:
    vfs = ctx.kernel.vfs
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    cur_dir = normalize_path(args[0], ctx.state.cwd) if args else ctx.state.cwd
    if not vfs.isdir(cur_dir):
        cur_dir = ctx.state.cwd

    if not ctx.is_tty or not is_interactive_tty():
        for name, is_d, sz in _list_pane(vfs, cur_dir, user.uid, gids):
            ctx.stdout.write(f"{name}{'/' if is_d and name != '..' else ''}\n")
        return 0

    cursor = 0
    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            while True:
                cols, rows = get_terminal_size()
                w1 = max(12, cols // 5)
                w2 = max(20, cols // 3)
                w3 = max(16, cols - w1 - w2 - 2)
                view_h = max(4, rows - 3)

                parent = dirname(cur_dir)
                parent_items = _list_pane(vfs, parent, user.uid, gids) if cur_dir != "/" else []
                cur_items = _list_pane(vfs, cur_dir, user.uid, gids)
                cursor = max(0, min(cursor, max(0, len(cur_items) - 1)))

                # Preview of selected item
                preview_lines: list[str] = []
                if cur_items:
                    sel_name, sel_dir, _ = cur_items[cursor]
                    sel_path = dirname(cur_dir) if sel_name == ".." else normalize_path(sel_name, cur_dir)
                    if sel_dir:
                        preview_lines = [
                            f"{n}{'/' if d and n != '..' else ''}"
                            for n, d, _ in _list_pane(vfs, sel_path, user.uid, gids)
                        ]
                    else:
                        try:
                            preview_lines = vfs.read_file(sel_path, uid=user.uid, gids=gids).splitlines()
                        except Exception as exc:
                            preview_lines = [str(exc)]

                ctx.stdout.write(ANSI.CLEAR_SCREEN)
                ctx.stdout.write(ANSI.move_to(1, 1) + colorize(f" {prog}: {cur_dir} ".ljust(cols), ANSI.BRIGHT_CYAN, ANSI.BOLD))

                for r in range(view_h):
                    c1 = parent_items[r][0][:w1] if r < len(parent_items) else ""
                    if r < len(cur_items):
                        n2, d2, _ = cur_items[r]
                        c2_raw = (n2 + ("/" if d2 and n2 != ".." else ""))[:w2].ljust(w2)
                        c2 = colorize(c2_raw, ANSI.REVERSE) if r == cursor else (colorize(c2_raw, ANSI.BRIGHT_BLUE) if d2 else c2_raw)
                    else:
                        c2 = " " * w2
                    c3 = preview_lines[r][:w3] if r < len(preview_lines) else ""
                    ctx.stdout.write(ANSI.move_to(2 + r, 1) + f"{c1:<{w1}}│{c2}│{c3}")

                ctx.stdout.write(ANSI.move_to(rows, 1) + colorize(" h/Left:Parent  j/k:Move  l/Enter:Open  q:Quit ".ljust(cols), ANSI.REVERSE))
                ctx.stdout.flush()

                key = read_key()
                if key in ("q", "Q", "ESC", "CTRL_C"):
                    break
                elif key in ("UP", "k"):
                    cursor = max(0, cursor - 1)
                elif key in ("DOWN", "j"):
                    cursor = min(len(cur_items) - 1, cursor + 1)
                elif key in ("LEFT", "h"):
                    if cur_dir != "/":
                        cur_dir = dirname(cur_dir)
                        cursor = 0
                elif key in ("RIGHT", "l", "ENTER") and cur_items:
                    name, is_d, _ = cur_items[cursor]
                    if name == "..":
                        cur_dir = dirname(cur_dir)
                        cursor = 0
                    elif is_d:
                        cur_dir = normalize_path(name, cur_dir)
                        cursor = 0
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def register_file_manager_commands(registry: CommandRegistry) -> None:
    registry.register("mc", cmd_mc, "Midnight Commander visual shell and file manager", "applications")
    registry.register("ranger", lambda a, c: cmd_ranger(a, c, "ranger"), "Console file manager with VI key bindings", "applications")
    registry.register("lf", lambda a, c: cmd_ranger(a, c, "lf"), "Terminal file manager", "applications")
    registry.register("yazi", lambda a, c: cmd_ranger(a, c, "yazi"), "Blazing fast terminal file manager", "applications")
