"""Atomic transaction execution and rollback for Pacman."""

from __future__ import annotations

import copy
import time

from archos.core.exceptions import PackageError
from archos.package_manager.database import PackageDatabase
from archos.package_manager.resolver import InstallPlan, RemovePlan
from archos.packages.metadata import InstalledPackage, PackageSpec
from archos.system.services import ServiceManager, ServiceUnit


class TransactionEngine:
    """Executes package installation and removal atomically with rollback support."""

    def __init__(
        self,
        db: PackageDatabase,
        services: ServiceManager,
    ) -> None:
        self.db = db
        self.vfs = db.vfs
        self.services = services

    def commit_install(self, plan: InstallPlan, download_only: bool = False) -> None:
        """Commit an InstallPlan atomically; roll back VFS, DB, and services on error."""
        vfs_snap = self.vfs.create_snapshot()
        db_snap = self.db.create_snapshot()
        svc_snap = copy.deepcopy(self.services.units)

        try:
            for spec, _reason in plan.packages:
                self.db.add_to_cache(spec)

            if download_only:
                return

            for spec, reason in plan.packages:
                self._install_single(spec, reason)
        except Exception as exc:
            self.vfs.restore_snapshot(vfs_snap)
            self.db.restore_snapshot(db_snap)
            self.services.units = svc_snap
            raise PackageError(f"transaction failed and was rolled back: {exc}") from exc

    def _install_single(self, spec: PackageSpec, reason: str) -> None:
        installed_files: list[str] = []

        # Create executable stubs in /usr/bin/<cmd>
        for cmd in spec.commands:
            bin_path = f"/usr/bin/{cmd}"
            stub = f"#!/usr/bin/archos-exec\n# package={spec.name} version={spec.version} command={cmd}\n"
            self.vfs.write_file(bin_path, stub, mode=0o755, uid=0, gid=0, bypass_perm=True)
            installed_files.append(bin_path)

        # Install package-owned config/runtime/doc files
        for fpath, content in spec.files.items():
            parent = fpath.rsplit("/", 1)[0] or "/"
            self.vfs.makedirs(parent, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
            self.vfs.write_file(fpath, content, mode=0o644, uid=0, gid=0, bypass_perm=True)
            installed_files.append(fpath)

        # Register package systemd services if applicable
        for svc_name, svc_desc, exec_start in spec.services:
            existing = self.services.get_unit(svc_name)
            if not existing:
                self.services.register_unit(
                    ServiceUnit(
                        name=svc_name,
                        description=svc_desc,
                        exec_start=exec_start,
                        active=False,
                        enabled=False,
                        package=spec.name,
                    )
                )
            unit_file = f"/etc/systemd/system/{svc_name}.service"
            if unit_file not in installed_files:
                installed_files.append(unit_file)

        record = InstalledPackage(
            name=spec.name,
            version=spec.version,
            description=spec.description,
            repo=spec.repo,
            arch=spec.arch,
            depends=list(spec.depends),
            optdepends=list(spec.optdepends),
            conflicts=list(spec.conflicts),
            provides=list(spec.provides),
            groups=list(spec.groups),
            installed_size=spec.installed_size,
            license=spec.license,
            maintainer=spec.maintainer,
            url=spec.url,
            install_reason=reason,
            install_date=time.strftime("%a %d %b %Y %I:%M:%S %p %Z"),
            files=sorted(installed_files),
            commands=list(spec.commands),
        )
        self.db.record_install(record)

    def commit_remove(self, plan: RemovePlan) -> None:
        """Commit a RemovePlan atomically; roll back on error."""
        vfs_snap = self.vfs.create_snapshot()
        db_snap = self.db.create_snapshot()
        svc_snap = copy.deepcopy(self.services.units)

        try:
            for pkg in plan.all_packages:
                self._remove_single(pkg, remove_configs=plan.remove_configs)
        except Exception as exc:
            self.vfs.restore_snapshot(vfs_snap)
            self.db.restore_snapshot(db_snap)
            self.services.units = svc_snap
            raise PackageError(f"removal transaction failed and was rolled back: {exc}") from exc

    def _remove_single(self, pkg: InstalledPackage, remove_configs: bool = False) -> None:
        self.services.unregister_package_units(pkg.name)
        owned_by_others = self.db.files_owned_by_others(pkg.name)
        for fpath in pkg.files:
            if fpath in owned_by_others:
                continue
            if fpath.startswith("/etc/") and not remove_configs and not fpath.startswith("/etc/systemd/"):
                # Preserve /etc config files unless -n (-Rns) is passed
                continue
            if self.vfs.exists(fpath, follow_symlinks=False):
                if self.vfs.isdir(fpath):
                    try:
                        self.vfs.rmdir(fpath, bypass_perm=True)
                    except Exception:
                        pass
                else:
                    self.vfs.unlink(fpath, bypass_perm=True)
        self.db.record_remove(pkg.name)
