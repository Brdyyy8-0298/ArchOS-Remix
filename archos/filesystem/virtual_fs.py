"""In-memory Virtual Linux Filesystem (FHS-compliant, non-persistent)."""

from __future__ import annotations

import copy
import fnmatch
import os
import random
import time
from typing import Callable

from archos.core.exceptions import (
    DirectoryNotEmptyVFSError,
    FileExistsVFSError,
    FileNotFoundVFSError,
    IsADirectoryVFSError,
    NotADirectoryVFSError,
    PermissionDeniedError,
    SymlinkLoopError,
)
from archos.filesystem.nodes import NodeType, VNode
from archos.filesystem.paths import basename, dirname, normalize_path
from archos.filesystem.permissions import R_OK, W_OK, X_OK, check_access, parse_chmod


class VirtualFileSystem:
    """Complete in-memory Linux virtual filesystem with POSIX permissions, symlinks, and /proc."""

    MAX_SYMLINKS = 40

    def __init__(self) -> None:
        self._next_inode = 100
        self.root = VNode(inode=2, node_type=NodeType.DIR, mode=0o755, uid=0, gid=0, nlink=2)
        self._build_initial_hierarchy()

    def _alloc_inode(self) -> int:
        self._next_inode += 1
        return self._next_inode

    def _build_initial_hierarchy(self) -> None:
        """Create standard Linux FHS directories, symlinks, devices, and base config files."""
        dirs = [
            "/bin",
            "/boot",
            "/boot/grub",
            "/dev",
            "/dev/pts",
            "/dev/shm",
            "/etc",
            "/etc/X11",
            "/etc/X11/xinit",
            "/etc/pacman.d",
            "/etc/pacman.d/hooks",
            "/etc/systemd",
            "/etc/systemd/system",
            "/etc/ssh",
            "/etc/skel",
            "/home",
            "/home/user",
            "/home/user/.config",
            "/home/user/.local",
            "/home/user/.local/share",
            "/home/user/.local/share/Trash",
            "/home/user/.local/share/Trash/files",
            "/home/user/Desktop",
            "/home/user/Documents",
            "/home/user/Downloads",
            "/home/user/Music",
            "/home/user/Pictures",
            "/home/user/Projects",
            "/home/user/Videos",
            "/lib",
            "/lib64",
            "/media",
            "/mnt",
            "/opt",
            "/proc",
            "/root",
            "/run",
            "/run/lock",
            "/sbin",
            "/srv",
            "/sys",
            "/sys/class",
            "/sys/kernel",
            "/tmp",
            "/usr",
            "/usr/bin",
            "/usr/include",
            "/usr/lib",
            "/usr/local",
            "/usr/local/bin",
            "/usr/local/sbin",
            "/usr/local/share",
            "/usr/sbin",
            "/usr/share",
            "/usr/share/applications",
            "/usr/share/backgrounds",
            "/usr/share/backgrounds/xfce",
            "/usr/share/doc",
            "/usr/share/icons",
            "/usr/share/themes",
            "/usr/share/man",
            "/usr/share/man/man1",
            "/var",
            "/var/cache",
            "/var/cache/pacman",
            "/var/cache/pacman/pkg",
            "/var/lib",
            "/var/lib/pacman",
            "/var/lib/pacman/local",
            "/var/lib/pacman/sync",
            "/var/log",
            "/var/tmp",
        ]
        for d in dirs:
            self.makedirs(d, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)

        # Permissions for special directories
        self.chmod("/tmp", 0o1777, uid=0, bypass_perm=True)
        self.chmod("/var/tmp", 0o1777, uid=0, bypass_perm=True)
        self.chmod("/dev/shm", 0o1777, uid=0, bypass_perm=True)
        self.chmod("/root", 0o700, uid=0, bypass_perm=True)

        # User home ownership (uid=1000, gid=1000)
        for p in [
            "/home/user",
            "/home/user/.config",
            "/home/user/.local",
            "/home/user/.local/share",
            "/home/user/.local/share/Trash",
            "/home/user/.local/share/Trash/files",
            "/home/user/Desktop",
            "/home/user/Documents",
            "/home/user/Downloads",
            "/home/user/Music",
            "/home/user/Pictures",
            "/home/user/Projects",
            "/home/user/Videos",
        ]:
            self.chown(p, 1000, 1000, bypass_perm=True)
            self.chmod(p, 0o755, uid=0, bypass_perm=True)

        # Arch Linux merged /usr symlinks & /lib64
        # Keep /bin, /sbin, /lib real or symlinked? In Arch, /bin -> usr/bin, /sbin -> usr/bin, /lib -> usr/lib
        # Let's keep /bin, /sbin, /lib as directories containing core links or symlinks.
        # Having /usr/bin as primary binary dir and symlinks for key core binaries in /bin works cleanly
        # while preserving the FHS tree shown in `tree /`!
        self.symlink("/usr/lib/ld-linux-x86-64.so.2", "/lib64/ld-linux-x86-64.so.2", uid=0, bypass_perm=True)

        # Virtual devices
        self._create_device("/dev/null", NodeType.CHARDEV, 0o666, 1, 3,
                            reader=lambda: "", writer=lambda _: None)
        self._create_device("/dev/zero", NodeType.CHARDEV, 0o666, 1, 5,
                            reader=lambda: "\x00" * 1024, writer=lambda _: None)
        self._create_device("/dev/random", NodeType.CHARDEV, 0o666, 1, 8,
                            reader=lambda: "".join(chr(random.randint(33, 126)) for _ in range(64)))
        self._create_device("/dev/urandom", NodeType.CHARDEV, 0o666, 1, 9,
                            reader=lambda: "".join(chr(random.randint(33, 126)) for _ in range(64)))
        self._create_device("/dev/tty", NodeType.CHARDEV, 0o666, 5, 0)
        self._create_device("/dev/sda", NodeType.BLKDEV, 0o660, 8, 0)
        self._create_device("/dev/sda1", NodeType.BLKDEV, 0o660, 8, 1)
        self._create_device("/dev/sda2", NodeType.BLKDEV, 0o660, 8, 2)

        # Kernel / boot artifacts
        self.write_file("/boot/vmlinuz-linux", "<simulated Linux 6.12.10-arch1-1 bzImage>",
                        mode=0o644, uid=0, gid=0, bypass_perm=True)
        self.write_file("/boot/initramfs-linux.img", "<simulated initramfs image>",
                        mode=0o644, uid=0, gid=0, bypass_perm=True)

        # User default files
        self.write_file(
            "/home/user/.bashrc",
            (
                "# ~/.bashrc - ArchOS user shell configuration\n"
                "export EDITOR=nano\n"
                "export PAGER=less\n"
                "alias ll='ls -la'\n"
                "alias la='ls -A'\n"
                "alias l='ls -CF'\n"
                "alias grep='grep --color=auto'\n"
            ),
            mode=0o644,
            uid=1000,
            gid=1000,
            bypass_perm=True,
        )
        self.write_file(
            "/home/user/.bash_history",
            "",
            mode=0o600,
            uid=1000,
            gid=1000,
            bypass_perm=True,
        )
        self.write_file(
            "/home/user/README.txt",
            (
                "Welcome to ArchOS Linux (Simulated Environment)!\n"
                "\n"
                "Quick Start:\n"
                "  help                 Show built-in shell help and command overview\n"
                "  fastfetch            Display simulated system summary\n"
                "  pacman -Ss <query>   Search the 280+ package repository\n"
                "  sudo pacman -S nvim  Install Neovim and make `nvim` available\n"
                "  pacman -Q            List installed packages\n"
                "  systemctl status     Inspect simulated systemd services\n"
                "  man <cmd>            Read manual pages\n"
                "\n"
                "Note: ArchOS runs purely in memory. All changes vanish on exit.\n"
            ),
            mode=0o644,
            uid=1000,
            gid=1000,
            bypass_perm=True,
        )
        self.write_file(
            "/home/user/Projects/hello.sh",
            (
                "#!/bin/bash\n"
                "echo \"Hello from ArchOS, $USER!\"\n"
                "for i in 1 2 3; do\n"
                "  echo \"Iteration $i\"\n"
                "done\n"
            ),
            mode=0o755,
            uid=1000,
            gid=1000,
            bypass_perm=True,
        )
        self.write_file(
            "/home/user/Documents/notes.md",
            (
                "# ArchOS Notes\n\n"
                "- Try `ls -la /etc` to explore system configs\n"
                "- Try `cat /proc/cpuinfo` or `free -h`\n"
                "- Install packages with `sudo pacman -S <pkg>`\n"
            ),
            mode=0o644,
            uid=1000,
            gid=1000,
            bypass_perm=True,
        )

    def _create_device(
        self,
        path: str,
        dev_type: NodeType,
        mode: int,
        major: int,
        minor: int,
        reader: Callable[[], str] | None = None,
        writer: Callable[[str], None] | None = None,
    ) -> VNode:
        parent_path = dirname(path)
        name = basename(path)
        parent = self._resolve_node(parent_path, uid=0, gids={0}, bypass_perm=True)
        node = VNode(
            inode=self._alloc_inode(),
            node_type=dev_type,
            mode=mode,
            uid=0,
            gid=0,
            major=major,
            minor=minor,
            dynamic_reader=reader,
            dynamic_writer=writer,
        )
        parent.children[name] = node
        return node

    def register_dynamic_file(
        self,
        path: str,
        reader: Callable[[], str],
        mode: int = 0o444,
        uid: int = 0,
        gid: int = 0,
        writer: Callable[[str], None] | None = None,
    ) -> VNode:
        """Mount a dynamic virtual file (such as /proc/* or /sys/*)."""
        parent_path = dirname(path)
        self.makedirs(parent_path, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        parent = self._resolve_node(parent_path, uid=0, gids={0}, bypass_perm=True)
        name = basename(path)
        node = VNode(
            inode=self._alloc_inode(),
            node_type=NodeType.FILE,
            mode=mode,
            uid=uid,
            gid=gid,
            dynamic_reader=reader,
            dynamic_writer=writer,
        )
        parent.children[name] = node
        return node

    def _resolve_node(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        follow_symlinks: bool = True,
        bypass_perm: bool = False,
        _depth: int = 0,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        if _depth > self.MAX_SYMLINKS:
            raise SymlinkLoopError(path)

        norm = normalize_path(path, cwd)
        if norm == "/":
            return self.root

        parts = [p for p in norm.split("/") if p]
        cur = self.root
        cur_path = ""
        for idx, part in enumerate(parts):
            if not cur.is_dir:
                raise NotADirectoryVFSError(cur_path or "/")
            if not bypass_perm and not check_access(cur, uid, gids, X_OK):
                raise PermissionDeniedError(path)
            if part not in cur.children:
                raise FileNotFoundVFSError(path)

            nxt = cur.children[part]
            cur_path = cur_path + "/" + part
            is_last = idx == len(parts) - 1

            if nxt.is_symlink and (follow_symlinks or not is_last):
                target = nxt.target
                if not target.startswith("/"):
                    target = normalize_path(target, dirname(cur_path))
                if not is_last:
                    remaining = "/".join(parts[idx + 1 :])
                    target = target.rstrip("/") + "/" + remaining
                return self._resolve_node(
                    target,
                    cwd="/",
                    uid=uid,
                    gids=gids,
                    follow_symlinks=follow_symlinks,
                    bypass_perm=bypass_perm,
                    _depth=_depth + 1,
                )
            cur = nxt
        return cur

    def resolve_realpath(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = True,
        _depth: int = 0,
    ) -> str:
        """Resolve symlinks along path and return canonical normalized absolute path."""
        if gids is None:
            gids = {uid}
        if _depth > self.MAX_SYMLINKS:
            raise SymlinkLoopError(path)

        norm = normalize_path(path, cwd)
        if norm == "/":
            return "/"

        parts = [p for p in norm.split("/") if p]
        cur = self.root
        resolved_parts: list[str] = []
        for idx, part in enumerate(parts):
            if not cur.is_dir:
                raise NotADirectoryVFSError("/" + "/".join(resolved_parts) or "/")
            if not bypass_perm and not check_access(cur, uid, gids, X_OK):
                raise PermissionDeniedError(path)
            if part not in cur.children:
                raise FileNotFoundVFSError(path)

            nxt = cur.children[part]
            if nxt.is_symlink:
                base_dir = "/" + "/".join(resolved_parts)
                target = nxt.target if nxt.target.startswith("/") else normalize_path(nxt.target, base_dir)
                if idx < len(parts) - 1:
                    target = target.rstrip("/") + "/" + "/".join(parts[idx + 1 :])
                return self.resolve_realpath(
                    target,
                    cwd="/",
                    uid=uid,
                    gids=gids,
                    bypass_perm=bypass_perm,
                    _depth=_depth + 1,
                )
            resolved_parts.append(part)
            cur = nxt
        return "/" + "/".join(resolved_parts)

    def _resolve_parent_and_name(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> tuple[VNode, str, str]:
        norm = normalize_path(path, cwd)
        if norm == "/":
            return self.root, "/", "/"
        parent_path = dirname(norm)
        name = basename(norm)
        parent = self._resolve_node(
            parent_path, cwd="/", uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm
        )
        if not parent.is_dir:
            raise NotADirectoryVFSError(parent_path)
        return parent, name, norm

    def stat(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        follow_symlinks: bool = True,
        bypass_perm: bool = False,
    ) -> VNode:
        return self._resolve_node(
            path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=follow_symlinks, bypass_perm=bypass_perm
        )

    def exists(self, path: str, cwd: str = "/", follow_symlinks: bool = True) -> bool:
        try:
            self._resolve_node(path, cwd=cwd, follow_symlinks=follow_symlinks, bypass_perm=True)
            return True
        except Exception:
            return False

    def isdir(self, path: str, cwd: str = "/") -> bool:
        try:
            return self._resolve_node(path, cwd=cwd, follow_symlinks=True, bypass_perm=True).is_dir
        except Exception:
            return False

    def isfile(self, path: str, cwd: str = "/") -> bool:
        try:
            return self._resolve_node(path, cwd=cwd, follow_symlinks=True, bypass_perm=True).is_file
        except Exception:
            return False

    def islink(self, path: str, cwd: str = "/") -> bool:
        try:
            return self._resolve_node(path, cwd=cwd, follow_symlinks=False, bypass_perm=True).is_symlink
        except Exception:
            return False

    def listdir(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> list[str]:
        if gids is None:
            gids = {uid}
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        if not node.is_dir:
            raise NotADirectoryVFSError(path)
        if not bypass_perm and not check_access(node, uid, gids, R_OK):
            raise PermissionDeniedError(path)
        return sorted(node.children.keys())

    def mkdir(
        self,
        path: str,
        cwd: str = "/",
        mode: int = 0o755,
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/" or name in parent.children:
            raise FileExistsVFSError(path)
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(path)

        node = VNode(
            inode=self._alloc_inode(),
            node_type=NodeType.DIR,
            mode=mode & 0o7777,
            uid=uid,
            gid=gid,
            nlink=2,
        )
        parent.children[name] = node
        parent.nlink += 1
        parent.mtime = time.time()
        return node

    def makedirs(
        self,
        path: str,
        cwd: str = "/",
        mode: int = 0o755,
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        exist_ok: bool = False,
        bypass_perm: bool = False,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        norm = normalize_path(path, cwd)
        if norm == "/":
            return self.root
        parts = [p for p in norm.split("/") if p]
        cur = self.root
        cur_path = ""
        for idx, part in enumerate(parts):
            cur_path += "/" + part
            if part in cur.children:
                nxt = cur.children[part]
                if nxt.is_symlink:
                    nxt = self._resolve_node(cur_path, uid=uid, gids=gids, bypass_perm=bypass_perm)
                if not nxt.is_dir:
                    raise FileExistsVFSError(cur_path)
                cur = nxt
                if idx == len(parts) - 1 and not exist_ok:
                    raise FileExistsVFSError(cur_path)
            else:
                if not bypass_perm and not check_access(cur, uid, gids, W_OK | X_OK):
                    raise PermissionDeniedError(cur_path)
                nxt = VNode(
                    inode=self._alloc_inode(),
                    node_type=NodeType.DIR,
                    mode=mode & 0o7777,
                    uid=uid,
                    gid=gid,
                    nlink=2,
                )
                cur.children[part] = nxt
                cur.nlink += 1
                cur.mtime = time.time()
                cur = nxt
        return cur

    def read_file(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> str:
        if gids is None:
            gids = {uid}
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        if node.is_dir:
            raise IsADirectoryVFSError(path)
        if not bypass_perm and not check_access(node, uid, gids, R_OK):
            raise PermissionDeniedError(path)
        return node.read_text()

    def write_file(
        self,
        path: str,
        content: str,
        cwd: str = "/",
        mode: int = 0o644,
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        append: bool = False,
        bypass_perm: bool = False,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/":
            raise IsADirectoryVFSError(path)

        if name in parent.children:
            node = parent.children[name]
            if node.is_symlink:
                # Follow symlink target
                try:
                    node = self._resolve_node(norm, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
                except FileNotFoundVFSError:
                    # Dangling symlink: create target
                    target = node.target if node.target.startswith("/") else normalize_path(node.target, dirname(norm))
                    return self.write_file(
                        target,
                        content,
                        mode=mode,
                        uid=uid,
                        gid=gid,
                        gids=gids,
                        append=append,
                        bypass_perm=bypass_perm,
                    )
            if node.is_dir:
                raise IsADirectoryVFSError(path)
            if not bypass_perm and not check_access(node, uid, gids, W_OK):
                raise PermissionDeniedError(path)
            if append and node.dynamic_writer is None:
                node.write_text(node.content + content)
            else:
                node.write_text(content)
            return node

        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(path)
        node = VNode(
            inode=self._alloc_inode(),
            node_type=NodeType.FILE,
            mode=mode & 0o7777,
            uid=uid,
            gid=gid,
            content=content,
        )
        parent.children[name] = node
        parent.mtime = time.time()
        return node

    def touch(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        try:
            node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
            if not bypass_perm and not check_access(node, uid, gids, W_OK):
                raise PermissionDeniedError(path)
            now = time.time()
            node.atime = now
            node.mtime = now
            return node
        except FileNotFoundVFSError:
            return self.write_file(
                path, "", cwd=cwd, mode=0o644, uid=uid, gid=gid, gids=gids, bypass_perm=bypass_perm
            )

    def symlink(
        self,
        target: str,
        link_path: str,
        cwd: str = "/",
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> VNode:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            link_path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/" or name in parent.children:
            raise FileExistsVFSError(link_path)
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(link_path)

        node = VNode(
            inode=self._alloc_inode(),
            node_type=NodeType.SYMLINK,
            mode=0o777,
            uid=uid,
            gid=gid,
            target=target,
        )
        parent.children[name] = node
        parent.mtime = time.time()
        return node

    def readlink(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> str:
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=False, bypass_perm=bypass_perm)
        if not node.is_symlink:
            raise ValueError(f"{path}: Invalid argument (not a symbolic link)")
        return node.target

    def unlink(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/":
            raise IsADirectoryVFSError(path)
        if name not in parent.children:
            raise FileNotFoundVFSError(path)
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(path)
        target = parent.children[name]
        if target.is_dir:
            raise IsADirectoryVFSError(path)
        del parent.children[name]
        parent.mtime = time.time()

    def rmdir(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/":
            raise PermissionDeniedError(path, "Device or resource busy")
        if name not in parent.children:
            raise FileNotFoundVFSError(path)
        target = parent.children[name]
        if not target.is_dir:
            raise NotADirectoryVFSError(path)
        if target.children:
            raise DirectoryNotEmptyVFSError(path)
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(path)
        del parent.children[name]
        parent.nlink = max(2, parent.nlink - 1)
        parent.mtime = time.time()

    def rm_recursive(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        parent, name, norm = self._resolve_parent_and_name(
            path, cwd=cwd, uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if norm == "/":
            raise PermissionDeniedError("/", "It is dangerous to operate recursively on '/'")
        if name not in parent.children:
            raise FileNotFoundVFSError(path)
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(path)
        node = parent.children[name]
        if node.is_dir:
            self._check_recursive_delete_perm(node, norm, uid, gids, bypass_perm)
            parent.nlink = max(2, parent.nlink - 1)
        del parent.children[name]
        parent.mtime = time.time()

    def _check_recursive_delete_perm(
        self, node: VNode, path: str, uid: int, gids: set[int], bypass_perm: bool
    ) -> None:
        if bypass_perm or uid == 0:
            return
        if node.children and not check_access(node, uid, gids, W_OK | X_OK | R_OK):
            raise PermissionDeniedError(path)
        for cname, child in node.children.items():
            if child.is_dir:
                self._check_recursive_delete_perm(child, path + "/" + cname, uid, gids, bypass_perm)

    def copy(
        self,
        src: str,
        dst: str,
        cwd: str = "/",
        uid: int = 0,
        gid: int = 0,
        gids: set[int] | None = None,
        recursive: bool = False,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        src_node = self._resolve_node(src, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        if src_node.is_dir and not recursive:
            raise IsADirectoryVFSError(src)

        dst_norm = normalize_path(dst, cwd)
        # If destination is an existing directory, copy inside it
        if self.isdir(dst_norm):
            dst_norm = normalize_path(basename(normalize_path(src, cwd)), dst_norm)

        parent, name, _ = self._resolve_parent_and_name(
            dst_norm, cwd="/", uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if not bypass_perm and not check_access(parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(dst)

        if src_node.is_dir:
            cloned = src_node.clone_subtree(self._alloc_inode)
            self._chown_recursive(cloned, uid, gid)
            parent.children[name] = cloned
            parent.nlink += 1
        else:
            if not bypass_perm and not check_access(src_node, uid, gids, R_OK):
                raise PermissionDeniedError(src)
            content = src_node.read_text()
            self.write_file(
                dst_norm,
                content,
                mode=src_node.mode,
                uid=uid,
                gid=gid,
                gids=gids,
                bypass_perm=bypass_perm,
            )

    def _chown_recursive(self, node: VNode, uid: int, gid: int) -> None:
        node.uid = uid
        node.gid = gid
        for child in node.children.values():
            self._chown_recursive(child, uid, gid)

    def move(
        self,
        src: str,
        dst: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        src_norm = normalize_path(src, cwd)
        if src_norm == "/":
            raise PermissionDeniedError("/", "cannot move '/'")
        src_parent, src_name, _ = self._resolve_parent_and_name(
            src_norm, cwd="/", uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if src_name not in src_parent.children:
            raise FileNotFoundVFSError(src)
        if not bypass_perm and not check_access(src_parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(src)

        node = src_parent.children[src_name]

        dst_norm = normalize_path(dst, cwd)
        if self.isdir(dst_norm):
            dst_norm = normalize_path(src_name, dst_norm)

        if dst_norm == src_norm:
            return
        if node.is_dir and dst_norm.startswith(src_norm.rstrip("/") + "/"):
            raise ValueError(f"cannot move '{src}' to a subdirectory of itself, '{dst}'")

        dst_parent, dst_name, _ = self._resolve_parent_and_name(
            dst_norm, cwd="/", uid=uid, gids=gids, bypass_perm=bypass_perm
        )
        if not bypass_perm and not check_access(dst_parent, uid, gids, W_OK | X_OK):
            raise PermissionDeniedError(dst)

        del src_parent.children[src_name]
        if node.is_dir:
            src_parent.nlink = max(2, src_parent.nlink - 1)
            dst_parent.nlink += 1
        dst_parent.children[dst_name] = node
        now = time.time()
        src_parent.mtime = now
        dst_parent.mtime = now
        node.ctime = now

    def chmod(
        self,
        path: str,
        mode: int | str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        recursive: bool = False,
        bypass_perm: bool = False,
    ) -> None:
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        if not bypass_perm and uid != 0 and uid != node.uid:
            raise PermissionDeniedError(path, "Operation not permitted")
        new_mode = parse_chmod(mode, node.mode, node.is_dir) if isinstance(mode, str) else (mode & 0o7777)
        node.mode = new_mode
        node.ctime = time.time()
        if recursive and node.is_dir:
            for cname, child in node.children.items():
                if child.is_symlink:
                    continue
                self.chmod(
                    normalize_path(cname, normalize_path(path, cwd)),
                    mode,
                    uid=uid,
                    gids=gids,
                    recursive=True,
                    bypass_perm=bypass_perm,
                )

    def chown(
        self,
        path: str,
        new_uid: int | None,
        new_gid: int | None,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        recursive: bool = False,
        bypass_perm: bool = False,
    ) -> None:
        if gids is None:
            gids = {uid}
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        if not bypass_perm and uid != 0:
            if new_uid is not None and new_uid != node.uid:
                raise PermissionDeniedError(path, "Operation not permitted")
            if new_gid is not None and (uid != node.uid or new_gid not in gids):
                raise PermissionDeniedError(path, "Operation not permitted")

        if new_uid is not None:
            node.uid = new_uid
        if new_gid is not None:
            node.gid = new_gid
        node.ctime = time.time()
        if recursive and node.is_dir:
            base = normalize_path(path, cwd)
            for cname, child in node.children.items():
                if child.is_symlink:
                    continue
                self.chown(
                    normalize_path(cname, base),
                    new_uid,
                    new_gid,
                    uid=uid,
                    gids=gids,
                    recursive=True,
                    bypass_perm=bypass_perm,
                )

    def du(self, path: str, cwd: str = "/", uid: int = 0, gids: set[int] | None = None) -> int:
        """Compute total byte size under path."""
        node = self._resolve_node(path, cwd=cwd, uid=uid, gids=gids, follow_symlinks=True, bypass_perm=False)
        return self._du_node(node)

    def _du_node(self, node: VNode) -> int:
        if not node.is_dir:
            return node.size
        total = 4096
        for child in node.children.values():
            if child.is_dir:
                total += self._du_node(child)
            else:
                total += child.size
        return total

    def total_used_bytes(self) -> int:
        return self._du_node(self.root)

    def walk(
        self,
        path: str,
        cwd: str = "/",
        uid: int = 0,
        gids: set[int] | None = None,
        bypass_perm: bool = False,
    ) -> list[tuple[str, VNode]]:
        """Return list of (path, node) recursively under path."""
        norm = normalize_path(path, cwd)
        start = self._resolve_node(norm, cwd="/", uid=uid, gids=gids, follow_symlinks=True, bypass_perm=bypass_perm)
        results: list[tuple[str, VNode]] = [(norm, start)]
        if start.is_dir:
            self._walk_rec(norm, start, results, uid, gids or {uid}, bypass_perm)
        return results

    def _walk_rec(
        self,
        cur_path: str,
        node: VNode,
        results: list[tuple[str, VNode]],
        uid: int,
        gids: set[int],
        bypass_perm: bool,
    ) -> None:
        if not bypass_perm and not check_access(node, uid, gids, R_OK | X_OK):
            return
        for name in sorted(node.children.keys()):
            child = node.children[name]
            child_path = ("/" + name) if cur_path == "/" else (cur_path + "/" + name)
            results.append((child_path, child))
            if child.is_dir:
                self._walk_rec(child_path, child, results, uid, gids, bypass_perm)

    def glob_pattern(self, pattern: str, cwd: str = "/", uid: int = 0, gids: set[int] | None = None) -> list[str]:
        """Expand *, ?, [...] glob patterns against the virtual filesystem."""
        if not any(ch in pattern for ch in "*?["):
            return [pattern]

        is_abs = pattern.startswith("/")
        if is_abs:
            search_pat = normalize_path(pattern, "/")
            segments = [s for s in search_pat.split("/") if s]
            candidates = [("/", self.root)]
            prefix_is_abs = True
        else:
            segments = [s for s in pattern.split("/") if s and s != "."]
            try:
                cwd_node = self._resolve_node(cwd, uid=uid, gids=gids, bypass_perm=True)
            except Exception:
                return [pattern]
            candidates = [("", cwd_node)]
            prefix_is_abs = False

        for idx, seg in enumerate(segments):
            next_candidates: list[tuple[str, VNode]] = []
            for cur_label, cur_node in candidates:
                if not cur_node.is_dir:
                    continue
                if seg == "..":
                    parent_abs = normalize_path("..", cur_label if prefix_is_abs else normalize_path(cur_label, cwd))
                    try:
                        pnode = self._resolve_node(parent_abs, bypass_perm=True)
                        next_label = parent_abs if prefix_is_abs else (cur_label + "/.." if cur_label else "..")
                        next_candidates.append((next_label, pnode))
                    except Exception:
                        pass
                    continue

                for name in sorted(cur_node.children.keys()):
                    # Bash does not match leading dot unless pattern explicitly starts with .
                    if name.startswith(".") and not seg.startswith("."):
                        continue
                    if fnmatch.fnmatchcase(name, seg):
                        child = cur_node.children[name]
                        if prefix_is_abs:
                            next_label = ("/" + name) if cur_label == "/" else (cur_label + "/" + name)
                        else:
                            next_label = name if not cur_label else (cur_label + "/" + name)
                        if idx < len(segments) - 1 and child.is_symlink:
                            try:
                                child = self._resolve_node(
                                    next_label if prefix_is_abs else normalize_path(next_label, cwd),
                                    bypass_perm=True,
                                )
                            except Exception:
                                continue
                        next_candidates.append((next_label, child))
            candidates = next_candidates

        matches = [label for label, _ in candidates]
        return sorted(matches) if matches else [pattern]

    def create_snapshot(self) -> tuple[VNode, int]:
        """Take an in-memory deep snapshot of root VNode for atomic rollback."""
        return copy.deepcopy(self.root), self._next_inode

    def restore_snapshot(self, snapshot: tuple[VNode, int]) -> None:
        """Restore VFS state from a prior snapshot."""
        self.root, self._next_inode = snapshot
