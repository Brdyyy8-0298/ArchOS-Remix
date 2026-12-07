"""User, group, privilege escalation, and permission commands."""

from __future__ import annotations

import getpass
from typing import TYPE_CHECKING

from archos.core.ansi import is_interactive_tty
from archos.core.exceptions import ShellExit
from archos.filesystem.paths import normalize_path

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


def _prompt_password(prompt: str, ctx: ExecContext) -> str:
    if ctx.is_tty and is_interactive_tty():
        try:
            return getpass.getpass(prompt)
        except Exception:
            pass
    return ctx.prompt_fn(prompt)


def cmd_sudo(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("usage: sudo [-u user] [-i|-s] <command> [args...]\n")
        return 1

    target_user = "root"
    login_shell = False
    open_shell = False
    idx = 0
    while idx < len(args) and args[idx].startswith("-"):
        opt = args[idx]
        if opt == "-u" and idx + 1 < len(args):
            target_user = args[idx + 1]
            idx += 2
        elif opt in ("-i", "--login"):
            login_shell = True
            open_shell = True
            idx += 1
        elif opt in ("-s", "--shell"):
            open_shell = True
            idx += 1
        elif opt == "-k":
            return 0
        elif opt == "--":
            idx += 1
            break
        else:
            break

    cmd_args = args[idx:]
    if not cmd_args and not open_shell:
        ctx.stderr.write("usage: sudo [-u user] <command>\n")
        return 1

    cur = ctx.kernel.users.current_user
    allowed, needs_pw = ctx.kernel.users.check_sudo(cur.username)
    if not allowed:
        ctx.stderr.write(f"{cur.username} is not in the sudoers file. This incident will be reported.\n")
        return 1

    if needs_pw and cur.uid != 0:
        for attempt in range(3):
            pw = _prompt_password(f"[sudo] password for {cur.username}: ", ctx)
            if ctx.kernel.users.verify_password(cur.username, pw):
                break
            ctx.stderr.write("Sorry, try again.\n")
        else:
            ctx.stderr.write("sudo: 3 incorrect password attempts\n")
            return 1

    target_acct = ctx.kernel.users.get_user(target_user)
    if not target_acct:
        ctx.stderr.write(f"sudo: unknown user: {target_user}\n")
        return 1

    prev_username = ctx.kernel.users.current_username
    prev_env = dict(ctx.state.env)
    prev_cwd = ctx.state.cwd

    ctx.kernel.users.current_username = target_acct.username
    ctx.state.env["USER"] = target_acct.username
    ctx.state.env["LOGNAME"] = target_acct.username
    ctx.state.env["HOME"] = target_acct.home
    if login_shell:
        ctx.state.cwd = target_acct.home
        ctx.state.env["PWD"] = target_acct.home

    try:
        if open_shell and not cmd_args:
            # Interactive elevated shell
            sub_shell = ctx.kernel.shell
            old_cwd = sub_shell.state.cwd
            sub_shell.sync_user_env(target_acct.home if login_shell else None)
            try:
                sub_shell.run_repl()
            except ShellExit:
                pass
            finally:
                ctx.kernel.users.current_username = prev_username
                sub_shell.sync_user_env(old_cwd)
            return 0
        return ctx.executor.run_command_name(cmd_args[0], cmd_args[1:], ctx)
    finally:
        ctx.kernel.users.current_username = prev_username
        ctx.state.env.update(prev_env)
        ctx.state.cwd = prev_cwd


def cmd_su(args: list[str], ctx: ExecContext) -> int:
    login = False
    target = "root"
    cmd_to_run: str | None = None

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-", "-l", "--login"):
            login = True
        elif a == "-c" and i + 1 < len(args):
            cmd_to_run = args[i + 1]
            i += 1
        elif not a.startswith("-"):
            target = a
        i += 1

    acct = ctx.kernel.users.get_user(target)
    if not acct:
        ctx.stderr.write(f"su: user {target} does not exist or the user entry does not exist\n")
        return 1

    cur = ctx.kernel.users.current_user
    if cur.uid != 0:
        pw = _prompt_password("Password: ", ctx)
        if not ctx.kernel.users.verify_password(acct.username, pw):
            ctx.stderr.write("su: Authentication failure\n")
            return 1

    if cmd_to_run is not None:
        prev = ctx.kernel.users.current_username
        ctx.kernel.users.current_username = acct.username
        ctx.state.env["USER"] = acct.username
        ctx.state.env["HOME"] = acct.home
        try:
            return ctx.executor.execute_source(cmd_to_run, ctx)
        finally:
            ctx.kernel.users.current_username = prev
            old_acct = ctx.kernel.users.current_user
            ctx.state.env["USER"] = old_acct.username
            ctx.state.env["HOME"] = old_acct.home

    ctx.kernel.users.current_username = acct.username
    ctx.state.env["USER"] = acct.username
    ctx.state.env["LOGNAME"] = acct.username
    ctx.state.env["HOME"] = acct.home
    ctx.state.env["SHELL"] = acct.shell
    if login:
        ctx.state.cwd = acct.home
        ctx.state.env["PWD"] = acct.home
    return 0


def cmd_passwd(args: list[str], ctx: ExecContext) -> int:
    cur = ctx.kernel.users.current_user
    target = args[0] if args and not args[0].startswith("-") else cur.username
    if target != cur.username and cur.uid != 0:
        ctx.stderr.write("passwd: You may not view or modify password information for " + target + ".\n")
        return 1
    if not ctx.kernel.users.get_user(target):
        ctx.stderr.write(f"passwd: user '{target}' does not exist\n")
        return 1

    if cur.uid != 0:
        old_pw = _prompt_password("Current password: ", ctx)
        if not ctx.kernel.users.verify_password(target, old_pw):
            ctx.stderr.write("passwd: Authentication token manipulation error\n")
            return 1

    pw1 = _prompt_password("New password: ", ctx)
    pw2 = _prompt_password("Retype new password: ", ctx)
    if pw1 != pw2:
        ctx.stderr.write("Sorry, passwords do not match.\n")
        return 1
    ctx.kernel.users.set_password(target, pw1)
    ctx.stdout.write("passwd: password updated successfully\n")
    return 0


def cmd_useradd(args: list[str], ctx: ExecContext) -> int:
    if ctx.kernel.users.current_user.uid != 0:
        ctx.stderr.write("useradd: Permission denied (must be root).\n")
        return 1
    create_home = False
    home_dir = None
    shell = "/bin/bash"
    uid = None
    gid = None
    extra_groups: list[str] = []
    username = None

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-m", "--create-home"):
            create_home = True
        elif a in ("-d", "--home-dir") and i + 1 < len(args):
            home_dir = args[i + 1]
            i += 1
        elif a in ("-s", "--shell") and i + 1 < len(args):
            shell = args[i + 1]
            i += 1
        elif a in ("-u", "--uid") and i + 1 < len(args):
            uid = int(args[i + 1])
            i += 1
        elif a in ("-g", "--gid") and i + 1 < len(args):
            g_arg = args[i + 1]
            if g_arg.isdigit():
                gid = int(g_arg)
            else:
                grp = ctx.kernel.users.get_group(g_arg)
                if not grp:
                    ctx.stderr.write(f"useradd: group '{g_arg}' does not exist\n")
                    return 6
                gid = grp.gid
            i += 1
        elif a in ("-G", "--groups") and i + 1 < len(args):
            extra_groups = [g.strip() for g in args[i + 1].split(",") if g.strip()]
            i += 1
        elif not a.startswith("-"):
            username = a
        i += 1

    if not username:
        ctx.stderr.write("useradd: missing username\n")
        return 2
    try:
        ctx.kernel.users.add_user(
            username,
            uid=uid,
            gid=gid,
            home=home_dir,
            shell=shell,
            create_home=create_home,
            extra_groups=extra_groups,
        )
    except Exception as exc:
        ctx.stderr.write(f"{exc}\n")
        return 1
    return 0


def cmd_userdel(args: list[str], ctx: ExecContext) -> int:
    if ctx.kernel.users.current_user.uid != 0:
        ctx.stderr.write("userdel: Permission denied (must be root).\n")
        return 1
    rm_home = "-r" in args or "--remove" in args
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        ctx.stderr.write("userdel: missing username\n")
        return 2
    try:
        ctx.kernel.users.delete_user(targets[0], remove_home=rm_home)
    except Exception as exc:
        ctx.stderr.write(f"{exc}\n")
        return 1
    return 0


def cmd_usermod(args: list[str], ctx: ExecContext) -> int:
    if ctx.kernel.users.current_user.uid != 0:
        ctx.stderr.write("usermod: Permission denied (must be root).\n")
        return 1
    append = "-a" in args or "-aG" in args
    new_home = None
    new_shell = None
    new_login = None
    groups: list[str] | None = None
    username = None

    i = 0
    while i < len(args):
        a = args[i]
        if a == "-aG" and i + 1 < len(args):
            append = True
            groups = [g.strip() for g in args[i + 1].split(",") if g.strip()]
            i += 1
        elif a == "-G" and i + 1 < len(args):
            groups = [g.strip() for g in args[i + 1].split(",") if g.strip()]
            i += 1
        elif a == "-d" and i + 1 < len(args):
            new_home = args[i + 1]
            i += 1
        elif a == "-s" and i + 1 < len(args):
            new_shell = args[i + 1]
            i += 1
        elif a == "-l" and i + 1 < len(args):
            new_login = args[i + 1]
            i += 1
        elif a == "-a":
            append = True
        elif not a.startswith("-"):
            username = a
        i += 1

    if not username:
        ctx.stderr.write("usermod: missing username\n")
        return 2
    try:
        ctx.kernel.users.modify_user(
            username,
            new_home=new_home,
            new_shell=new_shell,
            add_groups=groups,
            append_groups=append,
            new_login=new_login,
        )
    except Exception as exc:
        ctx.stderr.write(f"{exc}\n")
        return 1
    return 0


def cmd_groupadd(args: list[str], ctx: ExecContext) -> int:
    if ctx.kernel.users.current_user.uid != 0:
        ctx.stderr.write("groupadd: Permission denied (must be root).\n")
        return 1
    gid = None
    name = None
    i = 0
    while i < len(args):
        if args[i] == "-g" and i + 1 < len(args):
            gid = int(args[i + 1])
            i += 1
        elif not args[i].startswith("-"):
            name = args[i]
        i += 1
    if not name:
        ctx.stderr.write("groupadd: missing group name\n")
        return 2
    try:
        ctx.kernel.users.add_group(name, gid=gid)
    except Exception as exc:
        ctx.stderr.write(f"{exc}\n")
        return 1
    return 0


def cmd_groups(args: list[str], ctx: ExecContext) -> int:
    targets = args if args else [ctx.kernel.users.current_username]
    rc = 0
    for t in targets:
        if not ctx.kernel.users.get_user(t):
            ctx.stderr.write(f"groups: '{t}': no such user\n")
            rc = 1
            continue
        grps = [g.name for g in ctx.kernel.users.get_user_groups(t)]
        if args:
            ctx.stdout.write(f"{t} : {' '.join(grps)}\n")
        else:
            ctx.stdout.write(" ".join(grps) + "\n")
    return rc


def cmd_chmod(args: list[str], ctx: ExecContext) -> int:
    recursive = False
    mode_spec = None
    targets: list[str] = []
    for a in args:
        if a in ("-R", "--recursive"):
            recursive = True
        elif mode_spec is None:
            mode_spec = a
        else:
            targets.append(a)
    if not mode_spec or not targets:
        ctx.stderr.write("chmod: missing operand\n")
        return 1
    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            ctx.kernel.vfs.chmod(t, mode_spec, cwd=ctx.state.cwd, uid=user.uid, gids=gids, recursive=recursive)
        except Exception as exc:
            ctx.stderr.write(f"chmod: changing permissions of '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_chown(args: list[str], ctx: ExecContext) -> int:
    recursive = False
    spec = None
    targets: list[str] = []
    for a in args:
        if a in ("-R", "--recursive"):
            recursive = True
        elif spec is None:
            spec = a
        else:
            targets.append(a)
    if not spec or not targets:
        ctx.stderr.write("chown: missing operand\n")
        return 1

    owner_part, _, group_part = spec.partition(":")
    new_uid = None
    new_gid = None
    if owner_part:
        if owner_part.isdigit():
            new_uid = int(owner_part)
        else:
            u = ctx.kernel.users.get_user(owner_part)
            if not u:
                ctx.stderr.write(f"chown: invalid user: '{spec}'\n")
                return 1
            new_uid = u.uid
    if group_part:
        if group_part.isdigit():
            new_gid = int(group_part)
        else:
            g = ctx.kernel.users.get_group(group_part)
            if not g:
                ctx.stderr.write(f"chown: invalid group: '{spec}'\n")
                return 1
            new_gid = g.gid

    user = ctx.kernel.users.current_user
    gids = ctx.kernel.users.get_user_gids(user.username)
    rc = 0
    for t in targets:
        try:
            ctx.kernel.vfs.chown(
                t, new_uid, new_gid, cwd=ctx.state.cwd, uid=user.uid, gids=gids, recursive=recursive
            )
        except Exception as exc:
            ctx.stderr.write(f"chown: changing ownership of '{t}': {str(exc).split(': ', 1)[-1]}\n")
            rc = 1
    return rc


def cmd_chgrp(args: list[str], ctx: ExecContext) -> int:
    recursive = "-R" in args
    pos = [a for a in args if a != "-R"]
    if len(pos) < 2:
        ctx.stderr.write("chgrp: missing operand\n")
        return 1
    return cmd_chown((["-R"] if recursive else []) + [f":{pos[0]}"] + pos[1:], ctx)


def register_user_commands(registry: CommandRegistry) -> None:
    registry.register("sudo", cmd_sudo, "Execute a command as another user", "users")
    registry.register("su", cmd_su, "Run a command with substitute user and group ID", "users")
    registry.register("passwd", cmd_passwd, "Change user password", "users")
    registry.register("useradd", cmd_useradd, "Create a new user", "users")
    registry.register("userdel", cmd_userdel, "Delete a user account", "users")
    registry.register("usermod", cmd_usermod, "Modify a user account", "users")
    registry.register("groupadd", cmd_groupadd, "Create a new group", "users")
    registry.register("groups", cmd_groups, "Print the groups a user is in", "users")
    registry.register("chmod", cmd_chmod, "Change file mode bits", "users")
    registry.register("chown", cmd_chown, "Change file owner and group", "users")
    registry.register("chgrp", cmd_chgrp, "Change group ownership", "users")
