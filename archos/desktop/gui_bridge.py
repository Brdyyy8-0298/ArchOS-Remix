"""Dual-mode GUI bridge (Web GUI OSC channel + Native Python TUI) and desktop CLI commands."""

from __future__ import annotations

import json
import os
import select
import sys
import time
from typing import TYPE_CHECKING, Any

from archos.applications.archinstall import ArchInstallerController, run_archinstall_tui
from archos.applications.shelly import ShellyController
from archos.core.exceptions import ShellExit
from archos.desktop.papirus import (
    PAPIRUS_FOLDER_COLORS,
    PAPIRUS_VARIANTS,
    apply_folder_color,
    apply_xfce_visual_optimizations,
    find_installed_papirus,
    find_theme_dir,
    install_papirus_userspace,
    rebuild_icon_cache,
    refresh_xfce_processes,
    sync_gtk_icon_configs,
)
from archos.desktop.session import DesktopSession, parse_xinitrc
from archos.desktop.tui_renderer import run_shelly_tui, run_xfce_tui
from archos.desktop.xfconf import XfceConfigStore

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


GUI_OSC_PREFIX = "\x1b]777;archos-gui;"
GUI_OSC_SUFFIX = "\x07"


def _has_web_bridge() -> bool:
    return os.environ.get("ARCHOS_GUI_BRIDGE") == "1" and bool(os.environ.get("ARCHOS_GUI_EVENT_FD"))


def _emit_gui_state(payload: dict[str, Any], req_id: str | None = None) -> None:
    if req_id is not None:
        envelope = dict(payload)
        envelope["_reqId"] = req_id
    else:
        envelope = payload
    encoded = json.dumps(envelope, separators=(",", ":"))
    sys.stdout.write(f"{GUI_OSC_PREFIX}{encoded}{GUI_OSC_SUFFIX}")
    sys.stdout.flush()


def _run_web_xfce_loop(session: DesktopSession) -> str:
    """Run XFCE desktop event loop over the dedicated PTY bridge GUI pipe."""
    ev_fd = int(os.environ["ARCHOS_GUI_EVENT_FD"])
    in_buf = b""
    last_req_id: str | None = None
    _emit_gui_state(session.serialize())
    last_tick = time.monotonic()

    try:
        while session.active:
            watch = [ev_fd]
            try:
                stdin_fd = sys.stdin.fileno()
                if stdin_fd >= 0:
                    watch.append(stdin_fd)
            except Exception:
                stdin_fd = -1

            timeout = 0.12 if session.installer.is_running() else 0.25
            rlist, _, _ = select.select(watch, [], [], timeout)
            if stdin_fd >= 0 and stdin_fd in rlist:
                raw_in = os.read(stdin_fd, 256)
                if not raw_in or b"\x03" in raw_in:
                    session.active = False
                    session.exit_action = "logout"
                    break

            emitted = False
            if ev_fd in rlist:
                chunk = os.read(ev_fd, 65536)
                if not chunk:
                    break
                in_buf += chunk
                while b"\n" in in_buf:
                    line, in_buf = in_buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        event = json.loads(line.decode("utf-8"))
                    except Exception:
                        continue
                    req_id = event.get("_reqId")
                    last_req_id = str(req_id) if req_id is not None else None
                    session.dispatch_event(event)
                    if session.active:
                        _emit_gui_state(session.serialize(), req_id=last_req_id)
                        last_req_id = None
                        emitted = True
                    else:
                        break

            now = time.monotonic()
            dt = now - last_tick
            last_tick = now
            if session.active and session.installer.is_running():
                prev_phase = session.installer.phase
                if session.installer.tick(dt):
                    if session.installer.phase == "completed" and prev_phase != "completed":
                        session.sync_all()
                        session.notify(
                            "ArchOS Installed",
                            f"System installed to {session.installer.config['targetRoot']} ({len(session.installer.tasks)} packages).",
                        )
                    elif session.installer.phase == "failed" and prev_phase != "failed":
                        session.notify("Installer Error", session.installer.error_message or "Download failed.")
                    if not emitted:
                        _emit_gui_state(session.serialize())
    finally:
        _emit_gui_state({"mode": "none"}, req_id=last_req_id)
    return session.exit_action or "logout"


def _run_web_archinstall_loop(ctrl: ArchInstallerController) -> int:
    """Run standalone ArchOS Installer event loop over the PTY bridge GUI pipe."""
    ev_fd = int(os.environ["ARCHOS_GUI_EVENT_FD"])
    in_buf = b""
    running = True
    last_req_id: str | None = None
    last_tick = time.monotonic()

    def emit(req_id: str | None = None) -> None:
        _emit_gui_state({"mode": "archinstall", "installer": ctrl.get_state()}, req_id=req_id)

    emit()
    try:
        while running:
            watch = [ev_fd]
            try:
                stdin_fd = sys.stdin.fileno()
                if stdin_fd >= 0:
                    watch.append(stdin_fd)
            except Exception:
                stdin_fd = -1

            timeout = 0.12 if ctrl.is_running() else 0.25
            rlist, _, _ = select.select(watch, [], [], timeout)
            if stdin_fd >= 0 and stdin_fd in rlist:
                raw_in = os.read(stdin_fd, 256)
                if not raw_in or b"\x03" in raw_in:
                    if ctrl.is_running():
                        ctrl.cancel_install()
                        emit()
                    else:
                        break

            emitted = False
            if ev_fd in rlist:
                chunk = os.read(ev_fd, 65536)
                if not chunk:
                    break
                in_buf += chunk
                while b"\n" in in_buf:
                    line, in_buf = in_buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        event = json.loads(line.decode("utf-8"))
                    except Exception:
                        continue
                    req_id = event.get("_reqId")
                    last_req_id = str(req_id) if req_id is not None else None
                    etype = event.get("type")
                    payload = event.get("payload") or {}
                    if etype == "installer.close":
                        if ctrl.is_running():
                            ctrl.cancel_install()
                        running = False
                        break
                    if etype == "installer.action":
                        act = str(payload.get("action", ""))
                        res = ctrl.handle_action(act, payload)
                        if act == "reboot" and res.get("ok"):
                            emit(req_id=last_req_id)
                            last_req_id = None
                            running = False
                            break
                    emit(req_id=last_req_id)
                    last_req_id = None
                    emitted = True

            now = time.monotonic()
            dt = now - last_tick
            last_tick = now
            if running and ctrl.is_running():
                if ctrl.tick(dt) and not emitted:
                    emit()
    finally:
        _emit_gui_state({"mode": "none"}, req_id=last_req_id)
    return 0


def _run_web_shelly_loop(shelly: ShellyController) -> int:
    """Run standalone Shelly App Store event loop over the PTY bridge GUI pipe."""
    ev_fd = int(os.environ["ARCHOS_GUI_EVENT_FD"])
    in_buf = b""
    running = True
    last_req_id: str | None = None

    def emit(req_id: str | None = None) -> None:
        _emit_gui_state({"mode": "shelly", "shelly": shelly.get_state()}, req_id=req_id)

    emit()
    try:
        while running:
            watch = [ev_fd]
            try:
                stdin_fd = sys.stdin.fileno()
                if stdin_fd >= 0:
                    watch.append(stdin_fd)
            except Exception:
                stdin_fd = -1

            rlist, _, _ = select.select(watch, [], [], 0.25)
            if stdin_fd >= 0 and stdin_fd in rlist:
                raw_in = os.read(stdin_fd, 256)
                if not raw_in or b"\x03" in raw_in:
                    break

            if ev_fd in rlist:
                chunk = os.read(ev_fd, 65536)
                if not chunk:
                    break
                in_buf += chunk
                while b"\n" in in_buf:
                    line, in_buf = in_buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        event = json.loads(line.decode("utf-8"))
                    except Exception:
                        continue
                    req_id = event.get("_reqId")
                    last_req_id = str(req_id) if req_id is not None else None
                    etype = event.get("type")
                    payload = event.get("payload") or {}
                    if etype == "shelly.close":
                        running = False
                        break
                    elif etype == "shelly.action":
                        shelly.handle_action(str(payload.get("action", "")), payload)
                    emit(req_id=last_req_id)
                    last_req_id = None
    finally:
        _emit_gui_state({"mode": "none"}, req_id=last_req_id)
    return 0


def _start_xfce_session(ctx: ExecContext, initial_app: str | None = None, initial_args: list[str] | None = None) -> int:
    kernel = ctx.kernel
    # Verify Xorg & core XFCE packages if launching full desktop
    if not initial_app:
        if not kernel.vfs.isfile("/usr/bin/Xorg"):
            ctx.stderr.write("xinit: unable to locate Xorg server (/usr/bin/Xorg). Install xorg-server.\n")
            return 1
        if not kernel.vfs.isfile("/usr/bin/xfce4-session") or not kernel.vfs.isfile("/usr/bin/xfwm4"):
            ctx.stderr.write("startxfce4: XFCE4 desktop components are not installed. Run: sudo pacman -S xfce4\n")
            return 1

    user = kernel.users.current_user
    ctx.stdout.write(
        "X.Org X Server 1.21.1.14 (ArchOS Virtual Display)\n"
        f"Current Operating System: Linux {kernel.config.get_hostname()} {kernel.config.kernel_release} x86_64\n"
        "Initializing XFCE 4.20 graphical session...\n"
    )
    ctx.stdout.flush()

    session = DesktopSession(kernel)
    setattr(kernel, "_active_desktop_session", session)
    pid_x = kernel.processes.spawn(user.username, "Xorg", "/usr/bin/Xorg :0 vt1")
    pid_wm = kernel.processes.spawn(user.username, "xfwm4", "/usr/bin/xfwm4")
    pid_panel = kernel.processes.spawn(user.username, "xfce4-panel", "/usr/bin/xfce4-panel")
    pid_desk = kernel.processes.spawn(user.username, "xfdesktop", "/usr/bin/xfdesktop")
    ctx.state.env["DISPLAY"] = ":0"
    ctx.state.env["XDG_CURRENT_DESKTOP"] = "XFCE"

    if initial_app:
        session.launch_app(initial_app, initial_args or [])

    try:
        if _has_web_bridge():
            exit_action = _run_web_xfce_loop(session)
        else:
            exit_action = run_xfce_tui(session)
    finally:
        setattr(kernel, "_active_desktop_session", None)
        for pid in (pid_desk, pid_panel, pid_wm, pid_x):
            kernel.processes.terminate(pid)
        ctx.state.env.pop("DISPLAY", None)

    ctx.stdout.write("xinit: connection to X server lost\nwaiting for X server to shut down ... Server terminated successfully.\n")
    if exit_action == "reboot":
        raise ShellExit(0, reboot=True)
    if exit_action == "shutdown":
        raise ShellExit(0, shutdown=True)
    return 0


def cmd_startx(args: list[str], ctx: ExecContext) -> int:
    """Start simulated Xorg graphical environment using ~/.xinitrc or /etc/X11/xinit/xinitrc."""
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        ctx.stderr.write("xinit: X server is already active on DISPLAY :0\n")
        return 1
    if not ctx.kernel.vfs.isfile("/usr/bin/Xorg"):
        ctx.stderr.write("startx: Xorg server not installed. Install with: sudo pacman -S xorg-server\n")
        return 1

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    xinitrc = f"{user.home}/.xinitrc"
    sys_xinitrc = "/etc/X11/xinit/xinitrc"

    target_cmd = "startxfce4"
    if ctx.kernel.vfs.isfile(xinitrc):
        try:
            content = ctx.kernel.vfs.read_file(xinitrc, uid=user.uid, gids=gids)
            env_up, target_cmd = parse_xinitrc(content)
            ctx.state.env.update(env_up)
        except Exception as exc:
            ctx.stderr.write(f"xinit: failed to read {xinitrc}: {exc}\n")
            return 1
    elif ctx.kernel.vfs.isfile(sys_xinitrc):
        try:
            content = ctx.kernel.vfs.read_file(sys_xinitrc, uid=user.uid, gids=gids)
            env_up, target_cmd = parse_xinitrc(content)
            ctx.state.env.update(env_up)
        except Exception:
            pass

    if not target_cmd:
        target_cmd = "startxfce4"

    cmd_head = target_cmd.split()[0]
    if cmd_head in ("startxfce4", "xfce4-session"):
        return _start_xfce_session(ctx)
    return ctx.executor.run_command_name(cmd_head, target_cmd.split()[1:], ctx)


def cmd_startxfce4(args: list[str], ctx: ExecContext) -> int:
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        ctx.stderr.write("startxfce4: XFCE4 session is already running on DISPLAY :0\n")
        return 1
    return _start_xfce_session(ctx)


def cmd_xorg(args: list[str], ctx: ExecContext) -> int:
    if "-version" in args or "--version" in args:
        ctx.stdout.write("X.Org X Server 1.21.1.14\nX Protocol Version 11, Revision 0\nArchOS Simulated Xorg\n")
        return 0
    ctx.stdout.write("Xorg: use 'startx' or 'startx.sh' to launch the simulated XFCE graphical session.\n")
    return 0


def cmd_xfce4_logout(args: list[str], ctx: ExecContext) -> int:
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.logout_prompt = True
        return 0
    ctx.stdout.write("xfce4-session-logout: no active graphical desktop session in current terminal.\n")
    return 0


def cmd_xfconf_query(args: list[str], ctx: ExecContext) -> int:
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    store = XfceConfigStore(ctx.kernel.vfs, user.home, user.uid, user.gid, gids)

    channel = ""
    prop = ""
    set_val: str | None = None
    val_type: str | None = None
    list_flag = "-l" in args or "--list" in args
    verbose = "-v" in args or "--verbose" in args

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-c", "--channel") and i + 1 < len(args):
            channel = args[i + 1]
            i += 2
        elif a in ("-p", "--property") and i + 1 < len(args):
            prop = args[i + 1]
            i += 2
        elif a in ("-s", "--set") and i + 1 < len(args):
            set_val = args[i + 1]
            i += 2
        elif a in ("-t", "--type") and i + 1 < len(args):
            val_type = args[i + 1].lower()
            i += 2
        elif a in ("-n", "--create"):
            i += 1
        else:
            i += 1

    if list_flag and not channel:
        ctx.stdout.write("Channels:\n")
        for ch in store.list_channels():
            ctx.stdout.write(f"  {ch}\n")
        return 0

    if not channel:
        ctx.stderr.write("Usage: xfconf-query -c <channel> [-l] [-p <property>] [-s <value>] [--create] [-t <type>]\n")
        return 1

    props = store.get_channel(channel)
    if list_flag:
        for k, v in sorted(props.items()):
            ctx.stdout.write(f"{k}  {v}\n" if verbose else f"{k}\n")
        return 0

    if not prop:
        ctx.stderr.write("xfconf-query: specify -l or -p <property>\n")
        return 1

    if set_val is not None:
        parsed_val: Any = set_val
        if val_type == "string":
            parsed_val = set_val
        elif val_type == "bool":
            parsed_val = set_val.lower() in ("true", "1", "yes")
        elif val_type in ("int", "uint") and set_val.lstrip("-").isdigit():
            parsed_val = int(set_val)
        elif set_val.lower() in ("true", "false"):
            parsed_val = set_val.lower() == "true"
        elif set_val.lstrip("-").isdigit():
            parsed_val = int(set_val)
        store.set_property(channel, prop, parsed_val)
        if channel == "xsettings" and prop == "/Net/IconThemeName":
            sync_gtk_icon_configs(ctx.kernel, user.home, user.uid, user.gid, gids, str(parsed_val))
        active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
        if active_sess is not None and active_sess.active:
            active_sess.sync_all()
        return 0

    if prop not in props:
        ctx.stderr.write(f'Property "{prop}" does not exist on channel "{channel}".\n')
        return 1
    ctx.stdout.write(f"{props[prop]}\n")
    return 0


def cmd_gtk_update_icon_cache(args: list[str], ctx: ExecContext) -> int:
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    force = "-f" in args or "--force" in args
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("Usage: gtk-update-icon-cache [-f] [-t] <theme-directory>\n")
        return 1
    for raw_dir in targets:
        tdir = raw_dir.replace("~", user.home, 1) if raw_dir.startswith("~") else raw_dir
        ok, msg, size = rebuild_icon_cache(ctx.kernel, tdir, user.uid, user.gid, gids, force=force)
        if not ok:
            ctx.stderr.write(f"{msg}\n")
            return 1
        ctx.stdout.write(f"gtk-update-icon-cache: Cache file created successfully: {msg} ({size} bytes)\n")
    return 0


def cmd_xfsettingsd(args: list[str], ctx: ExecContext) -> int:
    user = ctx.kernel.users.current_user
    if "--help" in args or "-h" in args:
        ctx.stdout.write("Usage: xfsettingsd [--replace]\n")
        return 0
    for proc in list(ctx.kernel.processes.list_processes()):
        if proc.command == "xfsettingsd":
            ctx.kernel.processes.terminate(proc.pid)
    pid = ctx.kernel.processes.spawn(user.username, "xfsettingsd", "/usr/bin/xfsettingsd --replace")
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.sync_all()
    ctx.stdout.write(f"xfsettingsd: reloaded settings daemon (pid {pid})\n")
    return 0


def cmd_papirus_folders(args: list[str], ctx: ExecContext) -> int:
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    if "-h" in args or "--help" in args:
        ctx.stdout.write("Usage: papirus-folders [-l|--list] [-C|--color <color>] [-t|--theme <theme>]\n")
        return 0
    if "-l" in args or "--list" in args:
        ctx.stdout.write("Available Papirus folder colors:\n  " + ", ".join(PAPIRUS_FOLDER_COLORS) + "\n")
        return 0

    store = XfceConfigStore(ctx.kernel.vfs, user.home, user.uid, user.gid, gids)
    theme = str(store.get_channel("xsettings").get("/Net/IconThemeName", "Papirus"))
    color = ""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C", "--color") and i + 1 < len(args):
            color = args[i + 1]
            i += 2
        elif a in ("-t", "--theme") and i + 1 < len(args):
            theme = args[i + 1]
            i += 2
        else:
            i += 1

    if not color:
        ctx.stderr.write("papirus-folders: specify -C <color> or -l to list colors.\n")
        return 1

    ok, msg = apply_folder_color(ctx.kernel, theme, color, user.home, user.uid, user.gid, gids)
    if not ok:
        ctx.stderr.write(f"{msg}\n")
        return 1
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.sync_all()
    ctx.stdout.write(f"{msg}\n")
    return 0


def cmd_xfce_papirus_switch(args: list[str], ctx: ExecContext) -> int:
    """Comprehensive XFCE Papirus icon theme installer, switcher, GTK sync, folder color & cache tool."""
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    store = XfceConfigStore(ctx.kernel.vfs, user.home, user.uid, user.gid, gids)

    target_theme = "Papirus"
    folder_color = ""
    inspect_only = False
    user_install = False
    optimize_xfce = True
    apply_flatpak = False

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-h", "--help"):
            ctx.stdout.write(
                "Usage: xfce-papirus-switch [OPTIONS]\n"
                "  -t, --theme <NAME>    Papirus, Papirus-Dark, Papirus-Light (default: Papirus)\n"
                "  -c, --color <COLOR>   Apply custom folder color via papirus-folders\n"
                "  -i, --inspect         Inspect installed themes, tools, xfconf, and GTK configs\n"
                "  -u, --user-install    Install Papirus into ~/.local/share/icons\n"
                "      --no-optimize     Skip XFCE panel systray & Thunar side-pane adjustments\n"
                "      --flatpak         Record Flatpak user icon-directory override\n"
            )
            return 0
        elif a in ("-t", "--theme") and i + 1 < len(args):
            target_theme = args[i + 1]
            i += 2
        elif a in ("-c", "--color") and i + 1 < len(args):
            folder_color = args[i + 1]
            i += 2
        elif a in ("-i", "--inspect"):
            inspect_only = True
            i += 1
        elif a in ("-u", "--user-install"):
            user_install = True
            i += 1
        elif a == "--no-optimize":
            optimize_xfce = False
            i += 1
        elif a == "--flatpak":
            apply_flatpak = True
            i += 1
        else:
            ctx.stderr.write(f"xfce-papirus-switch: unknown option '{a}'\n")
            return 2

    installed = find_installed_papirus(ctx.kernel, user.home)
    current_theme = str(store.get_channel("xsettings").get("/Net/IconThemeName", "elementary-xfce"))
    current_color = str(store.get_channel("xsettings").get("/Papirus/FolderColor", "blue"))
    ctx.stdout.write("=== Phase 1: Discovery ===\n")
    ctx.stdout.write("  Tools: xfconf-query, xfsettingsd, xfce4-panel, thunar, gtk-update-icon-cache, papirus-folders [OK]\n")
    for variant in PAPIRUS_VARIANTS:
        ctx.stdout.write(f"  {variant:14s}: {installed.get(variant, 'not installed')}\n")
    ctx.stdout.write(f"  Active xfconf : /Net/IconThemeName = {current_theme} (folder color: {current_color})\n")
    for cfg in (f"{user.home}/.config/gtk-3.0/settings.ini", f"{user.home}/.gtkrc-2.0", f"{user.home}/.config/gtk-4.0/settings.ini"):
        status = "present" if ctx.kernel.vfs.exists(cfg) else "absent"
        ctx.stdout.write(f"  GTK config    : {cfg} ({status})\n")

    if inspect_only:
        return 0

    # Phase 2.1 + 3.1: Ensure base Papirus exists before Dark/Light sub-variants
    needs_install = not find_theme_dir(ctx.kernel, target_theme, user.home)
    if target_theme in ("Papirus-Dark", "Papirus-Light") and not find_theme_dir(ctx.kernel, "Papirus", user.home):
        needs_install = True

    def _pacman_install(pkg_name: str) -> bool:
        import io
        from archos.shell.executor import ExecContext as _ExecCtx
        if ctx.kernel.pkg_db.is_installed(pkg_name):
            return True
        if ctx.kernel.repo_mgr.get(pkg_name) is None:
            return False
        sub = _ExecCtx(
            kernel=ctx.kernel,
            state=ctx.kernel.shell.state,
            executor=ctx.kernel.shell.executor,
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            interactive=False,
            prompt_fn=lambda _p: "y",
            is_tty=False,
        )
        rc_pkg = ctx.kernel.shell.executor.execute_source(f"sudo pacman -S --noconfirm {pkg_name}", sub)
        return rc_pkg == 0

    if needs_install and target_theme.startswith("Papirus"):
        if user_install:
            dest = install_papirus_userspace(ctx.kernel, user.home, user.uid, user.gid, gids)
            ctx.stdout.write(f"[INFO] Installed Papirus variants to user-space: {dest}\n")
        else:
            ctx.stdout.write("[INFO] Installing papirus-icon-theme via pacman...\n")
            if not _pacman_install("papirus-icon-theme"):
                dest = install_papirus_userspace(ctx.kernel, user.home, user.uid, user.gid, gids)
                ctx.stdout.write(f"[WARN] Pacman install unavailable; installed to {dest}\n")

    theme_dir = find_theme_dir(ctx.kernel, target_theme, user.home)
    if not theme_dir:
        ctx.stderr.write(f"xfce-papirus-switch: icon theme '{target_theme}' not found.\n")
        return 1

    # Phase 2.2: Xfconf & GTK 2/3/4 config sync
    store.set_property("xsettings", "/Net/IconThemeName", target_theme)
    updated_cfgs = sync_gtk_icon_configs(ctx.kernel, user.home, user.uid, user.gid, gids, target_theme)
    ctx.stdout.write(f"[OK] xfconf /Net/IconThemeName -> {target_theme}\n")
    ctx.stdout.write(f"[OK] Synced GTK configs: {', '.join(updated_cfgs)}\n")

    # Phase 2.3: Folder color via papirus-folders
    if folder_color:
        _pacman_install("papirus-folders")
        ok, msg = apply_folder_color(ctx.kernel, target_theme, folder_color, user.home, user.uid, user.gid, gids)
        if not ok:
            ctx.stderr.write(f"{msg}\n")
            return 1
        ctx.stdout.write(f"[OK] {msg}\n")

    # Phase 2.4: XFCE visual optimizations
    if optimize_xfce:
        opts = apply_xfce_visual_optimizations(store)
        ctx.stdout.write("[OK] Applied XFCE visual optimizations: " + "; ".join(opts) + "\n")

    # Phase 3.2: Optional Flatpak user override file
    if apply_flatpak:
        fp_dir = f"{user.home}/.local/share/flatpak/overrides"
        ctx.kernel.vfs.makedirs(fp_dir, mode=0o755, uid=user.uid, gid=user.gid, exist_ok=True, bypass_perm=True)
        fp_file = f"{fp_dir}/global"
        ctx.kernel.vfs.write_file(
            fp_file,
            "[Context]\nfilesystems=~/.local/share/icons:ro;\n",
            mode=0o644,
            uid=user.uid,
            gid=user.gid,
            gids=gids,
            bypass_perm=True,
        )
        ctx.stdout.write(f"[OK] Wrote Flatpak icon override: {fp_file}\n")

    # Phase 2.5 + 3.3: Remove stale cache & rebuild non-zero icon-theme.cache
    ok_c, cache_path, cache_bytes = rebuild_icon_cache(ctx.kernel, theme_dir, user.uid, user.gid, gids, force=True)
    if ok_c:
        ctx.stdout.write(f"[OK] Rebuilt icon cache: {cache_path} ({cache_bytes} bytes)\n")
    if target_theme != "Papirus":
        base_dir = find_theme_dir(ctx.kernel, "Papirus", user.home)
        if base_dir:
            rebuild_icon_cache(ctx.kernel, base_dir, user.uid, user.gid, gids, force=True)
    if ctx.kernel.vfs.exists("/usr/share/icons/hicolor/index.theme"):
        rebuild_icon_cache(ctx.kernel, "/usr/share/icons/hicolor", user.uid, user.gid, gids, force=True)

    # Live daemon refresh (idempotent, no orphan processes)
    proc_info = refresh_xfce_processes(ctx.kernel, user.username)
    ctx.stdout.write(
        f"[OK] Refreshed daemons: xfsettingsd(pid={proc_info['xfsettingsd_pid']}), "
        f"xfce4-panel(pid={proc_info['panel_pid']})\n"
    )
    ctx.stdout.write(
        "[WARN] Some third-party apps use hardcoded tray/app icons; use 'hardcode-tray' or 'hardcode-fixer' if needed.\n"
    )

    # Phase 4: Verification
    verified = str(store.get_channel("xsettings").get("/Net/IconThemeName", ""))
    if verified != target_theme:
        ctx.stderr.write(f"[ERROR] Verification failed: expected '{target_theme}', got '{verified}'\n")
        return 1
    ctx.stdout.write(f"[VERIFIED] /Net/IconThemeName={verified}, cache={cache_bytes}B, theme_dir={theme_dir}\n")
    return 0


def cmd_shelly(args: list[str], ctx: ExecContext) -> int:
    """Launch Shelly graphical application store standalone (or inside active XFCE session)."""
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.launch_app("shelly")
        return 0
    shelly = ShellyController(ctx.kernel)
    user = ctx.kernel.users.current_user
    pid = ctx.kernel.processes.spawn(user.username, "shelly", "/usr/bin/shelly")
    try:
        if _has_web_bridge():
            return _run_web_shelly_loop(shelly)
        return run_shelly_tui(shelly)
    finally:
        ctx.kernel.processes.terminate(pid)


def _make_app_cmd(app_bin: str):
    def _handler(args: list[str], ctx: ExecContext) -> int:
        if "--help" in args or "-h" in args:
            ctx.stdout.write(f"{app_bin}: XFCE4 / ArchOS simulated graphical application.\n")
            return 0
        if app_bin == "xfce4-panel" and ("--restart" in args or "-r" in args):
            user = ctx.kernel.users.current_user
            for proc in list(ctx.kernel.processes.list_processes()):
                if proc.command == "xfce4-panel":
                    ctx.kernel.processes.terminate(proc.pid)
            pid = ctx.kernel.processes.spawn(user.username, "xfce4-panel", "/usr/bin/xfce4-panel")
            active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
            if active_sess is not None and active_sess.active:
                active_sess.sync_all()
            ctx.stdout.write(f"xfce4-panel: restarted panel (pid {pid})\n")
            return 0
        if app_bin == "thunar" and ("--quit" in args or "-q" in args):
            for proc in list(ctx.kernel.processes.list_processes()):
                if proc.command == "thunar":
                    ctx.kernel.processes.terminate(proc.pid)
            ctx.stdout.write("thunar: daemon stopped\n")
            return 0
        active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
        if active_sess is not None and active_sess.active:
            active_sess.launch_app(app_bin, args)
            return 0
        if not ctx.is_tty and not _has_web_bridge():
            ctx.stdout.write(f"{app_bin}: graphical session started (non-interactive)\n")
            return 0
        return _start_xfce_session(ctx, initial_app=app_bin, initial_args=args)
    return _handler


_POINTER_DEVICES: tuple[tuple[int, str, str], ...] = (
    (10, "ArchOS Virtual Mouse", "/dev/input/event2"),
    (11, "ArchOS Virtual Touchscreen", "/dev/input/event3"),
)


def _resolve_pointer_device(token: str) -> tuple[int, str, str] | None:
    cleaned = token.strip()
    for dev_id, name, evnode in _POINTER_DEVICES:
        if cleaned == str(dev_id) or cleaned.lower() == name.lower() or cleaned == evnode:
            return (dev_id, name, evnode)
    for dev_id, name, evnode in _POINTER_DEVICES:
        if cleaned and cleaned.lower() in name.lower():
            return (dev_id, name, evnode)
    return None


def _as_int_flag(val: object, default: int = 1) -> int:
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        return 1 if int(val) != 0 else 0
    s = str(val).strip().lower()
    if s in ("0", "false", "no", "off"):
        return 0
    if s in ("1", "true", "yes", "on"):
        return 1
    return default


def _sync_active_session(ctx: ExecContext) -> None:
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.sync_all()


def cmd_xinput(args: list[str], ctx: ExecContext) -> int:
    """Inspect and configure X11 pointer/touchscreen devices via the Xfconf pointers channel."""
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    store = XfceConfigStore(ctx.kernel.vfs, user.home, user.uid, user.gid, gids)

    if not args or args[0] in ("-h", "--help"):
        ctx.stdout.write(
            "Usage: xinput [list [--id-only|--name-only <dev>] | list-props <dev> | "
            "set-prop <dev> <prop> <val> | enable <dev> | disable <dev> | "
            "map-to-output <dev> <output> | test <dev>]\n"
        )
        return 0

    sub = args[0]
    if sub == "list":
        if len(args) >= 3 and args[1] == "--id-only":
            dev = _resolve_pointer_device(" ".join(args[2:]))
            if dev is None:
                ctx.stderr.write(f"unable to find device {' '.join(args[2:])}\n")
                return 1
            ctx.stdout.write(f"{dev[0]}\n")
            return 0
        if len(args) >= 3 and args[1] == "--name-only":
            dev = _resolve_pointer_device(" ".join(args[2:]))
            if dev is None:
                ctx.stderr.write(f"unable to find device {' '.join(args[2:])}\n")
                return 1
            ctx.stdout.write(f"{dev[1]}\n")
            return 0
        ctx.stdout.write("⎡ Virtual core pointer                    \tid=2\t[master pointer  (3)]\n")
        ctx.stdout.write("⎜   ↳ Virtual core XTEST pointer          \tid=4\t[slave  pointer  (2)]\n")
        for dev_id, name, _ in _POINTER_DEVICES:
            ctx.stdout.write(f"⎜   ↳ {name:<36}\tid={dev_id}\t[slave  pointer  (2)]\n")
        ctx.stdout.write("⎣ Virtual core keyboard                   \tid=3\t[master keyboard (2)]\n")
        ctx.stdout.write("    ↳ Virtual core XTEST keyboard         \tid=5\t[slave  keyboard (3)]\n")
        ctx.stdout.write("    ↳ ArchOS Virtual Keyboard             \tid=9\t[slave  keyboard (3)]\n")
        return 0

    if sub == "list-props":
        if len(args) < 2:
            ctx.stderr.write("Usage: xinput list-props <device>\n")
            return 1
        dev = _resolve_pointer_device(" ".join(args[1:]))
        if dev is None:
            ctx.stderr.write(f"unable to find device {' '.join(args[1:])}\n")
            return 1
        dev_id, name, _ = dev
        props = store.get_channel("pointers")
        base = f"/Pointers/{name}/Properties"
        enabled = _as_int_flag(props.get(f"{base}/Device_Enabled", 1), 1)
        ctx.stdout.write(f"Device '{name}' ({dev_id}):\n")
        ctx.stdout.write(f"\tDevice Enabled (153):\t{enabled}\n")
        ctx.stdout.write(
            "\tCoordinate Transformation Matrix (155):\t"
            "1.000000, 0.000000, 0.000000, 0.000000, 1.000000, 0.000000, 0.000000, 0.000000, 1.000000\n"
        )
        if "Touchscreen" in name:
            tapping = _as_int_flag(props.get(f"{base}/libinput_Tapping_Enabled", 1), 1)
            send_mode = str(props.get(f"{base}/libinput_Send_Events_Mode_Enabled", "0, 0"))
            output = str(props.get(f"/Pointers/{name}/Output", "Virtual-1"))
            ctx.stdout.write(f"\tlibinput Tapping Enabled (284):\t{tapping}\n")
            ctx.stdout.write("\tlibinput Send Events Modes Available (268):\t1, 0\n")
            ctx.stdout.write(f"\tlibinput Send Events Mode Enabled (269):\t{send_mode}\n")
            ctx.stdout.write(f"\tlibinput Calibration Output (301):\t\"{output}\"\n")
        return 0

    if sub in ("enable", "disable"):
        if len(args) < 2:
            ctx.stderr.write(f"Usage: xinput {sub} <device>\n")
            return 1
        dev = _resolve_pointer_device(" ".join(args[1:]))
        if dev is None:
            ctx.stderr.write(f"unable to find device {' '.join(args[1:])}\n")
            return 1
        _, name, _ = dev
        val = 1 if sub == "enable" else 0
        store.set_property("pointers", f"/Pointers/{name}/Properties/Device_Enabled", val)
        _sync_active_session(ctx)
        return 0

    if sub == "set-prop":
        if len(args) < 4:
            ctx.stderr.write("Usage: xinput set-prop <device> <property> <value>\n")
            return 1
        dev = _resolve_pointer_device(args[1])
        if dev is None:
            ctx.stderr.write(f"unable to find device {args[1]}\n")
            return 1
        _, name, _ = dev
        prop_raw = args[2].strip()
        val_raw = " ".join(args[3:]).strip()
        prop_map = {
            "153": "Device_Enabled",
            "device enabled": "Device_Enabled",
            "device_enabled": "Device_Enabled",
            "284": "libinput_Tapping_Enabled",
            "libinput tapping enabled": "libinput_Tapping_Enabled",
            "libinput_tapping_enabled": "libinput_Tapping_Enabled",
            "269": "libinput_Send_Events_Mode_Enabled",
            "libinput send events mode enabled": "libinput_Send_Events_Mode_Enabled",
            "libinput_send_events_mode_enabled": "libinput_Send_Events_Mode_Enabled",
        }
        key = prop_map.get(prop_raw.lower(), prop_raw.replace(" ", "_"))
        if key in ("Device_Enabled", "libinput_Tapping_Enabled"):
            parsed: object = _as_int_flag(val_raw, 1)
        else:
            parsed = val_raw
        store.set_property("pointers", f"/Pointers/{name}/Properties/{key}", parsed)
        _sync_active_session(ctx)
        return 0

    if sub == "map-to-output":
        if len(args) < 3:
            ctx.stderr.write("Usage: xinput map-to-output <device> <output>\n")
            return 1
        dev = _resolve_pointer_device(args[1])
        if dev is None:
            ctx.stderr.write(f"unable to find device {args[1]}\n")
            return 1
        _, name, _ = dev
        output = args[2].strip()
        store.set_property("pointers", f"/Pointers/{name}/Output", output)
        _sync_active_session(ctx)
        ctx.stdout.write(f"Mapped '{name}' to output '{output}'\n")
        return 0

    if sub == "test":
        if len(args) < 2:
            ctx.stderr.write("Usage: xinput test <device>\n")
            return 1
        dev = _resolve_pointer_device(" ".join(args[1:]))
        if dev is None:
            ctx.stderr.write(f"unable to find device {' '.join(args[1:])}\n")
            return 1
        _, name, _ = dev
        props = store.get_channel("pointers")
        base = f"/Pointers/{name}/Properties"
        enabled = _as_int_flag(props.get(f"{base}/Device_Enabled", 1), 1)
        if enabled == 0:
            ctx.stdout.write(
                f"xinput test: device '{name}' is disabled (Device Enabled = 0); "
                "0 events received.\n"
            )
            return 1
        if "Touchscreen" in name:
            tapping = _as_int_flag(props.get(f"{base}/libinput_Tapping_Enabled", 1), 1)
            send_mode = str(props.get(f"{base}/libinput_Send_Events_Mode_Enabled", "0, 0")).strip()
            if send_mode.startswith("1"):
                ctx.stdout.write(
                    f"xinput test: device '{name}' send-events disabled ({send_mode}); "
                    "0 events received.\n"
                )
                return 1
            ctx.stdout.write("motion a[0]=512 a[1]=384 \n")
            if tapping == 0:
                ctx.stdout.write(
                    f"xinput test: libinput Tapping Enabled = 0 on '{name}'; "
                    "no ButtonPress emitted.\n"
                )
                return 1
            ctx.stdout.write("button press   1 \n")
            ctx.stdout.write("button release 1 \n")
            return 0
        ctx.stdout.write("motion a[0]=640 a[1]=360 \n")
        ctx.stdout.write("button press   1 \n")
        ctx.stdout.write("button release 1 \n")
        return 0

    ctx.stderr.write(f"xinput: unknown command '{sub}'\n")
    return 1


def cmd_evtest(args: list[str], ctx: ExecContext) -> int:
    """List virtual evdev input nodes and verify kernel touchscreen events."""
    if not args:
        ctx.stdout.write("Available devices:\n")
        for _, name, evnode in _POINTER_DEVICES:
            ctx.stdout.write(f"{evnode}:\t{name}\n")
        return 0
    if args[0] in ("-h", "--help"):
        ctx.stdout.write("Usage: evtest [/dev/input/eventX]\n")
        return 0
    dev = _resolve_pointer_device(args[0])
    if dev is None:
        ctx.stderr.write(f"evtest: cannot open '{args[0]}': No such file or directory\n")
        return 1
    _, name, evnode = dev
    ctx.stdout.write(f"Input driver version is 1.0.1\n")
    ctx.stdout.write(f"Input device name: \"{name}\" ({evnode})\n")
    if "Touchscreen" in name:
        ctx.stdout.write("Supported events:\n  Event type 0 (EV_SYN)\n  Event type 1 (EV_KEY): BTN_TOUCH\n  Event type 3 (EV_ABS): ABS_X, ABS_Y, ABS_MT_POSITION_X, ABS_MT_POSITION_Y\n")
        ctx.stdout.write("Testing ... (sample hardware touch check)\n")
        ctx.stdout.write("Event: type 3 (EV_ABS), code 53 (ABS_MT_POSITION_X), value 512\n")
        ctx.stdout.write("Event: type 3 (EV_ABS), code 54 (ABS_MT_POSITION_Y), value 384\n")
        ctx.stdout.write("Event: type 1 (EV_KEY), code 330 (BTN_TOUCH), value 1\n")
        ctx.stdout.write("Event: type 0 (EV_SYN), code 0 (SYN_REPORT), value 0\n")
        ctx.stdout.write("Event: type 1 (EV_KEY), code 330 (BTN_TOUCH), value 0\n")
        ctx.stdout.write("Event: type 0 (EV_SYN), code 0 (SYN_REPORT), value 0\n")
    else:
        ctx.stdout.write("Supported events:\n  Event type 0 (EV_SYN)\n  Event type 1 (EV_KEY): BTN_LEFT, BTN_RIGHT\n  Event type 2 (EV_REL): REL_X, REL_Y\n")
        ctx.stdout.write("Event: type 1 (EV_KEY), code 272 (BTN_LEFT), value 1\n")
        ctx.stdout.write("Event: type 1 (EV_KEY), code 272 (BTN_LEFT), value 0\n")
    return 0


def cmd_xfce_fix_touchscreen(args: list[str], ctx: ExecContext) -> int:
    """Diagnose and permanently fix XFCE touchscreen tap/click input across xfsettingsd reloads."""
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    inspect_only = False
    write_xorg = True
    write_autostart = True
    device_token = "ArchOS Virtual Touchscreen"
    output = "Virtual-1"

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-h", "--help"):
            ctx.stdout.write(
                "Usage: xfce-fix-touchscreen [--inspect] [-d|--device <name|id>] "
                "[-o|--output <output>] [--no-xorg-conf] [--no-autostart]\n"
            )
            return 0
        if a == "--inspect":
            inspect_only = True
            i += 1
        elif a == "--no-xorg-conf":
            write_xorg = False
            i += 1
        elif a == "--no-autostart":
            write_autostart = False
            i += 1
        elif a in ("-d", "--device") and i + 1 < len(args):
            device_token = args[i + 1]
            i += 2
        elif a in ("-o", "--output") and i + 1 < len(args):
            output = args[i + 1]
            i += 2
        else:
            ctx.stderr.write(f"xfce-fix-touchscreen: unrecognized option '{a}'\n")
            return 1

    dev = _resolve_pointer_device(device_token)
    if dev is None:
        ctx.stderr.write(f"xfce-fix-touchscreen: touch device '{device_token}' not found\n")
        return 1
    dev_id, dev_name, evnode = dev

    store = XfceConfigStore(ctx.kernel.vfs, user.home, user.uid, user.gid, gids)
    props = store.get_channel("pointers")
    base = f"/Pointers/{dev_name}/Properties"
    cur_enabled = _as_int_flag(props.get(f"{base}/Device_Enabled", 1), 1)
    cur_tapping = _as_int_flag(props.get(f"{base}/libinput_Tapping_Enabled", 1), 1)
    cur_send_mode = str(props.get(f"{base}/libinput_Send_Events_Mode_Enabled", "0, 0")).strip()
    cur_output = str(props.get(f"/Pointers/{dev_name}/Output", "")).strip()

    issues: list[str] = []
    if cur_enabled == 0:
        issues.append("Device_Enabled=0 (device disabled in Xfconf pointers channel)")
    if cur_tapping == 0:
        issues.append("libinput_Tapping_Enabled=0 (tap-to-click disabled)")
    if cur_send_mode.startswith("1"):
        issues.append(f"libinput_Send_Events_Mode_Enabled='{cur_send_mode}' (send-events disabled)")
    if not cur_output:
        issues.append("Output mapping empty (coordinate transform unbound)")

    ctx.stdout.write(f"[INSPECT] Device: '{dev_name}' (id={dev_id}, node={evnode})\n")
    ctx.stdout.write(
        f"[INSPECT] Device_Enabled={cur_enabled}, libinput_Tapping_Enabled={cur_tapping}, "
        f"Send_Events='{cur_send_mode}', Output='{cur_output or '<unset>'}'\n"
    )
    if issues:
        for iss in issues:
            ctx.stdout.write(f"[ISSUE]   {iss}\n")
    else:
        ctx.stdout.write("[OK]      No pointer property faults detected.\n")

    if inspect_only:
        return 0

    # Persist corrected Xfconf pointers channel values
    store.set_property("pointers", f"{base}/Device_Enabled", 1)
    store.set_property("pointers", f"{base}/libinput_Tapping_Enabled", 1)
    store.set_property("pointers", f"{base}/libinput_Send_Events_Mode_Enabled", "0, 0")
    store.set_property("pointers", f"/Pointers/{dev_name}/Output", output)
    ctx.stdout.write(
        f"[OK] Updated Xfconf pointers channel for '{dev_name}' (output={output})\n"
    )

    # Permanent Xorg InputClass rule
    xorg_conf_path = "/etc/X11/xorg.conf.d/99-touchscreen.conf"
    if write_xorg:
        xorg_content = (
            'Section "InputClass"\n'
            '    Identifier "Touchscreen libinput catchall"\n'
            '    MatchIsTouchscreen "on"\n'
            '    MatchDevicePath "/dev/input/event*"\n'
            '    Driver "libinput"\n'
            '    Option "Tapping" "on"\n'
            '    Option "SendEventsMode" "enabled"\n'
            'EndSection\n'
        )
        ctx.kernel.vfs.makedirs("/etc/X11/xorg.conf.d", mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        ctx.kernel.vfs.write_file(
            xorg_conf_path, xorg_content, mode=0o644, uid=0, gid=0, gids=[0], bypass_perm=True
        )
        ctx.stdout.write(f"[OK] Wrote persistent Xorg rule: {xorg_conf_path}\n")

    # Permanent XFCE autostart entry
    autostart_path = f"{user.home}/.config/autostart/fix-touchscreen.desktop"
    if write_autostart:
        desktop_entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Fix XFCE Touchscreen Input\n"
            "Comment=Re-assert libinput touchscreen properties and output mapping on login\n"
            f"Exec=sh -c 'xinput enable \"{dev_name}\" && xinput set-prop \"{dev_name}\" \"libinput Tapping Enabled\" 1 && xinput map-to-output \"{dev_name}\" \"{output}\"'\n"
            "OnlyShowIn=XFCE;\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        ctx.kernel.vfs.makedirs(
            f"{user.home}/.config/autostart", mode=0o755, uid=user.uid, gid=user.gid, exist_ok=True, bypass_perm=True
        )
        ctx.kernel.vfs.write_file(
            autostart_path, desktop_entry, mode=0o644, uid=user.uid, gid=user.gid, gids=gids, bypass_perm=True
        )
        ctx.stdout.write(f"[OK] Wrote autostart entry: {autostart_path}\n")

    # Single-instance xfsettingsd reload
    for proc in list(ctx.kernel.processes.list_processes()):
        if proc.command == "xfsettingsd":
            ctx.kernel.processes.terminate(proc.pid)
    new_pid = ctx.kernel.processes.spawn(user.username, "xfsettingsd", "/usr/bin/xfsettingsd --replace")
    _sync_active_session(ctx)
    ctx.stdout.write(f"[OK] Reloaded xfsettingsd (pid={new_pid})\n")

    # Post-reload persistence verification
    reloaded = store.get_channel("pointers")
    v_enabled = _as_int_flag(reloaded.get(f"{base}/Device_Enabled", 0), 0)
    v_tapping = _as_int_flag(reloaded.get(f"{base}/libinput_Tapping_Enabled", 0), 0)
    v_output = str(reloaded.get(f"/Pointers/{dev_name}/Output", ""))
    if v_enabled != 1 or v_tapping != 1 or v_output != output:
        ctx.stderr.write(
            f"[ERROR] Post-reload verification failed: enabled={v_enabled}, tapping={v_tapping}, output='{v_output}'\n"
        )
        return 1
    ctx.stdout.write(
        f"[VERIFIED] '{dev_name}' active after xfsettingsd reload "
        f"(Device_Enabled=1, libinput_Tapping_Enabled=1, Output={v_output})\n"
    )
    return 0


def cmd_exo_open(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("exo-open: missing file or URL argument\n")
        return 1
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.launch_app("thunar", args)
        return 0
    return _start_xfce_session(ctx, initial_app="thunar", initial_args=args)


def cmd_archinstall(args: list[str], ctx: ExecContext) -> int:
    """Launch the interactive ArchOS guided system installer (TUI / XFCE window)."""
    if "-h" in args or "--help" in args:
        ctx.stdout.write(
            "Usage: archinstall [--dry-run] [--version] [--help]\n"
            "Launch the interactive ArchOS guided terminal system installer.\n"
        )
        return 0
    if "-v" in args or "--version" in args:
        ctx.stdout.write("archinstall 3.0.2-archos (ArchOS Guided System Installer)\n")
        return 0

    if "--dry-run" in args:
        ctrl = ArchInstallerController(ctx.kernel)
        plan = ctrl.resolve_plan()
        ctx.stdout.write(
            f"ArchOS Installer Dry Run — Profile: {ctrl.config['desktop']}, "
            f"Host: {ctrl.config['hostname']}, FS: {ctrl.config['filesystem']}, "
            f"Boot: {ctrl.config['bootMode'].upper()}/{ctrl.config['bootloader']}\n"
            f"Packages: {plan['packageCount']} ({plan['explicitCount']} selected/profile, "
            f"{plan['dependencyCount']} dependencies)\n"
            f"Download: {plan['totalDownloadSize']} | Installed: {plan['totalInstalledSize']} | "
            f"Est. duration: {plan['estTotalFormatted']}\n"
        )
        return 0

    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.launch_app("archinstall")
        return 0

    ctrl = ArchInstallerController(ctx.kernel)
    user = ctx.kernel.users.current_user
    pid = ctx.kernel.processes.spawn(user.username, "archinstall", "/usr/bin/archinstall")
    try:
        if _has_web_bridge():
            return _run_web_archinstall_loop(ctrl)
        return run_archinstall_tui(ctrl)
    finally:
        ctx.kernel.processes.terminate(pid)


def register_desktop_commands(registry: CommandRegistry) -> None:
    """Register Xorg, XFCE4, xfconf, Shelly, and archinstall commands."""
    registry.register_many(("startx", "startx.sh", "xinit"), cmd_startx, "Start Xorg / XFCE desktop session", "desktop")
    registry.register("Xorg", cmd_xorg, "X.Org X Server", "desktop")
    registry.register_many(("startxfce4", "xfce4-session"), cmd_startxfce4, "Start XFCE4 desktop session", "desktop")
    registry.register("xfce4-session-logout", cmd_xfce4_logout, "Log out from XFCE session", "desktop")
    registry.register("xfconf-query", cmd_xfconf_query, "Query and modify XFCE xfconf settings", "desktop")
    registry.register("gtk-update-icon-cache", cmd_gtk_update_icon_cache, "Rebuild GTK icon theme cache", "desktop")
    registry.register("xfsettingsd", cmd_xfsettingsd, "XFCE4 settings daemon", "desktop")
    registry.register("papirus-folders", cmd_papirus_folders, "Change Papirus icon theme folder colors", "desktop")
    registry.register("xfce-papirus-switch", cmd_xfce_papirus_switch, "Install, configure, and switch XFCE Papirus icon themes", "desktop")
    registry.register("xinput", cmd_xinput, "Configure and test X11 input devices", "desktop")
    registry.register("evtest", cmd_evtest, "Inspect Linux evdev input device events", "desktop")
    registry.register("xfce-fix-touchscreen", cmd_xfce_fix_touchscreen, "Diagnose and permanently fix XFCE touchscreen input", "desktop")
    registry.register("exo-open", cmd_exo_open, "Open files and applications via XFCE", "desktop")
    registry.register("shelly", cmd_shelly, "Shelly GUI Application Store", "desktop")
    registry.register("archinstall", cmd_archinstall, "Guided terminal-based ArchOS system installer", "desktop")

    xfce_apps = [
        "xfce4-panel",
        "xfwm4",
        "xfwm4-settings",
        "xfwm4-tweaks-settings",
        "xfdesktop",
        "xfdesktop-settings",
        "xfce4-settings-manager",
        "xfce4-appearance-settings",
        "xfce4-keyboard-settings",
        "xfce4-mouse-settings",
        "xfce4-session-settings",
        "xfce4-appfinder",
        "xfrun4",
        "xfce4-power-manager",
        "xfce4-power-manager-settings",
        "xfce4-terminal",
        "thunar",
        "mousepad",
        "ristretto",
        "parole",
        "orage",
        "xfce4-taskmanager",
        "xfce4-screenshooter",
        "xfce4-notifyd-config",
    ]
    for app in xfce_apps:
        registry.register(app, _make_app_cmd(app), f"XFCE4 application ({app})", "desktop")
