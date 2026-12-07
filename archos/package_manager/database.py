"""Virtual Pacman database stored under /var/lib/pacman/ in the VFS."""

from __future__ import annotations

import copy
import time

from archos.filesystem.virtual_fs import VirtualFileSystem
from archos.package_manager.repositories import RepositoryManager
from archos.packages.metadata import InstalledPackage, PackageSpec


class PackageDatabase:
    """Manages local and sync Pacman databases under /var/lib/pacman/."""

    LOCAL_DIR = "/var/lib/pacman/local"
    SYNC_DIR = "/var/lib/pacman/sync"
    CACHE_DIR = "/var/cache/pacman/pkg"

    def __init__(self, vfs: VirtualFileSystem, repo_mgr: RepositoryManager) -> None:
        self.vfs = vfs
        self.repo_mgr = repo_mgr
        self.installed: dict[str, InstalledPackage] = {}
        self.synced_catalog: dict[str, PackageSpec] = dict(repo_mgr.packages)
        self._init_dirs()

    def _init_dirs(self) -> None:
        self.vfs.makedirs(self.LOCAL_DIR, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.vfs.makedirs(self.SYNC_DIR, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.vfs.makedirs(self.CACHE_DIR, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.write_sync_databases()

    def write_sync_databases(self) -> None:
        """Persist simulated sync DB files under /var/lib/pacman/sync/*.db."""
        for repo in self.repo_mgr.repos:
            entries = [
                f"{s.name}-{s.version}\t{s.description}"
                for s in sorted(self.synced_catalog.values(), key=lambda x: x.name)
                if s.repo == repo
            ]
            self.vfs.write_file(
                f"{self.SYNC_DIR}/{repo}.db",
                "\n".join(entries) + "\n",
                mode=0o644,
                uid=0,
                gid=0,
                bypass_perm=True,
            )

    def sync_from_repositories(self) -> dict[str, int]:
        """Synchronize local sync DB from RepositoryManager."""
        self.synced_catalog = dict(self.repo_mgr.packages)
        self.repo_mgr.last_sync = time.time()
        self.write_sync_databases()
        counts: dict[str, int] = {}
        for repo in self.repo_mgr.repos:
            counts[repo] = sum(1 for s in self.synced_catalog.values() if s.repo == repo)
        return counts

    def is_installed(self, name: str) -> bool:
        return name in self.installed

    def get_installed(self, name: str) -> InstalledPackage | None:
        return self.installed.get(name)

    def resolve_installed_provider(self, target: str) -> InstalledPackage | None:
        if target in self.installed:
            return self.installed[target]
        for pkg in self.installed.values():
            if target in pkg.provides:
                return pkg
        return None

    def record_install(self, pkg: InstalledPackage) -> None:
        # Remove old version dir if upgrading
        old = self.installed.get(pkg.name)
        if old and old.version != pkg.version:
            old_dir = f"{self.LOCAL_DIR}/{old.name}-{old.version}"
            if self.vfs.exists(old_dir):
                self.vfs.rm_recursive(old_dir, bypass_perm=True)

        self.installed[pkg.name] = pkg
        pkg_dir = f"{self.LOCAL_DIR}/{pkg.name}-{pkg.version}"
        self.vfs.makedirs(pkg_dir, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)

        desc_lines = [
            "%NAME%", pkg.name, "",
            "%VERSION%", pkg.version, "",
            "%DESC%", pkg.description, "",
            "%URL%", pkg.url, "",
            "%ARCH%", pkg.arch, "",
            "%PACKAGER%", pkg.maintainer, "",
            "%SIZE%", str(pkg.installed_size * 1024), "",
            "%REASON%", "0" if pkg.install_reason == "explicit" else "1", "",
            "%LICENSE%", pkg.license, "",
        ]
        if pkg.depends:
            desc_lines.extend(["%DEPENDS%", *pkg.depends, ""])
        if pkg.optdepends:
            desc_lines.extend(["%OPTDEPENDS%", *pkg.optdepends, ""])
        if pkg.provides:
            desc_lines.extend(["%PROVIDES%", *pkg.provides, ""])
        if pkg.conflicts:
            desc_lines.extend(["%CONFLICTS%", *pkg.conflicts, ""])
        if pkg.groups:
            desc_lines.extend(["%GROUPS%", *pkg.groups, ""])

        self.vfs.write_file(
            f"{pkg_dir}/desc", "\n".join(desc_lines), mode=0o644, uid=0, gid=0, bypass_perm=True
        )
        self.vfs.write_file(
            f"{pkg_dir}/files",
            "%FILES%\n" + "\n".join(f.lstrip("/") for f in pkg.files) + "\n",
            mode=0o644,
            uid=0,
            gid=0,
            bypass_perm=True,
        )

    def record_remove(self, name: str) -> InstalledPackage | None:
        pkg = self.installed.pop(name, None)
        if not pkg:
            return None
        pkg_dir = f"{self.LOCAL_DIR}/{pkg.name}-{pkg.version}"
        if self.vfs.exists(pkg_dir):
            self.vfs.rm_recursive(pkg_dir, bypass_perm=True)
        return pkg

    def files_owned_by_others(self, excluding_pkg: str) -> set[str]:
        owned: set[str] = set()
        for name, pkg in self.installed.items():
            if name == excluding_pkg:
                continue
            owned.update(pkg.files)
        return owned

    def find_local_owner(self, path: str) -> list[InstalledPackage]:
        owners: list[InstalledPackage] = []
        for pkg in sorted(self.installed.values(), key=lambda p: p.name):
            if path in pkg.files:
                owners.append(pkg)
        return owners

    def cache_files(self) -> list[str]:
        try:
            return self.vfs.listdir(self.CACHE_DIR, bypass_perm=True)
        except Exception:
            return []

    def add_to_cache(self, spec: PackageSpec) -> str:
        fname = f"{spec.name}-{spec.version}-{spec.arch}.pkg.tar.zst"
        fpath = f"{self.CACHE_DIR}/{fname}"
        self.vfs.write_file(
            fpath,
            f"<ArchOS package archive {spec.name} {spec.version} ({spec.download_size} KiB)>",
            mode=0o644,
            uid=0,
            gid=0,
            bypass_perm=True,
        )
        return fpath

    def clean_cache(self, clean_all: bool = False) -> int:
        removed = 0
        installed_archives = {
            f"{p.name}-{p.version}-{p.arch}.pkg.tar.zst" for p in self.installed.values()
        }
        for fname in self.cache_files():
            if clean_all or fname not in installed_archives:
                self.vfs.unlink(f"{self.CACHE_DIR}/{fname}", bypass_perm=True)
                removed += 1
        return removed

    def create_snapshot(self) -> dict[str, InstalledPackage]:
        return copy.deepcopy(self.installed)

    def restore_snapshot(self, snap: dict[str, InstalledPackage]) -> None:
        self.installed = snap
