"""Dependency resolution, conflict detection, upgrade checking, and orphan discovery."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from archos.core.exceptions import PackageError
from archos.package_manager.database import PackageDatabase
from archos.package_manager.repositories import RepositoryManager
from archos.packages.metadata import InstalledPackage, PackageSpec


def _ver_key(version: str) -> tuple[int, list[tuple[int, str]]]:
    """Compare Arch-style versions `[epoch:]pkgver-pkgrel`."""
    epoch = 0
    rest = version
    if ":" in rest:
        ep_str, rest = rest.split(":", 1)
        if ep_str.isdigit():
            epoch = int(ep_str)
    tokens: list[tuple[int, str]] = []
    for part in re.findall(r"\d+|[a-zA-Z]+", rest):
        if part.isdigit():
            tokens.append((0, f"{int(part):012d}"))
        else:
            tokens.append((1, part))
    return epoch, tokens


def version_compare(v1: str, v2: str) -> int:
    """Return -1 if v1 < v2, 0 if equal, 1 if v1 > v2."""
    k1, k2 = _ver_key(v1), _ver_key(v2)
    if k1 < k2:
        return -1
    if k1 > k2:
        return 1
    return 0


@dataclass
class InstallPlan:
    packages: list[tuple[PackageSpec, str]] = field(default_factory=list)  # (spec, reason)
    upgrades: list[tuple[PackageSpec, str, str]] = field(default_factory=list)  # (spec, old_ver, reason)
    reinstalls: list[PackageSpec] = field(default_factory=list)
    total_download_kb: int = 0
    total_installed_kb: int = 0
    net_upgrade_kb: int = 0


@dataclass
class RemovePlan:
    targets: list[InstalledPackage] = field(default_factory=list)
    unused_deps: list[InstalledPackage] = field(default_factory=list)
    remove_configs: bool = False

    @property
    def all_packages(self) -> list[InstalledPackage]:
        return self.targets + self.unused_deps

    @property
    def total_removed_kb(self) -> int:
        return sum(p.installed_size for p in self.all_packages)


class DependencyResolver:
    """Resolves package installations, upgrades, conflicts, and removals."""

    def __init__(self, db: PackageDatabase, repo_mgr: RepositoryManager) -> None:
        self.db = db
        self.repo_mgr = repo_mgr

    def _lookup_sync(self, name: str) -> PackageSpec | None:
        if name in self.db.synced_catalog:
            return self.db.synced_catalog[name]
        for spec in self.db.synced_catalog.values():
            if name in spec.provides:
                return spec
        return None

    def find_upgrades(self) -> list[tuple[PackageSpec, InstalledPackage]]:
        upgrades: list[tuple[PackageSpec, InstalledPackage]] = []
        for name, inst in sorted(self.db.installed.items()):
            sync_spec = self.db.synced_catalog.get(name)
            if sync_spec and version_compare(inst.version, sync_spec.version) < 0:
                upgrades.append((sync_spec, inst))
        return upgrades

    def resolve_install(
        self,
        targets: list[str],
        needed: bool = False,
        include_upgrades: bool = False,
    ) -> InstallPlan:
        plan = InstallPlan()
        expanded_targets: list[str] = []

        for t in targets:
            spec = self._lookup_sync(t)
            if spec:
                expanded_targets.append(spec.name)
            else:
                grp = [s for s in self.db.synced_catalog.values() if t in s.groups]
                if grp:
                    expanded_targets.extend(s.name for s in sorted(grp, key=lambda x: x.name))
                else:
                    raise PackageError(f"target not found: {t}")

        if include_upgrades:
            for spec, _inst in self.find_upgrades():
                if spec.name not in expanded_targets:
                    expanded_targets.append(spec.name)

        explicit_set = set(expanded_targets)
        ordered: list[PackageSpec] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(pkg_name: str, required_by_target: bool = False) -> None:
            if pkg_name in visited:
                return
            spec = self._lookup_sync(pkg_name)
            if not spec:
                raise PackageError(f"cannot resolve dependency '{pkg_name}'")

            if spec.name in visiting:
                return  # Break benign circular deps cleanly (e.g., glibc/filesystem)
            visiting.add(spec.name)

            # Check if already satisfied by installed package (unless explicitly requested)
            inst = self.db.resolve_installed_provider(pkg_name)
            if inst and spec.name not in explicit_set and not include_upgrades:
                visiting.remove(spec.name)
                visited.add(spec.name)
                return

            for dep in spec.depends:
                visit(dep, required_by_target=False)

            visiting.remove(spec.name)
            visited.add(spec.name)

            inst_exact = self.db.get_installed(spec.name)
            if inst_exact:
                if version_compare(inst_exact.version, spec.version) < 0:
                    ordered.append(spec)
                elif spec.name in explicit_set and not needed:
                    ordered.append(spec)
            else:
                ordered.append(spec)

        for t in expanded_targets:
            visit(t, required_by_target=True)

        # Conflict check against installed packages and within transaction
        tx_names = {s.name for s in ordered}
        for spec in ordered:
            for conflict in spec.conflicts:
                if conflict in tx_names and conflict != spec.name:
                    raise PackageError(f"unresolvable package conflicts detected: {spec.name} and {conflict} are in conflict")
                inst_c = self.db.get_installed(conflict)
                if inst_c and inst_c.name not in tx_names:
                    raise PackageError(
                        f"{spec.name} and {inst_c.name} are in conflict ({inst_c.name} is already installed)"
                    )
            for inst in self.db.installed.values():
                if spec.name in inst.conflicts and inst.name != spec.name:
                    raise PackageError(f"{spec.name} and {inst.name} are in conflict")

        for spec in ordered:
            inst = self.db.get_installed(spec.name)
            if inst:
                reason = inst.install_reason
                if spec.name in explicit_set and not include_upgrades:
                    reason = "explicit"
                if version_compare(inst.version, spec.version) < 0:
                    plan.upgrades.append((spec, inst.version, reason))
                    plan.packages.append((spec, reason))
                    plan.total_download_kb += spec.download_size
                    plan.total_installed_kb += spec.installed_size
                    plan.net_upgrade_kb += spec.installed_size - inst.installed_size
                else:
                    plan.reinstalls.append(spec)
                    plan.packages.append((spec, reason))
                    plan.total_download_kb += spec.download_size
                    plan.total_installed_kb += spec.installed_size
            else:
                reason = "explicit" if spec.name in explicit_set else "dependency"
                plan.packages.append((spec, reason))
                plan.total_download_kb += spec.download_size
                plan.total_installed_kb += spec.installed_size
                plan.net_upgrade_kb += spec.installed_size

        return plan

    def _reverse_dependents(self, pkg: InstalledPackage, excluding: set[str]) -> list[str]:
        """Return installed package names that depend on `pkg` (by name or provides)."""
        provided = {pkg.name, *pkg.provides}
        dependents = []
        for other in self.db.installed.values():
            if other.name in excluding or other.name == pkg.name:
                continue
            if any(dep in provided for dep in other.depends):
                dependents.append(other.name)
        return sorted(dependents)

    def resolve_remove(
        self,
        targets: list[str],
        recursive: bool = False,
        cascade: bool = False,
        remove_configs: bool = False,
    ) -> RemovePlan:
        plan = RemovePlan(remove_configs=remove_configs)
        to_remove: dict[str, InstalledPackage] = {}

        for t in targets:
            inst = self.db.get_installed(t)
            if not inst:
                raise PackageError(f"target not found: {t}")
            to_remove[inst.name] = inst

        if cascade:
            # -Rc: also remove packages that depend on targets
            changed = True
            while changed:
                changed = False
                for name, pkg in list(to_remove.items()):
                    for dep_name in self._reverse_dependents(pkg, set(to_remove.keys())):
                        to_remove[dep_name] = self.db.installed[dep_name]
                        changed = True

        # Check remaining reverse dependencies
        removing_set = set(to_remove.keys())
        for pkg in to_remove.values():
            req_by = self._reverse_dependents(pkg, removing_set)
            if req_by:
                raise PackageError(
                    f"failed to prepare transaction (could not satisfy dependencies)\n"
                    f":: removing {pkg.name} breaks dependency '{pkg.name}' required by {', '.join(req_by)}"
                )

        plan.targets = list(to_remove.values())

        if recursive:
            # -Rs: remove dependencies that were installed as 'dependency' and are no longer needed
            unused: dict[str, InstalledPackage] = {}
            queue = list(to_remove.values())
            while queue:
                cur = queue.pop(0)
                for dep_name in cur.depends:
                    dep_pkg = self.db.resolve_installed_provider(dep_name)
                    if not dep_pkg:
                        continue
                    if dep_pkg.name in removing_set or dep_pkg.name in unused:
                        continue
                    if dep_pkg.install_reason != "dependency":
                        continue
                    req_by = self._reverse_dependents(dep_pkg, removing_set | set(unused.keys()))
                    if not req_by:
                        unused[dep_pkg.name] = dep_pkg
                        queue.append(dep_pkg)
            plan.unused_deps = list(unused.values())

        return plan

    def find_orphans(self) -> list[InstalledPackage]:
        orphans: list[InstalledPackage] = []
        for pkg in sorted(self.db.installed.values(), key=lambda p: p.name):
            if pkg.install_reason != "dependency":
                continue
            if not self._reverse_dependents(pkg, set()):
                orphans.append(pkg)
        return orphans
