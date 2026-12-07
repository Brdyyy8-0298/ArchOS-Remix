"""File viewing, stream processing, and text manipulation commands."""

from __future__ import annotations

import difflib
import json
import re
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def _read_inputs(files: list[str], ctx: ExecContext, cmd_name: str) -> tuple[list[tuple[str, str]], int]:
    """Read specified VFS files or stdin if none/`-`. Returns ([(label, content)], rc)."""
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    if not files:
        return [("stdin", ctx.stdin.read())], 0

    results: list[tuple[str, str]] = []
    rc = 0
    for f in files:
        if f == "-":
            results.append(("stdin", ctx.stdin.read()))
        else:
            try:
                results.append((f, vfs.read_file(f, cwd=ctx.state.cwd, uid=user.uid, gids=gids)))
            except Exception as exc:
                ctx.stderr.write(f"{cmd_name}: {f}: {str(exc).split(': ', 1)[-1]}\n")
                rc = 1
    return results, rc


def cmd_cat(args: list[str], ctx: ExecContext) -> int:
    number_lines = False
    files: list[str] = []
    for a in args:
        if a in ("-n", "--number"):
            number_lines = True
        elif a.startswith("-") and a != "-":
            pass
        else:
            files.append(a)

    inputs, rc = _read_inputs(files, ctx, "cat")
    line_no = 1
    for _label, content in inputs:
        if number_lines:
            for line in content.splitlines(keepends=True):
                ctx.stdout.write(f"{line_no:6d}\t{line}")
                line_no += 1
        else:
            ctx.stdout.write(content)
    return rc


def cmd_bat(args: list[str], ctx: ExecContext) -> int:
    files = [a for a in args if not a.startswith("-") or a == "-"]
    inputs, rc = _read_inputs(files, ctx, "bat")
    use_color = ctx.state.use_color and ctx.is_tty
    for label, content in inputs:
        ctx.stdout.write(colorize(f"─────── File: {label} ───────\n", ANSI.BRIGHT_CYAN, enabled=use_color))
        for idx, line in enumerate(content.splitlines(), start=1):
            num = colorize(f"{idx:4d}", ANSI.DIM, enabled=use_color)
            ctx.stdout.write(f"{num} │ {line}\n")
    return rc


def cmd_pager(args: list[str], ctx: ExecContext, prog: str = "less") -> int:
    files = [a for a in args if not a.startswith("-")]
    inputs, rc = _read_inputs(files, ctx, prog)
    if not inputs:
        return rc
    combined = "\n".join(c for _, c in inputs)
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write(combined)
        return rc

    lines = combined.splitlines()
    cols, rows = get_terminal_size()
    page_h = max(4, rows - 1)
    top = 0
    search_term = ""

    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON)
        try:
            while True:
                ctx.stdout.write(ANSI.CLEAR_SCREEN)
                visible = lines[top : top + page_h]
                for i, l in enumerate(visible):
                    txt = l[: cols - 1]
                    if search_term and search_term in txt:
                        txt = txt.replace(search_term, colorize(search_term, ANSI.REVERSE))
                    ctx.stdout.write(txt + "\r\n")
                pct = 100 if len(lines) <= page_h else min(100, int(((top + len(visible)) / len(lines)) * 100))
                status = f" {prog}: lines {top + 1}-{top + len(visible)}/{len(lines)} ({pct}%)  [q: quit, j/k/Space: scroll, /: search]"
                ctx.stdout.write(ANSI.move_to(rows, 1) + colorize(status[:cols].ljust(cols), ANSI.REVERSE))
                ctx.stdout.flush()

                key = read_key()
                if key in ("q", "Q", "ESC", "CTRL_C"):
                    break
                if key in ("DOWN", "j", "ENTER"):
                    if top + page_h < len(lines):
                        top += 1
                elif key in ("UP", "k"):
                    top = max(0, top - 1)
                elif key in (" ", "PGDN", "f"):
                    top = min(max(0, len(lines) - page_h), top + page_h)
                elif key in ("PGUP", "b"):
                    top = max(0, top - page_h)
                elif key == "g":
                    top = 0
                elif key == "G":
                    top = max(0, len(lines) - page_h)
                elif key == "/":
                    ctx.stdout.write(ANSI.move_to(rows, 1) + ANSI.CLEAR_LINE + "/")
                    ctx.stdout.flush()
                    buf = ""
                    while True:
                        k2 = read_key()
                        if k2 in ("ENTER", None):
                            break
                        if k2 in ("ESC", "CTRL_C"):
                            buf = ""
                            break
                        if k2 == "BACKSPACE":
                            buf = buf[:-1]
                        elif len(k2) == 1:
                            buf += k2
                        ctx.stdout.write(ANSI.move_to(rows, 1) + ANSI.CLEAR_LINE + "/" + buf)
                        ctx.stdout.flush()
                    if buf:
                        search_term = buf
                        for idx in range(top + 1, len(lines)):
                            if search_term in lines[idx]:
                                top = idx
                                break
        finally:
            ctx.stdout.write(ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return rc


def cmd_head(args: list[str], ctx: ExecContext) -> int:
    n = 10
    files: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-n" and i + 1 < len(args):
            n = int(args[i + 1])
            i += 2
        elif a.startswith("-n") and a[2:].isdigit():
            n = int(a[2:])
            i += 1
        elif a.startswith("-") and a[1:].isdigit():
            n = int(a[1:])
            i += 1
        else:
            files.append(a)
            i += 1
    inputs, rc = _read_inputs(files, ctx, "head")
    for idx, (label, content) in enumerate(inputs):
        if len(inputs) > 1:
            ctx.stdout.write(f"{chr(10) if idx else ''}==> {label} <==\n")
        lines = content.splitlines(keepends=True)
        ctx.stdout.write("".join(lines[:n]))
    return rc


def cmd_tail(args: list[str], ctx: ExecContext) -> int:
    n = 10
    files: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-n" and i + 1 < len(args):
            n = int(args[i + 1])
            i += 2
        elif a.startswith("-n") and a[2:].isdigit():
            n = int(a[2:])
            i += 1
        elif a.startswith("-") and a[1:].isdigit():
            n = int(a[1:])
            i += 1
        elif a == "-f":
            i += 1
        else:
            files.append(a)
            i += 1
    inputs, rc = _read_inputs(files, ctx, "tail")
    for idx, (label, content) in enumerate(inputs):
        if len(inputs) > 1:
            ctx.stdout.write(f"{chr(10) if idx else ''}==> {label} <==\n")
        lines = content.splitlines(keepends=True)
        ctx.stdout.write("".join(lines[-n:] if n > 0 else []))
    return rc


def cmd_grep(args: list[str], ctx: ExecContext, fixed: bool = False) -> int:
    ignore_case = False
    invert = False
    line_nums = False
    count_only = False
    recursive = False
    only_matching = False
    quiet = False
    patterns: list[str] = []
    files: list[str] = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-e" and i + 1 < len(args):
            patterns.append(args[i + 1])
            i += 2
            continue
        if a == "--color=auto" or a == "--color=always":
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch == "i":
                    ignore_case = True
                elif ch == "v":
                    invert = True
                elif ch == "n":
                    line_nums = True
                elif ch == "c":
                    count_only = True
                elif ch in ("r", "R"):
                    recursive = True
                elif ch == "F":
                    fixed = True
                elif ch == "o":
                    only_matching = True
                elif ch == "q":
                    quiet = True
                elif ch == "E":
                    fixed = False
            i += 1
            continue
        if not patterns:
            patterns.append(a)
        else:
            files.append(a)
        i += 1

    if not patterns:
        ctx.stderr.write("Usage: grep [OPTION]... PATTERNS [FILE]...\n")
        return 2

    pat_str = "|".join(re.escape(p) if fixed else p for p in patterns)
    flags = re.IGNORECASE if ignore_case else 0
    try:
        regex = re.compile(pat_str, flags)
    except re.error as exc:
        ctx.stderr.write(f"grep: invalid regex: {exc}\n")
        return 2

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs

    expanded_files: list[str] = []
    if recursive:
        roots = files or ["."]
        for r in roots:
            try:
                for p, node in vfs.walk(r, cwd=ctx.state.cwd, uid=user.uid, gids=gids):
                    if node.is_file:
                        expanded_files.append(p)
            except Exception as exc:
                ctx.stderr.write(f"grep: {r}: {str(exc).split(': ', 1)[-1]}\n")
    else:
        expanded_files = files

    inputs, rc = _read_inputs(expanded_files, ctx, "grep")
    show_fname = len(inputs) > 1 or recursive
    use_color = ctx.state.use_color and ctx.is_tty
    matched_any = False

    for label, content in inputs:
        count = 0
        for lno, line in enumerate(content.splitlines(), start=1):
            m = regex.search(line)
            is_match = (m is None) if invert else (m is not None)
            if is_match:
                matched_any = True
                if quiet:
                    return 0
                count += 1
                if count_only:
                    continue
                prefix = ""
                if show_fname:
                    prefix += colorize(label, ANSI.MAGENTA, enabled=use_color) + ":"
                if line_nums:
                    prefix += colorize(str(lno), ANSI.GREEN, enabled=use_color) + ":"
                if only_matching and not invert:
                    for match_str in regex.findall(line):
                        ctx.stdout.write(prefix + colorize(str(match_str), ANSI.BRIGHT_RED, ANSI.BOLD, enabled=use_color) + "\n")
                else:
                    out_line = line
                    if use_color and not invert:
                        out_line = regex.sub(lambda mm: colorize(mm.group(0), ANSI.BRIGHT_RED, ANSI.BOLD), line)
                    ctx.stdout.write(prefix + out_line + "\n")
        if count_only:
            prefix = f"{label}:" if show_fname else ""
            ctx.stdout.write(f"{prefix}{count}\n")

    if rc != 0:
        return rc
    return 0 if matched_any else 1


def cmd_sort(args: list[str], ctx: ExecContext) -> int:
    reverse = "-r" in args
    numeric = "-n" in args
    unique = "-u" in args
    ignore_case = "-f" in args
    files = [a for a in args if not a.startswith("-") or a == "-"]
    inputs, rc = _read_inputs(files, ctx, "sort")
    lines = []
    for _, content in inputs:
        lines.extend(content.splitlines())

    def key_fn(line: str):
        if numeric:
            m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)", line)
            return float(m.group(1)) if m else 0.0
        return line.lower() if ignore_case else line

    lines.sort(key=key_fn, reverse=reverse)
    if unique:
        seen = set()
        dedup = []
        for l in lines:
            k = l.lower() if ignore_case else l
            if k not in seen:
                seen.add(k)
                dedup.append(l)
        lines = dedup

    if lines:
        ctx.stdout.write("\n".join(lines) + "\n")
    return rc


def cmd_uniq(args: list[str], ctx: ExecContext) -> int:
    count = "-c" in args
    only_dup = "-d" in args
    only_uniq = "-u" in args
    ignore_case = "-i" in args
    files = [a for a in args if not a.startswith("-") or a == "-"]
    inputs, rc = _read_inputs(files[:1], ctx, "uniq")
    if not inputs:
        return rc
    lines = inputs[0][1].splitlines()
    if not lines:
        return rc

    groups: list[tuple[str, int]] = []
    for l in lines:
        if groups and ((l.lower() == groups[-1][0].lower()) if ignore_case else (l == groups[-1][0])):
            groups[-1] = (groups[-1][0], groups[-1][1] + 1)
        else:
            groups.append((l, 1))

    for text, cnt in groups:
        if only_dup and cnt < 2:
            continue
        if only_uniq and cnt > 1:
            continue
        if count:
            ctx.stdout.write(f"{cnt:7d} {text}\n")
        else:
            ctx.stdout.write(text + "\n")
    return rc


def cmd_wc(args: list[str], ctx: ExecContext) -> int:
    show_l = "-l" in args
    show_w = "-w" in args
    show_c = "-c" in args or "-m" in args
    if not (show_l or show_w or show_c):
        show_l = show_w = show_c = True
    files = [a for a in args if not a.startswith("-") or a == "-"]
    inputs, rc = _read_inputs(files, ctx, "wc")

    tot_l = tot_w = tot_c = 0
    for label, content in inputs:
        nl = content.count("\n")
        nw = len(content.split())
        nc = len(content.encode("utf-8"))
        tot_l += nl
        tot_w += nw
        tot_c += nc
        parts = []
        if show_l:
            parts.append(f"{nl:7d}")
        if show_w:
            parts.append(f"{nw:7d}")
        if show_c:
            parts.append(f"{nc:7d}")
        suffix = f" {label}" if files else ""
        ctx.stdout.write(" ".join(parts) + suffix + "\n")

    if len(inputs) > 1:
        parts = []
        if show_l:
            parts.append(f"{tot_l:7d}")
        if show_w:
            parts.append(f"{tot_w:7d}")
        if show_c:
            parts.append(f"{tot_c:7d}")
        ctx.stdout.write(" ".join(parts) + " total\n")
    return rc


def cmd_cut(args: list[str], ctx: ExecContext) -> int:
    delim = "\t"
    fields_spec: str | None = None
    chars_spec: str | None = None
    files: list[str] = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-d" and i + 1 < len(args):
            delim = args[i + 1]
            i += 2
        elif a.startswith("-d") and len(a) > 2:
            delim = a[2:]
            i += 1
        elif a == "-f" and i + 1 < len(args):
            fields_spec = args[i + 1]
            i += 2
        elif a.startswith("-f") and len(a) > 2:
            fields_spec = a[2:]
            i += 1
        elif a == "-c" and i + 1 < len(args):
            chars_spec = args[i + 1]
            i += 2
        elif a.startswith("-c") and len(a) > 2:
            chars_spec = a[2:]
            i += 1
        else:
            files.append(a)
            i += 1

    def parse_ranges(spec: str, length: int) -> list[int]:
        indices: list[int] = []
        for part in spec.split(","):
            if "-" in part:
                lo_s, hi_s = part.split("-", 1)
                lo = int(lo_s) if lo_s else 1
                hi = int(hi_s) if hi_s else length
                indices.extend(range(max(1, lo), min(length, hi) + 1))
            else:
                idx = int(part)
                if 1 <= idx <= length:
                    indices.append(idx)
        return sorted(set(indices))

    inputs, rc = _read_inputs(files, ctx, "cut")
    for _, content in inputs:
        for line in content.splitlines():
            if chars_spec:
                idxs = parse_ranges(chars_spec, len(line))
                ctx.stdout.write("".join(line[idx - 1] for idx in idxs) + "\n")
            elif fields_spec:
                cols = line.split(delim)
                if len(cols) == 1:
                    ctx.stdout.write(line + "\n")
                else:
                    idxs = parse_ranges(fields_spec, len(cols))
                    ctx.stdout.write(delim.join(cols[idx - 1] for idx in idxs) + "\n")
            else:
                ctx.stderr.write("cut: you must specify a list of bytes, characters, or fields\n")
                return 1
    return rc


def cmd_tr(args: list[str], ctx: ExecContext) -> int:
    delete = "-d" in args
    squeeze = "-s" in args
    operands = [a for a in args if not a.startswith("-")]
    if not operands:
        ctx.stderr.write("tr: missing operand\n")
        return 1

    def expand_set(s: str) -> str:
        s = s.replace("[:lower:]", "abcdefghijklmnopqrstuvwxyz")
        s = s.replace("[:upper:]", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        s = s.replace("[:digit:]", "0123456789")
        s = s.replace("[:space:]", " \t\n\r")
        out = []
        i = 0
        while i < len(s):
            if i + 2 < len(s) and s[i + 1] == "-":
                for code in range(ord(s[i]), ord(s[i + 2]) + 1):
                    out.append(chr(code))
                i += 3
            else:
                out.append(s[i])
                i += 1
        return "".join(out)

    text = ctx.stdin.read()
    set1 = expand_set(operands[0])

    if delete:
        remove_chars = set(set1)
        result = "".join(c for c in text if c not in remove_chars)
    elif len(operands) >= 2:
        set2 = expand_set(operands[1])
        if set2:
            if len(set2) < len(set1):
                set2 += set2[-1] * (len(set1) - len(set2))
            trans = str.maketrans(set1, set2[: len(set1)])
            result = text.translate(trans)
        else:
            result = text
    else:
        result = text

    if squeeze:
        sq_chars = set(expand_set(operands[1] if len(operands) > 1 else operands[0]))
        squeezed: list[str] = []
        for ch in result:
            if squeezed and squeezed[-1] == ch and ch in sq_chars:
                continue
            squeezed.append(ch)
        result = "".join(squeezed)

    ctx.stdout.write(result)
    return 0


def cmd_tee(args: list[str], ctx: ExecContext) -> int:
    append = "-a" in args
    files = [a for a in args if not a.startswith("-")]
    data = ctx.stdin.read()
    ctx.stdout.write(data)
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for f in files:
        try:
            ctx.kernel.vfs.write_file(
                f, data, cwd=ctx.state.cwd, mode=0o644, uid=user.uid, gid=user.gid, gids=gids, append=append
            )
        except Exception as exc:
            ctx.stderr.write(f"tee: {f}: {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_diff(args: list[str], ctx: ExecContext) -> int:
    unified = "-u" in args
    files = [a for a in args if not a.startswith("-")]
    if len(files) < 2:
        ctx.stderr.write("diff: missing operand\n")
        return 2
    inputs, rc = _read_inputs(files[:2], ctx, "diff")
    if rc != 0 or len(inputs) < 2:
        return 2
    lines1 = inputs[0][1].splitlines(keepends=True)
    lines2 = inputs[1][1].splitlines(keepends=True)
    if lines1 == lines2:
        return 0
    if unified:
        diff_lines = list(difflib.unified_diff(lines1, lines2, fromfile=files[0], tofile=files[1]))
    else:
        diff_lines = list(difflib.ndiff(lines1, lines2))
    ctx.stdout.write("".join(diff_lines))
    return 1


def cmd_cmp(args: list[str], ctx: ExecContext) -> int:
    files = [a for a in args if not a.startswith("-")]
    if len(files) < 2:
        ctx.stderr.write("cmp: missing operand\n")
        return 2
    inputs, rc = _read_inputs(files[:2], ctx, "cmp")
    if rc != 0 or len(inputs) < 2:
        return 2
    a, b = inputs[0][1], inputs[1][1]
    if a == b:
        return 0
    line = 1
    for idx, (ca, cb) in enumerate(zip(a, b), start=1):
        if ca != cb:
            ctx.stdout.write(f"{files[0]} {files[1]} differ: byte {idx}, line {line}\n")
            return 1
        if ca == "\n":
            line += 1
    ctx.stdout.write(f"cmp: EOF on {files[0] if len(a) < len(b) else files[1]}\n")
    return 1


def cmd_sed(args: list[str], ctx: ExecContext) -> int:
    suppress = "-n" in args
    in_place = "-i" in args
    exprs: list[str] = []
    files: list[str] = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-e" and i + 1 < len(args):
            exprs.append(args[i + 1])
            i += 2
        elif a.startswith("-"):
            i += 1
        elif not exprs:
            exprs.append(a)
            i += 1
        else:
            files.append(a)
            i += 1

    if not exprs:
        ctx.stderr.write("sed: no script specified\n")
        return 1

    inputs, rc = _read_inputs(files, ctx, "sed")
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)

    for label, content in inputs:
        lines = content.splitlines()
        out_lines: list[str] = []
        for lno, line in enumerate(lines, start=1):
            cur = line
            deleted = False
            printed = False
            for expr in exprs:
                if expr.startswith("s") and len(expr) >= 4:
                    delim = expr[1]
                    parts = expr[2:].split(delim)
                    if len(parts) >= 2:
                        pat = parts[0]
                        repl = parts[1].replace("\\n", "\n")
                        flags_str = parts[2] if len(parts) > 2 else ""
                        count = 0 if "g" in flags_str else 1
                        rflags = re.IGNORECASE if "i" in flags_str else 0
                        new_cur, subs = re.subn(pat, repl, cur, count=count, flags=rflags)
                        cur = new_cur
                        if "p" in flags_str and subs > 0:
                            out_lines.append(cur)
                            printed = True
                elif expr.endswith("d"):
                    addr = expr[:-1]
                    if not addr or (addr.isdigit() and int(addr) == lno):
                        deleted = True
                    elif addr.startswith("/") and addr.endswith("/") and re.search(addr[1:-1], cur):
                        deleted = True
                elif expr.endswith("p"):
                    addr = expr[:-1]
                    if not addr or (addr.isdigit() and int(addr) == lno):
                        out_lines.append(cur)
                        printed = True
            if not deleted and not suppress and not printed:
                out_lines.append(cur)

        result_text = ("\n".join(out_lines) + "\n") if out_lines else ""
        if in_place and label != "stdin":
            ctx.kernel.vfs.write_file(label, result_text, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids)
        else:
            ctx.stdout.write(result_text)
    return rc


def cmd_awk(args: list[str], ctx: ExecContext) -> int:
    fs = None
    prog = ""
    files: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-F" and i + 1 < len(args):
            fs = args[i + 1]
            i += 2
        elif a.startswith("-F") and len(a) > 2:
            fs = a[2:]
            i += 1
        elif a.startswith("-"):
            i += 1
        elif not prog:
            prog = a
            i += 1
        else:
            files.append(a)
            i += 1

    if not prog:
        ctx.stderr.write("awk: missing program\n")
        return 1

    inputs, rc = _read_inputs(files, ctx, "awk")
    # Support common awk patterns: '{print $1, $NF}', '/pat/{print $2}', 'NR>1{print $0}', 'BEGIN{...} ... END{...}'
    m = re.match(r"^\s*(.*?)\s*\{(.*)\}\s*$", prog, re.DOTALL)
    cond_str = m.group(1).strip() if m else ""
    body_str = m.group(2).strip() if m else prog.strip()

    nr = 0
    for _, content in inputs:
        for line in content.splitlines():
            nr += 1
            fields = line.split(fs) if fs else line.split()

            def get_field(idx: int) -> str:
                if idx == 0:
                    return line
                return fields[idx - 1] if 1 <= idx <= len(fields) else ""

            if cond_str:
                if cond_str.startswith("/") and cond_str.endswith("/"):
                    if not re.search(cond_str[1:-1], line):
                        continue
                elif cond_str.startswith("NR"):
                    try:
                        if not eval(cond_str.replace("NR", str(nr)), {"__builtins__": {}}, {}):
                            continue
                    except Exception:
                        continue

            if body_str.startswith("print"):
                expr = body_str[5:].strip()
                if not expr:
                    ctx.stdout.write(line + "\n")
                else:
                    parts_out = []
                    for tok in [t.strip() for t in expr.split(",")]:
                        if tok == "$0":
                            parts_out.append(line)
                        elif tok == "$NF":
                            parts_out.append(fields[-1] if fields else "")
                        elif tok == "NR":
                            parts_out.append(str(nr))
                        elif tok == "NF":
                            parts_out.append(str(len(fields)))
                        elif tok.startswith("$") and tok[1:].isdigit():
                            parts_out.append(get_field(int(tok[1:])))
                        elif (tok.startswith('"') and tok.endswith('"')) or (tok.startswith("'") and tok.endswith("'")):
                            parts_out.append(tok[1:-1])
                        else:
                            parts_out.append(tok)
                    ctx.stdout.write(" ".join(parts_out) + "\n")
    return rc


def cmd_jq(args: list[str], ctx: ExecContext) -> int:
    raw_out = "-r" in args
    query = "."
    files: list[str] = []
    for a in args:
        if a.startswith("-"):
            continue
        if query == "." and (a.startswith(".") or a == "keys" or a == "length"):
            query = a
        else:
            files.append(a)
    inputs, rc = _read_inputs(files, ctx, "jq")
    for _, content in inputs:
        if not content.strip():
            continue
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            ctx.stderr.write(f"parse error: {exc}\n")
            return 4

        val = data
        if query != ".":
            for part in [p for p in query.lstrip(".").split(".") if p]:
                if part.endswith("[]"):
                    key = part[:-2]
                    if key:
                        val = val[key]
                elif isinstance(val, dict):
                    val = val.get(part)
                elif isinstance(val, list) and part.isdigit():
                    val = val[int(part)]
                else:
                    val = None
        if raw_out and isinstance(val, str):
            ctx.stdout.write(val + "\n")
        else:
            ctx.stdout.write(json.dumps(val, indent=2) + "\n")
    return rc


def cmd_fzf(args: list[str], ctx: ExecContext) -> int:
    query = ""
    if "-q" in args:
        idx = args.index("-q")
        if idx + 1 < len(args):
            query = args[idx + 1]
    lines = ctx.stdin.read().splitlines()
    if not lines:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        lines = [p for p, _ in ctx.kernel.vfs.walk(ctx.state.cwd, uid=user.uid, gids=gids)]
    if query:
        matches = [l for l in lines if query.lower() in l.lower()]
        if matches:
            ctx.stdout.write(matches[0] + "\n")
            return 0
        return 1
    if lines:
        ctx.stdout.write("\n".join(lines[:20]) + "\n")
    return 0


def register_text_commands(registry: CommandRegistry) -> None:
    registry.register("cat", cmd_cat, "Concatenate files and print on the standard output", "text")
    registry.register("bat", cmd_bat, "A cat clone with syntax highlighting and line numbers", "text")
    registry.register("less", lambda a, c: cmd_pager(a, c, "less"), "Opposite of more (interactive file pager)", "text")
    registry.register("more", lambda a, c: cmd_pager(a, c, "more"), "File perusal filter for crt viewing", "text")
    registry.register("head", cmd_head, "Output the first part of files", "text")
    registry.register("tail", cmd_tail, "Output the last part of files", "text")
    registry.register("grep", lambda a, c: cmd_grep(a, c, False), "Print lines that match patterns", "text")
    registry.register("egrep", lambda a, c: cmd_grep(a, c, False), "Extended grep", "text")
    registry.register("fgrep", lambda a, c: cmd_grep(a, c, True), "Fixed-string grep", "text")
    registry.register("rg", lambda a, c: cmd_grep(["-rn"] + a, c, False), "Ripgrep fast recursive search", "text")
    registry.register("sort", cmd_sort, "Sort lines of text files", "text")
    registry.register("uniq", cmd_uniq, "Report or omit repeated lines", "text")
    registry.register("wc", cmd_wc, "Print newline, word, and byte counts for each file", "text")
    registry.register("cut", cmd_cut, "Remove sections from each line of files", "text")
    registry.register("tr", cmd_tr, "Translate or delete characters", "text")
    registry.register("tee", cmd_tee, "Read from standard input and write to standard output and files", "text")
    registry.register("diff", cmd_diff, "Compare files line by line", "text")
    registry.register("cmp", cmd_cmp, "Compare two files byte by byte", "text")
    registry.register("sed", cmd_sed, "Stream editor for filtering and transforming text", "text")
    registry.register("awk", cmd_awk, "Pattern scanning and processing language", "text")
    registry.register("gawk", cmd_awk, "GNU awk pattern scanning and processing language", "text")
    registry.register("jq", cmd_jq, "Command-line JSON processor", "text")
    registry.register("fzf", cmd_fzf, "Command-line fuzzy finder", "text")
