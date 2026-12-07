"""XFWM4 window manager simulation supporting workspaces, stacking, snapping, and Alt+Tab."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class WindowState:
    id: str
    app_id: str
    title: str
    icon: str
    x: int = 80
    y: int = 56
    width: int = 760
    height: int = 500
    workspace: int = 0
    minimized: bool = False
    maximized: bool = False
    shaded: bool = False
    snap: str = "none"  # none | left | right | top
    z_index: int = 1
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, focused: bool) -> dict[str, Any]:
        return {
            "id": self.id,
            "appId": self.app_id,
            "title": self.title,
            "icon": self.icon,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "workspace": self.workspace,
            "minimized": self.minimized,
            "maximized": self.maximized,
            "shaded": self.shaded,
            "snap": self.snap,
            "zIndex": self.z_index,
            "focused": focused,
            "data": self.data,
        }


class Xfwm4WindowManager:
    """XFWM4 window manager managing window lifecycle, workspaces, focus, and geometry."""

    def __init__(self, workspace_count: int = 4) -> None:
        self.workspace_count = max(1, min(8, workspace_count))
        self.active_workspace = 0
        self.windows: list[WindowState] = []
        self.focused_id: str | None = None
        self._next_id = 1
        self._top_z = 10

    def set_workspace_count(self, count: int) -> None:
        self.workspace_count = max(1, min(8, count))
        if self.active_workspace >= self.workspace_count:
            self.active_workspace = self.workspace_count - 1
        for w in self.windows:
            if w.workspace >= self.workspace_count:
                w.workspace = self.workspace_count - 1

    def _rebalance_z(self) -> None:
        ordered = sorted(self.windows, key=lambda w: (w.z_index, w.id))
        for idx, win in enumerate(ordered):
            win.z_index = 10 + idx
        self._top_z = 10 + len(ordered)

    def open_window(
        self,
        app_id: str,
        title: str,
        icon: str = "application-x-executable",
        width: int = 780,
        height: int = 500,
        data: dict[str, Any] | None = None,
    ) -> WindowState:
        win_id = f"win-{self._next_id}"
        self._next_id += 1
        self._top_z += 1
        cascade = ((len(self.windows) % 6) * 28)
        win = WindowState(
            id=win_id,
            app_id=app_id,
            title=title,
            icon=icon,
            x=72 + cascade,
            y=52 + cascade,
            width=width,
            height=height,
            workspace=self.active_workspace,
            z_index=self._top_z,
            data=data or {},
        )
        self.windows.append(win)
        self.focused_id = win.id
        self._rebalance_z()
        return win

    def get(self, win_id: str) -> WindowState | None:
        for w in self.windows:
            if w.id == win_id:
                return w
        return None

    def focus(self, win_id: str) -> None:
        win = self.get(win_id)
        if not win:
            return
        if win.workspace != self.active_workspace:
            self.active_workspace = win.workspace
        win.minimized = False
        self._top_z += 1
        win.z_index = self._top_z
        self.focused_id = win.id
        self._rebalance_z()

    def close(self, win_id: str) -> bool:
        before = len(self.windows)
        self.windows = [w for w in self.windows if w.id != win_id]
        if self.focused_id == win_id:
            visible = [w for w in self.windows if w.workspace == self.active_workspace and not w.minimized]
            visible.sort(key=lambda w: w.z_index, reverse=True)
            self.focused_id = visible[0].id if visible else None
        return len(self.windows) != before

    def minimize(self, win_id: str) -> None:
        win = self.get(win_id)
        if not win:
            return
        win.minimized = True
        if self.focused_id == win_id:
            visible = [w for w in self.windows if w.workspace == self.active_workspace and not w.minimized]
            visible.sort(key=lambda w: w.z_index, reverse=True)
            self.focused_id = visible[0].id if visible else None

    def toggle_minimize_or_focus(self, win_id: str) -> None:
        win = self.get(win_id)
        if not win:
            return
        if win.minimized:
            self.focus(win_id)
        elif self.focused_id == win_id:
            self.minimize(win_id)
        else:
            self.focus(win_id)

    def toggle_maximize(self, win_id: str) -> None:
        win = self.get(win_id)
        if not win:
            return
        win.maximized = not win.maximized
        win.snap = "top" if win.maximized else "none"
        self.focus(win_id)

    def toggle_shade(self, win_id: str) -> None:
        win = self.get(win_id)
        if not win:
            return
        win.shaded = not win.shaded
        self.focus(win_id)

    def move(self, win_id: str, x: int, y: int) -> None:
        win = self.get(win_id)
        if not win:
            return
        win.x = max(-win.width + 80, x)
        win.y = max(0, y)
        if win.maximized or win.snap != "none":
            win.maximized = False
            win.snap = "none"

    def resize(
        self,
        win_id: str,
        width: int,
        height: int,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        win = self.get(win_id)
        if not win:
            return
        win.width = max(320, width)
        win.height = max(220, height)
        if x is not None:
            win.x = max(-win.width + 80, x)
        if y is not None:
            win.y = max(0, y)
        win.maximized = False
        win.snap = "none"

    def snap_window(self, win_id: str, side: str, screen_w: int = 1280, screen_h: int = 720) -> None:
        win = self.get(win_id)
        if not win:
            return
        if side == "left":
            win.maximized = False
            win.snap = "left"
            win.x = 0
            win.y = 0
            win.width = max(360, screen_w // 2)
            win.height = max(300, screen_h)
        elif side == "right":
            win.maximized = False
            win.snap = "right"
            win.x = screen_w // 2
            win.y = 0
            win.width = max(360, screen_w // 2)
            win.height = max(300, screen_h)
        elif side == "top":
            win.maximized = True
            win.snap = "top"
        else:
            win.maximized = False
            win.snap = "none"
        self.focus(win_id)

    def switch_workspace(self, idx: int) -> None:
        if 0 <= idx < self.workspace_count:
            self.active_workspace = idx
            visible = [w for w in self.windows if w.workspace == idx and not w.minimized]
            visible.sort(key=lambda w: w.z_index, reverse=True)
            self.focused_id = visible[0].id if visible else None

    def move_to_workspace(self, win_id: str, idx: int) -> None:
        win = self.get(win_id)
        if win and 0 <= idx < self.workspace_count:
            win.workspace = idx
            if self.focused_id == win_id and idx != self.active_workspace:
                visible = [w for w in self.windows if w.workspace == self.active_workspace and not w.minimized]
                visible.sort(key=lambda w: w.z_index, reverse=True)
                self.focused_id = visible[0].id if visible else None

    def cycle_alt_tab(self, reverse: bool = False) -> WindowState | None:
        candidates = [w for w in self.windows if w.workspace == self.active_workspace]
        if not candidates:
            candidates = list(self.windows)
        if not candidates:
            return None
        candidates.sort(key=lambda w: w.z_index, reverse=True)
        if len(candidates) == 1:
            self.focus(candidates[0].id)
            return candidates[0]
        cur_idx = 0
        for i, w in enumerate(candidates):
            if w.id == self.focused_id:
                cur_idx = i
                break
        nxt_idx = (cur_idx - 1 if reverse else cur_idx + 1) % len(candidates)
        nxt = candidates[nxt_idx]
        self.focus(nxt.id)
        return nxt

    def serialize(self) -> dict[str, Any]:
        return {
            "activeWorkspace": self.active_workspace,
            "workspaceCount": self.workspace_count,
            "focusedId": self.focused_id,
            "windows": [w.to_dict(w.id == self.focused_id) for w in self.windows],
        }
