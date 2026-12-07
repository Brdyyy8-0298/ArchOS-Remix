"""Shell built-in commands for ArchOS."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize
from archos.core.exceptions import ShellBreak, ShellContinue, ShellExit, ShellReturn
from archos.filesystem.paths import expand_tilde, normalize_path

if TYPE_CHECKING:
    from archos.shell.executor import ExecContext


BUILTIN_NAMES: set[str] = {
    "cd", "pwd", "echo", "printf", "export", "unset", "local",
    "alias", "unalias", "source", ".", "exit", "history", "help",
    "clear", "read", "return", "break", "continue", "shift",
    "test", "[", "true", "false", "type", "command", "eval",
}


def run_builtin(name: str, args: list[str], ctx: ExecContext) -> int:
    if name == "cd":
        return _builtin_cd(args, ctx)
    if name == "pwd":
        return _builtin_pwd(args, ctx)
    if name == "echo":
        return _builtin_echo(args, ctx)
    if name == "printf":
        return _builtin_printf(args, ctx)
    if name == "export":
        return _builtin_export(args, ctx)
    if name == "unset":
        return _builtin_unset(args, ctx)
    if name == "local":
        return _builtin_local(args, ctx)
    if name == "alias":
        return _builtin_alias(args, ctx)
    if name == "unalias":
        return _builtin_unalias(args, ctx)
    if name in ("source", "."):
        return _builtin_source(args, ctx)
    if name == "exit":
        code = int(args[0]) if args and args[0].lstrip("-").isdigit() else ctx.state.last_status
        raise ShellExit(code=code)
    if name == "history":
        return _builtin_history(args, ctx)
    if name == "help":
        return _builtin_help(args, ctx)
    if name == "clear":
        ctx.stdout.write(ANSI.CLEAR_SCREEN)
        ctx.stdout.flush()
        return 0
    if name == "read":
        return _builtin_read(args, ctx)
    if name == "return":
        code = int(args[0]) if args and args[0].lstrip("-").isdigit() else ctx.state.last_status
        raise ShellReturn(code=code)
    if name == "break":
        lvl = int(args[0]) if args and args[0].isdigit() else 1
        raise ShellBreak(levels=max(1, lvl))
    if name == "continue":
        lvl = int(args[0]) if args and args[0].isdigit() else 1
        raise ShellContinue(levels=max(1, lvl))
    if name == "shift":
        n = int(args[0]) if args and args[0].isdigit() else 1
        if len(ctx.state.positional_args) > 1:
            del ctx.state.positional_args[1 : 1 + n]
        return 0
    if name in ("test", "["):
        return _builtin_test(name, args, ctx)
    if name == "true":
        return 0
    if name == "false":
        return 1
    if name == "type":
        return _builtin_type(args, ctx)
    if name == "command":
        return _builtin_command(args, ctx)
    if name == "eval":
        if not args:
            return 0
        return ctx.executor.execute_source(" ".join(args), ctx)
    return 1


def _builtin_cd(args: list[str], ctx: ExecContext) -> int:
    home = ctx.state.env.get("HOME", ctx.kernel.users.current_user.home)
    if not args:
        target = home
    elif args[0] == "-":
        target = ctx.state.env.get("OLDPWD", ctx.state.cwd)
        ctx.stdout.write(target + "\n")
    else:
        target = expand_tilde(
            args[0],
            home,
            lambda u: acct.home if (acct := ctx.kernel.users.get_user(u)) else None,
        )

    new_cwd = normalize_path(target, ctx.state.cwd)
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    try:
        node = ctx.kernel.vfs.stat(new_cwd, uid=user.uid, gids=gids)
        if not node.is_dir:
            ctx.stderr.write(f"bash: cd: {args[0] if args else target}: Not a directory\n")
            return 1
        # Check execute permission on target directory
        from archos.filesystem.permissions import X_OK, check_access

        if not check_access(node, user.uid, gids, X_OK):
            ctx.stderr.write(f"bash: cd: {args[0] if args else target}: Permission denied\n")
            return 1
        real = ctx.kernel.vfs.resolve_realpath(new_cwd, uid=user.uid, gids=gids)
    except Exception as exc:
        ctx.stderr.write(f"bash: cd: {args[0] if args else target}: {str(exc).split(': ', 1)[-1]}\n")
        return 1

    ctx.state.env["OLDPWD"] = ctx.state.cwd
    ctx.state.cwd = real
    ctx.state.env["PWD"] = real
    return 0


def _builtin_pwd(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(ctx.state.cwd + "\n")
    return 0


def _decode_escapes(s: str) -> str:
    return (
        s.replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\r", "\r")
        .replace("\\a", "\a")
        .replace("\\b", "\b")
        .replace("\\e", "\033")
        .replace("\\\\", "\\")
    )


def _builtin_echo(args: list[str], ctx: ExecContext) -> int:
    newline = True
    interpret = False
    idx = 0
    while idx < len(args) and args[idx].startswith("-") and len(args[idx]) > 1:
        flags = args[idx][1:]
        if all(c in "neE" for c in flags):
            if "n" in flags:
                newline = False
            if "e" in flags:
                interpret = True
            if "E" in flags:
                interpret = False
            idx += 1
        else:
            break
    out = " ".join(args[idx:])
    if interpret:
        out = _decode_escapes(out)
    ctx.stdout.write(out + ("\n" if newline else ""))
    return 0


def _builtin_printf(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("printf: usage: printf format [arguments]\n")
        return 2
    fmt = _decode_escapes(args[0])
    params = args[1:]
    # Simple format spec substitution
    idx = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal idx
        spec = match.group(0)
        if spec == "%%":
            return "%"
        val = params[idx] if idx < len(params) else ""
        idx += 1
        conv = spec[-1]
        if conv in ("d", "i"):
            try:
                num = int(val) if val else 0
            except ValueError:
                num = 0
            return (spec[:-1] + "d") % num
        if conv == "f":
            try:
                num_f = float(val) if val else 0.0
            except ValueError:
                num_f = 0.0
            return spec % num_f
        return spec % val

    rendered = re.sub(r"%(?:\d+|\.\d+|-|\+)*[sdifs]", repl, fmt)
    ctx.stdout.write(rendered)
    return 0


def _builtin_export(args: list[str], ctx: ExecContext) -> int:
    if not args or args == ["-p"]:
        for k in sorted(ctx.state.env):
            ctx.stdout.write(f"declare -x {k}=\"{ctx.state.env[k]}\"\n")
        return 0
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            ctx.state.env[k] = v
            ctx.state.exported_vars.add(k)
        else:
            ctx.state.exported_vars.add(a)
            ctx.state.env.setdefault(a, "")
    return 0


def _builtin_unset(args: list[str], ctx: ExecContext) -> int:
    for a in args:
        ctx.state.env.pop(a, None)
        ctx.state.functions.pop(a, None)
    return 0


def _builtin_local(args: list[str], ctx: ExecContext) -> int:
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            ctx.state.env[k] = v
        else:
            ctx.state.env.setdefault(a, "")
    return 0


def _builtin_alias(args: list[str], ctx: ExecContext) -> int:
    if not args:
        for k in sorted(ctx.state.aliases):
            ctx.stdout.write(f"alias {k}='{ctx.state.aliases[k]}'\n")
        return 0
    rc = 0
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            ctx.state.aliases[k] = v
        elif a in ctx.state.aliases:
            ctx.stdout.write(f"alias {a}='{ctx.state.aliases[a]}'\n")
        else:
            ctx.stderr.write(f"bash: alias: {a}: not found\n")
            rc = 1
    return rc


def _builtin_unalias(args: list[str], ctx: ExecContext) -> int:
    if "-a" in args:
        ctx.state.aliases.clear()
        return 0
    rc = 0
    for a in args:
        if a in ctx.state.aliases:
            del ctx.state.aliases[a]
        else:
            ctx.stderr.write(f"bash: unalias: {a}: not found\n")
            rc = 1
    return rc


def _builtin_source(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("bash: source: filename argument required\n")
        return 2
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    try:
        script = ctx.kernel.vfs.read_file(args[0], cwd=ctx.state.cwd, uid=user.uid, gids=gids)
    except Exception as exc:
        ctx.stderr.write(f"bash: {args[0]}: {exc}\n")
        return 1
    return ctx.executor.execute_source(script, ctx)


def _builtin_history(args: list[str], ctx: ExecContext) -> int:
    if "-c" in args:
        ctx.state.history.clear()
        return 0
    for idx, cmd in enumerate(ctx.state.history.entries, start=1):
        ctx.stdout.write(f" {idx:4d}  {cmd}\n")
    return 0


def _builtin_read(args: list[str], ctx: ExecContext) -> int:
    var_names = [a for a in args if not a.startswith("-")]
    if "-p" in args:
        p_idx = args.index("-p")
        if p_idx + 1 < len(args):
            prompt = args[p_idx + 1]
            var_names = [a for i, a in enumerate(args) if i not in (p_idx, p_idx + 1) and not a.startswith("-")]
        else:
            prompt = ""
    else:
        prompt = ""

    if not ctx.stdin.isatty() and ctx.stdin.getvalue() if hasattr(ctx.stdin, "getvalue") else False:
        line = ctx.stdin.readline()
    elif prompt or ctx.interactive:
        line = ctx.prompt_fn(prompt) + "\n"
    else:
        line = ctx.stdin.readline()

    if line == "":
        return 1
    line = line.rstrip("\n")
    if not var_names:
        ctx.state.env["REPLY"] = line
    elif len(var_names) == 1:
        ctx.state.env[var_names[0]] = line
    else:
        parts = line.split(None, len(var_names) - 1)
        for i, vname in enumerate(var_names):
            ctx.state.env[vname] = parts[i] if i < len(parts) else ""
    return 0


def _builtin_test(name: str, args: list[str], ctx: ExecContext) -> int:
    expr = list(args)
    if name == "[":
        if not expr or expr[-1] != "]":
            ctx.stderr.write("bash: [: missing `]'\n")
            return 2
        expr = expr[:-1]

    if not expr:
        return 1

    negate = False
    if expr[0] == "!":
        negate = True
        expr = expr[1:]

    res = _eval_test_expr(expr, ctx)
    return (1 - res) if negate else res


def _eval_test_expr(expr: list[str], ctx: ExecContext) -> int:
    if not expr:
        return 1
    if len(expr) == 1:
        return 0 if expr[0] else 1

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs

    if len(expr) == 2:
        op, arg = expr
        if op == "-z":
            return 0 if len(arg) == 0 else 1
        if op == "-n":
            return 0 if len(arg) > 0 else 1
        if op == "-e":
            return 0 if vfs.exists(arg, cwd=ctx.state.cwd) else 1
        if op == "-f":
            return 0 if vfs.isfile(arg, cwd=ctx.state.cwd) else 1
        if op == "-d":
            return 0 if vfs.isdir(arg, cwd=ctx.state.cwd) else 1
        if op == "-L":
            return 0 if vfs.islink(arg, cwd=ctx.state.cwd) else 1
        if op in ("-r", "-w", "-x"):
            from archos.filesystem.permissions import R_OK, W_OK, X_OK, check_access

            try:
                node = vfs.stat(arg, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
                need = {"-r": R_OK, "-w": W_OK, "-x": X_OK}[op]
                return 0 if check_access(node, user.uid, gids, need) else 1
            except Exception:
                return 1
        if op == "-s":
            try:
                return 0 if vfs.stat(arg, cwd=ctx.state.cwd, bypass_perm=True).size > 0 else 1
            except Exception:
                return 1
        return 1

    if len(expr) == 3:
        a, op, b = expr
        if op in ("=", "=="):
            return 0 if a == b else 1
        if op == "!=":
            return 0 if a != b else 1
        try:
            ia, ib = int(a), int(b)
            if op == "-eq":
                return 0 if ia == ib else 1
            if op == "-ne":
                return 0 if ia != ib else 1
            if op == "-lt":
                return 0 if ia < ib else 1
            if op == "-le":
                return 0 if ia <= ib else 1
            if op == "-gt":
                return 0 if ia > ib else 1
            if op == "-ge":
                return 0 if ia >= ib else 1
        except ValueError:
            pass
    return 1


def _builtin_type(args: list[str], ctx: ExecContext) -> int:
    rc = 0
    for a in args:
        if a in ctx.state.aliases:
            ctx.stdout.write(f"{a} is aliased to `{ctx.state.aliases[a]}'\n")
        elif a in ctx.state.functions:
            ctx.stdout.write(f"{a} is a function\n")
        elif a in BUILTIN_NAMES:
            ctx.stdout.write(f"{a} is a shell builtin\n")
        else:
            found = ctx.executor.resolve_in_path(a, ctx)
            if found:
                ctx.stdout.write(f"{a} is {found}\n")
            else:
                ctx.stderr.write(f"bash: type: {a}: not found\n")
                rc = 1
    return rc


def _builtin_command(args: list[str], ctx: ExecContext) -> int:
    if not args:
        return 0
    if args[0] == "-v":
        if len(args) < 2:
            return 1
        name = args[1]
        if name in BUILTIN_NAMES:
            ctx.stdout.write(name + "\n")
            return 0
        found = ctx.executor.resolve_in_path(name, ctx)
        if found:
            ctx.stdout.write(found + "\n")
            return 0
        return 1
    return ctx.executor.run_command_name(args[0], args[1:], ctx, bypass_functions=True)


def _builtin_help(args: list[str], ctx: ExecContext) -> int:
    use_color = ctx.state.use_color
    if args:
        topic = args[0]
        entry = ctx.kernel.registry.get(topic)
        if entry:
            ctx.stdout.write(f"{topic}: {entry.summary}\nUse `man {topic}` for detailed documentation.\n")
            return 0
    out = ctx.stdout
    out.write(colorize("ArchOS Linux — Interactive Shell & Command Reference\n", ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=use_color))
    out.write("Type `man <command>` for detailed manuals or `pacman -h` for package help.\n\n")
    sections = [
        ("Shell Builtins", "cd, pwd, echo, printf, export, unset, alias, unalias, source, history, read, test, [, clear, exit"),
        ("Filesystem", "ls, cd, pwd, mkdir, rmdir, touch, cp, mv, rm, ln, find, tree, stat, file, du, df, basename, dirname, readlink"),
        ("Text & Streams", "cat, less, more, head, tail, grep, sort, uniq, wc, cut, tr, tee, diff, cmp, sed, awk, jq, bat, rg"),
        ("Package Manager", "pacman (-S, -Sy, -Su, -Syu, -R, -Rs, -Rns, -Ss, -Qs, -Si, -Qi, -Q, -Qe, -Qdt, -Sc, -Scc, -U, -F)"),
        ("System & Users", "uname, hostname, uptime, whoami, id, date, cal, free, lscpu, lsblk, lspci, lsusb, ps, systemctl, journalctl, sudo, su, passwd, useradd, userdel, usermod, groupadd, groups, chmod, chown, chgrp"),
        ("Networking", "ip, ping, curl, wget, ss, netstat, nslookup, dig, traceroute, lynx"),
        ("Interactive Apps", "nano, vim, vi, micro, top, htop, btop, fastfetch, neofetch, mc, ranger, tmux, man"),
        ("Installable Extras", "sudo pacman -S neovim vim micro btop neofetch mc ranger tmux git python nodejs gcc rust cmatrix cowsay figlet lolcat nyancat sl asciiquarium"),
    ]
    for title, items in sections:
        out.write(f"  {colorize(title + ':', ANSI.BRIGHT_YELLOW, ANSI.BOLD, enabled=use_color)} {items}\n")
    out.write("\n")
    return 0
