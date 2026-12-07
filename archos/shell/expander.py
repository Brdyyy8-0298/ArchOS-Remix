"""Variable, tilde, command substitution, arithmetic, and glob expansion."""

from __future__ import annotations

import ast
import operator
import re
from typing import Callable

from archos.filesystem.paths import expand_tilde
from archos.filesystem.virtual_fs import VirtualFileSystem
from archos.shell.lexer import WordPart

_ARITH_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Div: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
}


def eval_arithmetic(expr: str, env_lookup: Callable[[str], str]) -> int:
    """Safely evaluate integer arithmetic expressions inside $((...))."""
    cleaned = expr.strip()
    if not cleaned:
        return 0
    # Replace $VAR or bare identifier with integer values
    cleaned = re.sub(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", lambda m: env_lookup(m.group(1)) or "0", cleaned)
    cleaned = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", lambda m: env_lookup(m.group(1)) or "0", cleaned)

    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError:
        return 0

    def _eval(node: ast.AST) -> int:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return int(node.value)
        if isinstance(node, ast.UnaryOp):
            v = _eval(node.operand)
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return v
            if isinstance(node.op, ast.Invert):
                return ~v
            if isinstance(node.op, ast.Not):
                return int(not v)
        if isinstance(node, ast.BinOp) and type(node.op) in _ARITH_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                return 0
            return int(_ARITH_OPS[type(node.op)](left, right))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            lval = _eval(node.left)
            rval = _eval(node.comparators[0])
            op = node.ops[0]
            if isinstance(op, ast.Eq):
                return int(lval == rval)
            if isinstance(op, ast.NotEq):
                return int(lval != rval)
            if isinstance(op, ast.Lt):
                return int(lval < rval)
            if isinstance(op, ast.LtE):
                return int(lval <= rval)
            if isinstance(op, ast.Gt):
                return int(lval > rval)
            if isinstance(op, ast.GtE):
                return int(lval >= rval)
        raise ValueError("Unsupported arithmetic node")

    try:
        return _eval(tree)
    except Exception:
        return 0


def expand_string(
    text: str,
    quoted: str,
    env: dict[str, str],
    last_status: int,
    shell_pid: int,
    positional_args: list[str],
    run_subst: Callable[[str], str],
) -> str:
    """Expand variables, arithmetic, and command substitutions inside a string segment."""
    if quoted == "'":
        return text

    def lookup(name: str) -> str:
        if name == "?":
            return str(last_status)
        if name == "$":
            return str(shell_pid)
        if name == "#":
            return str(max(0, len(positional_args) - 1))
        if name == "@":
            return " ".join(positional_args[1:])
        if name == "*":
            return " ".join(positional_args[1:])
        if name.isdigit():
            idx = int(name)
            return positional_args[idx] if idx < len(positional_args) else ""
        return env.get(name, "")

    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "`":
            j = i + 1
            while j < n and text[j] != "`":
                j += 1
            if j < n:
                out.append(run_subst(text[i + 1 : j]))
                i = j + 1
                continue
        if ch == "$" and i + 1 < n:
            if text.startswith("$((", i):
                depth = 2
                j = i + 3
                while j < n and depth > 0:
                    if text[j] == "(":
                        depth += 1
                    elif text[j] == ")":
                        depth -= 1
                    j += 1
                expr = text[i + 3 : j - 2] if depth == 0 else ""
                out.append(str(eval_arithmetic(expr, lookup)))
                i = j
                continue
            if text.startswith("$(", i):
                depth = 1
                j = i + 2
                in_sq = False
                in_dq = False
                while j < n and depth > 0:
                    c = text[j]
                    if c == "'" and not in_dq:
                        in_sq = not in_sq
                    elif c == '"' and not in_sq:
                        in_dq = not in_dq
                    elif not in_sq and not in_dq:
                        if c == "(":
                            depth += 1
                        elif c == ")":
                            depth -= 1
                    j += 1
                cmd_str = text[i + 2 : j - 1]
                out.append(run_subst(cmd_str))
                i = j
                continue
            if text[i + 1] == "{":
                j = text.find("}", i + 2)
                if j != -1:
                    inner = text[i + 2 : j]
                    if inner.startswith("#"):
                        val = lookup(inner[1:])
                        out.append(str(len(val)))
                    elif ":-" in inner:
                        vname, default = inner.split(":-", 1)
                        val = lookup(vname)
                        out.append(val if val else default)
                    else:
                        out.append(lookup(inner))
                    i = j + 1
                    continue
            if text[i + 1] in ("?", "$", "#", "@", "*") or text[i + 1].isdigit():
                out.append(lookup(text[i + 1]))
                i += 2
                continue
            if text[i + 1].isalpha() or text[i + 1] == "_":
                j = i + 1
                while j < n and (text[j].isalnum() or text[j] == "_"):
                    j += 1
                out.append(lookup(text[i + 1 : j]))
                i = j
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def expand_word(
    parts: list[WordPart],
    vfs: VirtualFileSystem,
    cwd: str,
    uid: int,
    gids: set[int],
    env: dict[str, str],
    last_status: int,
    shell_pid: int,
    positional_args: list[str],
    run_subst: Callable[[str], str],
    user_home_lookup: Callable[[str], str | None],
    allow_glob: bool = True,
) -> list[str]:
    """Expand a word's parts into 1 or more argument strings (after globbing)."""
    if not parts:
        return [""]

    has_quotes = any(p.quoted != "" for p in parts)
    # Tilde expansion only if leading part is unquoted and starts with ~
    expanded_segments: list[str] = []
    for idx, p in enumerate(parts):
        txt = expand_string(
            p.text, p.quoted, env, last_status, shell_pid, positional_args, run_subst
        )
        if idx == 0 and p.quoted == "" and txt.startswith("~"):
            txt = expand_tilde(txt, env.get("HOME", "/home/user"), user_home_lookup)
        expanded_segments.append(txt)

    joined = "".join(expanded_segments)

    if allow_glob and not has_quotes and any(c in joined for c in "*?["):
        return vfs.glob_pattern(joined, cwd=cwd, uid=uid, gids=gids)
    return [joined]
