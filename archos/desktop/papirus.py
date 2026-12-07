"""Papirus Icon Theme Switcher, GTK 2/3/4 config sync, folder color, and icon cache utilities for ArchOS."""

from __future__ import annotations

import hashlib
import re
import time
from typing import TYPE_CHECKING, Any

from archos.desktop.xfconf import XfceConfigStore

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel

PAPIRUS_VARIANTS = ("Papirus", "Papirus-Dark", "Papirus-Light")

PAPIRUS_FOLDER_COLORS = (
    "adwaita",
    "black",
    "blue",
    "bluegrey",
    "breeze",
    "brown",
    "carmine",
    "cyan",
    "darkcyan",
    "deeporange",
    "green",
    "grey",
    "indigo",
    "magenta",
    "nordic",
    "orange",
    "palebrown",
    "paleorange",
    "pink",
    "red",
    "teal",
    "violet",
    "white",
    "yaru",
    "yellow",
)


def icon_search_roots(home: str) -> list[str]:
    base_home = home.rstrip("/") or "/root"
    return [
        "/usr/share/icons",
        f"{base_home}/.local/share/icons",
        f"{base_home}/.icons",
    ]


def find_theme_dir(kernel: ArchOSKernel, theme: str, home: str) -> str | None:
    for root in icon_search_roots(home):
        candidate = f"{root}/{theme}"
        if kernel.vfs.exists(f"{candidate}/index.theme"):
            return candidate
    return None


def find_installed_papirus(kernel: ArchOSKernel, home: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for variant in PAPIRUS_VARIANTS:
        path = find_theme_dir(kernel, variant, home)
        if path:
            found[variant] = path
    return found


def install_papirus_userspace(kernel: ArchOSKernel, home: str, uid: int, gid: int, gids: list[int]) -> str:
    """Install Papirus, Papirus-Dark, and Papirus-Light into ~/.local/share/icons."""
    dest_root = f"{home.rstrip('/')}/.local/share/icons"
    vfs = kernel.vfs
    for variant in PAPIRUS_VARIANTS:
        vdir = f"{dest_root}/{variant}"
        vfs.makedirs(f"{vdir}/48x48/places", mode=0o755, uid=uid, gid=gid, exist_ok=True, bypass_perm=True)
        inherits = "breeze,hicolor" if variant == "Papirus" else (
            "Papirus,breeze-dark,hicolor" if variant == "Papirus-Dark" else "Papirus,breeze,hicolor"
        )
        index_txt = (
            f"[Icon Theme]\n"
            f"Name={variant}\n"
            f"Comment={variant} icon theme for Linux (user-space install)\n"
            f"Inherits={inherits}\n"
            f"Example=folder\n"
            f"Directories=16x16/places,24x24/panel,48x48/apps,48x48/places\n"
        )
        vfs.write_file(f"{vdir}/index.theme", index_txt, mode=0o644, uid=uid, gid=gid, gids=gids, bypass_perm=True)
        if not vfs.exists(f"{vdir}/48x48/places/.folder-color"):
            vfs.write_file(
                f"{vdir}/48x48/places/.folder-color",
                "blue\n",
                mode=0o644,
                uid=uid,
                gid=gid,
                gids=gids,
                bypass_perm=True,
            )
    return dest_root


def _upsert_ini_key(content: str, section: str, key: str, value: str) -> str:
    """Safely update or insert `key = value` under `[section]` preserving all other settings."""
    lines = content.splitlines()
    target_header = f"[{section}]"
    key_re = re.compile(rf"^\s*{re.escape(key)}\s*=")

    in_section = False
    section_found = False
    section_end_idx = len(lines)
    replaced = False

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_section:
                section_end_idx = idx
                in_section = False
            if stripped == target_header:
                in_section = True
                section_found = True
            continue
        if in_section and key_re.match(line):
            lines[idx] = f"{key} = {value}"
            replaced = True
            break

    if not replaced:
        if section_found:
            lines.insert(section_end_idx, f"{key} = {value}")
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(target_header)
            lines.append(f"{key} = {value}")

    return "\n".join(lines).rstrip("\n") + "\n"


def _upsert_gtkrc2_key(content: str, key: str, value: str) -> str:
    """Safely update or insert `gtk-icon-theme-name="Value"` in ~/.gtkrc-2.0."""
    lines = content.splitlines()
    key_re = re.compile(rf"^\s*{re.escape(key)}\s*=")
    replacement = f'{key}="{value}"'
    for idx, line in enumerate(lines):
        if key_re.match(line):
            lines[idx] = replacement
            return "\n".join(lines).rstrip("\n") + "\n"
    lines.append(replacement)
    return "\n".join(lines).rstrip("\n") + "\n"


def sync_gtk_icon_configs(
    kernel: ArchOSKernel,
    home: str,
    uid: int,
    gid: int,
    gids: list[int],
    theme: str,
) -> list[str]:
    """Synchronize GTK 2, GTK 3, and GTK 4 icon theme settings preserving existing keys."""
    vfs = kernel.vfs
    base = home.rstrip("/") or "/root"
    updated: list[str] = []

    for ver in ("gtk-3.0", "gtk-4.0"):
        cfg_dir = f"{base}/.config/{ver}"
        cfg_path = f"{cfg_dir}/settings.ini"
        vfs.makedirs(cfg_dir, mode=0o755, uid=uid, gid=gid, exist_ok=True, bypass_perm=True)
        existing = vfs.read_file(cfg_path, bypass_perm=True) if vfs.exists(cfg_path) else ""
        new_body = _upsert_ini_key(existing, "Settings", "gtk-icon-theme-name", theme)
        vfs.write_file(cfg_path, new_body, mode=0o644, uid=uid, gid=gid, gids=gids, bypass_perm=True)
        updated.append(cfg_path)

    gtkrc2 = f"{base}/.gtkrc-2.0"
    existing2 = vfs.read_file(gtkrc2, bypass_perm=True) if vfs.exists(gtkrc2) else ""
    new_body2 = _upsert_gtkrc2_key(existing2, "gtk-icon-theme-name", theme)
    vfs.write_file(gtkrc2, new_body2, mode=0o644, uid=uid, gid=gid, gids=gids, bypass_perm=True)
    updated.append(gtkrc2)
    return updated


def rebuild_icon_cache(
    kernel: ArchOSKernel,
    theme_dir: str,
    uid: int,
    gid: int,
    gids: list[int],
    force: bool = True,
) -> tuple[bool, str, int]:
    """Remove stale icon-theme.cache and generate a deterministic non-zero cache file."""
    vfs = kernel.vfs
    clean_dir = theme_dir.rstrip("/")
    index_path = f"{clean_dir}/index.theme"
    if not vfs.exists(index_path):
        return False, f"gtk-update-icon-cache: No theme index file in '{clean_dir}'.", 0

    cache_path = f"{clean_dir}/icon-theme.cache"
    if force and vfs.exists(cache_path):
        vfs.unlink(cache_path, bypass_perm=True)

    index_body = vfs.read_file(index_path, bypass_perm=True)
    color_path = f"{clean_dir}/48x48/places/.folder-color"
    color_val = vfs.read_file(color_path, bypass_perm=True).strip() if vfs.exists(color_path) else "default"
    digest = hashlib.sha256(f"{clean_dir}:{index_body}:{color_val}".encode("utf-8")).hexdigest()
    ts = int(time.time())
    cache_payload = (
        f"GTK-ICON-THEME-CACHE 1.0\n"
        f"directory={clean_dir}\n"
        f"folder-color={color_val}\n"
        f"generated={ts}\n"
        f"sha256={digest}\n"
    )
    vfs.write_file(cache_path, cache_payload, mode=0o644, uid=uid, gid=gid, gids=gids, bypass_perm=True)
    return True, cache_path, len(cache_payload.encode("utf-8"))


def apply_folder_color(
    kernel: ArchOSKernel,
    theme: str,
    color: str,
    home: str,
    uid: int,
    gid: int,
    gids: list[int],
) -> tuple[bool, str]:
    """Apply a Papirus folder color to the target variant and update xfconf."""
    norm_color = color.strip().lower()
    if norm_color not in PAPIRUS_FOLDER_COLORS:
        return False, f"papirus-folders: unsupported color '{color}'. Run 'papirus-folders -l' to list valid colors."

    tdir = find_theme_dir(kernel, theme, home)
    if not tdir:
        return False, f"papirus-folders: icon theme '{theme}' is not installed."

    places_dir = f"{tdir}/48x48/places"
    kernel.vfs.makedirs(places_dir, mode=0o755, uid=uid, gid=gid, exist_ok=True, bypass_perm=True)
    kernel.vfs.write_file(
        f"{places_dir}/.folder-color",
        f"{norm_color}\n",
        mode=0o644,
        uid=uid,
        gid=gid,
        gids=gids,
        bypass_perm=True,
    )
    store = XfceConfigStore(kernel.vfs, home, uid, gid, gids)
    store.set_property("xsettings", "/Papirus/FolderColor", norm_color)
    rebuild_icon_cache(kernel, tdir, uid, gid, gids, force=True)
    return True, f"Applied folder color '{norm_color}' to {theme} ({tdir})."


def _ensure_single_daemon(kernel: ArchOSKernel, username: str, name: str, cmdline: str) -> int:
    """Replace any existing daemon process with the same name so re-runs never leave orphans."""
    for proc in list(kernel.processes.list_processes()):
        if proc.command == name:
            kernel.processes.terminate(proc.pid)
    return kernel.processes.spawn(username, name, cmdline)


def refresh_xfce_processes(kernel: ArchOSKernel, username: str) -> dict[str, Any]:
    """Reload xfsettingsd, restart xfce4-panel cleanly, quit thunar daemon, and sync active session."""
    xfsettingsd_pid = _ensure_single_daemon(kernel, username, "xfsettingsd", "/usr/bin/xfsettingsd --replace")
    panel_pid = _ensure_single_daemon(kernel, username, "xfce4-panel", "/usr/bin/xfce4-panel")
    thunar_quit = 0
    for proc in list(kernel.processes.list_processes()):
        if proc.command == "thunar":
            kernel.processes.terminate(proc.pid)
            thunar_quit += 1

    active_sess = getattr(kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.sync_all()
        active_sess.refresh_desktop_icons()
        active_sess.notify("Icon Theme Updated", "Refreshed xfsettingsd, xfce4-panel, and icon caches.")

    return {
        "xfsettingsd_pid": xfsettingsd_pid,
        "panel_pid": panel_pid,
        "thunar_quit": thunar_quit,
    }


def apply_xfce_visual_optimizations(store: XfceConfigStore) -> list[str]:
    """Apply Papirus recommended XFCE panel systray & Thunar side-pane settings."""
    store.set_property("xfce4-panel", "/panels/panel-1/systray-icon-size", 24)
    store.set_property("xfce4-panel", "/panels/panel-1/systray-show-frame", False)
    store.set_property("thunar", "/shortcuts-icon-size", "THUNAR_ICON_SIZE_16")
    return [
        "xfce4-panel /panels/panel-1/systray-icon-size = 24",
        "xfce4-panel /panels/panel-1/systray-show-frame = false",
        "thunar /shortcuts-icon-size = THUNAR_ICON_SIZE_16",
    ]
