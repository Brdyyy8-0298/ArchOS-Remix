"""Shelly GUI App Store controller backed directly by ArchOS Pacman, Resolver, and VFS."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from archos.core.exceptions import PackageError
from archos.packages.metadata import PackageSpec

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel


SHELLY_CATEGORIES = [
    "Development",
    "Games",
    "Internet",
    "Multimedia",
    "Graphics",
    "Office",
    "Education",
    "System Utilities",
    "Terminal Applications",
    "Accessories",
]

FEATURED_NAMES = ["firefox", "neovim", "gimp", "xfce4", "blender", "vlc"]
POPULAR_NAMES = ["git", "python", "htop", "firefox", "neovim", "tmux", "mpv", "ripgrep", "docker", "thunderbird"]


def classify_package(spec: PackageSpec) -> str:
    """Dynamically classify any repository PackageSpec into a Shelly category."""
    name = spec.name.lower()
    desc = spec.description.lower()
    cat = spec.category.lower()

    if name in ("steam", "lutris", "gamemode", "mangohud", "wine", "bastet", "nsnake", "moon-buggy"):
        return "Games"
    if name in ("firefox", "chromium", "thunderbird", "lynx", "remmina", "rdesktop") or cat == "networking":
        return "Internet"
    if name in ("gimp", "inkscape", "krita", "blender", "imagemagick", "ristretto", "graphviz") or cat == "graphics":
        return "Graphics"
    if name in ("vlc", "mpv", "ffmpeg", "obs-studio", "audacity", "kdenlive", "parole", "cmus", "ncmpcpp", "mpd", "mpc", "cava", "pipewire", "pulseaudio", "alsa-utils") or cat == "multimedia":
        return "Multimedia"
    if name in ("libreoffice-fresh", "orage", "typst", "texlive-basic", "pandoc-cli", "poppler", "mousepad") or cat == "office":
        return "Office"
    if name in ("octave", "r", "numbat", "kalker", "gnuplot", "python-matplotlib", "python-scipy", "python-numpy", "python-pandas", "ipython-notebook", "ipython"):
        return "Education"
    if name in ("keepassxc", "bitwarden-cli", "xfce4-terminal", "xfce4-appfinder", "xfce4-screenshooter", "meld", "kdiff3", "pass", "gopass", "stow", "chezmoi", "yadm", "pastel") or cat == "accessories":
        return "Accessories"
    if cat == "dev" or any(k in desc for k in ("compiler", "programming language", "debugger", "version control", "container", "kubernetes")):
        return "Development"
    if cat in ("terminal", "editors", "fun") or any(k in desc for k in ("terminal", "fuzzy finder", "text editor", "file manager")):
        return "Terminal Applications"
    return "System Utilities"


def package_icon_hint(spec: PackageSpec) -> str:
    cat = classify_package(spec)
    mapping = {
        "Development": "code",
        "Games": "gamepad",
        "Internet": "globe",
        "Multimedia": "film",
        "Graphics": "palette",
        "Office": "file-text",
        "Education": "graduation-cap",
        "System Utilities": "settings",
        "Terminal Applications": "terminal",
        "Accessories": "sparkles",
    }
    if spec.name in ("firefox", "chromium"):
        return "globe"
    if spec.name in ("thunar",):
        return "folder"
    if spec.name in ("shelly",):
        return "shopping-bag"
    return mapping.get(cat, "package")


def _fmt_size(kib: int) -> str:
    if kib >= 1024 * 1024:
        return f"{kib / (1024 * 1024):.2f} GiB"
    if kib >= 1024:
        return f"{kib / 1024:.2f} MiB"
    return f"{kib} KiB"


class ShellyController:
    """GUI App Store controller executing real pacman operations via ArchOSKernel."""

    def __init__(self, kernel: ArchOSKernel) -> None:
        self.kernel = kernel
        self.view: str = "home"  # home | category | search | installed | updates | details
        self.selected_category: str = "Development"
        self.search_query: str = ""
        self.selected_package: str | None = None
        self.pending_action: dict[str, Any] | None = None
        self.progress: dict[str, Any] | None = None
        self.error_message: str | None = None
        self.status_banner: str | None = None

    def _catalog(self) -> dict[str, PackageSpec]:
        if self.kernel.pkg_db.synced_catalog:
            return self.kernel.pkg_db.synced_catalog
        return self.kernel.repo_mgr.packages

    def _can_manage_packages(self) -> bool:
        user = self.kernel.users.current_user
        if user.uid == 0:
            return True
        allowed, _requires_pw = self.kernel.users.check_sudo(user.username)
        if allowed:
            return True
        groups = {g.name for g in self.kernel.users.get_user_groups(user.username)}
        return "wheel" in groups

    def _available_disk_kb(self) -> int:
        used_kb = (self.kernel.vfs.total_used_bytes() // 1024) + 1850 * 1024
        return max(0, self.kernel.config.disk_total_kb - used_kb)

    def _serialize_summary(self, spec: PackageSpec, upgrade_map: dict[str, str]) -> dict[str, Any]:
        inst = self.kernel.pkg_db.get_installed(spec.name)
        has_update = spec.name in upgrade_map
        return {
            "name": spec.name,
            "version": spec.version,
            "installedVersion": inst.version if inst else None,
            "description": spec.description,
            "repo": spec.repo,
            "category": classify_package(spec),
            "icon": package_icon_hint(spec),
            "installed": inst is not None,
            "hasUpdate": has_update,
            "installReason": inst.install_reason if inst else None,
            "installedSize": _fmt_size(spec.installed_size),
            "installedSizeKb": spec.installed_size,
            "downloadSize": _fmt_size(spec.download_size),
            "downloadSizeKb": spec.download_size,
            "commands": list(spec.commands),
        }

    def _serialize_detail(self, spec: PackageSpec, upgrade_map: dict[str, str]) -> dict[str, Any]:
        summary = self._serialize_summary(spec, upgrade_map)
        inst = self.kernel.pkg_db.get_installed(spec.name)
        req_by = self.kernel.resolver._reverse_dependents(inst, set()) if inst else []
        summary.update(
            {
                "maintainer": spec.maintainer,
                "license": spec.license,
                "url": spec.url,
                "arch": spec.arch,
                "depends": list(spec.depends),
                "optdepends": list(spec.optdepends),
                "conflicts": list(spec.conflicts),
                "provides": list(spec.provides),
                "groups": list(spec.groups),
                "requiredBy": req_by,
                "installDate": inst.install_date if inst else None,
                "filesCount": len(inst.files) if inst else len(spec.all_files),
            }
        )
        return summary

    def get_state(self) -> dict[str, Any]:
        catalog = self._catalog()
        upgrades = self.kernel.resolver.find_upgrades()
        upgrade_map = {sync_spec.name: inst.version for sync_spec, inst in upgrades}

        cat_counts: dict[str, int] = {c: 0 for c in SHELLY_CATEGORIES}
        for spec in catalog.values():
            cat_counts[classify_package(spec)] += 1

        featured = [self._serialize_summary(catalog[n], upgrade_map) for n in FEATURED_NAMES if n in catalog]
        popular = [self._serialize_summary(catalog[n], upgrade_map) for n in POPULAR_NAMES if n in catalog]

        recent_specs: list[PackageSpec] = [s for s, _ in upgrades]
        for s in sorted(catalog.values(), key=lambda x: x.name):
            if len(recent_specs) >= 8:
                break
            if s.name not in {r.name for r in recent_specs} and s.commands:
                recent_specs.append(s)
        recently_updated = [self._serialize_summary(s, upgrade_map) for s in recent_specs[:8]]

        results: list[dict[str, Any]] = []
        if self.view == "category":
            matched = [
                s for s in sorted(catalog.values(), key=lambda x: x.name)
                if classify_package(s) == self.selected_category
            ]
            results = [self._serialize_summary(s, upgrade_map) for s in matched]
        elif self.view == "search":
            q = self.search_query.strip().lower()
            matched = [
                s for s in sorted(catalog.values(), key=lambda x: x.name)
                if not q
                or q in s.name.lower()
                or q in s.description.lower()
                or any(q in c.lower() for c in s.commands)
                or q in classify_package(s).lower()
            ]
            results = [self._serialize_summary(s, upgrade_map) for s in matched[:120]]
        elif self.view == "installed":
            matched = []
            for name in sorted(self.kernel.pkg_db.installed.keys()):
                if name in catalog:
                    matched.append(catalog[name])
                else:
                    inst = self.kernel.pkg_db.installed[name]
                    matched.append(
                        PackageSpec(
                            name=inst.name,
                            version=inst.version,
                            description=inst.description,
                            repo=inst.repo,
                            arch=inst.arch,
                            depends=tuple(inst.depends),
                            installed_size=inst.installed_size,
                            license=inst.license,
                            maintainer=inst.maintainer,
                            commands=tuple(inst.commands),
                        )
                    )
            results = [self._serialize_summary(s, upgrade_map) for s in matched]
        elif self.view == "updates":
            results = [self._serialize_summary(s, upgrade_map) for s, _inst in upgrades]

        detail = None
        if self.selected_package and self.selected_package in catalog:
            detail = self._serialize_detail(catalog[self.selected_package], upgrade_map)

        avail_kb = self._available_disk_kb()
        return {
            "view": self.view,
            "selectedCategory": self.selected_category,
            "searchQuery": self.search_query,
            "selectedPackage": self.selected_package,
            "detail": detail,
            "categories": [{"name": c, "count": cat_counts[c]} for c in SHELLY_CATEGORIES],
            "featured": featured,
            "popular": popular,
            "recentlyUpdated": recently_updated,
            "results": results,
            "installedCount": len(self.kernel.pkg_db.installed),
            "updatesCount": len(upgrades),
            "totalPackagesCount": len(catalog),
            "availableDisk": _fmt_size(avail_kb),
            "pendingAction": self.pending_action,
            "progress": self.progress,
            "errorMessage": self.error_message,
            "statusBanner": self.status_banner,
        }

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        self.error_message = None

        if action == "navigate":
            self.view = str(payload.get("view", "home"))
            if "category" in payload:
                self.selected_category = str(payload["category"])
            if "package" in payload:
                self.selected_package = str(payload["package"])
                self.view = "details"
            self.status_banner = None
        elif action == "search":
            self.search_query = str(payload.get("query", ""))
            self.view = "search" if self.search_query.strip() else "home"
            self.status_banner = None
        elif action == "openDetails":
            pkg = str(payload.get("package", ""))
            if pkg in self._catalog():
                self.selected_package = pkg
                self.view = "details"
        elif action == "syncRepos":
            counts = self.kernel.pkg_db.sync_from_repositories()
            total = sum(counts.values())
            self.status_banner = f"Synchronized package databases ({total} packages across core, extra, multilib)"
        elif action == "prepareInstall":
            self._prepare_install(str(payload.get("package", "")))
        elif action == "prepareRemove":
            self._prepare_remove(str(payload.get("package", "")))
        elif action == "prepareUpgradeAll":
            self._prepare_upgrade_all()
        elif action == "confirmTransaction":
            self._commit_pending()
        elif action == "cancelTransaction":
            self.pending_action = None
            self.progress = None
        elif action == "dismissError":
            self.error_message = None
            self.progress = None

        return self.get_state()

    def _prepare_install(self, pkg_name: str) -> None:
        if not self._can_manage_packages():
            self.error_message = "Permission denied: user lacks administrative privileges (wheel/sudoers required)."
            return
        try:
            plan = self.kernel.resolver.resolve_install([pkg_name], needed=False, include_upgrades=False)
        except PackageError as exc:
            self.error_message = str(exc)
            return

        if not plan.packages:
            self.status_banner = f"{pkg_name} is already up to date."
            return

        avail_kb = self._available_disk_kb()
        needed_kb = max(0, plan.net_upgrade_kb)
        if needed_kb > avail_kb:
            self.error_message = (
                f"Insufficient simulated disk space: requires {_fmt_size(needed_kb)}, "
                f"only {_fmt_size(avail_kb)} available on /."
            )
            return

        self.pending_action = {
            "kind": "install",
            "target": pkg_name,
            "packages": [
                {"name": s.name, "version": s.version, "reason": r, "downloadSize": _fmt_size(s.download_size)}
                for s, r in plan.packages
            ],
            "totalDownload": _fmt_size(plan.total_download_kb),
            "totalInstalled": _fmt_size(plan.total_installed_kb),
            "netSize": _fmt_size(max(0, plan.net_upgrade_kb)),
        }

    def _prepare_upgrade_all(self) -> None:
        if not self._can_manage_packages():
            self.error_message = "Permission denied: user lacks administrative privileges."
            return
        try:
            plan = self.kernel.resolver.resolve_install([], needed=False, include_upgrades=True)
        except PackageError as exc:
            self.error_message = str(exc)
            return
        if not plan.packages:
            self.status_banner = "All installed packages are up to date."
            return
        avail_kb = self._available_disk_kb()
        if max(0, plan.net_upgrade_kb) > avail_kb:
            self.error_message = (
                f"Insufficient simulated disk space for system upgrade: requires {_fmt_size(plan.net_upgrade_kb)}."
            )
            return
        self.pending_action = {
            "kind": "upgrade_all",
            "target": "System Upgrade",
            "packages": [
                {"name": s.name, "version": s.version, "reason": r, "downloadSize": _fmt_size(s.download_size)}
                for s, r in plan.packages
            ],
            "totalDownload": _fmt_size(plan.total_download_kb),
            "totalInstalled": _fmt_size(plan.total_installed_kb),
            "netSize": _fmt_size(max(0, plan.net_upgrade_kb)),
        }

    def _prepare_remove(self, pkg_name: str) -> None:
        if not self._can_manage_packages():
            self.error_message = "Permission denied: user lacks administrative privileges."
            return
        if pkg_name in ("base", "glibc", "bash", "pacman", "filesystem"):
            self.error_message = f"Refusing to remove essential core package '{pkg_name}'."
            return
        try:
            plan = self.kernel.resolver.resolve_remove([pkg_name], recursive=False, cascade=False, remove_configs=False)
        except PackageError as exc:
            self.error_message = str(exc)
            return
        self.pending_action = {
            "kind": "remove",
            "target": pkg_name,
            "packages": [
                {"name": p.name, "version": p.version, "reason": p.install_reason, "downloadSize": _fmt_size(p.installed_size)}
                for p in plan.all_packages
            ],
            "totalDownload": "0 KiB",
            "totalInstalled": _fmt_size(plan.total_removed_kb),
            "netSize": f"-{_fmt_size(plan.total_removed_kb)}",
        }

    def _commit_pending(self) -> None:
        pending = self.pending_action
        if not pending:
            return
        self.pending_action = None
        kind = pending["kind"]
        target = pending["target"]
        try:
            if kind == "install":
                plan = self.kernel.resolver.resolve_install([target], needed=False, include_upgrades=False)
                self.progress = {"step": "Downloading & installing packages", "pct": 70, "target": target}
                self.kernel.tx_engine.commit_install(plan, download_only=False)
                self.progress = None
                self.status_banner = f"Installed {target} ({len(plan.packages)} package(s) processed via pacman)"
            elif kind == "upgrade_all":
                plan = self.kernel.resolver.resolve_install([], needed=False, include_upgrades=True)
                self.kernel.tx_engine.commit_install(plan, download_only=False)
                self.progress = None
                self.status_banner = f"Upgraded {len(plan.packages)} package(s) via pacman"
            elif kind == "remove":
                plan = self.kernel.resolver.resolve_remove([target], recursive=False, cascade=False, remove_configs=False)
                self.kernel.tx_engine.commit_remove(plan)
                self.progress = None
                self.status_banner = f"Removed {target} via pacman"
        except PackageError as exc:
            self.progress = None
            self.error_message = str(exc)
