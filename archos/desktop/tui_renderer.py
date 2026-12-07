"""Native Python ANSI TUI renderer for XFCE4 Desktop and standalone Shelly App Store."""

from __future__ import annotations

import signal
import sys
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from archos.applications.shelly import SHELLY_CATEGORIES, ShellyController
from archos.core.ansi import (
    ANSI,
    MouseEvent,
    get_terminal_size,
    is_interactive_tty,
    parse_mouse_event,
    raw_terminal_mode,
    read_key,
)

if TYPE_CHECKING:
    from archos.desktop.session import DesktopSession


LAYER_DESKTOP = 0
LAYER_WINDOW = 10
LAYER_PANEL = 20
LAYER_DOCK = 20
LAYER_MODAL = 30

DEFAULT_MENU_ITEMS: tuple[tuple[str, str], ...] = (
    ("Thunar File Manager", "thunar"),
    ("Xfce Terminal", "xfce4-terminal"),
    ("Mousepad Editor", "mousepad"),
    ("Web Browser (Firefox)", "firefox"),
    ("Shelly App Store", "shelly"),
    ("ArchOS Installer", "archinstall"),
    ("Orage Calendar", "orage"),
    ("Settings Manager", "xfce4-settings-manager"),
    ("Application Finder", "xfce4-appfinder"),
    ("Task Manager", "xfce4-taskmanager"),
    ("Log Out (Return to CLI)", "__logout__"),
)

DEFAULT_DOCK_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("dock:terminal", "Term", "xfce4-terminal"),
    ("dock:thunar", "Files", "thunar"),
    ("dock:mousepad", "Edit", "mousepad"),
    ("dock:browser", "Web", "firefox"),
    ("dock:shelly", "Store", "shelly"),
    ("dock:appfinder", "Apps", "xfce4-appfinder"),
    ("dock:settings", "Prefs", "xfce4-settings-manager"),
)


@dataclass(frozen=True)
class HitRegion:
    """Interactive TUI widget bounding box in 1-based inclusive ANSI coordinates."""

    id: str
    label: str
    action: str
    x1: int
    y1: int
    x2: int
    y2: int
    layer: int = LAYER_PANEL
    payload: dict[str, Any] = field(default_factory=dict)

    def contains(self, x: int, y: int) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


class XfceTuiLayout:
    """Tracks absolute 1-based screen bounding boxes and performs layered hit testing."""

    def __init__(self, cols: int = 100, rows: int = 30) -> None:
        self.cols = max(40, cols)
        self.rows = max(12, rows)
        self.regions: list[HitRegion] = []

    def clear(self, cols: int, rows: int) -> None:
        self.cols = max(40, cols)
        self.rows = max(12, rows)
        self.regions = []

    def add(
        self,
        region_id: str,
        label: str,
        action: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        layer: int = LAYER_PANEL,
        payload: dict[str, Any] | None = None,
    ) -> HitRegion | None:
        cx1 = max(1, x1)
        cy1 = max(1, y1)
        cx2 = min(self.cols, x2)
        cy2 = min(self.rows, y2)
        if cx1 > cx2 or cy1 > cy2:
            return None
        reg = HitRegion(
            id=region_id,
            label=label,
            action=action,
            x1=cx1,
            y1=cy1,
            x2=cx2,
            y2=cy2,
            layer=layer,
            payload=dict(payload or {}),
        )
        self.regions.append(reg)
        return reg

    def hit_test(self, x: int, y: int) -> HitRegion | None:
        """Return the topmost HitRegion covering 1-based coordinate (x, y), or None."""
        best: HitRegion | None = None
        best_layer = -10**9
        for reg in self.regions:
            if reg.contains(x, y) and reg.layer >= best_layer:
                best = reg
                best_layer = reg.layer
        return best

    def get_region(self, region_id: str) -> HitRegion | None:
        for reg in self.regions:
            if reg.id == region_id:
                return reg
        return None


class XfceTuiController:
    """Stateful controller for the native ANSI XFCE desktop TUI with mouse and keyboard support."""

    def __init__(
        self,
        session: DesktopSession,
        menu_items: tuple[tuple[str, str], ...] = DEFAULT_MENU_ITEMS,
        dock_items: tuple[tuple[str, str, str], ...] = DEFAULT_DOCK_ITEMS,
    ) -> None:
        self.session = session
        self.menu_items = list(menu_items)
        self.dock_items = list(dock_items)
        self.layout = XfceTuiLayout()
        self.menu_open = False
        self.menu_idx = 0
        self.tray_open = False
        self.clock_open = False
        self.dock_focused = False
        self.dock_idx = 0
        self.pressed_id: str | None = None
        self.status_message = ""
        self.last_click_result: dict[str, Any] | None = None

    def _style_button(self, text: str, region_id: str, base_style: str, *, active: bool = False) -> str:
        if self.pressed_id == region_id:
            return f"{ANSI.REVERSE}{ANSI.BOLD}{text}{ANSI.RESET}{base_style}"
        if active:
            return f"{ANSI.BG_CYAN}{ANSI.BLACK}{ANSI.BOLD}{text}{ANSI.RESET}{base_style}"
        return text

    def render(self, cols: int, rows: int, *, clock_text: str | None = None) -> str:
        """Render the full XFCE TUI frame and rebuild exact 1-based widget bounding boxes."""
        cols = max(40, cols)
        rows = max(12, rows)
        self.layout.clear(cols, rows)

        snap = self.session.xfconf.get_snapshot()
        panel = snap["panel"]
        app_cfg = snap["appearance"]
        ws_count = snap["xfwm4"]["workspaceCount"]
        ws_idx = self.session.wm.active_workspace
        focused = self.session.wm.get(self.session.wm.focused_id) if self.session.wm.focused_id else None
        clock_str = clock_text or time.strftime("%H:%M")

        out: list[str] = [ANSI.CLEAR_SCREEN]

        # ------------------------------------------------------------------
        # Row 1: Top XFCE Panel (Applications, Taskbar, Workspaces, Tray, Clock)
        # ------------------------------------------------------------------
        panel_base = f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}"
        panel_parts: list[str] = [ANSI.move_to(1, 1), panel_base]
        col = 1

        def append_panel_text(txt: str) -> None:
            nonlocal col
            if col > cols or not txt:
                return
            clipped = txt[: cols - col + 1]
            panel_parts.append(clipped)
            col += len(clipped)

        def append_panel_btn(
            region_id: str,
            label: str,
            action: str,
            payload: dict[str, Any] | None = None,
            *,
            active: bool = False,
        ) -> None:
            nonlocal col
            if col > cols or not label:
                return
            avail = cols - col + 1
            clipped = label[:avail]
            start_col = col
            end_col = col + len(clipped) - 1
            self.layout.add(
                region_id,
                clipped,
                action,
                start_col,
                1,
                end_col,
                1,
                layer=LAYER_PANEL,
                payload=payload,
            )
            panel_parts.append(self._style_button(clipped, region_id, panel_base, active=active))
            col += len(clipped)

        # Precompute right-aligned cluster (workspaces + tray + clock) so it stays aligned on resize
        ws_tokens: list[tuple[int, str]] = [
            (i, f"[{i + 1}]" if i == ws_idx else f" {i + 1} ") for i in range(ws_count)
        ]
        note_count = len(self.session.notifications)
        tray_label = f"[N:{note_count}]" if note_count else "[Tray]"
        clock_label = f"[{clock_str}]"
        ws_width = sum(len(t) for _, t in ws_tokens)
        right_width = ws_width + 1 + len(tray_label) + 1 + len(clock_label) + 1
        right_start = max(1, cols - right_width + 1)

        # Applications menu button
        append_panel_text(" ")
        append_panel_btn("panel:applications", "[Applications]", "toggle_menu", active=self.menu_open)
        append_panel_text(" ")

        # Window taskbar buttons (include minimized windows so clicking restores them!)
        ws_windows = [w for w in self.session.wm.windows if w.workspace == ws_idx]
        max_task_col = right_start - 2
        if ws_windows and col <= max_task_col:
            for idx, win in enumerate(ws_windows):
                if col > max_task_col:
                    break
                if idx > 0 and col < max_task_col:
                    append_panel_text(" ")
                remaining = max_task_col - col + 1
                if remaining < 5:
                    break
                if win.minimized:
                    prefix = "(_)"
                elif win.id == self.session.wm.focused_id:
                    prefix = "*"
                else:
                    prefix = ""
                max_title = max(2, min(14, remaining - len(prefix) - 2))
                tab_label = f"[{prefix}{win.title[:max_title]}]"
                if len(tab_label) > remaining:
                    tab_label = tab_label[:remaining]
                append_panel_btn(
                    f"task:{win.id}",
                    tab_label,
                    "toggle_task",
                    {"winId": win.id},
                    active=(win.id == self.session.wm.focused_id and not win.minimized),
                )
        elif col <= max_task_col:
            append_panel_text("(no windows)"[: max(0, max_task_col - col + 1)])

        # Pad gap before right cluster
        if col < right_start:
            append_panel_text(" " * (right_start - col))

        # Workspace switcher buttons
        for i, tok in ws_tokens:
            if col > cols:
                break
            append_panel_btn(
                f"panel:ws:{i}",
                tok,
                "switch_workspace",
                {"workspace": i},
                active=(i == ws_idx),
            )
        append_panel_text(" ")
        append_panel_btn("panel:tray", tray_label, "toggle_tray", active=self.tray_open)
        append_panel_text(" ")
        append_panel_btn("panel:clock", clock_label, "toggle_clock", active=self.clock_open)
        if col <= cols:
            append_panel_text(" " * (cols - col + 1))
        panel_parts.append(ANSI.RESET)
        out.append("".join(panel_parts))

        # ------------------------------------------------------------------
        # Body area: rows 2 .. (rows - 3), toast at (rows - 2), dock at (rows - 1), footer at rows
        # ------------------------------------------------------------------
        dock_row = max(3, rows - 1)
        toast_row = max(2, rows - 2)
        body_bottom = max(2, toast_row - 1)
        body_rows = max(4, body_bottom - 1)

        if focused and not focused.minimized:
            # Register active window body region so clicks inside take priority over desktop below
            self.layout.add(
                f"win:body:{focused.id}",
                focused.title,
                "window_body",
                2,
                3,
                max(2, cols - 1),
                body_bottom,
                layer=LAYER_WINDOW,
                payload={"winId": focused.id},
            )
            title_row = 3
            min_btn = "[_]"
            close_btn = "[X]"
            ctrl_width = len(min_btn) + 1 + len(close_btn)
            title_max = max(8, cols - 6 - ctrl_width)
            title_text = f" [{focused.id}] {focused.title} (WS {focused.workspace + 1}) "[:title_max]
            out.append(ANSI.move_to(title_row, 3))
            title_base = f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}"
            out.append(f"{title_base}{title_text}")
            min_col = 3 + len(title_text) + 1
            if min_col + ctrl_width - 1 <= cols - 1:
                out.append(" ")
                self.layout.add(
                    f"win:min:{focused.id}",
                    min_btn,
                    "minimize_window",
                    min_col,
                    title_row,
                    min_col + len(min_btn) - 1,
                    title_row,
                    layer=LAYER_WINDOW + 1,
                    payload={"winId": focused.id},
                )
                out.append(self._style_button(min_btn, f"win:min:{focused.id}", title_base))
                out.append(" ")
                close_col = min_col + len(min_btn) + 1
                self.layout.add(
                    f"win:close:{focused.id}",
                    close_btn,
                    "close_window",
                    close_col,
                    title_row,
                    close_col + len(close_btn) - 1,
                    title_row,
                    layer=LAYER_WINDOW + 1,
                    payload={"winId": focused.id},
                )
                out.append(self._style_button(close_btn, f"win:close:{focused.id}", title_base))
            out.append(ANSI.RESET)

            cur_row = 4
            if cur_row <= body_bottom:
                out.append(ANSI.move_to(cur_row, 3))
                info = f"Theme: {app_cfg['gtkTheme']} | XFWM4: {snap['xfwm4']['theme']} | Panel: {panel['position']} ({panel['size']}px)"
                out.append(info[: max(1, cols - 4)])
                cur_row += 1
            if cur_row <= body_bottom:
                out.append(ANSI.move_to(cur_row, 3))
                out.append("=" * min(72, max(4, cols - 4)))
                cur_row += 1

            avail_lines = max(1, body_bottom - cur_row + 1)
            if focused.app_id == "thunar":
                if cur_row <= body_bottom:
                    out.append(ANSI.move_to(cur_row, 3))
                    out.append(f"Path: {focused.data.get('path', '/')}"[: cols - 4])
                    cur_row += 2
                for entry in focused.data.get("entries", [])[: max(0, body_bottom - cur_row + 1)]:
                    tag = "[DIR]" if entry["isDir"] else "     "
                    out.append(ANSI.move_to(cur_row, 3))
                    out.append(f"{tag} {entry['mode']} {entry['name']}"[: cols - 4])
                    cur_row += 1
            elif focused.app_id == "shelly":
                s_state = self.session.shelly.get_state()
                if cur_row <= body_bottom:
                    out.append(ANSI.move_to(cur_row, 3))
                    line = (
                        f"Shelly App Store · {s_state['installedCount']} installed · "
                        f"{s_state['updatesCount']} updates · Disk free: {s_state['availableDisk']}"
                    )
                    out.append(line[: cols - 4])
                    cur_row += 1
                if cur_row <= body_bottom:
                    out.append(ANSI.move_to(cur_row, 3))
                    out.append("Use CLI `pacman` or web preview for full graphical store."[: cols - 4])
            elif focused.app_id == "xfce4-terminal":
                for ln in focused.data.get("lines", [])[-avail_lines:]:
                    if cur_row > body_bottom:
                        break
                    out.append(ANSI.move_to(cur_row, 3))
                    out.append(str(ln)[: cols - 4])
                    cur_row += 1
            else:
                if cur_row <= body_bottom:
                    out.append(ANSI.move_to(cur_row, 3))
                    out.append(f"Application: {focused.app_id}"[: cols - 4])
                    cur_row += 1
                for k, v in list(focused.data.items())[: max(0, body_bottom - cur_row + 1)]:
                    if isinstance(v, (str, int, bool)) and cur_row <= body_bottom:
                        out.append(ANSI.move_to(cur_row, 5))
                        out.append(f"{k}: {str(v)[: max(4, cols - 16)]}"[: cols - 6])
                        cur_row += 1
        else:
            # Desktop icons (LAYER_DESKTOP)
            out.append(ANSI.move_to(3, 3))
            wp_name = snap["desktop"]["wallpaper"].rsplit("/", 1)[-1]
            out.append(f"{ANSI.BRIGHT_CYAN}XFCE 4.20 Desktop{ANSI.RESET} — {app_cfg['gtkTheme']} / {wp_name}"[: cols + 16])
            if body_bottom >= 4:
                out.append(ANSI.move_to(4, 3))
                out.append("Desktop Icons (click to open):")
            for idx, icon in enumerate(self.session.desktop_icons[: max(0, body_rows - 3)]):
                irow = 5 + idx
                if irow > body_bottom:
                    break
                text = f"[{icon['kind'].upper():10}] {icon['name']}"
                clipped = text[: max(4, cols - 6)]
                reg_id = f"desktop:{icon['id']}"
                self.layout.add(
                    reg_id,
                    clipped,
                    "open_desktop_icon",
                    5,
                    irow,
                    5 + len(clipped) - 1,
                    irow,
                    layer=LAYER_DESKTOP,
                    payload={"path": icon["path"], "kind": icon["kind"], "name": icon["name"]},
                )
                out.append(ANSI.move_to(irow, 5))
                out.append(self._style_button(clipped, reg_id, ANSI.RESET))

        # ------------------------------------------------------------------
        # Modal overlays (LAYER_MODAL) — take priority over window/desktop
        # ------------------------------------------------------------------
        if self.menu_open:
            menu_w = min(38, cols - 4)
            # Backdrop dismissing modal when clicking outside the menu (keeps panel row 1 clickable via explicit modal backdrop starting at row 2)
            self.layout.add("modal:backdrop", "Dismiss", "dismiss_modal", 1, 2, cols, dock_row, layer=LAYER_MODAL)
            out.append(ANSI.move_to(2, 2))
            hdr = f" XFCE Applications Menu ".ljust(menu_w)
            out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{hdr[:menu_w]}{ANSI.RESET}")
            for idx, (label, cmd) in enumerate(self.menu_items):
                mrow = 3 + idx
                if mrow >= dock_row:
                    break
                installed = cmd == "__logout__" or self.session._is_command_installed(cmd)
                suffix_tag = "" if installed else " *"
                entry_txt = f" {'>' if idx == self.menu_idx else ' '} {label}{suffix_tag}"[:menu_w].ljust(menu_w)
                reg_id = f"menu:{cmd}"
                action = "logout" if cmd == "__logout__" else "launch_app"
                payload = {} if cmd == "__logout__" else {"exec": cmd}
                self.layout.add(
                    reg_id,
                    label,
                    action,
                    2,
                    mrow,
                    2 + menu_w - 1,
                    mrow,
                    layer=LAYER_MODAL + 1,
                    payload=payload,
                )
                row_style = f"{ANSI.BG_CYAN}{ANSI.BLACK}" if idx == self.menu_idx else f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}"
                out.append(ANSI.move_to(mrow, 2))
                if self.pressed_id == reg_id:
                    out.append(f"{ANSI.REVERSE}{ANSI.BOLD}{entry_txt}{ANSI.RESET}")
                else:
                    out.append(f"{row_style}{entry_txt}{ANSI.RESET}")

        elif self.tray_open:
            pop_w = min(40, cols - 2)
            pop_x = max(1, cols - pop_w)
            self.layout.add("modal:backdrop", "Dismiss", "dismiss_modal", 1, 2, cols, dock_row, layer=LAYER_MODAL)
            out.append(ANSI.move_to(2, pop_x))
            out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{' Notifications '.ljust(pop_w)}{ANSI.RESET}")
            notes = list(reversed(self.session.notifications[-4:]))
            cur_r = 3
            if not notes:
                out.append(ANSI.move_to(cur_r, pop_x))
                out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{' No new notifications '.ljust(pop_w)}{ANSI.RESET}")
                cur_r += 1
            else:
                for n in notes:
                    if cur_r >= dock_row - 1:
                        break
                    line = f" {n['time']} {n['title']}: {n['body']}"[:pop_w].ljust(pop_w)
                    out.append(ANSI.move_to(cur_r, pop_x))
                    out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{line}{ANSI.RESET}")
                    cur_r += 1
            if cur_r < dock_row:
                out.append(ANSI.move_to(cur_r, pop_x))
                clr_btn = "[Clear]"
                cls_btn = "[Close]"
                base_s = f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}"
                out.append(f"{base_s} ")
                self.layout.add(
                    "tray:clear", clr_btn, "clear_notifications",
                    pop_x + 1, cur_r, pop_x + len(clr_btn), cur_r, layer=LAYER_MODAL + 1,
                )
                out.append(self._style_button(clr_btn, "tray:clear", base_s))
                out.append(" ")
                cx = pop_x + 1 + len(clr_btn) + 1
                self.layout.add(
                    "tray:close", cls_btn, "dismiss_modal",
                    cx, cur_r, cx + len(cls_btn) - 1, cur_r, layer=LAYER_MODAL + 1,
                )
                out.append(self._style_button(cls_btn, "tray:close", base_s))
                used = 1 + len(clr_btn) + 1 + len(cls_btn)
                if used < pop_w:
                    out.append(" " * (pop_w - used))
                out.append(ANSI.RESET)

        elif self.clock_open:
            pop_w = min(32, cols - 2)
            pop_x = max(1, cols - pop_w)
            self.layout.add("modal:backdrop", "Dismiss", "dismiss_modal", 1, 2, cols, dock_row, layer=LAYER_MODAL)
            out.append(ANSI.move_to(2, pop_x))
            out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{f' Calendar — {clock_str} '.ljust(pop_w)}{ANSI.RESET}")
            out.append(ANSI.move_to(3, pop_x))
            date_line = f" {time.strftime('%A, %Y-%m-%d')} "[:pop_w].ljust(pop_w)
            out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{date_line}{ANSI.RESET}")
            if 4 < dock_row:
                out.append(ANSI.move_to(4, pop_x))
                orage_btn = "[Open Orage]"
                cls_btn = "[Close]"
                base_s = f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}"
                out.append(f"{base_s} ")
                self.layout.add(
                    "clock:orage", orage_btn, "launch_app",
                    pop_x + 1, 4, pop_x + len(orage_btn), 4,
                    layer=LAYER_MODAL + 1, payload={"exec": "orage"},
                )
                out.append(self._style_button(orage_btn, "clock:orage", base_s))
                out.append(" ")
                cx = pop_x + 1 + len(orage_btn) + 1
                self.layout.add(
                    "clock:close", cls_btn, "dismiss_modal",
                    cx, 4, cx + len(cls_btn) - 1, 4, layer=LAYER_MODAL + 1,
                )
                out.append(self._style_button(cls_btn, "clock:close", base_s))
                used = 1 + len(orage_btn) + 1 + len(cls_btn)
                if used < pop_w:
                    out.append(" " * (pop_w - used))
                out.append(ANSI.RESET)

        # ------------------------------------------------------------------
        # Status / Notification feedback row (rows - 2)
        # ------------------------------------------------------------------
        if self.status_message and toast_row < dock_row:
            out.append(ANSI.move_to(toast_row, 1))
            msg = f" {self.status_message} "[:cols].ljust(cols)
            out.append(f"{ANSI.BG_YELLOW}{ANSI.BLACK}{msg}{ANSI.RESET}")

        # ------------------------------------------------------------------
        # Bottom Dock Launcher Bar (rows - 1) — centered with exact 1-based bounds
        # ------------------------------------------------------------------
        visible_dock: list[tuple[int, str, str, str]] = []
        total_dock_w = 0
        for idx, (reg_id, short_lbl, cmd) in enumerate(self.dock_items):
            btn_text = f"[{short_lbl}]"
            sep = 1 if visible_dock else 0
            if total_dock_w + sep + len(btn_text) > cols - 2:
                break
            visible_dock.append((idx, reg_id, btn_text, cmd))
            total_dock_w += sep + len(btn_text)

        dock_start = max(1, (cols - total_dock_w) // 2 + 1)
        dock_base = f"{ANSI.BG_BLACK}{ANSI.BRIGHT_CYAN}"
        out.append(ANSI.move_to(dock_row, 1))
        out.append(f"{dock_base}{' ' * max(0, dock_start - 1)}")
        dcol = dock_start
        for pos, (idx, reg_id, btn_text, cmd) in enumerate(visible_dock):
            if pos > 0:
                out.append(" ")
                dcol += 1
            x1 = dcol
            x2 = dcol + len(btn_text) - 1
            self.layout.add(
                reg_id,
                btn_text,
                "launch_app",
                x1,
                dock_row,
                x2,
                dock_row,
                layer=LAYER_DOCK,
                payload={"exec": cmd},
            )
            out.append(self._style_button(btn_text, reg_id, dock_base, active=(self.dock_focused and idx == self.dock_idx)))
            dcol += len(btn_text)
        if dcol <= cols:
            out.append(" " * (cols - dcol + 1))
        out.append(ANSI.RESET)

        # ------------------------------------------------------------------
        # Footer keyhints (row = rows)
        # ------------------------------------------------------------------
        out.append(ANSI.move_to(rows, 1))
        footer = " Click Panel/Dock | [m] Menu  [d] Dock  [t] Term  [f] Files  [s] Store  [Tab] Next Win  [w] WS  [x] Close  [q] Quit "
        out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{footer[:cols].ljust(cols)}{ANSI.RESET}")
        return "".join(out)

    def handle_click(self, x: int, y: int, cols: int | None = None, rows: int | None = None) -> dict[str, Any]:
        """Hit-test 1-based coordinate (x, y) and dispatch the button action callback."""
        if (cols is not None and rows is not None) and (
            not self.layout.regions or cols != self.layout.cols or rows != self.layout.rows
        ):
            self.render(cols, rows)

        region = self.layout.hit_test(x, y)
        if region is None:
            self.pressed_id = None
            res = {"handled": False, "action": None, "x": x, "y": y, "message": ""}
            self.last_click_result = res
            return res

        self.pressed_id = region.id
        res = self.session.handle_click(
            x,
            y,
            target={
                "id": region.id,
                "label": region.label,
                "action": region.action,
                "payload": region.payload,
            },
        )
        action = res.get("action")
        if action == "toggle_menu":
            self.menu_open = not self.menu_open
            self.tray_open = False
            self.clock_open = False
            self.status_message = ""
        elif action == "toggle_tray":
            self.tray_open = not self.tray_open
            self.menu_open = False
            self.clock_open = False
        elif action == "toggle_clock":
            self.clock_open = not self.clock_open
            self.menu_open = False
            self.tray_open = False
        elif action == "dismiss_modal":
            self.menu_open = False
            self.tray_open = False
            self.clock_open = False
        else:
            # Close open popups after executing a menu/modal/dock action
            if region.id.startswith(("menu:", "clock:", "dock:", "panel:ws:", "task:")):
                self.menu_open = False
                self.tray_open = False
                self.clock_open = False
            if res.get("message"):
                self.status_message = str(res["message"])

        self.last_click_result = res
        return res

    def handle_mouse_event(self, ev: MouseEvent, cols: int, rows: int) -> dict[str, Any]:
        """Process a parsed ANSI MouseEvent (triggers callbacks on left BUTTON_PRESS)."""
        if ev.kind == "BUTTON_PRESS" and ev.button == 0:
            return self.handle_click(ev.x, ev.y, cols, rows)
        if ev.kind == "BUTTON_RELEASE":
            self.pressed_id = None
            return {"handled": False, "action": "release", "x": ev.x, "y": ev.y, "message": ""}
        if ev.kind in ("SCROLL_UP", "SCROLL_DOWN") and self.menu_open and self.menu_items:
            delta = -1 if ev.kind == "SCROLL_UP" else 1
            self.menu_idx = (self.menu_idx + delta) % len(self.menu_items)
            return {"handled": True, "action": "menu_scroll", "x": ev.x, "y": ev.y, "message": ""}
        return {"handled": False, "action": None, "x": ev.x, "y": ev.y, "message": ""}

    def handle_key(self, key: str, cols: int, rows: int) -> bool:
        """Handle a keypress or ANSI mouse sequence. Returns True if a mouse press needs flash refresh."""
        ev = parse_mouse_event(key)
        if ev is not None:
            res = self.handle_mouse_event(ev, cols, rows)
            return bool(res.get("handled") and ev.kind == "BUTTON_PRESS")

        self.pressed_id = None
        if self.menu_open:
            if key in ("ESC", "m"):
                self.menu_open = False
            elif key == "UP":
                self.menu_idx = (self.menu_idx - 1) % len(self.menu_items)
            elif key == "DOWN":
                self.menu_idx = (self.menu_idx + 1) % len(self.menu_items)
            elif key == "ENTER":
                label, cmd = self.menu_items[self.menu_idx]
                self.menu_open = False
                if cmd == "__logout__":
                    self.session.active = False
                    self.session.exit_action = "logout"
                else:
                    res = self.session.handle_click(
                        0, 0, target={"id": f"menu:{cmd}", "label": label, "action": "launch_app", "payload": {"exec": cmd}}
                    )
                    if res.get("message"):
                        self.status_message = str(res["message"])
            return False

        if self.tray_open or self.clock_open:
            if key == "ESC":
                self.tray_open = False
                self.clock_open = False
                return False

        if self.dock_focused:
            if key in ("ESC", "d"):
                self.dock_focused = False
                return False
            if key in ("LEFT", "SHIFT_TAB"):
                self.dock_idx = (self.dock_idx - 1) % len(self.dock_items)
                return False
            if key in ("RIGHT", "TAB"):
                self.dock_idx = (self.dock_idx + 1) % len(self.dock_items)
                return False
            if key == "ENTER":
                reg_id, short_lbl, cmd = self.dock_items[self.dock_idx]
                self.dock_focused = False
                res = self.session.handle_click(
                    0, 0, target={"id": reg_id, "label": short_lbl, "action": "launch_app", "payload": {"exec": cmd}}
                )
                if res.get("message"):
                    self.status_message = str(res["message"])
                return False

        snap = self.session.xfconf.get_snapshot()
        ws_count = snap["xfwm4"]["workspaceCount"]
        focused = self.session.wm.get(self.session.wm.focused_id) if self.session.wm.focused_id else None

        if key in ("q", "CTRL_D"):
            self.session.active = False
            self.session.exit_action = "logout"
        elif key == "m":
            self.menu_open = True
            self.tray_open = False
            self.clock_open = False
        elif key == "d":
            self.dock_focused = True
        elif key == "t":
            res = self.session.handle_click(0, 0, target={"id": "key:t", "label": "Terminal", "action": "launch_app", "payload": {"exec": "xfce4-terminal"}})
            self.status_message = str(res.get("message", ""))
        elif key == "f":
            res = self.session.handle_click(0, 0, target={"id": "key:f", "label": "Thunar", "action": "launch_app", "payload": {"exec": "thunar"}})
            self.status_message = str(res.get("message", ""))
        elif key == "s":
            res = self.session.handle_click(0, 0, target={"id": "key:s", "label": "Shelly", "action": "launch_app", "payload": {"exec": "shelly"}})
            self.status_message = str(res.get("message", ""))
        elif key == "TAB":
            self.session.wm.cycle_alt_tab()
        elif key == "SHIFT_TAB":
            self.session.wm.cycle_alt_tab(reverse=True)
        elif key == "w":
            self.session.wm.switch_workspace((self.session.wm.active_workspace + 1) % ws_count)
        elif key == "x" and focused:
            self.session.wm.close(focused.id)
        elif key == "ESC":
            self.status_message = ""
        return False


def run_xfce_tui(session: DesktopSession) -> str:
    """Interactive terminal TUI loop for XFCE Desktop when running without Web GUI bridge."""
    if not is_interactive_tty():
        sys.stdout.write("X.Org X Server 21.1.14 (ArchOS Simulation)\nXFCE4 desktop initialized (non-interactive TTY).\n")
        return "logout"

    controller = XfceTuiController(session)
    resized = False
    prev_sigwinch = None
    has_sigwinch = hasattr(signal, "SIGWINCH")

    def _on_sigwinch(_signum: int, _frame: Any) -> None:
        nonlocal resized
        resized = True

    if has_sigwinch:
        try:
            prev_sigwinch = signal.getsignal(signal.SIGWINCH)
            signal.signal(signal.SIGWINCH, _on_sigwinch)
        except Exception:
            prev_sigwinch = None

    with raw_terminal_mode():
        sys.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR + ANSI.MOUSE_ON)
        sys.stdout.flush()
        try:
            while session.active:
                resized = False
                cols, rows = get_terminal_size()
                sys.stdout.write(controller.render(cols, rows))
                sys.stdout.flush()

                key = read_key(timeout=0.3)
                if key is None:
                    continue
                if resized:
                    cols, rows = get_terminal_size()
                    controller.render(cols, rows)

                flash = controller.handle_key(key, cols, rows)
                if flash and session.active:
                    # Render brief visual press highlight before clearing pressed state
                    sys.stdout.write(controller.render(cols, rows))
                    sys.stdout.flush()
                    time.sleep(0.05)
                    controller.pressed_id = None
        finally:
            sys.stdout.write(ANSI.MOUSE_OFF + ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            sys.stdout.flush()
            if has_sigwinch and prev_sigwinch is not None:
                try:
                    signal.signal(signal.SIGWINCH, prev_sigwinch)
                except Exception:
                    pass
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
