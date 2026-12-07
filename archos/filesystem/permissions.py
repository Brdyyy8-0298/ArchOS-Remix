"""POSIX file permissions, mode formatting, chmod parsing, and access control."""

from __future__ import annotations

from archos.filesystem.nodes import NodeType, VNode

R_OK = 4
W_OK = 2
X_OK = 1

S_ISUID = 0o4000
S_ISGID = 0o2000
S_ISVTX = 0o1000


def format_mode(node_type: NodeType, mode: int) -> str:
    """Format POSIX mode bits as a 10-character ls -l permission string."""
    type_char = {
        NodeType.DIR: "d",
        NodeType.FILE: "-",
        NodeType.SYMLINK: "l",
        NodeType.CHARDEV: "c",
        NodeType.BLKDEV: "b",
    }.get(node_type, "-")

    perms = mode & 0o7777
    chars = []

    # Owner
    chars.append("r" if perms & 0o400 else "-")
    chars.append("w" if perms & 0o200 else "-")
    if perms & S_ISUID:
        chars.append("s" if perms & 0o100 else "S")
    else:
        chars.append("x" if perms & 0o100 else "-")

    # Group
    chars.append("r" if perms & 0o040 else "-")
    chars.append("w" if perms & 0o020 else "-")
    if perms & S_ISGID:
        chars.append("s" if perms & 0o010 else "S")
    else:
        chars.append("x" if perms & 0o010 else "-")

    # Other
    chars.append("r" if perms & 0o004 else "-")
    chars.append("w" if perms & 0o002 else "-")
    if perms & S_ISVTX:
        chars.append("t" if perms & 0o001 else "T")
    else:
        chars.append("x" if perms & 0o001 else "-")

    return type_char + "".join(chars)


def parse_chmod(spec: str, current_mode: int, is_dir: bool = False) -> int:
    """Parse octal (e.g. 755, 0644) or symbolic (e.g. u+x, go-w, a=rx, +x) chmod spec."""
    spec = spec.strip()
    if not spec:
        raise ValueError("invalid mode: empty")

    # Octal mode
    if all(c in "01234567" for c in spec) and len(spec) <= 4:
        return int(spec, 8) & 0o7777

    mode = current_mode & 0o7777
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause:
            raise ValueError(f"invalid mode: '{spec}'")

        idx = 0
        who = ""
        while idx < len(clause) and clause[idx] in "ugoa":
            who += clause[idx]
            idx += 1
        if not who:
            who = "a"

        if idx >= len(clause) or clause[idx] not in "+-=":
            raise ValueError(f"invalid mode: '{spec}'")

        while idx < len(clause):
            op = clause[idx]
            if op not in "+-=":
                raise ValueError(f"invalid mode: '{spec}'")
            idx += 1
            perm_str = ""
            while idx < len(clause) and clause[idx] in "rwxXst":
                perm_str += clause[idx]
                idx += 1

            bits = 0
            special_bits = 0
            for p in perm_str:
                if p == "r":
                    bits |= 4
                elif p == "w":
                    bits |= 2
                elif p == "x":
                    bits |= 1
                elif p == "X":
                    if is_dir or (mode & 0o111):
                        bits |= 1
                elif p == "s":
                    if "u" in who or "a" in who:
                        special_bits |= S_ISUID
                    if "g" in who or "a" in who:
                        special_bits |= S_ISGID
                elif p == "t":
                    special_bits |= S_ISVTX

            masks = []
            if "u" in who or "a" in who:
                masks.append(6)
            if "g" in who or "a" in who:
                masks.append(3)
            if "o" in who or "a" in who:
                masks.append(0)

            for shift in masks:
                shifted = bits << shift
                clear_mask = 0o7 << shift
                if op == "+":
                    mode |= shifted
                elif op == "-":
                    mode &= ~shifted
                elif op == "=":
                    mode = (mode & ~clear_mask) | shifted

            if op == "+":
                mode |= special_bits
            elif op == "-":
                mode &= ~special_bits
            elif op == "=":
                if "u" in who or "a" in who:
                    mode = (mode & ~S_ISUID) | (special_bits & S_ISUID)
                if "g" in who or "a" in who:
                    mode = (mode & ~S_ISGID) | (special_bits & S_ISGID)
                if "o" in who or "a" in who:
                    mode = (mode & ~S_ISVTX) | (special_bits & S_ISVTX)

    return mode & 0o7777


def check_access(node: VNode, uid: int, gids: set[int] | list[int], needed: int) -> bool:
    """Check POSIX DAC permissions for uid/gids against node."""
    if needed == 0:
        return True

    # Root (uid 0) bypasses read/write and directory execute checks;
    # for regular files, execute still requires at least one execute bit.
    if uid == 0:
        if (needed & X_OK) and node.node_type == NodeType.FILE:
            return bool(node.mode & 0o111)
        return True

    if uid == node.uid:
        perm_bits = (node.mode >> 6) & 0o7
    elif node.gid in gids:
        perm_bits = (node.mode >> 3) & 0o7
    else:
        perm_bits = node.mode & 0o7

    return (perm_bits & needed) == needed
