"""Tab completion for commands, VFS paths, and Pacman package names."""

from __future__ import annotations

from typing import TYPE_CHECKING

from archos.filesystem.paths import dirname, expand_tilde, normalize_path

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel
    from archos.shell.executor import ShellState


class ShellCompleter:
    """Readline-compatible tab completer for ArchOS."""

    def __init__(self, kernel: ArchOSKernel, state: ShellState, builtins: set[str]) -> None:
        self.kernel = kernel
        self.state = state
        self.builtins = builtins
        self._matches: list[str] = []

    def complete(self, text: str, state_idx: int) -> str | None:
        if state_idx == 0:
            self._matches = self._compute_matches(text)
        if state_idx < len(self._matches):
            return self._matches[state_idx]
        return None

    def _compute_matches(
        self,
        text: str,
        line: str | None = None,
        begidx: int | None = None,
    ) -> list[str]:
        if line is None or begidx is None:
            try:
                import readline

                line = readline.get_line_buffer()
                begidx = readline.get_begidx()
            except Exception:
                line = text
                begidx = 0

        prefix_line = line[:begidx].lstrip()

        # Environment variable completion ($VAR or ${VAR)
        if text.startswith("${"):
            var_prefix = text[2:]
            return sorted(
                f"${{{k}}}" for k in self.state.env.keys() if k.startswith(var_prefix)
            )
        if text.startswith("$") and "/" not in text:
            var_prefix = text[1:]
            return sorted(
                f"${k}" for k in self.state.env.keys() if k.startswith(var_prefix)
            )

        # Pacman package completion
        words = prefix_line.split()
        if words and (words[0] == "pacman" or (len(words) >= 2 and words[0] == "sudo" and words[1] == "pacman")):
            if any(w.startswith("-R") or w.startswith("-Q") for w in words):
                return sorted(
                    name for name in self.kernel.pacman.db.installed if name.startswith(text)
                )
            if any(w.startswith("-S") for w in words):
                return sorted(
                    name for name in self.kernel.pacman.repo_mgr.packages if name.startswith(text)
                )

        # Command name completion at start of command or after |, ;, &&, ||, sudo
        is_cmd_pos = (
            not prefix_line
            or prefix_line.endswith(("|", ";", "&&", "||"))
            or (len(words) == 1 and words[0] == "sudo")
        )
        if is_cmd_pos and "/" not in text and not text.startswith("~"):
            candidates: set[str] = set(self.builtins)
            candidates.update(self.state.aliases.keys())
            candidates.update(self.state.functions.keys())
            for pdir in self.state.env.get("PATH", "/usr/bin:/bin").split(":"):
                if self.kernel.vfs.isdir(pdir):
                    try:
                        for name in self.kernel.vfs.listdir(pdir, bypass_perm=True):
                            candidates.add(name)
                    except Exception:
                        pass
            return sorted(c for c in candidates if c.startswith(text))

        # VFS path completion
        return self._complete_path(text)

    def complete_for_line(self, line: str, cursor_pos: int | None = None) -> dict[str, object]:
        """Compute tab completion for an arbitrary command buffer and cursor offset."""
        import os

        if cursor_pos is None:
            cursor_pos = len(line)
        cursor_pos = max(0, min(cursor_pos, len(line)))

        delims = set(" \t\n;|&<>()\"'")
        begidx = cursor_pos
        while begidx > 0 and line[begidx - 1] not in delims:
            begidx -= 1

        token = line[begidx:cursor_pos]
        matches = self._compute_matches(token, line=line, begidx=begidx)
        if not matches:
            return {
                "changed": False,
                "line": line,
                "cursorPos": cursor_pos,
                "matches": [],
                "showCandidates": False,
            }

        if len(matches) == 1:
            replacement = matches[0]
            trailing = line[cursor_pos:]
            add_space = not replacement.endswith("/") and (not trailing or not trailing[0].isspace())
            inserted = replacement + (" " if add_space else "")
            new_line = line[:begidx] + inserted + trailing
            new_cursor = begidx + len(inserted)
            return {
                "changed": new_line != line or new_cursor != cursor_pos,
                "line": new_line,
                "cursorPos": new_cursor,
                "matches": matches,
                "showCandidates": False,
            }

        lcp = os.path.commonprefix(matches)
        if len(lcp) > len(token):
            new_line = line[:begidx] + lcp + line[cursor_pos:]
            new_cursor = begidx + len(lcp)
            return {
                "changed": True,
                "line": new_line,
                "cursorPos": new_cursor,
                "matches": matches,
                "showCandidates": False,
            }

        return {
            "changed": False,
            "line": line,
            "cursorPos": cursor_pos,
            "matches": matches,
            "showCandidates": True,
        }

    def _complete_path(self, text: str) -> list[str]:
        expanded = expand_tilde(
            text,
            self.state.env.get("HOME", "/home/user"),
            lambda u: acct.home if (acct := self.kernel.users.get_user(u)) else None,
        )
        if "/" in expanded:
            dir_part, partial = expanded.rsplit("/", 1)
            dir_part = dir_part or "/"
            prefix_raw = text.rsplit("/", 1)[0] + "/"
        else:
            dir_part = self.state.cwd
            partial = expanded
            prefix_raw = ""

        abs_dir = normalize_path(dir_part, self.state.cwd)
        user = self.kernel.users.current_user
        gids = self.kernel.users.get_user_gids(user.username)
        try:
            entries = self.kernel.vfs.listdir(abs_dir, uid=user.uid, gids=gids)
        except Exception:
            return []

        matches: list[str] = []
        for name in entries:
            if name.startswith(".") and not partial.startswith("."):
                continue
            if name.startswith(partial):
                full_entry = normalize_path(name, abs_dir)
                suffix = "/" if self.kernel.vfs.isdir(full_entry) else ""
                matches.append(prefix_raw + name + suffix)
        return sorted(matches)
