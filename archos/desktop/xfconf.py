"""XFCE xfconf XML configuration store backed directly by the ArchOS VirtualFileSystem."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Any

from archos.filesystem.virtual_fs import VirtualFileSystem


DEFAULT_PANEL_PLUGINS = [
    "applicationsmenu",
    "launchers",
    "tasklist",
    "separator",
    "pager",
    "systray",
    "clock",
]

DEFAULT_LAUNCHERS = [
    "thunar",
    "xfce4-terminal",
    "mousepad",
    "shelly",
]

DEFAULT_KEYBOARD_SHORTCUTS: dict[str, str] = {
    "Alt+F1": "xfce4-popup-applicationsmenu",
    "Alt+F2": "xfce4-appfinder --collapsed",
    "Alt+F4": "close_window_key",
    "Alt+F10": "maximize_window_key",
    "Alt+Tab": "cycle_windows_key",
    "Ctrl+Alt+t": "xfce4-terminal",
    "Ctrl+Alt+Left": "left_workspace_key",
    "Ctrl+Alt+Right": "right_workspace_key",
    "Print": "xfce4-screenshooter",
}

WALLPAPERS = [
    {"id": "xfce-stripes", "name": "XFCE Classic Stripes", "path": "/usr/share/backgrounds/xfce/xfce-stripes.svg"},
    {"id": "xfce-teal", "name": "XFCE Alpine Teal", "path": "/usr/share/backgrounds/xfce/xfce-teal.svg"},
    {"id": "xfce-dusk", "name": "XFCE Blue Dusk", "path": "/usr/share/backgrounds/xfce/xfce-dusk.svg"},
    {"id": "arch-dark", "name": "ArchOS Midnight", "path": "/usr/share/backgrounds/xfce/arch-dark.svg"},
]


def _default_channel_props() -> dict[str, dict[str, Any]]:
    return {
        "xfce4-panel": {
            "/panels/panel-1/position": "top",
            "/panels/panel-1/orientation": "horizontal",
            "/panels/panel-1/size": 30,
            "/panels/panel-1/autohide-behavior": "never",
            "/panels/panel-1/enter-opacity": 100,
            "/panels/panel-1/leave-opacity": 94,
            "/panels/panel-1/plugin-ids": list(DEFAULT_PANEL_PLUGINS),
            "/panels/panel-1/launchers": list(DEFAULT_LAUNCHERS),
            "/panels/panel-1/systray-icon-size": 24,
            "/panels/panel-1/systray-show-frame": False,
        },
        "xfwm4": {
            "/general/theme": "Greybird",
            "/general/workspace_count": 4,
            "/general/workspace_names": ["Workspace 1", "Workspace 2", "Workspace 3", "Workspace 4"],
            "/general/snap_to_border": True,
            "/general/snap_to_windows": True,
            "/general/click_to_focus": True,
            "/general/title_alignment": "center",
            "/general/button_layout": "O|SHMC",
        },
        "xsettings": {
            "/Net/ThemeName": "Greybird",
            "/Net/IconThemeName": "elementary-xfce",
            "/Gtk/FontName": "Plus Jakarta Sans 10",
            "/Xfce/DarkMode": False,
            "/Papirus/FolderColor": "blue",
        },
        "xfce4-desktop": {
            "/backdrop/screen0/monitor0/workspace0/last-image": "/usr/share/backgrounds/xfce/xfce-stripes.svg",
            "/backdrop/screen0/monitor0/workspace0/image-style": "stretched",
            "/desktop-icons/file-icons/show-home": True,
            "/desktop-icons/file-icons/show-filesystem": True,
            "/desktop-icons/file-icons/show-trash": True,
            "/desktop-icons/file-icons/show-desktop-files": True,
            "/desktop-icons/icon-size": 44,
        },
        "xfce4-session": {
            "/general/SaveOnExit": True,
            "/general/PromptOnLogout": True,
            "/splash/Engine": "mice",
        },
        "xfce4-power-manager": {
            "/xfce4-power-manager/dpms-on-ac-off": 15,
            "/xfce4-power-manager/inactivity-on-ac": 30,
            "/xfce4-power-manager/lid-action-on-ac": "lock",
            "/xfce4-power-manager/power-profile": "balanced",
            "/xfce4-power-manager/show-tray-icon": True,
            "/xfce4-power-manager/battery-level": 94,
            "/xfce4-power-manager/on-ac": True,
        },
        "xfce4-keyboard-shortcuts": {
            f"/commands/custom/{k}": v for k, v in DEFAULT_KEYBOARD_SHORTCUTS.items()
        },
        "thunar": {
            "/last-view": "ThunarIconView",
            "/last-show-hidden": False,
            "/last-side-pane": "ThunarShortcutsPane",
            "/shortcuts-icon-size": "THUNAR_ICON_SIZE_16",
        },
        "pointers": {
            "/Pointers/ArchOS Virtual Mouse/Properties/Device_Enabled": 1,
            "/Pointers/ArchOS Virtual Touchscreen/Properties/Device_Enabled": 1,
            "/Pointers/ArchOS Virtual Touchscreen/Properties/libinput_Tapping_Enabled": 1,
            "/Pointers/ArchOS Virtual Touchscreen/Properties/libinput_Send_Events_Mode_Enabled": "0, 0",
            "/Pointers/ArchOS Virtual Touchscreen/Output": "Virtual-1",
        },
    }


def _infer_type(val: Any) -> str:
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, list):
        return "array"
    return "string"


def _serialize_channel_xml(channel_name: str, props: dict[str, Any]) -> str:
    root = ET.Element("channel", {"name": channel_name, "version": "1.0"})
    for prop_path, val in sorted(props.items()):
        ptype = _infer_type(val)
        if ptype == "array":
            el = ET.SubElement(root, "property", {"name": prop_path, "type": "array"})
            for item in val:
                ET.SubElement(el, "value", {"type": "string", "value": str(item)})
        elif ptype == "bool":
            ET.SubElement(root, "property", {"name": prop_path, "type": "bool", "value": "true" if val else "false"})
        else:
            ET.SubElement(root, "property", {"name": prop_path, "type": ptype, "value": str(val)})
    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _parse_channel_xml(xml_text: str) -> dict[str, Any]:
    props: dict[str, Any] = {}
    root = ET.fromstring(xml_text)

    def walk(node: ET.Element, prefix: str = "") -> None:
        for child in node.findall("property"):
            name = child.attrib.get("name", "")
            full = name if name.startswith("/") else f"{prefix}/{name}".replace("//", "/")
            ptype = child.attrib.get("type", "empty")
            if ptype == "empty":
                walk(child, full)
            elif ptype == "array":
                props[full] = [v.attrib.get("value", "") for v in child.findall("value")]
            elif ptype == "bool":
                props[full] = child.attrib.get("value", "false").lower() == "true"
            elif ptype == "int":
                try:
                    props[full] = int(child.attrib.get("value", "0"))
                except ValueError:
                    props[full] = 0
            else:
                props[full] = child.attrib.get("value", "")

    walk(root)
    return props


class XfceConfigStore:
    """Persistent-in-memory XFCE config store reading/writing XML files under ~/.config/xfce4/."""

    def __init__(self, vfs: VirtualFileSystem, home_dir: str, uid: int, gid: int, gids: list[int]) -> None:
        self.vfs = vfs
        self.home_dir = home_dir.rstrip("/") or "/root"
        self.uid = uid
        self.gid = gid
        self.gids = gids
        self.xml_dir = f"{self.home_dir}/.config/xfce4/xfconf/xfce-perchannel-xml"

    def ensure_initialized(self) -> None:
        dirs = [
            f"{self.home_dir}/.config",
            f"{self.home_dir}/.config/xfce4",
            f"{self.home_dir}/.config/xfce4/xfconf",
            self.xml_dir,
            f"{self.home_dir}/.config/xfce4/terminal",
            f"{self.home_dir}/.config/Thunar",
            f"{self.home_dir}/.config/orage",
        ]
        for d in dirs:
            self.vfs.makedirs(d, mode=0o755, uid=self.uid, gid=self.gid, exist_ok=True, bypass_perm=True)

        defaults = _default_channel_props()
        for ch_name, props in defaults.items():
            fpath = f"{self.xml_dir}/{ch_name}.xml"
            if not self.vfs.exists(fpath):
                self.vfs.write_file(
                    fpath,
                    _serialize_channel_xml(ch_name, props),
                    mode=0o644,
                    uid=self.uid,
                    gid=self.gid,
                    bypass_perm=True,
                )

        termrc = f"{self.home_dir}/.config/xfce4/terminal/terminalrc"
        if not self.vfs.exists(termrc):
            self.vfs.write_file(
                termrc,
                "[Configuration]\nFontName=JetBrains Mono 10\nScrollingLines=2000\nColorForeground=#e2e8f0\nColorBackground=#0b0f17\n",
                mode=0o644,
                uid=self.uid,
                gid=self.gid,
                bypass_perm=True,
            )

        uca = f"{self.home_dir}/.config/Thunar/uca.xml"
        if not self.vfs.exists(uca):
            self.vfs.write_file(
                uca,
                '<?xml version="1.0" encoding="UTF-8"?>\n<actions>\n  <action>\n    <name>Open Terminal Here</name>\n    <command>xfce4-terminal --working-directory=%f</command>\n  </action>\n</actions>\n',
                mode=0o644,
                uid=self.uid,
                gid=self.gid,
                bypass_perm=True,
            )

        orage_events = f"{self.home_dir}/.config/orage/events.json"
        if not self.vfs.exists(orage_events):
            self.vfs.write_file(
                orage_events,
                json.dumps(
                    [
                        {"date": "2026-12-06", "title": "ArchOS XFCE Desktop Setup", "time": "09:00"},
                        {"date": "2026-12-10", "title": "System Pacman Upgrade Check", "time": "14:00"},
                    ],
                    indent=2,
                )
                + "\n",
                mode=0o644,
                uid=self.uid,
                gid=self.gid,
                bypass_perm=True,
            )

    def list_channels(self) -> list[str]:
        self.ensure_initialized()
        entries = self.vfs.listdir(self.xml_dir, uid=self.uid, gids=self.gids)
        return sorted(name[:-4] for name in entries if not name.startswith(".") and name.endswith(".xml"))

    def get_channel(self, channel: str) -> dict[str, Any]:
        self.ensure_initialized()
        defaults = _default_channel_props().get(channel, {})
        fpath = f"{self.xml_dir}/{channel}.xml"
        if not self.vfs.exists(fpath):
            return dict(defaults)
        try:
            raw = self.vfs.read_file(fpath, uid=self.uid, gids=self.gids)
            parsed = _parse_channel_xml(raw)
            merged = dict(defaults)
            merged.update(parsed)
            return merged
        except Exception:
            return dict(defaults)

    def get_property(self, channel: str, prop: str, default: Any = None) -> Any:
        return self.get_channel(channel).get(prop, default)

    def set_property(self, channel: str, prop: str, value: Any) -> None:
        self.ensure_initialized()
        props = self.get_channel(channel)
        props[prop] = value
        fpath = f"{self.xml_dir}/{channel}.xml"
        self.vfs.write_file(
            fpath,
            _serialize_channel_xml(channel, props),
            mode=0o644,
            uid=self.uid,
            gid=self.gid,
            gids=self.gids,
        )

    def set_properties(self, channel: str, updates: dict[str, Any]) -> None:
        self.ensure_initialized()
        props = self.get_channel(channel)
        props.update(updates)
        fpath = f"{self.xml_dir}/{channel}.xml"
        self.vfs.write_file(
            fpath,
            _serialize_channel_xml(channel, props),
            mode=0o644,
            uid=self.uid,
            gid=self.gid,
            gids=self.gids,
        )

    def get_orage_events(self) -> list[dict[str, str]]:
        self.ensure_initialized()
        fpath = f"{self.home_dir}/.config/orage/events.json"
        try:
            data = json.loads(self.vfs.read_file(fpath, uid=self.uid, gids=self.gids))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []

    def save_orage_events(self, events: list[dict[str, str]]) -> None:
        self.ensure_initialized()
        fpath = f"{self.home_dir}/.config/orage/events.json"
        self.vfs.write_file(
            fpath,
            json.dumps(events, indent=2) + "\n",
            mode=0o644,
            uid=self.uid,
            gid=self.gid,
            gids=self.gids,
        )

    def get_snapshot(self) -> dict[str, Any]:
        panel = self.get_channel("xfce4-panel")
        xfwm4 = self.get_channel("xfwm4")
        xset = self.get_channel("xsettings")
        desk = self.get_channel("xfce4-desktop")
        sess = self.get_channel("xfce4-session")
        pwr = self.get_channel("xfce4-power-manager")
        kbd = self.get_channel("xfce4-keyboard-shortcuts")
        thunar = self.get_channel("thunar")

        shortcuts = {
            k.split("/commands/custom/", 1)[-1]: str(v)
            for k, v in kbd.items()
            if k.startswith("/commands/custom/")
        }

        return {
            "panel": {
                "position": panel.get("/panels/panel-1/position", "top"),
                "orientation": panel.get("/panels/panel-1/orientation", "horizontal"),
                "size": int(panel.get("/panels/panel-1/size", 30)),
                "autohide": panel.get("/panels/panel-1/autohide-behavior", "never"),
                "enterOpacity": int(panel.get("/panels/panel-1/enter-opacity", 100)),
                "leaveOpacity": int(panel.get("/panels/panel-1/leave-opacity", 94)),
                "plugins": list(panel.get("/panels/panel-1/plugin-ids", DEFAULT_PANEL_PLUGINS)),
                "launchers": list(panel.get("/panels/panel-1/launchers", DEFAULT_LAUNCHERS)),
                "systrayIconSize": int(panel.get("/panels/panel-1/systray-icon-size", 24)),
                "systrayShowFrame": bool(panel.get("/panels/panel-1/systray-show-frame", False)),
            },
            "xfwm4": {
                "theme": xfwm4.get("/general/theme", "Greybird"),
                "workspaceCount": max(1, min(8, int(xfwm4.get("/general/workspace_count", 4)))),
                "workspaceNames": list(xfwm4.get("/general/workspace_names", ["Workspace 1", "Workspace 2", "Workspace 3", "Workspace 4"])),
                "snapToBorder": bool(xfwm4.get("/general/snap_to_border", True)),
                "snapToWindows": bool(xfwm4.get("/general/snap_to_windows", True)),
                "clickToFocus": bool(xfwm4.get("/general/click_to_focus", True)),
                "titleAlignment": xfwm4.get("/general/title_alignment", "center"),
                "buttonLayout": xfwm4.get("/general/button_layout", "O|SHMC"),
            },
            "appearance": {
                "gtkTheme": xset.get("/Net/ThemeName", "Greybird"),
                "iconTheme": xset.get("/Net/IconThemeName", "elementary-xfce"),
                "folderColor": str(xset.get("/Papirus/FolderColor", "blue")),
                "fontName": xset.get("/Gtk/FontName", "Plus Jakarta Sans 10"),
                "darkMode": bool(xset.get("/Xfce/DarkMode", False)),
            },
            "desktop": {
                "wallpaper": desk.get("/backdrop/screen0/monitor0/workspace0/last-image", "/usr/share/backgrounds/xfce/xfce-stripes.svg"),
                "wallpaperStyle": desk.get("/backdrop/screen0/monitor0/workspace0/image-style", "stretched"),
                "showHome": bool(desk.get("/desktop-icons/file-icons/show-home", True)),
                "showFilesystem": bool(desk.get("/desktop-icons/file-icons/show-filesystem", True)),
                "showTrash": bool(desk.get("/desktop-icons/file-icons/show-trash", True)),
                "showDesktopFiles": bool(desk.get("/desktop-icons/file-icons/show-desktop-files", True)),
                "iconSize": int(desk.get("/desktop-icons/icon-size", 44)),
                "wallpapers": WALLPAPERS,
            },
            "session": {
                "saveOnExit": bool(sess.get("/general/SaveOnExit", True)),
                "promptOnLogout": bool(sess.get("/general/PromptOnLogout", True)),
                "splashEngine": sess.get("/splash/Engine", "mice"),
            },
            "power": {
                "displayBlankMin": int(pwr.get("/xfce4-power-manager/dpms-on-ac-off", 15)),
                "sleepMin": int(pwr.get("/xfce4-power-manager/inactivity-on-ac", 30)),
                "lidAction": pwr.get("/xfce4-power-manager/lid-action-on-ac", "lock"),
                "profile": pwr.get("/xfce4-power-manager/power-profile", "balanced"),
                "showTrayIcon": bool(pwr.get("/xfce4-power-manager/show-tray-icon", True)),
                "batteryPct": int(pwr.get("/xfce4-power-manager/battery-level", 94)),
                "onAc": bool(pwr.get("/xfce4-power-manager/on-ac", True)),
            },
            "shortcuts": shortcuts,
            "thunar": {
                "viewMode": thunar.get("/last-view", "ThunarIconView"),
                "showHidden": bool(thunar.get("/last-show-hidden", False)),
                "showSidebar": thunar.get("/last-side-pane", "ThunarShortcutsPane") != "None",
                "shortcutsIconSize": str(thunar.get("/shortcuts-icon-size", "THUNAR_ICON_SIZE_16")),
            },
        }
