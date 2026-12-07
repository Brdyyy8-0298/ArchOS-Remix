"""POSIX path utilities for ArchOS virtual filesystem."""

from __future__ import annotations

from typing import Callable


def normalize_path(path: str, cwd: str = "/") -> str:
    """Normalize a POSIX path relative to cwd without resolving symlinks."""
    if not path:
        return cwd or "/"
    if path.startswith("/"):
        raw = path
    else:
        raw = cwd.rstrip("/") + "/" + path

    parts: list[str] = []
    for part in raw.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/" + "/".join(parts)


def dirname(path: str) -> str:
    """Return parent directory of a POSIX path."""
    norm = normalize_path(path)
    if norm == "/":
        return "/"
    idx = norm.rfind("/")
    return "/" if idx == 0 else norm[:idx]


def basename(path: str) -> str:
    """Return final component of a POSIX path."""
    norm = normalize_path(path)
    if norm == "/":
        return "/"
    idx = norm.rfind("/")
    return norm[idx + 1 :]


def join_path(base: str, *parts: str) -> str:
    """Join path segments and normalize."""
    cur = base
    for p in parts:
        if p.startswith("/"):
            cur = p
        else:
            cur = cur.rstrip("/") + "/" + p
    return normalize_path(cur)


def expand_tilde(
    path: str,
    home_dir: str,
    user_lookup: Callable[[str], str | None] | None = None,
) -> str:
    """Expand leading ~ or ~user in a path."""
    if path == "~":
        return home_dir
    if path.startswith("~/"):
        return join_path(home_dir, path[2:])
    if path.startswith("~") and user_lookup is not None:
        slash = path.find("/")
        username = path[1:] if slash == -1 else path[1:slash]
        rest = "" if slash == -1 else path[slash + 1 :]
        target_home = user_lookup(username)
        if target_home:
            return join_path(target_home, rest) if rest else target_home
    return path
