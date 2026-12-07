"""Dual-mode GUI bridge (Web GUI OSC channel + Native Python TUI) and desktop CLI commands."""

from __future__ import annotations

import json
import os
import select
import sys
from typing import TYPE_CHECKING, Any

from archos.applications.shelly import ShellyController
from archos.core.exceptions import ShellExit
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

    try:
        while session.active:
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
                    session.active = False
                    session.exit_action = "logout"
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
                    session.dispatch_event(event)
                    if session.active:
                        _emit_gui_state(session.serialize(), req_id=last_req_id)
                        last_req_id = None
                    else:
                        break
    finally:
        _emit_gui_state({"mode": "none"}, req_id=last_req_id)
    return session.exit_action or "logout"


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
        else:
            i += 1

    if list_flag and not channel:
        ctx.stdout.write("Channels:\n")
        for ch in store.list_channels():
            ctx.stdout.write(f"  {ch}\n")
        return 0

    if not channel:
        ctx.stderr.write("Usage: xfconf-query -c <channel> [-l] [-p <property>] [-s <value>]\n")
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
        if set_val.lower() in ("true", "false"):
            parsed_val = set_val.lower() == "true"
        elif set_val.lstrip("-").isdigit():
            parsed_val = int(set_val)
        store.set_property(channel, prop, parsed_val)
        return 0

    if prop not in props:
        ctx.stderr.write(f'Property "{prop}" does not exist on channel "{channel}".\n')
        return 1
    ctx.stdout.write(f"{props[prop]}\n")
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
        active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
        if active_sess is not None and active_sess.active:
            active_sess.launch_app(app_bin, args)
            return 0
        if not ctx.is_tty and not _has_web_bridge():
            ctx.stdout.write(f"{app_bin}: graphical session started (non-interactive)\n")
            return 0
        return _start_xfce_session(ctx, initial_app=app_bin, initial_args=args)
    return _handler


def cmd_exo_open(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("exo-open: missing file or URL argument\n")
        return 1
    active_sess = getattr(ctx.kernel, "_active_desktop_session", None)
    if active_sess is not None and active_sess.active:
        active_sess.launch_app("thunar", args)
        return 0
    return _start_xfce_session(ctx, initial_app="thunar", initial_args=args)


def register_desktop_commands(registry: CommandRegistry) -> None:
    """Register Xorg, XFCE4, xfconf, and Shelly commands."""
    registry.register_many(("startx", "startx.sh", "xinit"), cmd_startx, "Start Xorg / XFCE desktop session", "desktop")
    registry.register("Xorg", cmd_xorg, "X.Org X Server", "desktop")
    registry.register_many(("startxfce4", "xfce4-session"), cmd_startxfce4, "Start XFCE4 desktop session", "desktop")
    registry.register("xfce4-session-logout", cmd_xfce4_logout, "Log out from XFCE session", "desktop")
    registry.register("xfconf-query", cmd_xfconf_query, "Query and modify XFCE xfconf settings", "desktop")
    registry.register("exo-open", cmd_exo_open, "Open files and applications via XFCE", "desktop")
    registry.register("shelly", cmd_shelly, "Shelly GUI Application Store", "desktop")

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
