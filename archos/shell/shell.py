"""Interactive Bash-inspired shell REPL for ArchOS."""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty
from archos.core.exceptions import ShellExit
from archos.shell.builtins import BUILTIN_NAMES
from archos.shell.completion import ShellCompleter
from archos.shell.executor import ExecContext, ShellExecutor, ShellState
from archos.shell.history import HistoryManager

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel


class ArchShell:
    """Interactive shell loop supporting readline, tab completion, history, and scripts."""

    def __init__(self, kernel: ArchOSKernel) -> None:
        self.kernel = kernel
        self.executor = ShellExecutor(kernel)
        self.history = HistoryManager(kernel.vfs)
        self.state = self._create_initial_state()

    def _create_initial_state(self) -> ShellState:
        user = self.kernel.users.current_user
        hostname = self.kernel.config.get_hostname()
        env = {
            "HOME": user.home,
            "USER": user.username,
            "LOGNAME": user.username,
            "SHELL": user.shell,
            "PWD": user.home,
            "OLDPWD": user.home,
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "TERM": os.environ.get("TERM", "xterm-256color"),
            "LANG": "en_US.UTF-8",
            "HOSTNAME": hostname,
            "EDITOR": "nano",
            "PAGER": "less",
        }
        state = ShellState(
            cwd=user.home,
            env=env,
            history=self.history,
            use_color=True,
        )
        # Source ~/.bashrc if present
        bashrc = f"{user.home}/.bashrc"
        if self.kernel.vfs.isfile(bashrc):
            try:
                content = self.kernel.vfs.read_file(bashrc, bypass_perm=True)
                ctx = ExecContext(
                    kernel=self.kernel,
                    state=state,
                    executor=self.executor,
                    interactive=False,
                    is_tty=False,
                )
                self.executor.execute_source(content, ctx)
            except Exception:
                pass
        return state

    def sync_user_env(self, new_cwd: str | None = None) -> None:
        user = self.kernel.users.current_user
        self.state.env["USER"] = user.username
        self.state.env["LOGNAME"] = user.username
        self.state.env["HOME"] = user.home
        self.state.env["SHELL"] = user.shell
        if new_cwd:
            self.state.cwd = new_cwd
            self.state.env["PWD"] = new_cwd

    def get_prompt(self) -> str:
        user = self.kernel.users.current_user
        hostname = self.kernel.config.get_hostname()
        cwd = self.state.cwd
        home = user.home
        if cwd == home:
            disp_cwd = "~"
        elif cwd.startswith(home.rstrip("/") + "/"):
            disp_cwd = "~" + cwd[len(home) :]
        else:
            disp_cwd = cwd

        prompt_char = "#" if user.uid == 0 else "$"
        if self.state.use_color:
            u_col = ANSI.BRIGHT_RED if user.uid == 0 else ANSI.BRIGHT_GREEN
            return (
                f"[{colorize(user.username, u_col, ANSI.BOLD)}"
                f"@{colorize(hostname, ANSI.BRIGHT_CYAN)}"
                f" {colorize(disp_cwd, ANSI.BRIGHT_BLUE, ANSI.BOLD)}]{prompt_char} "
            )
        return f"[{user.username}@{hostname} {disp_cwd}]{prompt_char} "

    def run_command(self, line: str, interactive: bool = False) -> int:
        ctx = ExecContext(
            kernel=self.kernel,
            state=self.state,
            executor=self.executor,
            stdin=sys.stdin,
            stdout=sys.stdout,
            stderr=sys.stderr,
            interactive=interactive,
            prompt_fn=input,
            is_tty=is_interactive_tty(),
        )
        return self.executor.execute_source(line, ctx)

    def _setup_readline(self) -> None:
        try:
            import readline

            completer = ShellCompleter(self.kernel, self.state, BUILTIN_NAMES)
            readline.set_completer(completer.complete)
            readline.set_completer_delims(" \t\n;|&<>()\"'")
            readline.parse_and_bind("tab: complete")
        except Exception:
            pass

    def _needs_continuation(self, buf: str) -> bool:
        """Check if a multiline construct (quotes, if/for/while, trailing backslash) is open."""
        stripped = buf.rstrip()
        if stripped.endswith("\\"):
            return True
        # Quick heuristic for unclosed quotes or compound keywords
        in_sq = False
        in_dq = False
        i = 0
        while i < len(buf):
            c = buf[i]
            if c == "\\" and not in_sq:
                i += 2
                continue
            if c == "'" and not in_dq:
                in_sq = not in_sq
            elif c == '"' and not in_sq:
                in_dq = not in_dq
            i += 1
        if in_sq or in_dq:
            return True

        # Check compound block balance
        try:
            from archos.shell.lexer import TokenType, tokenize

            toks = tokenize(buf)
            depth = 0
            for t in toks:
                if t.kind == TokenType.WORD and all(p.quoted == "" for p in t.parts):
                    if t.value in ("if", "for", "while", "until", "{"):
                        depth += 1
                    elif t.value in ("fi", "done", "}"):
                        depth -= 1
            return depth > 0
        except Exception:
            return False

    def run_repl(self) -> str:
        """Run interactive shell loop. Returns 'exit', 'shutdown', or 'reboot'."""
        self._setup_readline()
        buffer = ""

        while True:
            try:
                prompt = "> " if buffer else self.get_prompt()
                line = input(prompt)
            except KeyboardInterrupt:
                sys.stdout.write("^C\n")
                sys.stdout.flush()
                buffer = ""
                self.state.last_status = 130
                continue
            except EOFError:
                sys.stdout.write("\nlogout\n")
                sys.stdout.flush()
                return "exit"

            if buffer:
                if buffer.rstrip().endswith("\\"):
                    buffer = buffer.rstrip()[:-1] + line
                else:
                    buffer += "\n" + line
            else:
                buffer = line

            if not buffer.strip():
                buffer = ""
                continue

            if self._needs_continuation(buffer):
                continue

            cmd_text = buffer
            buffer = ""

            user = self.kernel.users.current_user
            self.history.add(cmd_text, user.home, user.uid, user.gid)

            try:
                self.run_command(cmd_text, interactive=True)
            except KeyboardInterrupt:
                sys.stdout.write("\n^C\n")
                self.state.last_status = 130
            except ShellExit as exc:
                if exc.reboot:
                    return "reboot"
                if exc.shutdown:
                    return "shutdown"
                return "exit"
