"""AST interpreter executing pipelines, redirections, scripts, and registered commands."""

from __future__ import annotations

import copy
import io
import os
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, TextIO

from archos.core.exceptions import (
    ArchOSError,
    PermissionDeniedError,
    ShellBreak,
    ShellContinue,
    ShellExit,
    ShellReturn,
    ShellSyntaxError,
)
from archos.filesystem.paths import normalize_path
from archos.filesystem.permissions import R_OK, W_OK, X_OK, check_access
from archos.shell.builtins import BUILTIN_NAMES, run_builtin
from archos.shell.expander import expand_string, expand_word
from archos.shell.history import HistoryManager
from archos.shell.parser import (
    ASTNode,
    BraceGroupNode,
    ForNode,
    FunctionDefNode,
    IfNode,
    ListNode,
    Pipeline,
    Redirection,
    SimpleCommand,
    SubshellNode,
    WhileNode,
    parse_script,
)

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel


@dataclass
class ShellState:
    cwd: str
    env: dict[str, str]
    history: HistoryManager
    aliases: dict[str, str] = field(default_factory=dict)
    functions: dict[str, ASTNode] = field(default_factory=dict)
    exported_vars: set[str] = field(default_factory=set)
    last_status: int = 0
    positional_args: list[str] = field(default_factory=lambda: ["bash"])
    use_color: bool = True

    def clone_for_subshell(self) -> ShellState:
        return ShellState(
            cwd=self.cwd,
            env=dict(self.env),
            history=self.history,
            aliases=dict(self.aliases),
            functions=copy.copy(self.functions),
            exported_vars=set(self.exported_vars),
            last_status=self.last_status,
            positional_args=list(self.positional_args),
            use_color=self.use_color,
        )


@dataclass
class ExecContext:
    kernel: ArchOSKernel
    state: ShellState
    executor: ShellExecutor
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    stdout: TextIO = field(default_factory=lambda: sys.stdout)
    stderr: TextIO = field(default_factory=lambda: sys.stderr)
    interactive: bool = True
    prompt_fn: Callable[[str], str] = input
    is_tty: bool = True

    def with_streams(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        is_tty: bool | None = None,
    ) -> ExecContext:
        return ExecContext(
            kernel=self.kernel,
            state=self.state,
            executor=self.executor,
            stdin=stdin if stdin is not None else self.stdin,
            stdout=stdout if stdout is not None else self.stdout,
            stderr=stderr if stderr is not None else self.stderr,
            interactive=self.interactive,
            prompt_fn=self.prompt_fn,
            is_tty=self.is_tty if is_tty is None else is_tty,
        )


class ShellExecutor:
    """Executes parsed Bash-like AST nodes against the ArchOS kernel and VFS."""

    def __init__(self, kernel: ArchOSKernel) -> None:
        self.kernel = kernel

    def execute_source(self, source: str, ctx: ExecContext) -> int:
        try:
            ast_node = parse_script(source)
        except ShellSyntaxError as exc:
            ctx.stderr.write(f"bash: {exc}\n")
            ctx.state.last_status = 2
            return 2

        if ast_node is None:
            return ctx.state.last_status

        return self.execute_node(ast_node, ctx)

    def execute_node(self, node: ASTNode, ctx: ExecContext) -> int:
        if isinstance(node, SimpleCommand):
            code = self._exec_simple(node, ctx)
        elif isinstance(node, Pipeline):
            code = self._exec_pipeline(node, ctx)
        elif isinstance(node, ListNode):
            code = self._exec_list(node, ctx)
        elif isinstance(node, SubshellNode):
            code = self._exec_subshell(node, ctx)
        elif isinstance(node, BraceGroupNode):
            code = self._exec_with_redirs(node.redirections, ctx, lambda c: self.execute_node(node.body, c))
        elif isinstance(node, IfNode):
            code = self._exec_with_redirs(node.redirections, ctx, lambda c: self._exec_if(node, c))
        elif isinstance(node, ForNode):
            code = self._exec_with_redirs(node.redirections, ctx, lambda c: self._exec_for(node, c))
        elif isinstance(node, WhileNode):
            code = self._exec_with_redirs(node.redirections, ctx, lambda c: self._exec_while(node, c))
        elif isinstance(node, FunctionDefNode):
            ctx.state.functions[node.name] = node.body
            code = 0
        else:
            code = 1

        ctx.state.last_status = code
        return code

    def _exec_list(self, node: ListNode, ctx: ExecContext) -> int:
        code = self.execute_node(node.first, ctx)
        for op, nxt in node.rest:
            if op == "&&":
                if code == 0:
                    code = self.execute_node(nxt, ctx)
            elif op == "||":
                if code != 0:
                    code = self.execute_node(nxt, ctx)
            else:
                code = self.execute_node(nxt, ctx)
        return code

    def _exec_pipeline(self, node: Pipeline, ctx: ExecContext) -> int:
        prev_in = ctx.stdin
        last_code = 0
        for idx, stage in enumerate(node.commands):
            is_last = idx == len(node.commands) - 1
            out_buf = None if is_last else io.StringIO()
            stage_ctx = ctx.with_streams(
                stdin=prev_in,
                stdout=ctx.stdout if is_last else out_buf,
                is_tty=ctx.is_tty if is_last else False,
            )
            last_code = self.execute_node(stage, stage_ctx)
            if not is_last and out_buf is not None:
                prev_in = io.StringIO(out_buf.getvalue())
        return last_code

    def _exec_subshell(self, node: SubshellNode, ctx: ExecContext) -> int:
        sub_state = ctx.state.clone_for_subshell()
        sub_ctx = ExecContext(
            kernel=ctx.kernel,
            state=sub_state,
            executor=self,
            stdin=ctx.stdin,
            stdout=ctx.stdout,
            stderr=ctx.stderr,
            interactive=ctx.interactive,
            prompt_fn=ctx.prompt_fn,
            is_tty=ctx.is_tty,
        )
        try:
            return self._exec_with_redirs(node.redirections, sub_ctx, lambda c: self.execute_node(node.body, c))
        except ShellExit as exc:
            return exc.code

    def _exec_if(self, node: IfNode, ctx: ExecContext) -> int:
        for cond, body in node.branches:
            if self.execute_node(cond, ctx) == 0:
                return self.execute_node(body, ctx)
        if node.else_body is not None:
            return self.execute_node(node.else_body, ctx)
        return 0

    def _exec_for(self, node: ForNode, ctx: ExecContext) -> int:
        items: list[str] = []
        for word_parts in node.items:
            items.extend(self._expand(word_parts, ctx, allow_glob=True))
        code = 0
        for item in items:
            ctx.state.env[node.var_name] = item
            try:
                code = self.execute_node(node.body, ctx)
            except ShellContinue as c:
                if c.levels > 1:
                    raise ShellContinue(c.levels - 1)
                continue
            except ShellBreak as b:
                if b.levels > 1:
                    raise ShellBreak(b.levels - 1)
                break
        return code

    def _exec_while(self, node: WhileNode, ctx: ExecContext) -> int:
        code = 0
        iterations = 0
        max_iter = 10000
        while iterations < max_iter:
            iterations += 1
            cond_rc = self.execute_node(node.condition, ctx)
            should_run = (cond_rc != 0) if node.until else (cond_rc == 0)
            if not should_run:
                break
            try:
                code = self.execute_node(node.body, ctx)
            except ShellContinue as c:
                if c.levels > 1:
                    raise ShellContinue(c.levels - 1)
                continue
            except ShellBreak as b:
                if b.levels > 1:
                    raise ShellBreak(b.levels - 1)
                break
        return code

    def _run_subst(self, cmd_str: str, ctx: ExecContext) -> str:
        buf = io.StringIO()
        sub_state = ctx.state.clone_for_subshell()
        sub_ctx = ExecContext(
            kernel=ctx.kernel,
            state=sub_state,
            executor=self,
            stdin=io.StringIO(""),
            stdout=buf,
            stderr=ctx.stderr,
            interactive=False,
            prompt_fn=ctx.prompt_fn,
            is_tty=False,
        )
        try:
            self.execute_source(cmd_str, sub_ctx)
        except ShellExit:
            pass
        return buf.getvalue().rstrip("\n")

    def _expand(self, parts, ctx: ExecContext, allow_glob: bool = True) -> list[str]:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        return expand_word(
            parts,
            vfs=ctx.kernel.vfs,
            cwd=ctx.state.cwd,
            uid=user.uid,
            gids=gids,
            env=ctx.state.env,
            last_status=ctx.state.last_status,
            shell_pid=ctx.kernel.processes.shell_pid,
            positional_args=ctx.state.positional_args,
            run_subst=lambda s: self._run_subst(s, ctx),
            user_home_lookup=lambda u: acct.home if (acct := ctx.kernel.users.get_user(u)) else None,
            allow_glob=allow_glob,
        )

    def _exec_with_redirs(
        self,
        redirs: list[Redirection],
        ctx: ExecContext,
        fn: Callable[[ExecContext], int],
    ) -> int:
        if not redirs:
            return fn(ctx)

        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        vfs = ctx.kernel.vfs

        new_in = ctx.stdin
        new_out = ctx.stdout
        new_err = ctx.stderr
        is_tty = ctx.is_tty

        pending_writes: list[tuple[str, io.StringIO, bool]] = []  # (path, buf, append)

        for r in redirs:
            if r.op == "2>&1":
                new_err = new_out
                continue
            targets = self._expand(r.target_parts, ctx, allow_glob=False)
            target_path = targets[0]
            if r.op == "<":
                try:
                    content = vfs.read_file(target_path, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
                    new_in = io.StringIO(content)
                except Exception as exc:
                    ctx.stderr.write(f"bash: {target_path}: {str(exc).split(': ', 1)[-1]}\n")
                    return 1
            elif r.op in (">", ">>"):
                # Pre-validate write access before executing command
                if not self._can_write_redir(target_path, ctx):
                    return 1
                buf = io.StringIO()
                new_out = buf
                is_tty = False
                pending_writes.append((target_path, buf, r.op == ">>"))
            elif r.op in ("2>", "2>>"):
                if not self._can_write_redir(target_path, ctx):
                    return 1
                buf = io.StringIO()
                new_err = buf
                pending_writes.append((target_path, buf, r.op == "2>>"))
            elif r.op == "&>":
                if not self._can_write_redir(target_path, ctx):
                    return 1
                buf = io.StringIO()
                new_out = buf
                new_err = buf
                is_tty = False
                pending_writes.append((target_path, buf, False))

        redir_ctx = ctx.with_streams(stdin=new_in, stdout=new_out, stderr=new_err, is_tty=is_tty)
        rc = fn(redir_ctx)

        for target_path, buf, append in pending_writes:
            try:
                vfs.write_file(
                    target_path,
                    buf.getvalue(),
                    cwd=ctx.state.cwd,
                    mode=0o644,
                    uid=user.uid,
                    gid=user.gid,
                    gids=gids,
                    append=append,
                )
            except Exception as exc:
                ctx.stderr.write(f"bash: {target_path}: {exc}\n")
                return 1
        return rc

    def _can_write_redir(self, target_path: str, ctx: ExecContext) -> bool:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        vfs = ctx.kernel.vfs
        try:
            if vfs.exists(target_path, cwd=ctx.state.cwd):
                node = vfs.stat(target_path, cwd=ctx.state.cwd, uid=user.uid, gids=gids)
                if node.is_dir:
                    ctx.stderr.write(f"bash: {target_path}: Is a directory\n")
                    return False
                if not check_access(node, user.uid, gids, W_OK):
                    ctx.stderr.write(f"bash: {target_path}: Permission denied\n")
                    return False
            else:
                from archos.filesystem.paths import dirname

                parent = vfs.stat(dirname(normalize_path(target_path, ctx.state.cwd)), uid=user.uid, gids=gids)
                if not check_access(parent, user.uid, gids, W_OK | X_OK):
                    ctx.stderr.write(f"bash: {target_path}: Permission denied\n")
                    return False
            return True
        except Exception as exc:
            ctx.stderr.write(f"bash: {target_path}: {str(exc).split(': ', 1)[-1]}\n")
            return False

    def _exec_simple(self, cmd: SimpleCommand, ctx: ExecContext) -> int:
        # Handle pure variable assignments (no command words)
        if not cmd.words:
            for var_name, val_parts in cmd.assignments:
                expanded_vals = self._expand(val_parts, ctx, allow_glob=False)
                ctx.state.env[var_name] = expanded_vals[0]
            return 0

        # Expand command words
        argv: list[str] = []
        for idx, word_parts in enumerate(cmd.words):
            expanded = self._expand(word_parts, ctx, allow_glob=True)
            argv.extend(expanded)

        if not argv or not argv[0]:
            return 0

        # Alias expansion (only if first word was unquoted and not recursive)
        cmd_name = argv[0]
        if cmd.words[0] and all(p.quoted == "" for p in cmd.words[0]) and cmd_name in ctx.state.aliases:
            alias_val = ctx.state.aliases[cmd_name]
            from archos.shell.lexer import tokenize

            alias_words = [t.value for t in tokenize(alias_val) if t.kind.value == "WORD"]
            if alias_words:
                argv = alias_words + argv[1:]
                cmd_name = argv[0]

        # Temporary inline env assignments for command invocation
        saved_env: dict[str, str | None] = {}
        for var_name, val_parts in cmd.assignments:
            saved_env[var_name] = ctx.state.env.get(var_name)
            ctx.state.env[var_name] = self._expand(val_parts, ctx, allow_glob=False)[0]

        try:
            return self._exec_with_redirs(
                cmd.redirections,
                ctx,
                lambda c: self.run_command_name(cmd_name, argv[1:], c),
            )
        finally:
            for var_name, old_val in saved_env.items():
                if old_val is None:
                    ctx.state.env.pop(var_name, None)
                else:
                    ctx.state.env[var_name] = old_val

    def resolve_in_path(self, name: str, ctx: ExecContext) -> str | None:
        """Resolve a command name via $PATH in the VFS."""
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        vfs = ctx.kernel.vfs
        if "/" in name:
            norm = normalize_path(name, ctx.state.cwd)
            if vfs.isfile(norm):
                return norm
            return None
        for directory in ctx.state.env.get("PATH", "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin").split(":"):
            if not directory:
                continue
            cand = normalize_path(name, directory)
            if vfs.isfile(cand):
                try:
                    node = vfs.stat(cand, uid=user.uid, gids=gids)
                    if check_access(node, user.uid, gids, X_OK):
                        return cand
                except Exception:
                    pass
        return None

    def run_command_name(
        self,
        name: str,
        args: list[str],
        ctx: ExecContext,
        bypass_functions: bool = False,
    ) -> int:
        # 1. Functions
        if not bypass_functions and name in ctx.state.functions:
            fn_body = ctx.state.functions[name]
            old_pos = ctx.state.positional_args
            ctx.state.positional_args = [name] + args
            try:
                return self.execute_node(fn_body, ctx)
            except ShellReturn as ret:
                return ret.code
            finally:
                ctx.state.positional_args = old_pos

        # 2. Shell Builtins
        if name in BUILTIN_NAMES:
            return run_builtin(name, args, ctx)

        # 3. Direct path execution (./script.sh, /usr/bin/foo)
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        vfs = ctx.kernel.vfs

        if "/" in name:
            abs_path = normalize_path(name, ctx.state.cwd)
            if not vfs.exists(abs_path):
                ctx.stderr.write(f"bash: {name}: No such file or directory\n")
                return 127
            node = vfs.stat(abs_path, uid=user.uid, gids=gids)
            if node.is_dir:
                ctx.stderr.write(f"bash: {name}: Is a directory\n")
                return 126
            if not check_access(node, user.uid, gids, X_OK):
                ctx.stderr.write(f"bash: {name}: Permission denied\n")
                return 126
            return self._execute_vfs_binary_or_script(abs_path, args, ctx)

        # 4. PATH lookup in VFS
        resolved_path = self.resolve_in_path(name, ctx)
        if resolved_path:
            return self._execute_vfs_binary_or_script(resolved_path, args, ctx, invoked_name=name)

        # 5. Built-in non-VFS fallback commands (e.g., if coreutils wasn't removed, handled above)
        entry = ctx.kernel.registry.get(name)
        if entry and not entry.requires_vfs_binary:
            return entry.handler(args, ctx)

        # 6. Check if command belongs to an uninstalled package in repository
        ctx.stderr.write(f"bash: {name}: command not found\n")
        provider = ctx.kernel.pacman.repo_mgr.find_command_provider(name)
        if provider and not ctx.kernel.pacman.db.is_installed(provider.name):
            ctx.stderr.write(
                f"archos: '{name}' is provided by package '{provider.name}' ({provider.repo}). "
                f"Install with: sudo pacman -S {provider.name}\n"
            )
        return 127

    def _execute_vfs_binary_or_script(
        self,
        vfs_path: str,
        args: list[str],
        ctx: ExecContext,
        invoked_name: str | None = None,
    ) -> int:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        content = ctx.kernel.vfs.read_file(vfs_path, uid=user.uid, gids=gids)

        # Package-installed simulated binary stub
        if content.startswith("#!/usr/bin/archos-exec"):
            cmd_name = invoked_name or vfs_path.rsplit("/", 1)[-1]
            # Parse `# command=xyz` if present
            for line in content.splitlines()[:3]:
                if "command=" in line:
                    for part in line.split():
                        if part.startswith("command="):
                            cmd_name = part.split("=", 1)[1]
            entry = ctx.kernel.registry.get(cmd_name)
            if entry:
                pid = ctx.kernel.processes.spawn(
                    user.username, cmd_name, f"{cmd_name} {' '.join(args)}".strip()
                )
                try:
                    return entry.handler(args, ctx)
                except ArchOSError as exc:
                    ctx.stderr.write(f"{cmd_name}: {exc}\n")
                    return exc.exit_code
                finally:
                    ctx.kernel.processes.terminate(pid)
            ctx.stderr.write(f"{cmd_name}: binary present in {vfs_path}, no simulation handler attached\n")
            return 0

        # Compiled C/C++ simulated executable from gcc/clang
        if content.startswith("#!/usr/bin/archos-compiled"):
            output = ""
            for line in content.splitlines()[1:]:
                if line.startswith("PRINT:"):
                    output += line[6:] + "\n"
            ctx.stdout.write(output)
            return 0

        # Shell script in VFS
        old_pos = ctx.state.positional_args
        ctx.state.positional_args = [vfs_path] + args
        try:
            return self.execute_source(content, ctx)
        finally:
            ctx.state.positional_args = old_pos
