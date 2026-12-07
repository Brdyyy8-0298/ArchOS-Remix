"""XFCE4 Desktop Session manager integrating XFWM4, Panel, XFDesktop, Applications, and Shelly."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from archos.applications.archinstall import ArchInstallerController
from archos.applications.shelly import ShellyController
from archos.desktop.apps import (
    build_mousepad_data,
    build_orage_data,
    build_parole_data,
    build_ristretto_data,
    build_taskmanager_data,
    build_terminal_data,
    build_thunar_data,
    handle_app_action,
    refresh_thunar_data,
)
from archos.desktop.wm import WindowState, Xfwm4WindowManager
from archos.desktop.xfconf import DEFAULT_PANEL_PLUGINS, XfceConfigStore
from archos.filesystem.paths import basename

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel


XFCE_CATEGORY_MAP = {
    "Settings": "Settings",
    "DesktopSettings": "Settings",
    "HardwareSettings": "Settings",
    "System": "System",
    "FileManager": "System",
    "TerminalEmulator": "System",
    "PackageManager": "System",
    "Monitor": "System",
    "Development": "Development",
    "TextEditor": "Accessories",
    "Utility": "Accessories",
    "Accessories": "Accessories",
    "Graphics": "Graphics",
    "2DGraphics": "Graphics",
    "3DGraphics": "Graphics",
    "VectorGraphics": "Graphics",
    "Viewer": "Graphics",
    "Network": "Internet",
    "WebBrowser": "Internet",
    "Email": "Internet",
    "AudioVideo": "Multimedia",
    "Audio": "Multimedia",
    "Video": "Multimedia",
    "Player": "Multimedia",
    "Recorder": "Multimedia",
    "Office": "Office",
    "Calendar": "Office",
    "Game": "Games",
}


def parse_desktop_file(content: str, filename: str) -> dict[str, Any] | None:
    """Parse an XDG .desktop entry from VFS."""
    in_entry = False
    fields: dict[str, str] = {}
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
            continue
        if in_entry and "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v.strip()

    if not fields.get("Name") or not fields.get("Exec"):
        return None
    cats_raw = [c for c in fields.get("Categories", "Utility;").split(";") if c]
    menu_cat = "Accessories"
    for c in cats_raw:
        if c in XFCE_CATEGORY_MAP:
            menu_cat = XFCE_CATEGORY_MAP[c]
            break

    exec_cmd = fields["Exec"].split()[0]
    return {
        "id": filename[:-8] if filename.endswith(".desktop") else filename,
        "name": fields["Name"],
        "genericName": fields.get("GenericName", ""),
        "comment": fields.get("Comment", ""),
        "exec": fields["Exec"],
        "bin": exec_cmd,
        "icon": fields.get("Icon", "application-x-executable"),
        "category": menu_cat,
        "terminal": fields.get("Terminal", "false").lower() == "true",
    }


def parse_xinitrc(content: str) -> tuple[dict[str, str], str]:
    """Parse ~/.xinitrc for exported env vars and target session command."""
    env_updates: dict[str, str] = {}
    target_cmd = "startxfce4"
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and "=" in line:
            kv = line[7:].strip()
            k, v = kv.split("=", 1)
            env_updates[k.strip()] = v.strip().strip("\"'")
            continue
        if line.startswith("exec "):
            target_cmd = line[5:].strip()
        elif not any(line.startswith(kw) for kw in ("if ", "fi", "else", "then", ". ")):
            target_cmd = line
    return env_updates, target_cmd


class DesktopSession:
    """Cohesive XFCE4 Desktop Session controller tied directly to ArchOSKernel."""

    def __init__(self, kernel: ArchOSKernel) -> None:
        self.kernel = kernel
        user = kernel.users.current_user
        gids = kernel.users.get_user_gids(user.username)
        self.xfconf = XfceConfigStore(kernel.vfs, user.home, user.uid, user.gid, gids)
        self.xfconf.ensure_initialized()

        ws_count = int(self.xfconf.get_property("xfwm4", "/general/workspace_count", 4))
        self.wm = Xfwm4WindowManager(workspace_count=ws_count)
        self.shelly = ShellyController(kernel)
        self.installer = ArchInstallerController(kernel)

        self.active = True
        self.logout_prompt = False
        self.exit_action: str | None = None  # "logout" | "reboot" | "shutdown"
        self.notifications: list[dict[str, str]] = []
        self.desktop_icons: list[dict[str, Any]] = []
        self.refresh_desktop_icons()

    def notify(self, title: str, body: str) -> None:
        self.notifications.append(
            {
                "id": f"n-{int(time.time() * 1000)}",
                "title": title,
                "body": body,
                "time": time.strftime("%H:%M"),
            }
        )
        self.notifications = self.notifications[-8:]

    def scan_applications(self) -> list[dict[str, Any]]:
        """Discover installed applications dynamically from /usr/share/applications/."""
        app_dir = "/usr/share/applications"
        apps: list[dict[str, Any]] = []
        if not self.kernel.vfs.isdir(app_dir):
            return apps
        user = self.kernel.users.current_user
        gids = self.kernel.users.get_user_gids(user.username)
        for fname in sorted(self.kernel.vfs.listdir(app_dir, uid=user.uid, gids=gids)):
            if fname.startswith(".") or not fname.endswith(".desktop"):
                continue
            fpath = f"{app_dir}/{fname}"
            try:
                raw = self.kernel.vfs.read_file(fpath, uid=user.uid, gids=gids)
                parsed = parse_desktop_file(raw, fname)
                if parsed:
                    apps.append(parsed)
            except Exception:
                continue
        return apps

    def refresh_desktop_icons(self) -> None:
        user = self.kernel.users.current_user
        gids = self.kernel.users.get_user_gids(user.username)
        vfs = self.kernel.vfs
        snap = self.xfconf.get_snapshot()["desktop"]
        icons: list[dict[str, Any]] = []

        if snap["showHome"]:
            icons.append({"id": "home", "name": "Home", "path": user.home, "kind": "home"})
        if snap["showFilesystem"]:
            icons.append({"id": "filesystem", "name": "File System", "path": "/", "kind": "filesystem"})
        if snap["showTrash"]:
            trash_dir = f"{user.home}/.local/share/Trash/files"
            trash_count = 0
            if vfs.isdir(trash_dir):
                try:
                    trash_count = len(vfs.listdir(trash_dir, uid=user.uid, gids=gids))
                except Exception:
                    pass
            icons.append(
                {
                    "id": "trash",
                    "name": f"Trash ({trash_count})" if trash_count else "Trash",
                    "path": trash_dir,
                    "kind": "trash",
                }
            )
        icons.append(
            {
                "id": "installer",
                "name": "ArchOS Installer",
                "path": "/usr/share/applications/archinstall.desktop",
                "kind": "installer",
            }
        )

        desktop_dir = f"{user.home}/Desktop"
        if snap["showDesktopFiles"] and vfs.isdir(desktop_dir):
            try:
                for fname in sorted(vfs.listdir(desktop_dir, uid=user.uid, gids=gids)):
                    if fname.startswith("."):
                        continue
                    fpath = f"{desktop_dir}/{fname}"
                    is_dir = vfs.isdir(fpath)
                    icons.append(
                        {
                            "id": f"file:{fpath}",
                            "name": fname,
                            "path": fpath,
                            "kind": "folder" if is_dir else "file",
                        }
                    )
            except Exception:
                pass
        self.desktop_icons = icons

    def _is_command_installed(self, cmd: str) -> bool:
        return self.kernel.vfs.isfile(f"/usr/bin/{cmd}")

    def _notify_missing_package(self, cmd: str, pkg_hint: str | None = None) -> None:
        pkg = pkg_hint or cmd
        self.notify(
            "Package Missing",
            f"'{cmd}' is not installed. Run: sudo pacman -S {pkg}",
        )

    def launch_app(self, exec_or_id: str, args: list[str] | None = None) -> WindowState | None:
        """Launch an installed XFCE / desktop / Shelly application window."""
        args = args or []
        parts = exec_or_id.strip().split()
        if not parts:
            return None
        cmd = parts[0]
        extra_args = parts[1:] + args

        # Map settings subcommands to single settings hub window with target tab
        settings_tabs = {
            "xfce4-settings-manager": "overview",
            "xfce4-appearance-settings": "appearance",
            "xfwm4-settings": "xfwm4",
            "xfwm4-tweaks-settings": "xfwm4",
            "xfdesktop-settings": "desktop",
            "xfce4-keyboard-settings": "keyboard",
            "xfce4-mouse-settings": "overview",
            "xfce4-session-settings": "session",
        }
        if cmd == "xfce4-panel" and "--preferences" in extra_args:
            settings_tabs["xfce4-panel"] = "panel"

        if cmd == "xfce4-session-logout":
            self.logout_prompt = True
            return None

        if cmd in settings_tabs:
            if not self._is_command_installed(cmd):
                self.notify("Launch Failed", f"'{cmd}' is not installed.")
                return None
            tab = settings_tabs[cmd]
            for w in self.wm.windows:
                if w.app_id == "xfce4-settings":
                    w.data["tab"] = tab
                    w.data["snapshot"] = self.xfconf.get_snapshot()
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="xfce4-settings",
                title="Settings",
                icon="preferences-desktop",
                width=780,
                height=520,
                data={"tab": tab, "snapshot": self.xfconf.get_snapshot()},
            )

        if cmd == "xfce4-power-manager-settings" or cmd == "xfce4-power-manager":
            if not self._is_command_installed("xfce4-power-manager"):
                self._notify_missing_package("xfce4-power-manager")
                return None
            for w in self.wm.windows:
                if w.app_id == "xfce4-power-manager":
                    w.data["power"] = self.xfconf.get_snapshot()["power"]
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="xfce4-power-manager",
                title="Power Manager",
                icon="xfce4-power-manager-settings",
                width=580,
                height=420,
                data={"power": self.xfconf.get_snapshot()["power"]},
            )

        if cmd == "thunar":
            if not self._is_command_installed("thunar"):
                self._notify_missing_package("thunar")
                return None
            target = extra_args[0] if extra_args else None
            data = build_thunar_data(self, target)
            title_name = data["path"].rsplit("/", 1)[-1] or "/"
            return self.wm.open_window(
                app_id="thunar",
                title=f"{title_name} - File Manager",
                icon="system-file-manager",
                width=820,
                height=510,
                data=data,
            )

        if cmd == "mousepad":
            if not self._is_command_installed("mousepad"):
                self._notify_missing_package("mousepad")
                return None
            target = extra_args[0] if extra_args else None
            data = build_mousepad_data(self, target)
            fname = data["path"].rsplit("/", 1)[-1] if data["path"] else "Untitled"
            return self.wm.open_window(
                app_id="mousepad",
                title=f"{fname} - Mousepad",
                icon="accessories-text-editor",
                width=720,
                height=480,
                data=data,
            )

        if cmd == "xfce4-terminal":
            if not self._is_command_installed("xfce4-terminal"):
                self._notify_missing_package("xfce4-terminal")
                return None
            cwd = None
            for a in extra_args:
                if a.startswith("--working-directory="):
                    cwd = a.split("=", 1)[1]
                elif not a.startswith("-"):
                    cwd = a
            return self.wm.open_window(
                app_id="xfce4-terminal",
                title=f"Terminal - {self.kernel.users.current_username}@{self.kernel.config.get_hostname()}",
                icon="utilities-terminal",
                width=740,
                height=450,
                data=build_terminal_data(self, cwd),
            )

        if cmd in ("xfce4-appfinder", "xfrun4"):
            if not self._is_command_installed(cmd):
                self._notify_missing_package(cmd, "xfce4-appfinder")
                return None
            for w in self.wm.windows:
                if w.app_id == "xfce4-appfinder":
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="xfce4-appfinder",
                title="Application Finder",
                icon="system-search",
                width=520,
                height=420,
                data={"query": ""},
            )

        if cmd == "xfce4-taskmanager":
            if not self._is_command_installed("xfce4-taskmanager"):
                self._notify_missing_package("xfce4-taskmanager")
                return None
            for w in self.wm.windows:
                if w.app_id == "xfce4-taskmanager":
                    w.data = build_taskmanager_data(self)
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="xfce4-taskmanager",
                title="Task Manager",
                icon="utilities-system-monitor",
                width=740,
                height=460,
                data=build_taskmanager_data(self),
            )

        if cmd == "ristretto":
            if not self._is_command_installed("ristretto"):
                self._notify_missing_package("ristretto")
                return None
            target = extra_args[0] if extra_args else None
            return self.wm.open_window(
                app_id="ristretto",
                title="Ristretto Image Viewer",
                icon="image-x-generic",
                width=760,
                height=520,
                data=build_ristretto_data(self, target),
            )

        if cmd == "parole":
            if not self._is_command_installed("parole"):
                self._notify_missing_package("parole")
                return None
            target = extra_args[0] if extra_args else None
            return self.wm.open_window(
                app_id="parole",
                title="Parole Media Player",
                icon="multimedia-player",
                width=640,
                height=420,
                data=build_parole_data(target),
            )

        if cmd == "orage":
            if not self._is_command_installed("orage"):
                self._notify_missing_package("orage")
                return None
            for w in self.wm.windows:
                if w.app_id == "orage":
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="orage",
                title="Orage Calendar",
                icon="x-office-calendar",
                width=620,
                height=440,
                data=build_orage_data(self),
            )

        if cmd == "xfce4-screenshooter":
            if not self._is_command_installed("xfce4-screenshooter"):
                self._notify_missing_package("xfce4-screenshooter")
                return None
            return self.wm.open_window(
                app_id="xfce4-screenshooter",
                title="Screenshot",
                icon="applets-screenshooter",
                width=420,
                height=260,
                data={"mode": "fullscreen", "lastSaved": ""},
            )

        if cmd == "shelly":
            if not self._is_command_installed("shelly"):
                self._notify_missing_package("shelly")
                return None
            for w in self.wm.windows:
                if w.app_id == "shelly":
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="shelly",
                title="Shelly — Software Center",
                icon="system-software-install",
                width=960,
                height=600,
                data={},
            )

        if cmd == "archinstall":
            for w in self.wm.windows:
                if w.app_id == "archinstall":
                    self.wm.focus(w.id)
                    return w
            return self.wm.open_window(
                app_id="archinstall",
                title="ArchOS Installer — archinstall",
                icon="utilities-terminal",
                width=980,
                height=620,
                data={},
            )

        # Installed generic desktop or terminal packages (e.g., firefox, gimp, htop, neovim)
        if not self._is_command_installed(cmd):
            self.notify("Command Not Found", f"'{cmd}' is not installed in /usr/bin.")
            return None

        app_entry = next((a for a in self.scan_applications() if a["bin"] == cmd), None)
        if app_entry and app_entry.get("terminal"):
            win = self.launch_app("xfce4-terminal")
            if win:
                handle_app_action(self, win, "runCommand", {"command": cmd})
            return win

        return self.wm.open_window(
            app_id="generic-app",
            title=app_entry["name"] if app_entry else cmd,
            icon=app_entry["icon"] if app_entry else "application-x-executable",
            width=740,
            height=480,
            data={
                "bin": cmd,
                "name": app_entry["name"] if app_entry else cmd,
                "comment": app_entry["comment"] if app_entry else f"Running {cmd}",
                "status": f"Simulated graphical session for /usr/bin/{cmd}",
            },
        )

    def handle_click(
        self,
        x: int,
        y: int,
        target: dict[str, Any] | None = None,
        regions: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Resolve and dispatch a 1-based terminal mouse click on a panel, dock, modal, or desktop widget."""
        resolved: dict[str, Any] | None = target
        if resolved is None and regions:
            best = None
            best_layer = -10**9
            for reg in regions:
                contains_fn = getattr(reg, "contains", None)
                if callable(contains_fn):
                    hit = bool(contains_fn(x, y))
                    layer = int(getattr(reg, "layer", 0))
                    cand = {
                        "id": getattr(reg, "id", ""),
                        "label": getattr(reg, "label", ""),
                        "action": getattr(reg, "action", ""),
                        "payload": getattr(reg, "payload", {}) or {},
                    }
                elif isinstance(reg, dict):
                    x1 = int(reg.get("x1", 0))
                    y1 = int(reg.get("y1", 0))
                    x2 = int(reg.get("x2", -1))
                    y2 = int(reg.get("y2", -1))
                    hit = x1 <= x <= x2 and y1 <= y <= y2
                    layer = int(reg.get("layer", 0))
                    cand = reg
                else:
                    continue
                if hit and layer >= best_layer:
                    best = cand
                    best_layer = layer
            resolved = best

        if not resolved:
            return {"handled": False, "action": None, "x": x, "y": y, "message": ""}

        action = str(resolved.get("action", "")).strip()
        payload = resolved.get("payload") or {}
        label = str(resolved.get("label", action or "button"))
        region_id = str(resolved.get("id", ""))
        result: dict[str, Any] = {
            "handled": True,
            "id": region_id,
            "label": label,
            "action": action,
            "x": x,
            "y": y,
            "message": "",
        }

        if action in ("toggle_menu", "toggle_tray", "toggle_clock", "dismiss_modal"):
            return result

        if action == "launch_app":
            cmd = str(payload.get("exec", "")).strip()
            args = payload.get("args")
            before_notes = len(self.notifications)
            win = self.launch_app(cmd, args) if cmd else None
            if win is not None:
                result["winId"] = win.id
                result["message"] = f"Launched {win.title}"
            elif self.logout_prompt and cmd == "xfce4-session-logout":
                result["message"] = "Logout requested"
            else:
                if len(self.notifications) == before_notes:
                    self.notify("Launch Unavailable", f"'{cmd or label}' is not installed or has no handler.")
                latest = self.notifications[-1] if self.notifications else None
                result["message"] = latest["body"] if latest else f"Unable to launch {label}"
                result["missing"] = True
        elif action == "toggle_task":
            win_id = str(payload.get("winId", ""))
            self.wm.toggle_minimize_or_focus(win_id)
            win = self.wm.get(win_id)
            if win:
                result["message"] = f"{'Minimized' if win.minimized else 'Focused'} {win.title}"
        elif action == "focus_window":
            win_id = str(payload.get("winId", ""))
            self.wm.focus(win_id)
        elif action == "minimize_window":
            win_id = str(payload.get("winId", ""))
            self.wm.minimize(win_id)
            result["message"] = "Window minimized"
        elif action == "close_window":
            win_id = str(payload.get("winId", ""))
            self.wm.close(win_id)
            result["message"] = "Window closed"
        elif action == "switch_workspace":
            ws_idx = int(payload.get("workspace", 0))
            self.wm.switch_workspace(ws_idx)
            result["message"] = f"Workspace {self.wm.active_workspace + 1}"
        elif action == "open_desktop_icon":
            self.dispatch_event({"type": "desktop.openIcon", "payload": payload})
            result["message"] = f"Opened {payload.get('name', label)}"
            return result
        elif action == "clear_notifications":
            self.notifications.clear()
            result["message"] = "Notifications cleared"
        elif action == "logout":
            self.active = False
            self.exit_action = "logout"
            result["message"] = "Logging out..."
            return result
        elif action == "window_body":
            win_id = str(payload.get("winId", ""))
            if win_id:
                self.wm.focus(win_id)
        else:
            self.notify("Action Unavailable", f"No handler registered for '{label}' ({action or 'unmapped'}).")
            result["message"] = f"Action unavailable: {label}"
            result["unmapped"] = True

        if self.active:
            self.sync_all()
        return result

    def dispatch_event(self, event: dict[str, Any]) -> None:
        """Process a desktop/WM/app/shelly event from TUI or Web GUI."""
        etype = str(event.get("type", ""))
        payload = event.get("payload") or {}

        # Window Manager actions
        if etype == "wm.focus":
            self.wm.focus(str(payload.get("winId", "")))
        elif etype == "wm.close":
            self.wm.close(str(payload.get("winId", "")))
        elif etype == "wm.minimize":
            self.wm.minimize(str(payload.get("winId", "")))
        elif etype == "wm.toggleTask":
            self.wm.toggle_minimize_or_focus(str(payload.get("winId", "")))
        elif etype == "wm.maximize":
            self.wm.toggle_maximize(str(payload.get("winId", "")))
        elif etype == "wm.shade":
            self.wm.toggle_shade(str(payload.get("winId", "")))
        elif etype == "wm.move":
            self.wm.move(str(payload.get("winId", "")), int(payload.get("x", 0)), int(payload.get("y", 0)))
        elif etype == "wm.resize":
            rx = int(payload["x"]) if payload.get("x") is not None else None
            ry = int(payload["y"]) if payload.get("y") is not None else None
            self.wm.resize(
                str(payload.get("winId", "")),
                int(payload.get("width", 640)),
                int(payload.get("height", 420)),
                x=rx,
                y=ry,
            )
        elif etype == "wm.snap":
            self.wm.snap_window(
                str(payload.get("winId", "")),
                str(payload.get("side", "none")),
                int(payload.get("screenW", 1280)),
                int(payload.get("screenH", 720)),
            )
        elif etype == "wm.switchWorkspace":
            self.wm.switch_workspace(int(payload.get("workspace", 0)))
        elif etype == "wm.moveToWorkspace":
            self.wm.move_to_workspace(str(payload.get("winId", "")), int(payload.get("workspace", 0)))
        elif etype == "wm.altTab":
            self.wm.cycle_alt_tab(bool(payload.get("reverse", False)))
        elif etype == "wm.showDesktop":
            for w in self.wm.windows:
                if w.workspace == self.wm.active_workspace:
                    w.minimized = True
            self.wm.focused_id = None

        # App launching & desktop icons
        elif etype == "app.launch":
            self.launch_app(str(payload.get("exec", "")), payload.get("args"))
        elif etype == "app.action":
            win = self.wm.get(str(payload.get("winId", "")))
            if win:
                handle_app_action(self, win, str(payload.get("action", "")), payload)
                # Refresh settings windows if config changed externally
                if win.app_id == "xfce4-settings":
                    win.data["snapshot"] = self.xfconf.get_snapshot()

        elif etype == "desktop.openIcon":
            path = str(payload.get("path", ""))
            kind = str(payload.get("kind", ""))
            if kind == "installer" or path.endswith("archinstall.desktop"):
                self.launch_app("archinstall")
            elif kind in ("home", "filesystem", "trash", "folder") or self.kernel.vfs.isdir(path):
                self.launch_app("thunar", args=[path])
            elif path.lower().endswith((".svg", ".png", ".jpg", ".jpeg")):
                self.launch_app("ristretto", args=[path])
            else:
                self.launch_app("mousepad", args=[path])
        elif etype == "desktop.mkdir":
            user = self.kernel.users.current_user
            gids = self.kernel.users.get_user_gids(user.username)
            name = str(payload.get("name", "New Folder")).strip() or "New Folder"
            target = f"{user.home}/Desktop/{name}"
            try:
                self.kernel.vfs.mkdir(target, mode=0o755, uid=user.uid, gid=user.gid, gids=gids)
                self.refresh_desktop_icons()
            except Exception as exc:
                self.notify("Desktop Error", str(exc))
        elif etype == "desktop.touch":
            user = self.kernel.users.current_user
            gids = self.kernel.users.get_user_gids(user.username)
            name = str(payload.get("name", "New File.txt")).strip() or "New File.txt"
            target = f"{user.home}/Desktop/{name}"
            try:
                self.kernel.vfs.write_file(target, "", mode=0o644, uid=user.uid, gid=user.gid, gids=gids)
                self.refresh_desktop_icons()
            except Exception as exc:
                self.notify("Desktop Error", str(exc))

        # Panel customization directly writing xfconf
        elif etype == "panel.update":
            prop = str(payload.get("prop", ""))
            value = payload.get("value")
            if prop:
                self.xfconf.set_property("xfce4-panel", prop, value)
        elif etype == "panel.togglePlugin":
            plugin = str(payload.get("plugin", ""))
            plugins = list(self.xfconf.get_property("xfce4-panel", "/panels/panel-1/plugin-ids", DEFAULT_PANEL_PLUGINS))
            if plugin in plugins:
                plugins.remove(plugin)
            elif plugin:
                plugins.append(plugin)
            self.xfconf.set_property("xfce4-panel", "/panels/panel-1/plugin-ids", plugins)
        elif etype == "panel.movePlugin":
            plugin = str(payload.get("plugin", ""))
            direction = int(payload.get("delta", 0))
            plugins = list(self.xfconf.get_property("xfce4-panel", "/panels/panel-1/plugin-ids", DEFAULT_PANEL_PLUGINS))
            if plugin in plugins and direction != 0:
                idx = plugins.index(plugin)
                nxt = max(0, min(len(plugins) - 1, idx + direction))
                plugins[idx], plugins[nxt] = plugins[nxt], plugins[idx]
                self.xfconf.set_property("xfce4-panel", "/panels/panel-1/plugin-ids", plugins)

        # Shelly actions
        elif etype == "shelly.action":
            self.shelly.handle_action(str(payload.get("action", "")), payload)

        # ArchOS Installer (archinstall) actions
        elif etype == "installer.action":
            act = str(payload.get("action", ""))
            res = self.installer.handle_action(act, payload)
            if act == "reboot" and res.get("ok"):
                prof = res.get("profile") or {}
                self.notify(
                    "Simulated Reboot Complete",
                    f"Booted {prof.get('desktopName', 'ArchOS')} on host '{prof.get('hostname', 'archlinux')}' ({prof.get('packageCount', 0)} packages).",
                )
                if res.get("exitToCli"):
                    self.exit_action = "logout"
                    self.active = False

        # Session / Logout
        elif etype == "session.requestLogout":
            self.logout_prompt = True
        elif etype == "session.cancelLogout":
            self.logout_prompt = False
        elif etype == "session.logout":
            self.exit_action = str(payload.get("action", "logout"))
            self.logout_prompt = False
            self.active = False

        # Notifications
        elif etype == "notify.clear":
            self.notifications.clear()

        if self.active:
            self.sync_all()

    def sync_all(self) -> None:
        """Reconcile all open windows, desktop icons, and WM state with live VFS, xfconf, and processes."""
        snap = self.xfconf.get_snapshot()
        desired_ws = int(snap["xfwm4"]["workspaceCount"])
        if self.wm.workspace_count != desired_ws:
            self.wm.set_workspace_count(desired_ws)

        self.refresh_desktop_icons()

        user = self.kernel.users.current_user
        gids = self.kernel.users.get_user_gids(user.username)
        vfs = self.kernel.vfs

        for win in self.wm.windows:
            if win.app_id == "thunar":
                prev_path = win.data.get("path")
                refresh_thunar_data(self, win.data)
                if win.data.get("path") != prev_path:
                    win.title = f"{basename(str(win.data.get('path') or '/')) or '/'} - File Manager"
            elif win.app_id == "xfce4-settings":
                win.data["snapshot"] = snap
            elif win.app_id == "xfce4-power-manager":
                win.data["power"] = snap["power"]
            elif win.app_id == "xfce4-taskmanager":
                win.data = build_taskmanager_data(self)
            elif win.app_id == "orage":
                win.data["events"] = self.xfconf.get_orage_events()
            elif win.app_id == "ristretto":
                folder = str(win.data.get("folder") or "/usr/share/backgrounds/xfce")
                imgs = win.data.get("images") or []
                idx = int(win.data.get("index", 0))
                cur_path = imgs[idx]["path"] if imgs and 0 <= idx < len(imgs) else ""
                rebuilt = build_ristretto_data(self, cur_path or folder)
                win.data["folder"] = rebuilt["folder"]
                win.data["images"] = rebuilt["images"]
                win.data["index"] = rebuilt["index"]
            elif win.app_id == "xfce4-terminal":
                latest_host = self.kernel.config.get_hostname()
                win.data["promptUser"] = user.username
                win.data["hostname"] = latest_host
                win.data["history"] = list(self.kernel.shell.history.entries[-200:])
                win.title = f"Terminal - {user.username}@{latest_host}"
            elif win.app_id == "mousepad":
                fpath = str(win.data.get("path") or "")
                if fpath and not win.data.get("dirty") and vfs.isfile(fpath):
                    try:
                        latest = vfs.read_file(fpath, uid=user.uid, gids=gids)
                        if latest != win.data.get("savedContent"):
                            win.data["content"] = latest
                            win.data["savedContent"] = latest
                            win.data["docVersion"] = int(win.data.get("docVersion", 1)) + 1
                            win.data["status"] = f"Reloaded {fpath}"
                    except Exception:
                        pass

    def serialize(self) -> dict[str, Any]:
        user = self.kernel.users.current_user
        snap = self.xfconf.get_snapshot()
        wp_path = snap["desktop"]["wallpaper"]
        wp_svg = ""
        if self.kernel.vfs.isfile(wp_path):
            try:
                wp_svg = self.kernel.vfs.read_file(wp_path, bypass_perm=True)
            except Exception:
                wp_svg = ""
        return {
            "mode": "xfce",
            "user": user.username,
            "hostname": self.kernel.config.get_hostname(),
            "xfconf": snap,
            "wallpaperSvg": wp_svg,
            "wm": self.wm.serialize(),
            "desktopIcons": self.desktop_icons,
            "applications": self.scan_applications(),
            "notifications": self.notifications,
            "logoutPrompt": self.logout_prompt,
            "shelly": self.shelly.get_state(),
            "installer": self.installer.get_state(),
        }
