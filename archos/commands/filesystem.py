"""Filesystem CLI commands for ArchOS."""

from __future__ import annotations

import fnmatch
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize
from archos.filesystem.nodes import NodeType, VNode
from archos.filesystem.paths import basename, dirname, normalize_path
from archos.filesystem.permissions import format_mode

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def _human_size(num: int) -> str:
    for unit in ("B", "K", "M", "G", "T"):
        if num < 1024 or unit == "T":
            if unit == "B":
                return f"{num}"
            return f"{num:.1f}{unit}" if num < 10 else f"{int(round(num))}{unit}"
        num /= 1024.0
    return f"{num}"


def _color_name(name: str, node: VNode, use_color: bool) -> str:
    if not use_color:
        return name
    if node.is_symlink:
        return colorize(name, ANSI.BRIGHT_CYAN, ANSI.BOLD)
    if node.is_dir:
        return colorize(name, ANSI.BRIGHT_BLUE, ANSI.BOLD)
    if node.node_type in (NodeType.CHARDEV, NodeType.BLKDEV):
        return colorize(name, ANSI.BRIGHT_YELLOW, ANSI.BOLD)
    if node.mode & 0o111:
        return colorize(name, ANSI.BRIGHT_GREEN, ANSI.BOLD)
    if name.endswith((".tar.gz", ".tar.zst", ".zip", ".xz", ".bz2")):
        return colorize(name, ANSI.BRIGHT_RED)
    return name


def cmd_ls(args: list[str], ctx: ExecContext) -> int:
    show_all = False
    almost_all = False
    long_fmt = False
    human = False
    classify = False
    recursive = False
    one_per_line = False
    reverse = False
    targets: list[str] = []

    for a in args:
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch == "a":
                    show_all = True
                elif ch == "A":
                    almost_all = True
                elif ch == "l":
                    long_fmt = True
                elif ch == "h":
                    human = True
                elif ch == "F":
                    classify = True
                elif ch == "R":
                    recursive = True
                elif ch == "1":
                    one_per_line = True
                elif ch == "r":
                    reverse = True
                elif ch == "C":
                    one_per_line = False
                elif ch in ("d", "t", "S"):
                    pass
                else:
                    ctx.stderr.write(f"ls: invalid option -- '{ch}'\n")
                    return 2
        else:
            targets.append(a)

    if not targets:
        targets = ["."]

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    use_color = ctx.state.use_color and ctx.is_tty
    rc = 0

    def format_entry_name(name: str, node: VNode) -> str:
        disp = _color_name(name, node, use_color)
        if classify:
            if node.is_dir:
                disp += "/"
            elif node.is_symlink:
                disp += "@"
            elif node.mode & 0o111:
                disp += "*"
        return disp

    def print_dir(dir_path: str, show_header: bool = False) -> None:
        nonlocal rc
        try:
            node = vfs.stat(dir_path, cwd=ctx.state.cwd, uid=user.uid, gids=gids, follow_symlinks=True)
        except Exception as exc:
            ctx.stderr.write(f"ls: cannot access '{dir_path}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 2
            return

        if not node.is_dir:
            if long_fmt:
                _print_long_line(basename(dir_path), node, human, ctx, use_color)
            else:
                ctx.stdout.write(format_entry_name(dir_path, node) + "\n")
            return

        try:
            names = vfs.listdir(dir_path, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"ls: cannot open directory '{dir_path}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 2
            return

        if show_all:
            entries = [".", ".."] + names
        elif almost_all:
            entries = names
        else:
            entries = [n for n in names if not n.startswith(".")]

        if reverse:
            entries = list(reversed(entries))

        if show_header:
            ctx.stdout.write(f"{dir_path}:\n")

        if long_fmt:
            total_blocks = 0
            resolved_items: list[tuple[str, VNode]] = []
            for n in entries:
                if n == ".":
                    cnode = node
                elif n == "..":
                    cnode = vfs.stat(dirname(normalize_path(dir_path, ctx.state.cwd)), bypass_perm=True)
                else:
                    cnode = vfs.stat(normalize_path(n, normalize_path(dir_path, ctx.state.cwd)), follow_symlinks=False, bypass_perm=True)
                total_blocks += max(1, (cnode.size + 1023) // 1024)
                resolved_items.append((n, cnode))
            ctx.stdout.write(f"total {total_blocks}\n")
            for n, cnode in resolved_items:
                _print_long_line(n, cnode, human, ctx, use_color)
        else:
            sep = "\n" if (one_per_line or not ctx.is_tty) else "  "
            out_items = []
            for n in entries:
                if n in (".", ".."):
                    cnode = node
                else:
                    cnode = vfs.stat(normalize_path(n, normalize_path(dir_path, ctx.state.cwd)), follow_symlinks=False, bypass_perm=True)
                out_items.append(format_entry_name(n, cnode))
            if out_items:
                ctx.stdout.write(sep.join(out_items) + "\n")

        if recursive:
            base_abs = normalize_path(dir_path, ctx.state.cwd)
            for n in names:
                if not show_all and not almost_all and n.startswith("."):
                    continue
                sub = ("/" + n) if base_abs == "/" else (base_abs + "/" + n)
                snode = vfs.stat(sub, follow_symlinks=False, bypass_perm=True)
                if snode.is_dir:
                    ctx.stdout.write("\n")
                    print_dir(sub, show_header=True)

    multi = len(targets) > 1 or recursive
    for idx, t in enumerate(targets):
        if idx > 0:
            ctx.stdout.write("\n")
        print_dir(t, show_header=multi and vfs.isdir(t, cwd=ctx.state.cwd))
    return rc


def _print_long_line(name: str, node: VNode, human: bool, ctx: ExecContext, use_color: bool) -> None:
    mode_str = format_mode(node.node_type, node.mode)
    owner = ctx.kernel.users.uid_to_name(node.uid)
    group = ctx.kernel.users.gid_to_name(node.gid)
    if node.node_type in (NodeType.CHARDEV, NodeType.BLKDEV):
        size_str = f"{node.major:3d}, {node.minor:3d}"
    elif human:
        size_str = f"{_human_size(node.size):>6}"
    else:
        size_str = f"{node.size:>7}"
    ts = time.strftime("%b %d %H:%M", time.localtime(node.mtime))
    disp = _color_name(name, node, use_color)
    if node.is_symlink:
        disp += f" -> {node.target}"
    ctx.stdout.write(f"{mode_str} {node.nlink:2d} {owner:<8} {group:<8} {size_str} {ts} {disp}\n")


def cmd_mkdir(args: list[str], ctx: ExecContext) -> int:
    parents = False
    mode_val: int | None = None
    targets: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-p", "--parents"):
            parents = True
        elif a in ("-m", "--mode") and i + 1 < len(args):
            i += 1
            try:
                mode_val = int(args[i], 8)
            except ValueError:
                ctx.stderr.write(f"mkdir: invalid mode '{args[i]}'\n")
                return 1
        elif a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch == "p":
                    parents = True
                elif ch == "v":
                    pass
                else:
                    ctx.stderr.write(f"mkdir: invalid option -- '{ch}'\n")
                    return 1
        else:
            targets.append(a)
        i += 1

    if not targets:
        ctx.stderr.write("mkdir: missing operand\n")
        return 1

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            if parents:
                ctx.kernel.vfs.makedirs(
                    t, cwd=ctx.state.cwd, mode=mode_val or 0o755, uid=user.uid, gid=user.gid, gids=gids, exist_ok=True
                )
            else:
                ctx.kernel.vfs.mkdir(
                    t, cwd=ctx.state.cwd, mode=mode_val or 0o755, uid=user.uid, gid=user.gid, gids=gids
                )
        except Exception as exc:
            ctx.stderr.write(f"mkdir: cannot create directory '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_rmdir(args: list[str], ctx: ExecContext) -> int:
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("rmdir: missing operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            ctx.kernel.vfs.rmdir(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"rmdir: failed to remove '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_touch(args: list[str], ctx: ExecContext) -> int:
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("touch: missing file operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            ctx.kernel.vfs.touch(t, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"touch: cannot touch '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_cp(args: list[str], ctx: ExecContext) -> int:
    recursive = False
    targets: list[str] = []
    for a in args:
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch in ("r", "R", "a"):
                    recursive = True
                elif ch in ("f", "v", "p", "i"):
                    pass
                else:
                    ctx.stderr.write(f"cp: invalid option -- '{ch}'\n")
                    return 1
        else:
            targets.append(a)

    if len(targets) < 2:
        ctx.stderr.write("cp: missing file operand\n")
        return 1

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    dst = targets[-1]
    srcs = targets[:-1]
    if len(srcs) > 1 and not ctx.kernel.vfs.isdir(dst, cwd=ctx.state.cwd):
        ctx.stderr.write(f"cp: target '{dst}' is not a directory\n")
        return 1

    rc = 0
    for src in srcs:
        try:
            ctx.kernel.vfs.copy(
                src, dst, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids, recursive=recursive
            )
        except Exception as exc:
            ctx.stderr.write(f"cp: cannot copy '{src}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_mv(args: list[str], ctx: ExecContext) -> int:
    targets = [a for a in args if not a.startswith("-")]
    if len(targets) < 2:
        ctx.stderr.write("mv: missing file operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    dst = targets[-1]
    srcs = targets[:-1]
    if len(srcs) > 1 and not ctx.kernel.vfs.isdir(dst, cwd=ctx.state.cwd):
        ctx.stderr.write(f"mv: target '{dst}' is not a directory\n")
        return 1

    rc = 0
    for src in srcs:
        try:
            ctx.kernel.vfs.move(src, dst, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"mv: cannot move '{src}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_rm(args: list[str], ctx: ExecContext) -> int:
    recursive = False
    force = False
    rm_dir = False
    targets: list[str] = []
    for a in args:
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch in ("r", "R"):
                    recursive = True
                elif ch == "f":
                    force = True
                elif ch == "d":
                    rm_dir = True
                elif ch in ("v", "i"):
                    pass
                else:
                    ctx.stderr.write(f"rm: invalid option -- '{ch}'\n")
                    return 1
        else:
            targets.append(a)

    if not targets:
        if force:
            return 0
        ctx.stderr.write("rm: missing operand\n")
        return 1

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    rc = 0
    for t in targets:
        try:
            if recursive:
                vfs.rm_recursive(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
            else:
                node = vfs.stat(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids, follow_symlinks=False)
                if node.is_dir:
                    if rm_dir:
                        vfs.rmdir(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
                    else:
                        ctx.stderr.write(f"rm: cannot remove '{t}': Is a directory\n")
                        rc = 1
                else:
                    vfs.unlink(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            if not force:
                ctx.stderr.write(f"rm: cannot remove '{t}': {str(exc).split(': ', 1)[-1]}\n")
                rc = 1
    return rc


def cmd_ln(args: list[str], ctx: ExecContext) -> int:
    symbolic = False
    force = False
    targets: list[str] = []
    for a in args:
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch == "s":
                    symbolic = True
                elif ch == "f":
                    force = True
                elif ch in ("v", "n"):
                    pass
                else:
                    ctx.stderr.write(f"ln: invalid option -- '{ch}'\n")
                    return 1
        else:
            targets.append(a)

    if len(targets) < 2:
        ctx.stderr.write("ln: missing file operand\n")
        return 1

    target, link_name = targets[0], targets[1]
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs

    if vfs.isdir(link_name, cwd=ctx.state.cwd):
        link_name = normalize_path(basename(target), normalize_path(link_name, ctx.state.cwd))

    try:
        if force and vfs.exists(link_name, cwd=ctx.state.cwd, follow_symlinks=False):
            vfs.unlink(link_name, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        if symbolic:
            vfs.symlink(target, link_name, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids)
        else:
            # Hardlink fallback: copy node reference into parent dir
            src_node = vfs.stat(target, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
            if src_node.is_dir:
                ctx.stderr.write(f"ln: {target}: hard link not allowed for directory\n")
                return 1
            norm_link = normalize_path(link_name, ctx.state.cwd)
            parent, name, _ = vfs._resolve_parent_and_name(norm_link, uid=user.uid, gids=gids)
            if name in parent.children:
                ctx.stderr.write(f"ln: failed to create hard link '{link_name}': File exists\n")
                return 1
            src_node.nlink += 1
            parent.children[name] = src_node
    except Exception as exc:
        ctx.stderr.write(f"ln: failed to create link '{link_name}': {str(exc).split(': ', 1)[-1]}\n")
        return 1
    return 0


def cmd_find(args: list[str], ctx: ExecContext) -> int:
    roots: list[str] = []
    name_pat: str | None = None
    iname_pat: str | None = None
    type_filter: str | None = None
    max_depth: int | None = None

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-name" and i + 1 < len(args):
            name_pat = args[i + 1]
            i += 2
        elif a == "-iname" and i + 1 < len(args):
            iname_pat = args[i + 1].lower()
            i += 2
        elif a == "-type" and i + 1 < len(args):
            type_filter = args[i + 1]
            i += 2
        elif a == "-maxdepth" and i + 1 < len(args):
            max_depth = int(args[i + 1])
            i += 2
        elif not a.startswith("-"):
            roots.append(a)
            i += 1
        else:
            i += 1

    if not roots:
        roots = ["."]

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    rc = 0

    for r in roots:
        try:
            r_norm = normalize_path(r, ctx.state.cwd)
            entries = vfs.walk(r, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"find: '{r}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
            continue

        for full_path, node in entries:
            if max_depth is not None:
                rel = full_path[len(r_norm) :].strip("/")
                depth = 0 if not rel else len(rel.split("/"))
                if depth > max_depth:
                    continue
            if type_filter:
                if type_filter == "f" and not node.is_file:
                    continue
                if type_filter == "d" and not node.is_dir:
                    continue
                if type_filter == "l" and not node.is_symlink:
                    continue
            bname = basename(full_path)
            if name_pat and not fnmatch.fnmatchcase(bname, name_pat):
                continue
            if iname_pat and not fnmatch.fnmatchcase(bname.lower(), iname_pat):
                continue
            # Preserve relative display if root was `.` or relative
            if r == ".":
                rel_p = full_path[len(normalize_path(".", ctx.state.cwd)) :].lstrip("/")
                disp = "." if not rel_p else f"./{rel_p}"
            else:
                disp = full_path
            ctx.stdout.write(disp + "\n")
    return rc


def cmd_tree(args: list[str], ctx: ExecContext) -> int:
    show_all = False
    dirs_only = False
    max_level: int | None = None
    targets: list[str] = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-a":
            show_all = True
        elif a == "-d":
            dirs_only = True
        elif a == "-L" and i + 1 < len(args):
            max_level = int(args[i + 1])
            i += 1
        elif not a.startswith("-"):
            targets.append(a)
        i += 1

    target = targets[0] if targets else "."
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    use_color = ctx.state.use_color and ctx.is_tty

    try:
        root_node = vfs.stat(target, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
    except Exception as exc:
        ctx.stderr.write(f"tree: {target}: {str(exc).split(': ', 1)[-1]}\n")
        return 1

    dir_count = 0
    file_count = 0
    ctx.stdout.write(_color_name(target, root_node, use_color) + "\n")

    def walk_tree(cur_path: str, prefix: str, level: int) -> None:
        nonlocal dir_count, file_count
        if max_level is not None and level > max_level:
            return
        try:
            names = vfs.listdir(cur_path, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception:
            return
        if not show_all:
            names = [n for n in names if not n.startswith(".")]

        base_abs = normalize_path(cur_path, ctx.state.cwd)
        items: list[tuple[str, str, VNode]] = []
        for n in names:
            sub = ("/" + n) if base_abs == "/" else (base_abs + "/" + n)
            node = vfs.stat(sub, follow_symlinks=False, bypass_perm=True)
            if dirs_only and not node.is_dir:
                continue
            items.append((n, sub, node))

        for idx, (n, sub, node) in enumerate(items):
            is_last = idx == len(items) - 1
            conn = "└── " if is_last else "├── "
            disp = _color_name(n, node, use_color)
            if node.is_symlink:
                disp += f" -> {node.target}"
            ctx.stdout.write(prefix + conn + disp + "\n")
            if node.is_dir:
                dir_count += 1
                walk_tree(sub, prefix + ("    " if is_last else "│   "), level + 1)
            else:
                file_count += 1

    if root_node.is_dir:
        walk_tree(target, "", 1)
    ctx.stdout.write(f"\n{dir_count} directories, {file_count} files\n")
    return 0


def cmd_stat(args: list[str], ctx: ExecContext) -> int:
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("stat: missing operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            node = ctx.kernel.vfs.stat(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids, follow_symlinks=False)
        except Exception as exc:
            ctx.stderr.write(f"stat: cannot stat '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
            continue
        type_label = {
            NodeType.FILE: "regular file" if node.size > 0 else "regular empty file",
            NodeType.DIR: "directory",
            NodeType.SYMLINK: "symbolic link",
            NodeType.CHARDEV: "character special file",
            NodeType.BLKDEV: "block special file",
        }[node.node_type]
        owner = ctx.kernel.users.uid_to_name(node.uid)
        group = ctx.kernel.users.gid_to_name(node.gid)
        ctx.stdout.write(f"  File: {t}" + (f" -> {node.target}" if node.is_symlink else "") + "\n")
        ctx.stdout.write(f"  Size: {node.size:<10} Blocks: {max(1, (node.size + 511) // 512):<10} IO Block: 4096   {type_label}\n")
        ctx.stdout.write(f"Device: 8,2        Inode: {node.inode:<11} Links: {node.nlink}\n")
        ctx.stdout.write(f"Access: ({node.mode:04o}/{format_mode(node.node_type, node.mode)})  Uid: ({node.uid:5d}/{owner:>8})   Gid: ({node.gid:5d}/{group:>8})\n")
        ctx.stdout.write(f"Access: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(node.atime))}\n")
        ctx.stdout.write(f"Modify: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(node.mtime))}\n")
        ctx.stdout.write(f"Change: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(node.ctime))}\n")
    return rc


def cmd_file(args: list[str], ctx: ExecContext) -> int:
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("Usage: file FILE...\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            node = ctx.kernel.vfs.stat(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids, follow_symlinks=False)
        except Exception as exc:
            ctx.stdout.write(f"{t}: cannot open ({str(exc).split(': ', 1)[-1]})\n")
            rc = 1
            continue
        if node.is_dir:
            desc = "directory"
        elif node.is_symlink:
            desc = f"symbolic link to {node.target}"
        elif node.node_type == NodeType.CHARDEV:
            desc = f"character special ({node.major}/{node.minor})"
        elif node.node_type == NodeType.BLKDEV:
            desc = f"block special ({node.major}/{node.minor})"
        else:
            content = node.read_text()
            if not content:
                desc = "empty"
            elif content.startswith("#!/usr/bin/archos-exec") or content.startswith("#!/usr/bin/archos-compiled"):
                desc = "ELF 64-bit LSB pie executable, x86-64, dynamically linked"
            elif content.startswith("#!/bin/bash") or content.startswith("#!/bin/sh"):
                desc = "Bourne-Again shell script, ASCII text executable"
            elif content.startswith("#!/usr/bin/env python") or t.endswith(".py"):
                desc = "Python script, ASCII text executable"
            elif t.endswith(".json"):
                desc = "JSON text data"
            elif t.endswith(".md"):
                desc = "Markdown text, UTF-8 text"
            else:
                desc = "ASCII text" if content.isascii() else "UTF-8 Unicode text"
        ctx.stdout.write(f"{t}: {desc}\n")
    return rc


def cmd_du(args: list[str], ctx: ExecContext) -> int:
    human = False
    summary = False
    targets: list[str] = []
    for a in args:
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch == "h":
                    human = True
                elif ch == "s":
                    summary = True
                elif ch == "a":
                    pass
                else:
                    ctx.stderr.write(f"du: invalid option -- '{ch}'\n")
                    return 1
        else:
            targets.append(a)
    if not targets:
        targets = ["."]

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    rc = 0
    for t in targets:
        try:
            if summary:
                b = vfs.du(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
                sz = _human_size(b) if human else str(max(4, (b + 1023) // 1024))
                ctx.stdout.write(f"{sz}\t{t}\n")
            else:
                for p, node in reversed(vfs.walk(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids)):
                    if node.is_dir:
                        b = vfs._du_node(node)
                        sz = _human_size(b) if human else str(max(4, (b + 1023) // 1024))
                        ctx.stdout.write(f"{sz}\t{p}\n")
        except Exception as exc:
            ctx.stderr.write(f"du: cannot access '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_df(args: list[str], ctx: ExecContext) -> int:
    human = "-h" in args or "-Th" in args
    used_bytes = ctx.kernel.vfs.total_used_bytes() + 1850 * 1024 * 1024
    total_bytes = ctx.kernel.config.disk_total_kb * 1024
    avail_bytes = max(0, total_bytes - used_bytes)
    pct = min(100, int((used_bytes / max(1, total_bytes)) * 100))

    def fmt(b: int) -> str:
        return _human_size(b) if human else str(b // 1024)

    ctx.stdout.write(f"{'Filesystem':<16} {'Size' if human else '1K-blocks':>10} {'Used':>8} {'Avail':>8} {'Use%':>5} Mounted on\n")
    ctx.stdout.write(f"{'/dev/sda2':<16} {fmt(total_bytes):>10} {fmt(used_bytes):>8} {fmt(avail_bytes):>8} {pct:>4}% /\n")
    ctx.stdout.write(f"{'/dev/sda1':<16} {fmt(512*1024*1024):>10} {fmt(64*1024*1024):>8} {fmt(448*1024*1024):>8} {'13%':>5} /boot\n")
    ctx.stdout.write(f"{'tmpfs':<16} {fmt(8*1024*1024*1024):>10} {fmt(12*1024*1024):>8} {fmt(8*1024*1024*1024):>8} {'1%':>5} /tmp\n")
    return 0


def cmd_basename(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("basename: missing operand\n")
        return 1
    name = basename(args[0])
    if len(args) > 1 and name.endswith(args[1]):
        name = name[: -len(args[1])]
    ctx.stdout.write(name + "\n")
    return 0


def cmd_dirname(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("dirname: missing operand\n")
        return 1
    for a in args:
        idx = a.rstrip("/").rfind("/")
        if idx == -1:
            ctx.stdout.write(".\n")
        elif idx == 0:
            ctx.stdout.write("/\n")
        else:
            ctx.stdout.write(a.rstrip("/")[:idx] + "\n")
    return 0


def cmd_readlink(args: list[str], ctx: ExecContext) -> int:
    canonical = "-f" in args or "-e" in args
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("readlink: missing operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            if canonical:
                ctx.stdout.write(ctx.kernel.vfs.resolve_realpath(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids) + "\n")
            else:
                ctx.stdout.write(ctx.kernel.vfs.readlink(t, cwd=ctx.state.cwd, uid=user.uid, gids=gids) + "\n")
        except Exception:
            rc = 1
    return rc


def cmd_fd(args: list[str], ctx: ExecContext) -> int:
    pattern = args[0] if args else ""
    root = args[1] if len(args) > 1 else "."
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    for p, _ in ctx.kernel.vfs.walk(root, cwd=ctx.state.cwd, uid=user.uid, gids=gids):
        if not pattern or pattern.lower() in basename(p).lower():
            ctx.stdout.write(p + "\n")
    return 0


def register_filesystem_commands(registry: CommandRegistry) -> None:
    registry.register("ls", cmd_ls, "List directory contents", "filesystem")
    registry.register("eza", cmd_ls, "Modern replacement for ls", "filesystem")
    registry.register("mkdir", cmd_mkdir, "Make directories", "filesystem")
    registry.register("rmdir", cmd_rmdir, "Remove empty directories", "filesystem")
    registry.register("touch", cmd_touch, "Change file timestamps or create empty files", "filesystem")
    registry.register("cp", cmd_cp, "Copy files and directories", "filesystem")
    registry.register("mv", cmd_mv, "Move (rename) files", "filesystem")
    registry.register("rm", cmd_rm, "Remove files or directories", "filesystem")
    registry.register("ln", cmd_ln, "Make links between files", "filesystem")
    registry.register("find", cmd_find, "Search for files in a directory hierarchy", "filesystem")
    registry.register("fd", cmd_fd, "Simple, fast alternative to find", "filesystem")
    registry.register("tree", cmd_tree, "List contents of directories in a tree-like format", "filesystem")
    registry.register("stat", cmd_stat, "Display file or file system status", "filesystem")
    registry.register("file", cmd_file, "Determine file type", "filesystem")
    registry.register("du", cmd_du, "Estimate file space usage", "filesystem")
    registry.register("df", cmd_df, "Report file system disk space usage", "filesystem")
    registry.register("basename", cmd_basename, "Strip directory and suffix from filenames", "filesystem")
    registry.register("dirname", cmd_dirname, "Strip last component from file name", "filesystem")
    registry.register("readlink", cmd_readlink, "Print resolved symbolic links or canonical file names", "filesystem")
