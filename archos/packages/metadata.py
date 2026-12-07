"""Structured package metadata dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PackageSpec:
    name: str
    version: str
    description: str
    repo: str = "extra"
    arch: str = "x86_64"
    depends: tuple[str, ...] = ()
    optdepends: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    installed_size: int = 1024  # KiB
    download_size: int = 256  # KiB
    license: str = "GPL-3.0-or-later"
    maintainer: str = "ArchOS Maintainers <maintainers@archos.local>"
    url: str = "https://archlinux.org/"
    category: str = "system"
    commands: tuple[str, ...] = ()
    files: dict[str, str] = field(default_factory=dict)
    services: tuple[tuple[str, str, str], ...] = ()  # (service_name, description, exec_start)

    @property
    def all_files(self) -> list[str]:
        paths = [f"/usr/bin/{cmd}" for cmd in self.commands]
        for p in self.files:
            if p not in paths:
                paths.append(p)
        return sorted(paths)


@dataclass
class InstalledPackage:
    name: str
    version: str
    description: str
    repo: str
    arch: str
    depends: list[str]
    optdepends: list[str]
    conflicts: list[str]
    provides: list[str]
    groups: list[str]
    installed_size: int
    license: str
    maintainer: str
    url: str
    install_reason: str  # "explicit" or "dependency"
    install_date: str
    files: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
