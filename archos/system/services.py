"""Systemd-style service manager for ArchOS."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from archos.filesystem.virtual_fs import VirtualFileSystem
from archos.system.processes import ProcessManager


@dataclass
class ServiceUnit:
    name: str
    description: str
    exec_start: str
    active: bool = False
    enabled: bool = False
    pid: int | None = None
    package: str = "systemd"
    since: float | None = None
    logs: list[str] = field(default_factory=list)

    @property
    def unit_name(self) -> str:
        return self.name if self.name.endswith(".service") else f"{self.name}.service"


class ServiceManager:
    """Simulates systemd units, enable/disable symlinks, process lifecycle, and journal logs."""

    def __init__(self, vfs: VirtualFileSystem, proc_mgr: ProcessManager) -> None:
        self.vfs = vfs
        self.proc_mgr = proc_mgr
        self.units: dict[str, ServiceUnit] = {}
        self.journal: list[str] = []
        self._init_default_units()

    def _log(self, unit: ServiceUnit, message: str) -> None:
        ts = time.strftime("%b %d %H:%M:%S")
        entry = f"{ts} archos {unit.name}[{unit.pid or 1}]: {message}"
        unit.logs.append(entry)
        self.journal.append(entry)
        self.vfs.write_file("/var/log/messages", "\n".join(self.journal) + "\n", mode=0o644, uid=0, gid=0, bypass_perm=True)

    def _init_default_units(self) -> None:
        self.vfs.makedirs("/etc/systemd/system/multi-user.target.wants", exist_ok=True, bypass_perm=True)
        defaults = [
            ServiceUnit(
                "systemd-journald",
                "Journal Service",
                "/usr/lib/systemd/systemd-journald",
                active=True,
                enabled=True,
                pid=142,
                since=self.proc_mgr.boot_time,
            ),
            ServiceUnit(
                "systemd-udevd",
                "Rule-based Manager for Device Events and Files",
                "/usr/lib/systemd/systemd-udevd",
                active=True,
                enabled=True,
                pid=178,
                since=self.proc_mgr.boot_time,
            ),
            ServiceUnit(
                "dbus",
                "D-Bus System Message Bus",
                "/usr/bin/dbus-daemon --system",
                active=True,
                enabled=True,
                pid=241,
                package="dbus",
                since=self.proc_mgr.boot_time,
            ),
            ServiceUnit(
                "NetworkManager",
                "Network Manager",
                "/usr/bin/NetworkManager --no-daemon",
                active=True,
                enabled=True,
                pid=285,
                package="networkmanager",
                since=self.proc_mgr.boot_time,
            ),
            ServiceUnit(
                "systemd-timesyncd",
                "Network Time Synchronization",
                "/usr/lib/systemd/systemd-timesyncd",
                active=True,
                enabled=True,
                pid=312,
                since=self.proc_mgr.boot_time,
            ),
        ]
        for u in defaults:
            self.register_unit(u)
            self._log(u, f"Started {u.description}.")

    def _normalize_name(self, name: str) -> str:
        return name[:-8] if name.endswith(".service") else name

    def register_unit(self, unit: ServiceUnit) -> None:
        key = self._normalize_name(unit.name)
        self.units[key] = unit
        unit_path = f"/etc/systemd/system/{unit.unit_name}"
        content = (
            f"[Unit]\nDescription={unit.description}\n\n"
            f"[Service]\nExecStart={unit.exec_start}\n\n"
            f"[Install]\nWantedBy=multi-user.target\n"
        )
        self.vfs.write_file(unit_path, content, mode=0o644, uid=0, gid=0, bypass_perm=True)
        if unit.enabled:
            want_link = f"/etc/systemd/system/multi-user.target.wants/{unit.unit_name}"
            if not self.vfs.exists(want_link):
                self.vfs.symlink(unit_path, want_link, bypass_perm=True)

    def unregister_package_units(self, package_name: str) -> None:
        to_remove = [k for k, u in self.units.items() if u.package == package_name]
        for key in to_remove:
            unit = self.units[key]
            if unit.active:
                self.stop(key)
            want_link = f"/etc/systemd/system/multi-user.target.wants/{unit.unit_name}"
            if self.vfs.exists(want_link, follow_symlinks=False):
                self.vfs.unlink(want_link, bypass_perm=True)
            unit_file = f"/etc/systemd/system/{unit.unit_name}"
            if self.vfs.exists(unit_file):
                self.vfs.unlink(unit_file, bypass_perm=True)
            del self.units[key]

    def get_unit(self, name: str) -> ServiceUnit | None:
        return self.units.get(self._normalize_name(name))

    def start(self, name: str) -> tuple[bool, str]:
        unit = self.get_unit(name)
        if not unit:
            return False, f"Failed to start {name}: Unit {self._normalize_name(name)}.service not found."
        if unit.active:
            return True, ""
        pid = self.proc_mgr.spawn("root", unit.name, unit.exec_start, ppid=1, tty="?", state="S", rss_kb=12800)
        unit.active = True
        unit.pid = pid
        unit.since = time.time()
        self._log(unit, f"Started {unit.description}.")
        return True, ""

    def stop(self, name: str) -> tuple[bool, str]:
        unit = self.get_unit(name)
        if not unit:
            return False, f"Failed to stop {name}: Unit {self._normalize_name(name)}.service not found."
        if not unit.active:
            return True, ""
        if unit.pid:
            self.proc_mgr.terminate(unit.pid)
        self._log(unit, f"Stopped {unit.description}.")
        unit.active = False
        unit.pid = None
        unit.since = None
        return True, ""

    def restart(self, name: str) -> tuple[bool, str]:
        unit = self.get_unit(name)
        if not unit:
            return False, f"Failed to restart {name}: Unit {self._normalize_name(name)}.service not found."
        if unit.active:
            self.stop(name)
        return self.start(name)

    def enable(self, name: str) -> tuple[bool, str]:
        unit = self.get_unit(name)
        if not unit:
            return False, f"Failed to enable unit: Unit file {self._normalize_name(name)}.service does not exist."
        unit.enabled = True
        unit_path = f"/etc/systemd/system/{unit.unit_name}"
        want_link = f"/etc/systemd/system/multi-user.target.wants/{unit.unit_name}"
        if not self.vfs.exists(want_link, follow_symlinks=False):
            self.vfs.symlink(unit_path, want_link, bypass_perm=True)
        return True, f"Created symlink {want_link} -> {unit_path}."

    def disable(self, name: str) -> tuple[bool, str]:
        unit = self.get_unit(name)
        if not unit:
            return False, f"Failed to disable unit: Unit file {self._normalize_name(name)}.service does not exist."
        unit.enabled = False
        want_link = f"/etc/systemd/system/multi-user.target.wants/{unit.unit_name}"
        if self.vfs.exists(want_link, follow_symlinks=False):
            self.vfs.unlink(want_link, bypass_perm=True)
            return True, f"Removed \"{want_link}\"."
        return True, ""

    def list_units(self) -> list[ServiceUnit]:
        return [self.units[k] for k in sorted(self.units)]
