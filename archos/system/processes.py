"""Simulated Linux process table for ArchOS."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field


@dataclass
class Process:
    pid: int
    ppid: int
    user: str
    command: str
    cmdline: str
    state: str = "S"  # R=running, S=sleeping, I=idle, Z=zombie
    cpu_pct: float = 0.0
    mem_pct: float = 0.1
    vsz_kb: int = 12400
    rss_kb: int = 4200
    tty: str = "?"
    start_time: float = field(default_factory=time.time)
    nice: int = 0
    priority: int = 20


class ProcessManager:
    """Tracks simulated kernel, service, and shell processes."""

    def __init__(self) -> None:
        self._next_pid = 100
        self.processes: dict[int, Process] = {}
        self.boot_time = time.time()
        self._init_base_processes()

    def _init_base_processes(self) -> None:
        base = [
            Process(1, 0, "root", "systemd", "/sbin/init", state="S", cpu_pct=0.1, mem_pct=0.1, vsz_kb=168420, rss_kb=12480),
            Process(2, 0, "root", "kthreadd", "[kthreadd]", state="S", cpu_pct=0.0, mem_pct=0.0, vsz_kb=0, rss_kb=0),
            Process(3, 2, "root", "kworker/0:0", "[kworker/0:0]", state="I", cpu_pct=0.0, mem_pct=0.0, vsz_kb=0, rss_kb=0),
            Process(142, 1, "root", "systemd-journald", "/usr/lib/systemd/systemd-journald", state="S", cpu_pct=0.0, mem_pct=0.2, vsz_kb=98420, rss_kb=28400),
            Process(178, 1, "root", "systemd-udevd", "/usr/lib/systemd/systemd-udevd", state="S", cpu_pct=0.0, mem_pct=0.1, vsz_kb=44200, rss_kb=9120),
            Process(241, 1, "root", "dbus-daemon", "/usr/bin/dbus-daemon --system", state="S", cpu_pct=0.0, mem_pct=0.1, vsz_kb=19400, rss_kb=5120),
            Process(285, 1, "root", "NetworkManager", "/usr/bin/NetworkManager --no-daemon", state="S", cpu_pct=0.1, mem_pct=0.2, vsz_kb=248100, rss_kb=21600),
            Process(312, 1, "root", "systemd-timesyncd", "/usr/lib/systemd/systemd-timesyncd", state="S", cpu_pct=0.0, mem_pct=0.1, vsz_kb=91200, rss_kb=6800),
        ]
        for p in base:
            self.processes[p.pid] = p
        self._next_pid = 400
        # Interactive shell process
        self.shell_pid = self.spawn("user", "bash", "/bin/bash", ppid=1, tty="tty1", state="S", rss_kb=7840, vsz_kb=24120)

    def spawn(
        self,
        user: str,
        command: str,
        cmdline: str,
        ppid: int | None = None,
        tty: str = "tty1",
        state: str = "R",
        cpu_pct: float | None = None,
        rss_kb: int = 5400,
        vsz_kb: int = 18200,
    ) -> int:
        self._next_pid += 1
        pid = self._next_pid
        if cpu_pct is None:
            cpu_pct = round(random.uniform(0.0, 1.8), 1)
        mem_pct = round((rss_kb / (16 * 1024 * 1024)) * 100.0, 1)
        self.processes[pid] = Process(
            pid=pid,
            ppid=ppid if ppid is not None else getattr(self, "shell_pid", 1),
            user=user,
            command=command,
            cmdline=cmdline,
            state=state,
            cpu_pct=cpu_pct,
            mem_pct=max(0.1, mem_pct) if rss_kb > 0 else 0.0,
            vsz_kb=vsz_kb,
            rss_kb=rss_kb,
            tty=tty,
        )
        return pid

    def terminate(self, pid: int) -> bool:
        if pid in (1, 2) or pid not in self.processes:
            return False
        del self.processes[pid]
        return True

    def list_processes(self) -> list[Process]:
        return [self.processes[pid] for pid in sorted(self.processes)]

    def uptime_seconds(self) -> float:
        return max(1.0, time.time() - self.boot_time)

    def total_rss_kb(self) -> int:
        return sum(p.rss_kb for p in self.processes.values())
