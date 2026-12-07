"""Core utilities, pacman wrapper, man pages, dev tool simulations, and system control."""

from __future__ import annotations

import io
import json
import sqlite3
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize
from archos.core.exceptions import ShellExit
from archos.filesystem.paths import normalize_path

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def cmd_pacman(args: list[str], ctx: ExecContext) -> int:
    user = ctx.kernel.users.current_user
    return ctx.kernel.pacman.run_cli(
        args,
        uid=user.uid,
        stdout=ctx.stdout.write,
        stderr=ctx.stderr.write,
        prompt_input=ctx.prompt_fn,
        use_color=ctx.state.use_color and ctx.is_tty,
        sleep_fn=time.sleep if ctx.is_tty else (lambda _: None),
    )


def cmd_which(args: list[str], ctx: ExecContext) -> int:
    if not args:
        return 1
    rc = 0
    for name in args:
        found = ctx.executor.resolve_in_path(name, ctx)
        if found:
            ctx.stdout.write(found + "\n")
        else:
            ctx.stderr.write(f"which: no {name} in ({ctx.state.env.get('PATH', '')})\n")
            rc = 1
    return rc


def cmd_whereis(args: list[str], ctx: ExecContext) -> int:
    if not args:
        return 1
    for name in args:
        locs = []
        for p in (f"/usr/bin/{name}", f"/bin/{name}", f"/usr/sbin/{name}", f"/etc/{name}"):
            if ctx.kernel.vfs.exists(p):
                locs.append(p)
        ctx.stdout.write(f"{name}:" + (" " + " ".join(locs) if locs else "") + "\n")
    return 0


def cmd_env(args: list[str], ctx: ExecContext) -> int:
    for k in sorted(ctx.state.env):
        ctx.stdout.write(f"{k}={ctx.state.env[k]}\n")
    return 0


def cmd_sleep(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("sleep: missing operand\n")
        return 1
    try:
        secs = float(args[0].rstrip("s"))
        time.sleep(min(secs, 10.0))
    except ValueError:
        ctx.stderr.write(f"sleep: invalid time interval '{args[0]}'\n")
        return 1
    return 0


def cmd_time(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("\nreal\t0m0.000s\nuser\t0m0.000s\nsys\t0m0.000s\n")
        return 0
    t0 = time.perf_counter()
    rc = ctx.executor.run_command_name(args[0], args[1:], ctx)
    dt = time.perf_counter() - t0
    ctx.stderr.write(f"\nreal\t0m{dt:.3f}s\nuser\t0m{dt*0.7:.3f}s\nsys\t0m{dt*0.2:.3f}s\n")
    return rc


def cmd_yes(args: list[str], ctx: ExecContext) -> int:
    text = " ".join(args) if args else "y"
    # In piped/buffered mode emit a finite safe batch so non-streaming StringIO pipes don't OOM
    limit = 1000 if not ctx.is_tty else 200
    for _ in range(limit):
        ctx.stdout.write(text + "\n")
    return 0


def cmd_xargs(args: list[str], ctx: ExecContext) -> int:
    cmd = args if args else ["echo"]
    items = ctx.stdin.read().split()
    if not items:
        return 0
    return ctx.executor.run_command_name(cmd[0], cmd[1:] + items, ctx)


def cmd_bc(args: list[str], ctx: ExecContext) -> int:
    expr = ctx.stdin.read().strip()
    if not expr:
        return 0
    import ast
    import operator

    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](ev(node.left), ev(node.right))
        raise ValueError("invalid expression")

    for line in expr.splitlines():
        line = line.strip()
        if not line or line == "quit":
            continue
        try:
            res = ev(ast.parse(line.replace("^", "**"), mode="eval"))
            ctx.stdout.write(f"{res}\n")
        except Exception:
            ctx.stderr.write("(standard_in) 1: syntax error\n")
    return 0


def cmd_man(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("What manual page do you want?\nFor example, try 'man pacman'.\n")
        return 1
    topic = args[0]
    entry = ctx.kernel.registry.get(topic)
    pkg = ctx.kernel.pacman.repo_mgr.find_command_provider(topic)
    if not entry and not pkg:
        ctx.stderr.write(f"No manual entry for {topic}\n")
        return 16

    summary = entry.summary if entry else (pkg.description if pkg else topic)
    custom_docs = {
        "pacman": (
            "NAME\n       pacman - ArchOS package manager utility\n\n"
            "SYNOPSIS\n       pacman <operation> [options] [targets]\n\n"
            "OPERATIONS\n"
            "       -S     Synchronize packages (install, -Sy refresh, -Su upgrade, -Syu full upgrade, -Ss search, -Si info, -Sc clean cache)\n"
            "       -R     Remove packages (-Rs remove unused deps, -Rns remove deps & configs)\n"
            "       -Q     Query local database (-Qe explicit, -Qs search, -Qi info, -Qdt orphans, -Ql files, -Qo owner)\n"
            "       -U     Install or upgrade from a local package archive\n"
            "       -F     Query the sync file database\n"
        ),
        "ls": (
            "NAME\n       ls - list directory contents\n\n"
            "SYNOPSIS\n       ls [OPTION]... [FILE]...\n\n"
            "OPTIONS\n"
            "       -a     do not ignore entries starting with .\n"
            "       -A     do not list implied . and ..\n"
            "       -l     use a long listing format\n"
            "       -h     with -l, print human readable sizes\n"
            "       -R     list subdirectories recursively\n"
            "       -F     append indicator (one of */=@) to entries\n"
        ),
        "systemctl": (
            "NAME\n       systemctl - Control the systemd system and service manager\n\n"
            "SYNOPSIS\n       systemctl [OPTIONS...] COMMAND [UNIT...]\n\n"
            "COMMANDS\n"
            "       list-units           List loaded service units\n"
            "       status [UNIT]        Show runtime status of one or more units\n"
            "       start UNIT           Start (activate) a service unit\n"
            "       stop UNIT            Stop (deactivate) a service unit\n"
            "       restart UNIT         Restart a service unit\n"
            "       enable UNIT          Enable unit to start on boot\n"
            "       disable UNIT         Disable unit\n"
        ),
    }
    page = custom_docs.get(
        topic,
        f"{topic.upper()}(1)                  ArchOS User Commands                  {topic.upper()}(1)\n\n"
        f"NAME\n       {topic} - {summary}\n\n"
        f"SYNOPSIS\n       {topic} [OPTION]... [ARG]...\n\n"
        f"DESCRIPTION\n       {summary}.\n"
        + (f"\nPACKAGE\n       Provided by {pkg.name} ({pkg.repo}) {pkg.version}\n" if pkg else ""),
    )
    from archos.commands.text import cmd_pager

    pager_ctx = ctx.with_streams(stdin=io.StringIO(page))
    return cmd_pager(["-"], pager_ctx, prog=f"man({topic})")


def cmd_tldr(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("usage: tldr <command>\n")
        return 1
    topic = args[0]
    examples = {
        "pacman": "pacman -Syu            # Update all packages\npacman -Ss <query>     # Search packages\npacman -S <pkg>        # Install package\npacman -Rns <pkg>      # Remove package & unused deps\n",
        "find": "find . -name '*.py'    # Find files by name\nfind /etc -type d      # Find directories\n",
        "grep": "grep -rn 'pattern' .   # Recursive search with line numbers\n",
    }
    ctx.stdout.write(examples.get(topic, f"# {topic}\nSee `man {topic}` for usage.\n"))
    return 0


def cmd_bash(args: list[str], ctx: ExecContext) -> int:
    if "-c" in args:
        idx = args.index("-c")
        if idx + 1 < len(args):
            return ctx.executor.execute_source(args[idx + 1], ctx)
    files = [a for a in args if not a.startswith("-")]
    if files:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        try:
            script = ctx.kernel.vfs.read_file(files[0], cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"bash: {files[0]}: {str(exc).split(': ', 1)[-1]}\n")
            return 127
        old_pos = ctx.state.positional_args
        ctx.state.positional_args = files
        try:
            return ctx.executor.execute_source(script, ctx)
        finally:
            ctx.state.positional_args = old_pos
    return 0


def cmd_python(args: list[str], ctx: ExecContext) -> int:
    if "--version" in args or "-V" in args:
        ctx.stdout.write("Python 3.13.1 (ArchOS simulated runtime)\n")
        return 0
    if "-c" in args:
        idx = args.index("-c")
        code = args[idx + 1] if idx + 1 < len(args) else ""
        return _exec_sandboxed_python(code, ctx)
    files = [a for a in args if not a.startswith("-")]
    if files:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        try:
            code = ctx.kernel.vfs.read_file(files[0], cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"python3: can't open file '{files[0]}': {str(exc).split(': ', 1)[-1]}\n")
            return 2
        return _exec_sandboxed_python(code, ctx)
    ctx.stdout.write("Python 3.13.1 (ArchOS) — use `python -c '...'` or `python script.py`\n")
    return 0


def _exec_sandboxed_python(code: str, ctx: ExecContext) -> int:
    """Execute simple safe Python code with stdout redirected to ArchOS shell stream (no host FS access)."""
    safe_builtins = {
        "print": lambda *a, **kw: ctx.stdout.write(kw.get("sep", " ").join(map(str, a)) + kw.get("end", "\n")),
        "len": len, "range": range, "int": int, "float": float, "str": str,
        "list": list, "dict": dict, "set": set, "tuple": tuple, "bool": bool,
        "sum": sum, "min": min, "max": max, "abs": abs, "round": round,
        "sorted": sorted, "enumerate": enumerate, "zip": zip, "map": map, "filter": filter,
    }
    try:
        exec(code, {"__builtins__": safe_builtins}, {})
        return 0
    except Exception as exc:
        ctx.stderr.write(f"Traceback (ArchOS sandbox): {exc}\n")
        return 1


def cmd_git(args: list[str], ctx: ExecContext) -> int:
    if not args or args[0] in ("--version", "-v"):
        ctx.stdout.write("git version 2.47.1\n")
        return 0
    sub = args[0]
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    vfs = ctx.kernel.vfs
    git_dir = normalize_path(".git", ctx.state.cwd)

    if sub == "init":
        vfs.makedirs(git_dir + "/objects", exist_ok=True, uid=user.uid, gid=user.gid, gids=gids)
        vfs.makedirs(git_dir + "/refs/heads", exist_ok=True, uid=user.uid, gid=user.gid, gids=gids)
        vfs.write_file(git_dir + "/HEAD", "ref: refs/heads/main\n", uid=user.uid, gid=user.gid, gids=gids)
        vfs.write_file(git_dir + "/index.json", json.dumps({"staged": [], "commits": []}), uid=user.uid, gid=user.gid, gids=gids)
        ctx.stdout.write(f"Initialized empty Git repository in {git_dir}/\n")
        return 0

    if not vfs.isdir(git_dir):
        ctx.stderr.write("fatal: not a git repository (or any of the parent directories): .git\n")
        return 128

    idx_path = git_dir + "/index.json"
    state = json.loads(vfs.read_file(idx_path, uid=user.uid, gids=gids)) if vfs.isfile(idx_path) else {"staged": [], "commits": []}

    if sub == "status":
        ctx.stdout.write("On branch main\n")
        if state["staged"]:
            ctx.stdout.write("Changes to be committed:\n")
            for f in state["staged"]:
                ctx.stdout.write(f"\tmodified/new:   {f}\n")
        else:
            ctx.stdout.write("nothing to commit, working tree clean\n" if state["commits"] else "No commits yet\n")
        return 0

    if sub == "add":
        targets = args[1:]
        if "." in targets:
            for p, node in vfs.walk(ctx.state.cwd, uid=user.uid, gids=gids):
                if node.is_file and "/.git/" not in p and p not in state["staged"]:
                    state["staged"].append(p)
        else:
            for t in targets:
                p = normalize_path(t, ctx.state.cwd)
                if vfs.exists(p):
                    if p not in state["staged"]:
                        state["staged"].append(p)
                else:
                    ctx.stderr.write(f"fatal: pathspec '{t}' did not match any files\n")
                    return 128
        vfs.write_file(idx_path, json.dumps(state), uid=user.uid, gid=user.gid, gids=gids)
        return 0

    if sub == "commit":
        msg = "commit"
        if "-m" in args:
            i = args.index("-m")
            if i + 1 < len(args):
                msg = args[i + 1]
        if not state["staged"]:
            ctx.stdout.write("nothing to commit\n")
            return 1
        sha = f"{abs(hash(msg + str(time.time()))) % 10**7:07x}"
        state["commits"].append({"sha": sha, "author": user.username, "msg": msg, "files": list(state["staged"])})
        count = len(state["staged"])
        state["staged"] = []
        vfs.write_file(idx_path, json.dumps(state), uid=user.uid, gid=user.gid, gids=gids)
        ctx.stdout.write(f"[main {sha}] {msg}\n {count} file(s) changed\n")
        return 0

    if sub == "log":
        for c in reversed(state["commits"]):
            ctx.stdout.write(colorize(f"commit {c['sha']}\n", ANSI.YELLOW, enabled=ctx.state.use_color))
            ctx.stdout.write(f"Author: {c['author']} <{c['author']}@archos>\n\n    {c['msg']}\n\n")
        return 0

    ctx.stderr.write(f"git: '{sub}' is not a supported simulated subcommand\n")
    return 1


def cmd_gcc(args: list[str], ctx: ExecContext) -> int:
    if "--version" in args:
        ctx.stdout.write("gcc (GCC) 14.2.1 20240910 (ArchOS)\n")
        return 0
    out_file = "a.out"
    srcs: list[str] = []
    i = 0
    while i < len(args):
        if args[i] == "-o" and i + 1 < len(args):
            out_file = args[i + 1]
            i += 2
        elif not args[i].startswith("-"):
            srcs.append(args[i])
            i += 1
        else:
            i += 1
    if not srcs:
        ctx.stderr.write("gcc: fatal error: no input files\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    prints = []
    import re

    for s in srcs:
        try:
            code = ctx.kernel.vfs.read_file(s, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
        except Exception as exc:
            ctx.stderr.write(f"gcc: error: {s}: {str(exc).split(': ', 1)[-1]}\n")
            return 1
        for m in re.finditer(r'printf\s*\(\s*"([^"]*)"', code):
            prints.append("PRINT:" + m.group(1).replace("\\n", ""))
    stub = "#!/usr/bin/archos-compiled\n" + "\n".join(prints or [f"PRINT:Compiled binary {out_file} executed."]) + "\n"
    ctx.kernel.vfs.write_file(out_file, stub, cwd=ctx.state.cwd, mode=0o755, uid=user.uid, gid=user.gid, gids=gids)
    return 0


def cmd_sqlite3(args: list[str], ctx: ExecContext) -> int:
    sql_cmds = [a for a in args if not a.startswith("-") and not a.endswith(".db")]
    if not sql_cmds:
        sql_cmds = [ctx.stdin.read().strip()]
    conn = sqlite3.connect(":memory:")
    try:
        for stmt in sql_cmds:
            if not stmt:
                continue
            cur = conn.execute(stmt)
            if cur.description:
                for row in cur.fetchall():
                    ctx.stdout.write("|".join(map(str, row)) + "\n")
    except Exception as exc:
        ctx.stderr.write(f"Error: {exc}\n")
        return 1
    finally:
        conn.close()
    return 0


def cmd_gui_stub(name: str, ctx: ExecContext) -> int:
    ctx.stderr.write(
        f"{name}: cannot open display (ArchOS runs as a CLI-only simulated environment without an X11/Wayland display server)\n"
    )
    return 1


def register_utility_commands(registry: CommandRegistry) -> None:
    registry.register("pacman", cmd_pacman, "ArchOS package manager utility", "package")
    registry.register("which", cmd_which, "Locate a command in PATH", "utilities")
    registry.register("whereis", cmd_whereis, "Locate the binary, source, and manual page files for a command", "utilities")
    registry.register("env", cmd_env, "Print exported environment variables", "utilities")
    registry.register("sleep", cmd_sleep, "Delay for a specified amount of time", "utilities")
    registry.register("time", cmd_time, "Time a simple command", "utilities")
    registry.register("yes", cmd_yes, "Output a string repeatedly", "utilities")
    registry.register("xargs", cmd_xargs, "Build and execute command lines from standard input", "utilities")
    registry.register("bc", cmd_bc, "An arbitrary precision calculator language", "utilities")
    registry.register("man", cmd_man, "An interface to the system reference manuals", "utilities")
    registry.register("tldr", cmd_tldr, "Collaborative cheatsheets for console commands", "utilities")
    registry.register("bash", cmd_bash, "GNU Bourne-Again SHell", "utilities")
    registry.register("sh", cmd_bash, "POSIX command interpreter", "utilities")
    registry.register("python", cmd_python, "Python interpreter (sandboxed ArchOS runtime)", "dev")
    registry.register("python3", cmd_python, "Python 3 interpreter (sandboxed ArchOS runtime)", "dev")
    registry.register("git", cmd_git, "The stupid content tracker", "dev")
    registry.register_many(("gcc", "g++", "cc", "clang", "clang++"), cmd_gcc, "C/C++ compiler simulation", "dev")
    registry.register("sqlite3", cmd_sqlite3, "Command line interface for SQLite 3", "database")
    registry.register("reboot", lambda a, c: (_ for _ in ()).throw(ShellExit(0, reboot=True)), "Reboot simulated ArchOS", "system", requires_vfs_binary=False)
    registry.register("shutdown", lambda a, c: (_ for _ in ()).throw(ShellExit(0, shutdown=True)), "Shut down simulated ArchOS", "system", requires_vfs_binary=False)
    registry.register("reset", lambda a, c: (c.kernel.reset_system(), c.stdout.write("ArchOS reset to clean factory state.\n"), 0)[2], "Reset simulated ArchOS to initial state", "system", requires_vfs_binary=False)

    # GUI applications present honest display-server error instead of pretending to launch GUI
    for gui in ("firefox", "chromium", "blender", "obs", "vlc", "gimp", "inkscape", "krita", "libreoffice", "soffice", "alacritty", "kitty"):
        registry.register(gui, lambda a, c, g=gui: cmd_gui_stub(g, c), f"{gui} (requires graphical display)", "applications")
