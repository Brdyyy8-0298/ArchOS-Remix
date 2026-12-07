"""Native Python ANSI TUI renderer for XFCE4 Desktop and standalone Shelly App Store."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from archos.applications.shelly import SHELLY_CATEGORIES, ShellyController
from archos.core.ansi import ANSI, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key

if TYPE_CHECKING:
    from archos.desktop.session import DesktopSession


def run_xfce_tui(session: DesktopSession) -> str:
    """Interactive terminal TUI loop for XFCE Desktop when running without Web GUI bridge."""
    if not is_interactive_tty():
        sys.stdout.write("X.Org X Server 21.1.14 (ArchOS Simulation)\nXFCE4 desktop initialized (non-interactive TTY).\n")
        return "logout"

    menu_open = False
    menu_idx = 0
    menu_items = [
        ("Thunar File Manager", "thunar"),
        ("Xfce Terminal", "xfce4-terminal"),
        ("Mousepad Editor", "mousepad"),
        ("Shelly App Store", "shelly"),
        ("Settings Manager", "xfce4-settings-manager"),
        ("Application Finder", "xfce4-appfinder"),
        ("Task Manager", "xfce4-taskmanager"),
        ("Log Out (Return to CLI)", "__logout__"),
    ]

    with raw_terminal_mode():
        sys.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        sys.stdout.flush()
        try:
            while session.active:
                cols, rows = get_terminal_size()
                snap = session.xfconf.get_snapshot()
                panel = snap["panel"]
                app_cfg = snap["appearance"]
                ws_count = snap["xfwm4"]["workspaceCount"]
                ws_idx = session.wm.active_workspace
                focused = session.wm.get(session.wm.focused_id) if session.wm.focused_id else None

                out: list[str] = [ANSI.CLEAR_SCREEN]
                # Panel bar
                win_tabs = " | ".join(
                    f"{'*' if w.id == session.wm.focused_id else ''}{w.title[:16]}"
                    for w in session.wm.windows
                    if w.workspace == ws_idx and not w.minimized
                ) or "(no windows)"
                ws_bar = " ".join(
                    f"[{i+1}]" if i == ws_idx else f" {i+1} "
                    for i in range(ws_count)
                )
                header = f" [Applications]  {win_tabs[:max(16, cols - 46)]}  {ws_bar}  {session.kernel.users.current_username}@{session.kernel.config.get_hostname()} "
                out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{header[:cols].ljust(cols)}{ANSI.RESET}\n")

                # Desktop / Focused window body
                body_rows = max(8, rows - 4)
                if menu_open:
                    out.append(f"\n  {ANSI.BOLD}{ANSI.BRIGHT_CYAN}XFCE Applications Menu{ANSI.RESET} (Up/Down, Enter, Esc)\n")
                    out.append("  " + "-" * 40 + "\n")
                    for idx, (label, _cmd) in enumerate(menu_items):
                        prefix = f"{ANSI.BG_CYAN}{ANSI.BLACK} > " if idx == menu_idx else "   "
                        suffix = ANSI.RESET if idx == menu_idx else ""
                        out.append(f"  {prefix}{label:<34}{suffix}\n")
                elif focused:
                    out.append(f"\n  {ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE} [{focused.id}] {focused.title} (WS {focused.workspace+1}) {ANSI.RESET}\n")
                    out.append(f"  Theme: {app_cfg['gtkTheme']} | XFWM4: {snap['xfwm4']['theme']} | Panel: {panel['position']} ({panel['size']}px)\n")
                    out.append("  " + "=" * min(72, cols - 4) + "\n")
                    if focused.app_id == "thunar":
                        out.append(f"  Path: {focused.data.get('path', '/')}\n\n")
                        for entry in focused.data.get("entries", [])[:max(4, body_rows - 8)]:
                            tag = "[DIR]" if entry["isDir"] else "     "
                            out.append(f"  {tag} {entry['mode']} {entry['name']}\n")
                    elif focused.app_id == "shelly":
                        s_state = session.shelly.get_state()
                        out.append(f"  Shelly App Store · {s_state['installedCount']} installed · {s_state['updatesCount']} updates · Disk free: {s_state['availableDisk']}\n")
                        out.append("  Press 's' inside GUI or use CLI `pacman` / web preview for full graphical store.\n")
                    elif focused.app_id == "xfce4-terminal":
                        for ln in focused.data.get("lines", [])[-(body_rows - 6):]:
                            out.append(f"  {ln[:cols-4]}\n")
                    else:
                        out.append(f"  Application: {focused.app_id}\n")
                        for k, v in list(focused.data.items())[:8]:
                            if isinstance(v, (str, int, bool)):
                                out.append(f"    {k}: {str(v)[:cols-16]}\n")
                else:
                    out.append(f"\n  {ANSI.BRIGHT_CYAN}XFCE 4.20 Desktop{ANSI.RESET} — {app_cfg['gtkTheme']} / {snap['desktop']['wallpaper'].rsplit('/', 1)[-1]}\n")
                    out.append("  Desktop Icons:\n")
                    for icon in session.desktop_icons[:10]:
                        out.append(f"    [{icon['kind'].upper():10}] {icon['name']} ({icon['path']})\n")

                # Footer keyhints
                out.append(ANSI.move_to(rows, 1))
                footer = " [m] Menu  [t] Terminal  [f] Thunar  [s] Shelly  [Tab] Next Win  [w] Next WS  [x] Close Win  [q] Log Out "
                out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{footer[:cols].ljust(cols)}{ANSI.RESET}")
                sys.stdout.write("".join(out))
                sys.stdout.flush()

                key = read_key(timeout=0.3)
                if key is None:
                    continue
                if menu_open:
                    if key in ("ESC", "m"):
                        menu_open = False
                    elif key == "UP":
                        menu_idx = (menu_idx - 1) % len(menu_items)
                    elif key == "DOWN":
                        menu_idx = (menu_idx + 1) % len(menu_items)
                    elif key == "ENTER":
                        _lbl, cmd = menu_items[menu_idx]
                        menu_open = False
                        if cmd == "__logout__":
                            session.active = False
                            session.exit_action = "logout"
                        else:
                            session.launch_app(cmd)
                    continue

                if key in ("q", "CTRL_D"):
                    session.active = False
                    session.exit_action = "logout"
                elif key == "m":
                    menu_open = True
                elif key == "t":
                    session.launch_app("xfce4-terminal")
                elif key == "f":
                    session.launch_app("thunar")
                elif key == "s":
                    session.launch_app("shelly")
                elif key == "TAB":
                    session.wm.cycle_alt_tab()
                elif key == "w":
                    session.wm.switch_workspace((session.wm.active_workspace + 1) % ws_count)
                elif key == "x" and focused:
                    session.wm.close(focused.id)
        finally:
            sys.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            sys.stdout.flush()
    return session.exit_action or "logout"


def run_shelly_tui(shelly: ShellyController) -> int:
    """Interactive terminal TUI loop for standalone Shelly App Store."""
    if not is_interactive_tty():
        st = shelly.get_state()
        sys.stdout.write(
            f"Shelly Software Center — {st['totalPackagesCount']} packages available, "
            f"{st['installedCount']} installed, {st['updatesCount']} updates available.\n"
        )
        return 0

    cat_idx = 0
    item_idx = 0
    shelly.handle_action("navigate", {"view": "category", "category": SHELLY_CATEGORIES[0]})

    with raw_terminal_mode():
        sys.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        sys.stdout.flush()
        try:
            while True:
                cols, rows = get_terminal_size()
                st = shelly.get_state()
                items = st["results"] or st["featured"]
                if items:
                    item_idx = max(0, min(item_idx, len(items) - 1))

                out: list[str] = [ANSI.CLEAR_SCREEN]
                top = f" Shelly Software Center  |  Category: {st['selectedCategory']}  |  Installed: {st['installedCount']}  |  Updates: {st['updatesCount']} "
                out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{top[:cols].ljust(cols)}{ANSI.RESET}\n")

                if st["statusBanner"]:
                    out.append(f"  {ANSI.BRIGHT_GREEN}{st['statusBanner']}{ANSI.RESET}\n")
                if st["errorMessage"]:
                    out.append(f"  {ANSI.BRIGHT_RED}Error: {st['errorMessage']}{ANSI.RESET}\n")

                if st["view"] == "details" and st["detail"]:
                    d = st["detail"]
                    out.append(f"\n  {ANSI.BOLD}{d['name']}{ANSI.RESET} ({d['version']}) [{d['repo']}]\n")
                    out.append(f"  {d['description']}\n")
                    out.append(f"  Maintainer: {d['maintainer']} · License: {d['license']} · Size: {d['installedSize']}\n")
                    out.append(f"  Dependencies: {', '.join(d['depends']) or 'None'}\n")
                    out.append(f"  Status: {'Installed' if d['installed'] else 'Available'}\n\n")
                    out.append("  [i] Install / [r] Remove / [b] Back\n")
                else:
                    max_rows = max(5, rows - 6)
                    for idx, pkg in enumerate(items[:max_rows]):
                        mark = "[installed]" if pkg["installed"] else "           "
                        sel = f"{ANSI.BG_CYAN}{ANSI.BLACK}> " if idx == item_idx else "  "
                        end = ANSI.RESET if idx == item_idx else ""
                        line = f"{sel}{pkg['name']:<24} {pkg['version']:<16} {mark} {pkg['description']}"
                        out.append(f"  {line[:cols - 4]}{end}\n")

                out.append(ANSI.move_to(rows, 1))
                foot = " [Up/Down] Select  [Left/Right] Category  [Enter] Details  [i] Install  [r] Remove  [u] Installed  [q] Quit "
                out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{foot[:cols].ljust(cols)}{ANSI.RESET}")
                sys.stdout.write("".join(out))
                sys.stdout.flush()

                key = read_key(timeout=0.3)
                if key is None:
                    continue
                if key in ("q", "CTRL_D"):
                    break
                elif key == "UP" and items:
                    item_idx = (item_idx - 1) % len(items)
                elif key == "DOWN" and items:
                    item_idx = (item_idx + 1) % len(items)
                elif key == "LEFT":
                    cat_idx = (cat_idx - 1) % len(SHELLY_CATEGORIES)
                    item_idx = 0
                    shelly.handle_action("navigate", {"view": "category", "category": SHELLY_CATEGORIES[cat_idx]})
                elif key == "RIGHT":
                    cat_idx = (cat_idx + 1) % len(SHELLY_CATEGORIES)
                    item_idx = 0
                    shelly.handle_action("navigate", {"view": "category", "category": SHELLY_CATEGORIES[cat_idx]})
                elif key == "u":
                    item_idx = 0
                    shelly.handle_action("navigate", {"view": "installed"})
                elif key == "b":
                    shelly.handle_action("navigate", {"view": "category", "category": SHELLY_CATEGORIES[cat_idx]})
                elif key == "ENTER" and items:
                    shelly.handle_action("openDetails", {"package": items[item_idx]["name"]})
                elif key == "i":
                    pkg_name = st["detail"]["name"] if st["detail"] else (items[item_idx]["name"] if items else "")
                    if pkg_name:
                        shelly.handle_action("prepareInstall", {"package": pkg_name})
                        shelly.handle_action("confirmTransaction")
                elif key == "r":
                    pkg_name = st["detail"]["name"] if st["detail"] else (items[item_idx]["name"] if items else "")
                    if pkg_name:
                        shelly.handle_action("prepareRemove", {"package": pkg_name})
                        shelly.handle_action("confirmTransaction")
        finally:
            sys.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            sys.stdout.flush()
    return 0
