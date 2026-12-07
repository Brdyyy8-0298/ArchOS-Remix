"""Interactive system monitors (htop, btop, top) and system fetchers (fastfetch, neofetch)."""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


_ARCH_LOGO = [
    "                   -`                 ",
    "                  .o+`                ",
    "                 `ooo/                ",
    "                `+oooo:               ",
    "               `+oooooo:              ",
    "               -+oooooo+:             ",
    "             `/:-:++oooo+:            ",
    "            `/++++/+++++++:           ",
    "           `/++++++++++++++:          ",
    "          `/+++ooooooooooooo/`        ",
    "         ./ooosssso++osssssso+`       ",
    "        .oossssso-````/ossssss+`      ",
    "       -osssssso.      :ssssssso.     ",
    "      :osssssss/        osssso+++.    ",
    "     /ossssssss/        +ssssooo/-    ",
    "   `/ossssso+/:-        -:/+osssso+-  ",
    "  `+sso+:-`                 `.-/+oso: ",
    " `++:.                           `-/+/",
    " .`                                 `/",
]


def cmd_fetch(args: list[str], ctx: ExecContext, tool: str = "fastfetch") -> int:
    cfg = ctx.kernel.config
    user = ctx.kernel.users.current_username
    host = cfg.get_hostname()
    pkg_count = len(ctx.kernel.pacman.db.installed)
    secs = int(ctx.kernel.processes.uptime_seconds())
    mins, s = divmod(secs, 60)
    hrs, m = divmod(mins, 60)
    up_str = f"{hrs} hours, {m} mins" if hrs else f"{m} mins, {s} secs"
    used_mem_mib = (ctx.kernel.processes.total_rss_kb() + 512000) // 1024
    tot_mem_mib = cfg.total_mem_kb // 1024
    used_disk_gb = (ctx.kernel.vfs.total_used_bytes() + 1850 * 1024 * 1024) / (1024**3)
    use_color = ctx.state.use_color and ctx.is_tty

    info = [
        f"{colorize(user, ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}@{colorize(host, ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}",
        "-" * (len(user) + len(host) + 1),
        f"{colorize('OS', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {cfg.distro_name} {cfg.arch}",
        f"{colorize('Host', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: ArchOS Simulated Machine",
        f"{colorize('Kernel', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {cfg.kernel_release}",
        f"{colorize('Uptime', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {up_str}",
        f"{colorize('Packages', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {pkg_count} (pacman)",
        f"{colorize('Shell', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: bash 5.2.037",
        f"{colorize('Terminal', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {ctx.state.env.get('TERM', 'xterm-256color')}",
        f"{colorize('CPU', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {cfg.cpu_model} ({cfg.cpu_cores})",
        f"{colorize('Memory', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {used_mem_mib} MiB / {tot_mem_mib} MiB",
        f"{colorize('Disk (/)', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {used_disk_gb:.2f} GiB / 64.00 GiB (ext4)",
        f"{colorize('Local IP', ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color)}: {cfg.interfaces['enp0s3'].ipv4}/{cfg.interfaces['enp0s3'].cidr}",
        "",
        "".join(colorize("   ", bg) for bg in (ANSI.BG_BLACK, ANSI.BG_RED, ANSI.BG_GREEN, ANSI.BG_YELLOW, ANSI.BG_BLUE, ANSI.BG_MAGENTA, ANSI.BG_CYAN, ANSI.BG_WHITE)) if use_color else "",
    ]

    total_rows = max(len(_ARCH_LOGO), len(info))
    for i in range(total_rows):
        left = colorize(_ARCH_LOGO[i], ANSI.BRIGHT_CYAN, enabled=use_color) if i < len(_ARCH_LOGO) else " " * 38
        right = info[i] if i < len(info) else ""
        ctx.stdout.write(f"{left}  {right}\n")
    return 0


def _bar(pct: float, width: int = 24) -> str:
    filled = int(max(0.0, min(100.0, pct)) / 100.0 * width)
    return "[" + colorize("|" * filled, ANSI.BRIGHT_GREEN) + " " * (width - filled) + f" {pct:5.1f}%]"


def cmd_htop(args: list[str], ctx: ExecContext, mode: str = "htop") -> int:
    if not ctx.is_tty or not is_interactive_tty():
        from archos.commands.system import cmd_ps

        return cmd_ps(["aux"], ctx)

    sort_key = "cpu"
    selected_idx = 0
    status_msg = ""

    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            while True:
                cols, rows = get_terminal_size()
                procs = ctx.kernel.processes.list_processes()
                if sort_key == "cpu":
                    procs.sort(key=lambda p: (-p.cpu_pct, p.pid))
                elif sort_key == "mem":
                    procs.sort(key=lambda p: (-p.mem_pct, p.pid))
                else:
                    procs.sort(key=lambda p: p.pid)

                selected_idx = max(0, min(selected_idx, max(0, len(procs) - 1)))
                ctx.stdout.write(ANSI.CLEAR_SCREEN)

                cfg = ctx.kernel.config
                used_kb = ctx.kernel.processes.total_rss_kb() + 512000
                mem_pct = min(99.0, used_kb / cfg.total_mem_kb * 100.0)
                cpu_total = min(98.0, sum(p.cpu_pct for p in procs) + random.uniform(0.8, 3.2))
                secs = int(ctx.kernel.processes.uptime_seconds())
                up_fmt = f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}:{secs % 60:02d}"

                if mode == "btop":
                    ctx.stdout.write(colorize(f" btop++ — ArchOS ({cfg.get_hostname()})   Uptime: {up_fmt}   Procs: {len(procs)} ", ANSI.BRIGHT_CYAN, ANSI.BOLD) + "\r\n")
                    ctx.stdout.write(f" CPU [{cpu_total:5.1f}%] {'█' * int(cpu_total / 4):<25}  Mem [{used_kb // 1024} MiB / {cfg.total_mem_kb // 1024} MiB] ({mem_pct:.1f}%)\r\n")
                    ctx.stdout.write(f" Net enp0s3: 192.168.1.42  RX {cfg.interfaces['enp0s3'].rx_bytes // 1024} KiB  TX {cfg.interfaces['enp0s3'].tx_bytes // 1024} KiB\r\n")
                else:
                    ctx.stdout.write(f"  CPU {_bar(cpu_total, 24)}   Tasks: {len(procs)}, 1 running\r\n")
                    ctx.stdout.write(f"  Mem {_bar(mem_pct, 24)}   Uptime: {up_fmt}   Load: 0.14 0.11 0.08\r\n")
                    ctx.stdout.write(f"  Swp {_bar(0.0, 24)}   Mem: {used_kb // 1024}M/{cfg.total_mem_kb // 1024}M\r\n")

                header = f"  {'PID':>5} {'USER':<9} {'PRI':>3} {'NI':>3} {'VIRT':>7} {'RES':>6} {'S':1} {'CPU%':>5} {'MEM%':>5}  COMMAND"
                ctx.stdout.write(colorize(header[:cols].ljust(cols), ANSI.REVERSE) + "\r\n")

                list_h = max(3, rows - 6)
                for i in range(list_h):
                    if i >= len(procs):
                        ctx.stdout.write("\r\n")
                        continue
                    p = procs[i]
                    line = (
                        f"  {p.pid:5d} {p.user:<9} {p.priority:3d} {p.nice:3d} "
                        f"{p.vsz_kb:6d}K {p.rss_kb:5d}K {p.state:1} {p.cpu_pct:5.1f} {p.mem_pct:5.1f}  {p.cmdline}"
                    )[:cols]
                    if i == selected_idx and mode != "top":
                        ctx.stdout.write(colorize(line.ljust(cols), ANSI.REVERSE) + "\r\n")
                    else:
                        ctx.stdout.write(line + "\r\n")

                footer = status_msg or f" [Sort: {sort_key.upper()}]  Up/Down:Select  s:Sort(CPU/MEM/PID)  k:Kill  q:Quit"
                ctx.stdout.write(ANSI.move_to(rows, 1) + colorize(footer[:cols].ljust(cols), ANSI.REVERSE))
                ctx.stdout.flush()
                status_msg = ""

                key = read_key(timeout=0.5)
                if key in ("q", "Q", "ESC", "CTRL_C", "F10"):
                    break
                elif key in ("UP", "k"):
                    if key == "k" and mode != "top" and procs:
                        target_p = procs[selected_idx]
                        if ctx.kernel.processes.terminate(target_p.pid):
                            status_msg = f"Terminated PID {target_p.pid} ({target_p.command})"
                        else:
                            status_msg = f"Cannot kill PID {target_p.pid}"
                    else:
                        selected_idx = max(0, selected_idx - 1)
                elif key in ("DOWN", "j"):
                    selected_idx = min(len(procs) - 1, selected_idx + 1)
                elif key in ("s", "F6"):
                    order = ("cpu", "mem", "pid")
                    sort_key = order[(order.index(sort_key) + 1) % len(order)]
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def register_monitor_commands(registry: CommandRegistry) -> None:
    registry.register("fastfetch", lambda a, c: cmd_fetch(a, c, "fastfetch"), "Fast system information tool", "system")
    registry.register("neofetch", lambda a, c: cmd_fetch(a, c, "neofetch"), "CLI system information tool", "system")
    registry.register("htop", lambda a, c: cmd_htop(a, c, "htop"), "Interactive process viewer", "system")
    registry.register("btop", lambda a, c: cmd_htop(a, c, "btop"), "Resource monitor dashboard", "system")
    registry.register("top", lambda a, c: cmd_htop(a, c, "top"), "Display Linux processes", "system")
