"""Repository manager for ArchOS Pacman."""

from __future__ import annotations

from archos.packages.catalog import build_catalog
from archos.packages.metadata import PackageSpec


class RepositoryManager:
    """Manages package repositories (core, extra, multilib) and package lookup."""

    def __init__(self) -> None:
        self.repos: tuple[str, ...] = ("core", "extra", "multilib")
        self.packages: dict[str, PackageSpec] = build_catalog()
        self.last_sync: float | None = None

    def register_package(self, spec: PackageSpec) -> None:
        """Dynamically add or update a package in the repository catalog."""
        self.packages[spec.name] = spec

    def get(self, name: str) -> PackageSpec | None:
        return self.packages.get(name)

    def resolve_provider(self, target: str) -> PackageSpec | None:
        """Find a package by exact name or via `provides`."""
        if target in self.packages:
            return self.packages[target]
        for spec in self.packages.values():
            if target in spec.provides:
                return spec
        return None

    def get_group(self, group_name: str) -> list[PackageSpec]:
        return [s for s in self.packages.values() if group_name in s.groups]

    def search(self, query: str) -> list[PackageSpec]:
        q = query.lower()
        results = []
        for spec in sorted(self.packages.values(), key=lambda s: (self.repos.index(s.repo) if s.repo in self.repos else 99, s.name)):
            if (
                q in spec.name.lower()
                or q in spec.description.lower()
                or any(q in cmd.lower() for cmd in spec.commands)
                or any(q in grp.lower() for grp in spec.groups)
            ):
                results.append(spec)
        return results

    def find_command_provider(self, cmd: str) -> PackageSpec | None:
        for spec in self.packages.values():
            if cmd in spec.commands:
                return spec
        return None

    def find_file_owners(self, query: str) -> list[tuple[PackageSpec, list[str]]]:
        q = query.lower().lstrip("/")
        matches: list[tuple[PackageSpec, list[str]]] = []
        for spec in sorted(self.packages.values(), key=lambda s: s.name):
            matched_files = [f for f in spec.all_files if q in f.lower()]
            if matched_files:
                matches.append((spec, matched_files))
        return matches
