"""Pacman CLI interface for ArchOS."""

from __future__ import annotations

import time
from typing import Callable

from archos.core.ansi import ANSI, colorize
from archos.core.exceptions import PackageError
from archos.package_manager.database import PackageDatabase
from archos.package_manager.repositories import RepositoryManager
from archos.package_manager.resolver import DependencyResolver
from archos.package_manager.transactions import TransactionEngine
from archos.packages.catalog import BASE_INSTALLED_PACKAGES, INITIAL_INSTALLED_VERSION_OVERRIDES
from archos.packages.metadata import InstalledPackage, PackageSpec


def _fmt_mib(kib: int) -> str:
    return f"{kib / 1024.0:.2f} MiB"


class PacmanManager:
    """High-level Pacman coordinator and CLI command handler."""

    def __init__(
        self,
        db: PackageDatabase,
        repo_mgr: RepositoryManager,
        resolver: DependencyResolver,
        tx_engine: TransactionEngine,
    ) -> None:
        self.db = db
        self.repo_mgr = repo_mgr
        self.resolver = resolver
        self.tx_engine = tx_engine
        self._bootstrap_base_system()

    def _bootstrap_base_system(self) -> None:
        """Install initial ArchOS base packages into VFS & local DB."""
        explicit_roots = {
            "base", "pacman", "sudo", "man-db", "iproute2", "iputils", "inetutils",
            "traceroute", "net-tools", "networkmanager", "nano", "vi", "htop",
            "fastfetch", "curl", "pciutils", "usbutils", "which", "less",
        }
        for name in BASE_INSTALLED_PACKAGES:
            spec = self.repo_mgr.get(name)
            if not spec:
                continue
            override_ver = INITIAL_INSTALLED_VERSION_OVERRIDES.get(name)
            if override_ver:
                spec = PackageSpec(
                    name=spec.name,
                    version=override_ver,
                    description=spec.description,
                    repo=spec.repo,
                    arch=spec.arch,
                    depends=spec.depends,
                    optdepends=spec.optdepends,
                    conflicts=spec.conflicts,
                    provides=spec.provides,
                    groups=spec.groups,
                    installed_size=spec.installed_size,
                    download_size=spec.download_size,
                    license=spec.license,
                    maintainer=spec.maintainer,
                    url=spec.url,
                    category=spec.category,
                    commands=spec.commands,
                    files=spec.files,
                    services=spec.services,
                )
            reason = "explicit" if name in explicit_roots else "dependency"
            self.tx_engine._install_single(spec, reason)

    def run_cli(
        self,
        args: list[str],
        uid: int,
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        prompt_input: Callable[[str], str],
        use_color: bool = True,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> int:
        if not args or "-h" in args or "--help" in args:
            self._print_help(args, stdout)
            return 0

        if "-V" in args or "--version" in args:
            stdout(" .--.                  Pacman v7.0.0 - libalpm v15.0.0\n")
            stdout("/ _.-' .-.  .-.  .-.   Copyright (C) 2006-2024 Pacman Development Team\n")
            stdout("\\  '-. '-'  '-'  '-'   ArchOS Simulated Package Manager\n")
            stdout(" '--'\n")
            return 0

        noconfirm = "--noconfirm" in args
        needed = "--needed" in args

        # Parse operation flag and modifiers
        op = None
        short_flags: set[str] = set()
        c_count = 0
        targets: list[str] = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("--noconfirm", "--needed", "--color", "--quiet"):
                i += 1
                continue
            if a.startswith("-") and len(a) > 1 and not a.startswith("--"):
                for ch in a[1:]:
                    if ch in ("S", "R", "Q", "U", "F"):
                        if op and op != ch:
                            stderr("error: only one operation may be used at a time\n")
                            return 1
                        op = ch
                    else:
                        if ch == "c":
                            c_count += 1
                        short_flags.add(ch)
            elif a.startswith("--"):
                stderr(f"error: unrecognized option '{a}'\n")
                return 1
            else:
                targets.append(a)
            i += 1

        if not op:
            stderr("error: no operation specified (use -h for help)\n")
            return 1

        try:
            if op == "S":
                return self._handle_sync(
                    short_flags, targets, uid, noconfirm, needed, stdout, stderr, prompt_input, use_color, sleep_fn,
                    clean_all=(c_count >= 2),
                )
            if op == "R":
                return self._handle_remove(
                    short_flags, targets, uid, noconfirm, stdout, stderr, prompt_input, use_color
                )
            if op == "Q":
                return self._handle_query(short_flags, targets, stdout, stderr, use_color)
            if op == "U":
                return self._handle_upgrade_local(
                    targets, uid, noconfirm, stdout, stderr, prompt_input, use_color, sleep_fn
                )
            if op == "F":
                return self._handle_files(targets, stdout, stderr, use_color)
        except PackageError as exc:
            stderr(colorize(f"error: {exc}\n", ANSI.BRIGHT_RED, enabled=use_color))
            return 1

        return 0

    def _handle_sync(
        self,
        flags: set[str],
        targets: list[str],
        uid: int,
        noconfirm: bool,
        needed: bool,
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        prompt_input: Callable[[str], str],
        use_color: bool,
        sleep_fn: Callable[[float], None],
        clean_all: bool = False,
    ) -> int:
        # -Ss: Search repos
        if "s" in flags:
            if not targets:
                return 0
            query = " ".join(targets)
            results = self.repo_mgr.search(query)
            if not results:
                return 1
            for spec in results:
                repo_str = colorize(f"{spec.repo}/", ANSI.BRIGHT_MAGENTA, ANSI.BOLD, enabled=use_color)
                name_str = colorize(spec.name, ANSI.BOLD, enabled=use_color)
                ver_str = colorize(spec.version, ANSI.BRIGHT_GREEN, enabled=use_color)
                inst_tag = ""
                inst = self.db.get_installed(spec.name)
                if inst:
                    if inst.version == spec.version:
                        inst_tag = " " + colorize("[installed]", ANSI.BRIGHT_CYAN, enabled=use_color)
                    else:
                        inst_tag = " " + colorize(f"[installed: {inst.version}]", ANSI.BRIGHT_CYAN, enabled=use_color)
                stdout(f"{repo_str}{name_str} {ver_str}{inst_tag}\n")
                stdout(f"    {spec.description}\n")
            return 0

        # -Si: Package info
        if "i" in flags:
            if not targets:
                stderr("error: no targets specified (use -h for help)\n")
                return 1
            rc = 0
            for t in targets:
                spec = self.repo_mgr.resolve_provider(t)
                if not spec:
                    stderr(f"error: package '{t}' was not found\n")
                    rc = 1
                    continue
                self._print_sync_info(spec, stdout)
            return rc

        # -Sc / -Scc: Clean package cache
        if "c" in flags:
            if uid != 0:
                stderr("error: you cannot perform this operation unless you are root.\n")
                return 1
            if not clean_all:
                stdout("Packages to keep:\n  All locally installed packages\n")
            prompt_msg = (
                ":: Do you want to remove ALL files from cache? [y/N] "
                if clean_all
                else ":: Do you want to remove all other packages from cache? [Y/n] "
            )
            ans = "y" if noconfirm else prompt_input(prompt_msg)
            accept = ans.strip().lower() in ("y", "yes") if clean_all else ans.strip().lower() in ("", "y", "yes")
            if accept:
                removed = self.db.clean_cache(clean_all=clean_all)
                stdout(f"removing {'all' if clean_all else 'old'} packages from cache... ({removed} removed)\n")
            return 0

        # Modifying operations require root
        if uid != 0:
            stderr("error: you cannot perform this operation unless you are root.\n")
            return 1

        # -Sy: Synchronize package databases
        if "y" in flags:
            stdout(":: Synchronizing package databases...\n")
            counts = self.db.sync_from_repositories()
            for repo, count in counts.items():
                stdout(f" {repo} is up to date ({count} packages)\n")

        do_upgrade = "u" in flags
        download_only = "w" in flags

        if not targets and not do_upgrade:
            if "y" in flags:
                return 0
            stderr("error: no targets specified (use -h for help)\n")
            return 1

        stdout("resolving dependencies...\n")
        plan = self.resolver.resolve_install(targets, needed=needed, include_upgrades=do_upgrade)

        if not plan.packages:
            stdout(" there is nothing to do\n")
            return 0

        stdout("looking for conflicting packages...\n\n")
        pkg_labels = [f"{spec.name}-{spec.version}" for spec, _ in plan.packages]
        stdout(f"Packages ({len(plan.packages)}) {'  '.join(pkg_labels)}\n\n")
        stdout(f"Total Download Size:   {_fmt_mib(plan.total_download_kb)}\n")
        stdout(f"Total Installed Size:  {_fmt_mib(plan.total_installed_kb)}\n")
        if plan.upgrades:
            stdout(f"Net Upgrade Size:      {_fmt_mib(plan.net_upgrade_kb)}\n")
        stdout("\n")

        if not noconfirm:
            ans = prompt_input(":: Proceed with installation? [Y/n] ")
            if ans.strip().lower() not in ("", "y", "yes"):
                return 1

        stdout(":: Retrieving packages...\n")
        for spec, _ in plan.packages:
            stdout(f" {spec.name}-{spec.version}-{spec.arch}  ({_fmt_mib(spec.download_size)})\n")
            sleep_fn(0.01)

        if download_only:
            self.tx_engine.commit_install(plan, download_only=True)
            return 0

        stdout(":: Processing package changes...\n")
        self.tx_engine.commit_install(plan, download_only=False)
        for spec, _ in plan.packages:
            verb = "upgrading" if any(u[0].name == spec.name for u in plan.upgrades) else "installing"
            stdout(f"({verb}) {spec.name} ({spec.version})...\n")
            if spec.optdepends:
                stdout(f"Optional dependencies for {spec.name}\n")
                for opt in spec.optdepends:
                    stdout(f"    {opt}\n")
        return 0

    def _handle_remove(
        self,
        flags: set[str],
        targets: list[str],
        uid: int,
        noconfirm: bool,
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        prompt_input: Callable[[str], str],
        use_color: bool,
    ) -> int:
        if uid != 0:
            stderr("error: you cannot perform this operation unless you are root.\n")
            return 1
        if not targets:
            stderr("error: no targets specified (use -h for help)\n")
            return 1

        stdout("checking dependencies...\n")
        plan = self.resolver.resolve_remove(
            targets,
            recursive="s" in flags,
            cascade="c" in flags,
            remove_configs="n" in flags,
        )
        all_pkgs = plan.all_packages
        labels = [f"{p.name}-{p.version}" for p in all_pkgs]
        stdout(f"\nPackages ({len(all_pkgs)}) {'  '.join(labels)}\n\n")
        stdout(f"Total Removed Size:  {_fmt_mib(plan.total_removed_kb)}\n\n")

        if not noconfirm:
            ans = prompt_input(":: Do you want to remove these packages? [Y/n] ")
            if ans.strip().lower() not in ("", "y", "yes"):
                return 1

        stdout(":: Processing package changes...\n")
        self.tx_engine.commit_remove(plan)
        for pkg in all_pkgs:
            stdout(f"removing {pkg.name} ({pkg.version})...\n")
        return 0

    def _handle_query(
        self,
        flags: set[str],
        targets: list[str],
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        use_color: bool,
    ) -> int:
        # -Qo <file>
        if "o" in flags:
            if not targets:
                stderr("error: no targets specified\n")
                return 1
            rc = 0
            for t in targets:
                owners = self.db.find_local_owner(t)
                if not owners:
                    stderr(f"error: No package owns {t}\n")
                    rc = 1
                else:
                    for o in owners:
                        stdout(f"{t} is owned by {o.name} {o.version}\n")
            return rc

        # -Ql <pkg>
        if "l" in flags:
            pkgs = [self.db.get_installed(t) for t in targets] if targets else list(self.db.installed.values())
            rc = 0
            for t, p in zip(targets or [x.name for x in pkgs if x], pkgs):
                if not p:
                    stderr(f"error: package '{t}' was not found\n")
                    rc = 1
                    continue
                for fpath in p.files:
                    stdout(f"{p.name} {fpath}\n")
            return rc

        # -Qi <pkg>
        if "i" in flags:
            pkgs = [self.db.get_installed(t) for t in targets] if targets else sorted(self.db.installed.values(), key=lambda x: x.name)
            rc = 0
            for idx, p in enumerate(pkgs):
                if not p:
                    stderr(f"error: package '{targets[idx]}' was not found\n")
                    rc = 1
                    continue
                self._print_local_info(p, stdout)
            return rc

        # -Qs <query>
        if "s" in flags:
            q = " ".join(targets).lower()
            matched = [
                p for p in sorted(self.db.installed.values(), key=lambda x: x.name)
                if not q or q in p.name.lower() or q in p.description.lower()
            ]
            for p in matched:
                stdout(
                    f"{colorize('local/', ANSI.BRIGHT_MAGENTA, ANSI.BOLD, enabled=use_color)}"
                    f"{colorize(p.name, ANSI.BOLD, enabled=use_color)} "
                    f"{colorize(p.version, ANSI.BRIGHT_GREEN, enabled=use_color)}\n"
                )
                stdout(f"    {p.description}\n")
            return 0 if matched else 1

        # -Qu: list upgradable
        if "u" in flags:
            ups = self.resolver.find_upgrades()
            for sync_spec, inst in ups:
                stdout(f"{inst.name} {inst.version} -> {sync_spec.version}\n")
            return 0 if ups else 1

        # -Qdt: orphaned dependencies
        if "d" in flags and "t" in flags:
            orphans = self.resolver.find_orphans()
            for p in orphans:
                stdout(f"{p.name} {p.version}\n")
            return 0 if orphans else 1

        # -Qe / -Qd / -Q
        pkgs = sorted(self.db.installed.values(), key=lambda x: x.name)
        if "e" in flags:
            pkgs = [p for p in pkgs if p.install_reason == "explicit"]
        elif "d" in flags:
            pkgs = [p for p in pkgs if p.install_reason == "dependency"]

        if targets:
            filtered = []
            for t in targets:
                p = self.db.get_installed(t)
                if not p:
                    stderr(f"error: package '{t}' was not found\n")
                    return 1
                filtered.append(p)
            pkgs = filtered

        for p in pkgs:
            stdout(f"{p.name} {p.version}\n")
        return 0

    def _handle_upgrade_local(
        self,
        targets: list[str],
        uid: int,
        noconfirm: bool,
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        prompt_input: Callable[[str], str],
        use_color: bool,
        sleep_fn: Callable[[float], None],
    ) -> int:
        if uid != 0:
            stderr("error: you cannot perform this operation unless you are root.\n")
            return 1
        if not targets:
            stderr("error: no targets specified (use -h for help)\n")
            return 1

        resolved_names: list[str] = []
        for t in targets:
            if not self.db.vfs.exists(t):
                stderr(f"error: '{t}': could not find or read package\n")
                return 1
            # Extract package name from filename `<name>-<ver>-x86_64.pkg.tar.zst` or direct name
            base = t.rsplit("/", 1)[-1]
            matched = None
            for name in sorted(self.repo_mgr.packages.keys(), key=len, reverse=True):
                if base == name or base.startswith(name + "-"):
                    matched = name
                    break
            if not matched:
                stderr(f"error: '{t}': invalid or unrecognized local package archive\n")
                return 1
            resolved_names.append(matched)

        stdout("loading packages...\n")
        stdout("resolving dependencies...\n")
        plan = self.resolver.resolve_install(resolved_names)
        stdout("looking for conflicting packages...\n\n")
        labels = [f"{s.name}-{s.version}" for s, _ in plan.packages]
        stdout(f"Packages ({len(plan.packages)}) {'  '.join(labels)}\n\n")
        stdout(f"Total Installed Size:  {_fmt_mib(plan.total_installed_kb)}\n\n")

        if not noconfirm:
            ans = prompt_input(":: Proceed with installation? [Y/n] ")
            if ans.strip().lower() not in ("", "y", "yes"):
                return 1

        self.tx_engine.commit_install(plan)
        for s, _ in plan.packages:
            stdout(f"installing {s.name} ({s.version})...\n")
            sleep_fn(0.01)
        return 0

    def _handle_files(
        self,
        targets: list[str],
        stdout: Callable[[str], None],
        stderr: Callable[[str], None],
        use_color: bool,
    ) -> int:
        if not targets:
            stderr("error: no targets specified\n")
            return 1
        found_any = False
        for t in targets:
            matches = self.repo_mgr.find_file_owners(t)
            for spec, files in matches:
                found_any = True
                inst_tag = " [installed]" if self.db.is_installed(spec.name) else ""
                stdout(
                    f"{colorize(spec.repo + '/', ANSI.BRIGHT_MAGENTA, enabled=use_color)}"
                    f"{colorize(spec.name, ANSI.BOLD, enabled=use_color)} "
                    f"{colorize(spec.version, ANSI.BRIGHT_GREEN, enabled=use_color)}{inst_tag}\n"
                )
                for f in files:
                    stdout(f"    {f}\n")
        if not found_any:
            return 1
        return 0

    def _print_sync_info(self, s: PackageSpec, stdout: Callable[[str], None]) -> None:
        stdout(f"Repository      : {s.repo}\n")
        stdout(f"Name            : {s.name}\n")
        stdout(f"Version         : {s.version}\n")
        stdout(f"Description     : {s.description}\n")
        stdout(f"Architecture    : {s.arch}\n")
        stdout(f"URL             : {s.url}\n")
        stdout(f"Licenses        : {s.license}\n")
        stdout(f"Groups          : {'  '.join(s.groups) if s.groups else 'None'}\n")
        stdout(f"Provides        : {'  '.join(s.provides) if s.provides else 'None'}\n")
        stdout(f"Depends On      : {'  '.join(s.depends) if s.depends else 'None'}\n")
        stdout(f"Optional Deps   : {chr(10).join('                  ' + o if i else o for i, o in enumerate(s.optdepends)) if s.optdepends else 'None'}\n")
        stdout(f"Conflicts With  : {'  '.join(s.conflicts) if s.conflicts else 'None'}\n")
        stdout(f"Download Size   : {_fmt_mib(s.download_size)}\n")
        stdout(f"Installed Size  : {_fmt_mib(s.installed_size)}\n")
        stdout(f"Packager        : {s.maintainer}\n\n")

    def _print_local_info(self, p: InstalledPackage, stdout: Callable[[str], None]) -> None:
        req_by = self.resolver._reverse_dependents(p, set())
        stdout(f"Name            : {p.name}\n")
        stdout(f"Version         : {p.version}\n")
        stdout(f"Description     : {p.description}\n")
        stdout(f"Architecture    : {p.arch}\n")
        stdout(f"URL             : {p.url}\n")
        stdout(f"Licenses        : {p.license}\n")
        stdout(f"Groups          : {'  '.join(p.groups) if p.groups else 'None'}\n")
        stdout(f"Provides        : {'  '.join(p.provides) if p.provides else 'None'}\n")
        stdout(f"Depends On      : {'  '.join(p.depends) if p.depends else 'None'}\n")
        stdout(f"Optional Deps   : {chr(10).join('                  ' + o if i else o for i, o in enumerate(p.optdepends)) if p.optdepends else 'None'}\n")
        stdout(f"Required By     : {'  '.join(req_by) if req_by else 'None'}\n")
        stdout(f"Conflicts With  : {'  '.join(p.conflicts) if p.conflicts else 'None'}\n")
        stdout(f"Installed Size  : {_fmt_mib(p.installed_size)}\n")
        stdout(f"Packager        : {p.maintainer}\n")
        stdout(f"Install Date    : {p.install_date}\n")
        stdout(f"Install Reason  : {'Explicitly installed' if p.install_reason == 'explicit' else 'Installed as a dependency for another package'}\n\n")

    def _print_help(self, args: list[str], stdout: Callable[[str], None]) -> None:
        stdout(
            "usage:  pacman <operation> [...]\n"
            "operations:\n"
            "    pacman {-h --help}\n"
            "    pacman {-V --version}\n"
            "    pacman {-F --files}   [options] [file(s)]\n"
            "    pacman {-Q --query}   [options] [package(s)]\n"
            "    pacman {-R --remove}  [options] <package(s)>\n"
            "    pacman {-S --sync}    [options] [package(s)]\n"
            "    pacman {-U --upgrade} [options] <file(s)>\n\n"
            "common examples:\n"
            "    pacman -S <pkg>       Install package(s) from repositories\n"
            "    pacman -Sy            Synchronize repository databases\n"
            "    pacman -Su            Upgrade all out-of-date packages\n"
            "    pacman -Syu           Synchronize databases and upgrade system\n"
            "    pacman -Ss <query>    Search remote repositories\n"
            "    pacman -Si <pkg>      Show remote package information\n"
            "    pacman -R <pkg>       Remove package\n"
            "    pacman -Rs <pkg>      Remove package and unused dependencies\n"
            "    pacman -Rns <pkg>     Remove package, unused deps, and config files\n"
            "    pacman -Q             List all installed packages\n"
            "    pacman -Qe            List explicitly installed packages\n"
            "    pacman -Qs <query>    Search installed packages\n"
            "    pacman -Qi <pkg>      Show installed package information\n"
            "    pacman -Qdt           Find orphaned dependencies\n"
            "    pacman -Sc            Clean old packages from cache\n"
            "    pacman -F <file>      Search package file databases\n"
        )
