"""System information, hardware inspection, process, and systemd service commands."""

from __future__ import annotations

import calendar
import datetime
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def cmd_uname(args: list[str], ctx: ExecContext) -> int:
    cfg = ctx.kernel.config
    if not args or "-s" in args:
        if not args:
            ctx.stdout.write("Linux\n")
            return 0
    if "-a" in args:
        ctx.stdout.write(
            f"Linux {cfg.get_hostname()} {cfg.kernel_release} "
            f"#1 SMP PREEMPT_DYNAMIC {cfg.arch} GNU/Linux\n"
        )
        return 0
    parts = []
    if "-s" in args:
        parts.append("Linux")
    if "-n" in args:
        parts.append(cfg.get_hostname())
    if "-r" in args:
        parts.append(cfg.kernel_release)
    if "-v" in args:
        parts.append("#1 SMP PREEMPT_DYNAMIC")
    if "-m" in args or "-p" in args or "-i" in args:
        parts.append(cfg.arch)
    if "-o" in args:
        parts.append("GNU/Linux")
    ctx.stdout.write(" ".join(parts or ["Linux"]) + "\n")
    return 0


def cmd_hostname(args: list[str], ctx: ExecContext) -> int:
    if args and not args[0].startswith("-"):
        if ctx.kernel.users.current_user.uid != 0:
            ctx.stderr.write("hostname: you must be root to change the host name\n")
            return 1
        ctx.kernel.config.set_hostname(args[0])
        ctx.state.env["HOSTNAME"] = args[0]
        return 0
    if "-i" in args or "-I" in args:
        ips = [iface.ipv4 for name, iface in ctx.kernel.config.interfaces.items() if name != "lo"]
        ctx.stdout.write(" ".join(ips or ["127.0.0.1"]) + "\n")
        return 0
    ctx.stdout.write(ctx.kernel.config.get_hostname() + "\n")
    return 0


def cmd_uptime(args: list[str], ctx: ExecContext) -> int:
    secs = int(ctx.kernel.processes.uptime_seconds())
    mins, s = divmod(secs, 60)
    hrs, m = divmod(mins, 60)
    if "-p" in args:
        ctx.stdout.write(f"up {hrs} hours, {m} minutes\n" if hrs else f"up {m} minutes\n")
        return 0
    now_str = time.strftime("%H:%M:%S")
    up_disp = f"{hrs}:{m:02d}" if hrs else f"{m} min"
    ctx.stdout.write(f" {now_str} up {up_disp},  1 user,  load average: 0.14, 0.11, 0.08\n")
    return 0


def cmd_whoami(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(ctx.kernel.users.current_user.username + "\n")
    return 0


def cmd_id(args: list[str], ctx: ExecContext) -> int:
    target = args[0] if args and not args[0].startswith("-") else ctx.kernel.users.current_username
    user = ctx.kernel.users.get_user(target)
    if not user:
        ctx.stderr.write(f"id: '{target}': no such user\n")
        return 1
    groups = ctx.kernel.users.get_user_groups(user.username)
    if "-u" in args:
        ctx.stdout.write(f"{user.uid}\n")
        return 0
    if "-g" in args:
        ctx.stdout.write(f"{user.gid}\n")
        return 0
    if "-un" in args:
        ctx.stdout.write(f"{user.username}\n")
        return 0
    pg = ctx.kernel.users.get_group_by_gid(user.gid)
    pg_name = pg.name if pg else str(user.gid)
    g_list = ",".join(f"{g.gid}({g.name})" for g in groups)
    ctx.stdout.write(f"uid={user.uid}({user.username}) gid={user.gid}({pg_name}) groups={g_list}\n")
    return 0


def cmd_date(args: list[str], ctx: ExecContext) -> int:
    now = datetime.datetime.now()
    for a in args:
        if a.startswith("+"):
            ctx.stdout.write(now.strftime(a[1:]) + "\n")
            return 0
    ctx.stdout.write(now.strftime("%a %b %e %H:%M:%S %Z %Y") + "\n")
    return 0


def cmd_cal(args: list[str], ctx: ExecContext) -> int:
    now = datetime.datetime.now()
    year, month = now.year, now.month
    nums = [int(a) for a in args if a.isdigit()]
    if len(nums) == 1:
        year = nums[0]
        ctx.stdout.write(calendar.TextCalendar().formatyear(year))
        return 0
    if len(nums) >= 2:
        month, year = nums[0], nums[1]
    ctx.stdout.write(calendar.TextCalendar().formatmonth(year, month))
    return 0


def cmd_free(args: list[str], ctx: ExecContext) -> int:
    human = "-h" in args
    mega = "-m" in args
    cfg = ctx.kernel.config
    total = cfg.total_mem_kb
    used = ctx.kernel.processes.total_rss_kb() + 512000
    buff_cache = 420000
    free = max(65536, total - used - buff_cache)
    avail = free + buff_cache - 80000

    def fmt(kb: int) -> str:
        if human:
            if kb >= 1024 * 1024:
                return f"{kb / (1024 * 1024):.1f}Gi"
            if kb >= 1024:
                return f"{kb / 1024:.0f}Mi"
            return f"{kb}Ki"
        if mega:
            return str(kb // 1024)
        return str(kb)

    ctx.stdout.write(f"{'':15} {'total':>9} {'used':>9} {'free':>9} {'shared':>9} {'buff/cache':>10} {'available':>9}\n")
    ctx.stdout.write(
        f"{'Mem:':15} {fmt(total):>9} {fmt(used):>9} {fmt(free):>9} {fmt(32768):>9} {fmt(buff_cache):>10} {fmt(avail):>9}\n"
    )
    ctx.stdout.write(
        f"{'Swap:':15} {fmt(cfg.swap_total_kb):>9} {fmt(0):>9} {fmt(cfg.swap_total_kb):>9}\n"
    )
    return 0


def cmd_lscpu(args: list[str], ctx: ExecContext) -> int:
    cfg = ctx.kernel.config
    ctx.stdout.write(
        f"Architecture:            {cfg.arch}\n"
        f"CPU op-mode(s):          32-bit, 64-bit\n"
        f"Address sizes:           48 bits physical, 48 bits virtual\n"
        f"Byte Order:              Little Endian\n"
        f"CPU(s):                  {cfg.cpu_cores}\n"
        f"On-line CPU(s) list:     0-{cfg.cpu_cores - 1}\n"
        f"Vendor ID:               AuthenticAMD\n"
        f"Model name:              {cfg.cpu_model}\n"
        f"Thread(s) per core:      2\n"
        f"Core(s) per socket:      {cfg.cpu_cores // 2}\n"
        f"Socket(s):               1\n"
        f"CPU max MHz:             5100.0000\n"
        f"CPU min MHz:             400.0000\n"
        f"L1d cache:               256 KiB\n"
        f"L2 cache:                4 MiB\n"
        f"L3 cache:                16 MiB\n"
    )
    return 0


def cmd_lsblk(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(
        "NAME   MAJ:MIN RM   SIZE RO TYPE MOUNTPOINTS\n"
        "sda      8:0    0    64G  0 disk \n"
        "├─sda1   8:1    0   512M  0 part /boot\n"
        "└─sda2   8:2    0  63.5G  0 part /\n"
    )
    return 0


def cmd_lspci(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(
        "00:00.0 Host bridge: Advanced Micro Devices, Inc. [AMD] Phoenix Root Complex\n"
        "00:02.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Phoenix1 (Radeon 780M)\n"
        "00:08.0 Audio device: Advanced Micro Devices, Inc. [AMD] Rembrandt Radeon High Definition Audio\n"
        "00:14.0 SMBus: Advanced Micro Devices, Inc. [AMD] FCH SMBus Controller\n"
        "01:00.0 Non-Volatile memory controller: Samsung Electronics Co Ltd NVMe SSD Controller PM9A1\n"
        "02:00.0 Ethernet controller: Intel Corporation Ethernet Controller I225-V (rev 03)\n"
    )
    return 0


def cmd_lsusb(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(
        "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n"
        "Bus 001 Device 002: ID 046d:c52b Logitech, Inc. Unifying Receiver\n"
        "Bus 002 Device 001: ID 1d6b:0003 Linux Foundation 3.0 root hub\n"
        "Bus 002 Device 003: ID 8087:0033 Intel Corp. AX211 Bluetooth\n"
    )
    return 0


def cmd_ps(args: list[str], ctx: ExecContext) -> int:
    aux = "aux" in args or "-ef" in args or "-e" in args or "-A" in args
    procs = ctx.kernel.processes.list_processes()
    cur_user = ctx.kernel.users.current_username
    if not aux:
        procs = [p for p in procs if p.user == cur_user or p.tty == "tty1"]
        ctx.stdout.write("    PID TTY          TIME CMD\n")
        for p in procs:
            ctx.stdout.write(f"{p.pid:7d} {p.tty:<8} 00:00:00 {p.command}\n")
        return 0

    ctx.stdout.write("USER         PID %CPU %MEM    VSZ   RSS TTY      STAT START   TIME COMMAND\n")
    for p in procs:
        st = time.strftime("%H:%M", time.localtime(p.start_time))
        ctx.stdout.write(
            f"{p.user:<10} {p.pid:5d} {p.cpu_pct:4.1f} {p.mem_pct:4.1f} "
            f"{p.vsz_kb:6d} {p.rss_kb:5d} {p.tty:<8} {p.state:<4} {st}   0:00 {p.cmdline}\n"
        )
    return 0


def cmd_kill(args: list[str], ctx: ExecContext) -> int:
    pids = [int(a) for a in args if a.isdigit()]
    if not pids:
        ctx.stderr.write("kill: usage: kill [-s sigspec] pid ...\n")
        return 1
    rc = 0
    for pid in pids:
        if not ctx.kernel.processes.terminate(pid):
            ctx.stderr.write(f"bash: kill: ({pid}) - No such process or operation not permitted\n")
            rc = 1
    return rc


def cmd_pkill(args: list[str], ctx: ExecContext) -> int:
    if not args:
        return 1
    pat = args[-1]
    killed = False
    for p in list(ctx.kernel.processes.list_processes()):
        if pat in p.command or pat in p.cmdline:
            if ctx.kernel.processes.terminate(p.pid):
                killed = True
    return 0 if killed else 1


def cmd_pgrep(args: list[str], ctx: ExecContext) -> int:
    if not args:
        return 1
    pat = args[-1]
    found = False
    for p in ctx.kernel.processes.list_processes():
        if pat in p.command or pat in p.cmdline:
            ctx.stdout.write(f"{p.pid}\n")
            found = True
    return 0 if found else 1


def cmd_systemctl(args: list[str], ctx: ExecContext) -> int:
    svc = ctx.kernel.services
    use_color = ctx.state.use_color and ctx.is_tty
    if not args or args[0] == "list-units":
        ctx.stdout.write("  UNIT                         LOAD   ACTIVE SUB     DESCRIPTION\n")
        for u in svc.list_units():
            act = "active" if u.active else "inactive"
            sub = "running" if u.active else "dead"
            dot = colorize("●", ANSI.BRIGHT_GREEN if u.active else ANSI.BRIGHT_BLACK, enabled=use_color)
            ctx.stdout.write(f"{dot} {u.unit_name:<28} loaded {act:<6} {sub:<7} {u.description}\n")
        return 0

    action = args[0]
    target = args[1] if len(args) > 1 else ""

    if action == "status":
        if not target:
            ctx.stdout.write(f"● {ctx.kernel.config.get_hostname()}\n    State: running\n    Units: {len(svc.units)} loaded\n")
            return 0
        u = svc.get_unit(target)
        if not u:
            ctx.stderr.write(f"Unit {target}.service could not be found.\n")
            return 4
        dot = colorize("●", ANSI.BRIGHT_GREEN if u.active else ANSI.BRIGHT_BLACK, enabled=use_color)
        active_line = (
            colorize("active (running)", ANSI.BRIGHT_GREEN, ANSI.BOLD, enabled=use_color)
            if u.active
            else "inactive (dead)"
        )
        en_str = "enabled" if u.enabled else "disabled"
        ctx.stdout.write(
            f"{dot} {u.unit_name} - {u.description}\n"
            f"     Loaded: loaded (/etc/systemd/system/{u.unit_name}; {en_str}; preset: disabled)\n"
            f"     Active: {active_line}\n"
        )
        if u.pid:
            ctx.stdout.write(f"   Main PID: {u.pid} ({u.name})\n")
        if u.logs:
            ctx.stdout.write("\n")
            for log_line in u.logs[-5:]:
                ctx.stdout.write(log_line + "\n")
        return 0 if u.active else 3

    if action in ("is-active", "is-enabled"):
        if not target:
            return 1
        u = svc.get_unit(target)
        if not u:
            ctx.stdout.write("inactive\n" if action == "is-active" else "not-found\n")
            return 3
        if action == "is-active":
            ctx.stdout.write(("active" if u.active else "inactive") + "\n")
            return 0 if u.active else 3
        ctx.stdout.write(("enabled" if u.enabled else "disabled") + "\n")
        return 0 if u.enabled else 1

    # Mutating actions require root
    if ctx.kernel.users.current_user.uid != 0:
        ctx.stderr.write("Failed to execute operation: Interactive authentication required (use sudo).\n")
        return 1
    if not target:
        ctx.stderr.write(f"systemctl: {action} requires a unit name\n")
        return 1

    if action == "start":
        ok, msg = svc.start(target)
    elif action == "stop":
        ok, msg = svc.stop(target)
    elif action == "restart":
        ok, msg = svc.restart(target)
    elif action == "enable":
        ok, msg = svc.enable(target)
    elif action == "disable":
        ok, msg = svc.disable(target)
    else:
        ctx.stderr.write(f"Unknown command verb '{action}'.\n")
        return 1

    if msg:
        (ctx.stdout if ok else ctx.stderr).write(msg + "\n")
    return 0 if ok else 1


def cmd_journalctl(args: list[str], ctx: ExecContext) -> int:
    unit_filter = None
    if "-u" in args:
        idx = args.index("-u")
        if idx + 1 < len(args):
            unit_filter = args[idx + 1].replace(".service", "")
    logs = ctx.kernel.services.journal
    if unit_filter:
        logs = [l for l in logs if f" {unit_filter}[" in l]
    for l in logs[-50:]:
        ctx.stdout.write(l + "\n")
    return 0


def cmd_dmesg(args: list[str], ctx: ExecContext) -> int:
    msgs = [
        "[    0.000000] Linux version 6.12.10-arch1-1 (linux@archlinux) (gcc (GCC) 14.2.1)",
        "[    0.001240] Command line: BOOT_IMAGE=/vmlinuz-linux root=/dev/sda2 rw quiet",
        "[    0.184000] smpboot: CPU0: AMD Ryzen 7 7840U (family: 0x19, model: 0x74)",
        "[    0.420100] PCI: Using configuration type 1 for base access",
        "[    0.892000] nvme nvme0: pci function 0000:01:00.0",
        "[    1.142000] EXT4-fs (sda2): mounted filesystem with ordered data mode.",
        "[    1.482000] systemd[1]: Detected architecture x86-64.",
    ]
    ctx.stdout.write("\n".join(msgs) + "\n")
    return 0


def register_system_commands(registry: CommandRegistry) -> None:
    registry.register("uname", cmd_uname, "Print system information", "system")
    registry.register("hostname", cmd_hostname, "Show or set the system's host name", "system")
    registry.register("hostnamectl", cmd_hostname, "Control the system hostname", "system")
    registry.register("uptime", cmd_uptime, "Tell how long the system has been running", "system")
    registry.register("whoami", cmd_whoami, "Print effective userid", "system")
    registry.register("id", cmd_id, "Print real and effective user and group IDs", "system")
    registry.register("date", cmd_date, "Print or set the system date and time", "system")
    registry.register("cal", cmd_cal, "Display a calendar", "system")
    registry.register("free", cmd_free, "Display amount of free and used memory in the system", "system")
    registry.register("lscpu", cmd_lscpu, "Display information about the CPU architecture", "system")
    registry.register("lsblk", cmd_lsblk, "List block devices", "system")
    registry.register("lspci", cmd_lspci, "List all PCI devices", "system")
    registry.register("lsusb", cmd_lsusb, "List USB devices", "system")
    registry.register("ps", cmd_ps, "Report a snapshot of the current processes", "system")
    registry.register("kill", cmd_kill, "Send a signal to a process", "system")
    registry.register("pkill", cmd_pkill, "Signal processes based on name", "system")
    registry.register("pgrep", cmd_pgrep, "Look up processes based on name", "system")
    registry.register("systemctl", cmd_systemctl, "Control the systemd system and service manager", "system")
    registry.register("journalctl", cmd_journalctl, "Query the systemd journal", "system")
    registry.register("dmesg", cmd_dmesg, "Print or control the kernel ring buffer", "system")
    registry.register("mount", lambda a, c: (c.stdout.write(c.kernel.vfs.read_file("/proc/mounts", bypass_perm=True)), 0)[1], "Mount a filesystem", "system")
