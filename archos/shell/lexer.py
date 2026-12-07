"""Bash-inspired tokenizer/lexer for ArchOS."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from archos.core.exceptions import ShellSyntaxError


class TokenType(str, Enum):
    WORD = "WORD"
    PIPE = "PIPE"          # |
    AND_IF = "AND_IF"      # &&
    OR_IF = "OR_IF"        # ||
    SEMI = "SEMI"          # ;
    NEWLINE = "NEWLINE"    # \n
    REDIR_OUT = "REDIR_OUT"      # >
    REDIR_APP = "REDIR_APP"      # >>
    REDIR_IN = "REDIR_IN"        # <
    REDIR_ERR = "REDIR_ERR"      # 2>
    REDIR_ERR_APP = "REDIR_ERR_APP"  # 2>>
    REDIR_ERR_TO_OUT = "REDIR_ERR_TO_OUT"  # 2>&1
    REDIR_BOTH = "REDIR_BOTH"    # &>
    LPAREN = "LPAREN"      # (
    RPAREN = "RPAREN"      # )
    EOF = "EOF"


@dataclass
class WordPart:
    """A segment inside a shell word, preserving quote context."""

    text: str
    quoted: str = ""  # "", "'", or '"'


@dataclass
class Token:
    kind: TokenType
    value: str
    parts: list[WordPart] = field(default_factory=list)


def tokenize(source: str) -> list[Token]:
    """Tokenize a Bash-like command string into Tokens with quote metadata."""
    tokens: list[Token] = []
    i = 0
    n = len(source)

    def skip_ws() -> None:
        nonlocal i
        while i < n and source[i] in (" ", "\t", "\r"):
            i += 1

    while i < n:
        skip_ws()
        if i >= n:
            break

        ch = source[i]

        # Comment
        if ch == "#":
            while i < n and source[i] != "\n":
                i += 1
            continue

        # Newline
        if ch == "\n":
            tokens.append(Token(TokenType.NEWLINE, "\n"))
            i += 1
            continue

        # Operators
        if ch == "|":
            if i + 1 < n and source[i + 1] == "|":
                tokens.append(Token(TokenType.OR_IF, "||"))
                i += 2
            else:
                tokens.append(Token(TokenType.PIPE, "|"))
                i += 1
            continue

        if ch == "&":
            if i + 1 < n and source[i + 1] == "&":
                tokens.append(Token(TokenType.AND_IF, "&&"))
                i += 2
            elif i + 1 < n and source[i + 1] == ">":
                tokens.append(Token(TokenType.REDIR_BOTH, "&>"))
                i += 2
            else:
                # Treat background `&` as sequential separator in single-process sim
                tokens.append(Token(TokenType.SEMI, ";"))
                i += 1
            continue

        if ch == ";":
            tokens.append(Token(TokenType.SEMI, ";"))
            i += 1
            continue

        if ch == "(":
            tokens.append(Token(TokenType.LPAREN, "("))
            i += 1
            continue

        if ch == ")":
            tokens.append(Token(TokenType.RPAREN, ")"))
            i += 1
            continue

        if source.startswith("2>&1", i):
            tokens.append(Token(TokenType.REDIR_ERR_TO_OUT, "2>&1"))
            i += 4
            continue
        if source.startswith("2>>", i):
            tokens.append(Token(TokenType.REDIR_ERR_APP, "2>>"))
            i += 3
            continue
        if source.startswith("2>", i):
            tokens.append(Token(TokenType.REDIR_ERR, "2>"))
            i += 2
            continue
        if ch == ">":
            if i + 1 < n and source[i + 1] == ">":
                tokens.append(Token(TokenType.REDIR_APP, ">>"))
                i += 2
            else:
                tokens.append(Token(TokenType.REDIR_OUT, ">"))
                i += 1
            continue
        if ch == "<":
            tokens.append(Token(TokenType.REDIR_IN, "<"))
            i += 1
            continue

        # Word token (may combine adjacent unquoted, '...', "...", $(...), `...`)
        parts: list[WordPart] = []
        raw_start = i
        while i < n:
            c = source[i]
            if c in (" ", "\t", "\r", "\n", "|", "&", ";", "(", ")", "<", ">"):
                break
            if c == "'":
                i += 1
                start = i
                while i < n and source[i] != "'":
                    i += 1
                if i >= n:
                    raise ShellSyntaxError("unexpected EOF while looking for matching `''")
                parts.append(WordPart(source[start:i], quoted="'"))
                i += 1
            elif c == '"':
                i += 1
                buf: list[str] = []
                while i < n and source[i] != '"':
                    if source[i] == "\\" and i + 1 < n:
                        nxt = source[i + 1]
                        if nxt in ('"', "\\", "$", "`"):
                            buf.append(nxt)
                            i += 2
                            continue
                        if nxt == "\n":
                            i += 2
                            continue
                    if source.startswith("$(", i):
                        sub, new_i = _consume_dollar_paren(source, i)
                        buf.append(sub)
                        i = new_i
                        continue
                    buf.append(source[i])
                    i += 1
                if i >= n:
                    raise ShellSyntaxError("unexpected EOF while looking for matching `\"'")
                parts.append(WordPart("".join(buf), quoted='"'))
                i += 1
            elif c == "\\" and i + 1 < n:
                nxt = source[i + 1]
                i += 2
                if nxt == "\n":
                    continue
                # Escaped literal character shouldn't expand or glob
                parts.append(WordPart(nxt, quoted="'"))
            elif source.startswith("$(", i):
                sub, new_i = _consume_dollar_paren(source, i)
                parts.append(WordPart(sub, quoted=""))
                i = new_i
            elif c == "`":
                i += 1
                start = i
                while i < n and source[i] != "`":
                    if source[i] == "\\" and i + 1 < n:
                        i += 2
                    else:
                        i += 1
                if i >= n:
                    raise ShellSyntaxError("unexpected EOF while looking for matching ``'")
                parts.append(WordPart("`" + source[start:i] + "`", quoted=""))
                i += 1
            else:
                start = i
                while i < n and source[i] not in (" ", "\t", "\r", "\n", "|", "&", ";", "(", ")", "<", ">", "'", '"', "\\", "`"):
                    if source.startswith("$(", i):
                        break
                    i += 1
                parts.append(WordPart(source[start:i], quoted=""))

        raw_val = "".join(p.text for p in parts)
        if not parts and i == raw_start:
            raise ShellSyntaxError(f"unexpected character: {source[i]}")
        tokens.append(Token(TokenType.WORD, raw_val, parts=parts))

    tokens.append(Token(TokenType.EOF, ""))
    return tokens


def _consume_dollar_paren(source: str, start: int) -> tuple[str, int]:
    """Consume $(...) or $((...)) respecting nested parens and quotes."""
    n = len(source)
    if source.startswith("$((", start):
        depth = 2
        i = start + 3
        while i < n and depth > 0:
            if source[i] == "(":
                depth += 1
            elif source[i] == ")":
                depth -= 1
            i += 1
        if depth != 0:
            raise ShellSyntaxError("unexpected EOF while looking for matching `))'")
        return source[start:i], i

    depth = 1
    i = start + 2
    in_sq = False
    in_dq = False
    while i < n and depth > 0:
        c = source[i]
        if c == "\\" and not in_sq and i + 1 < n:
            i += 2
            continue
        if c == "'" and not in_dq:
            in_sq = not in_sq
        elif c == '"' and not in_sq:
            in_dq = not in_dq
        elif not in_sq and not in_dq:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
        i += 1
    if depth != 0:
        raise ShellSyntaxError("unexpected EOF while looking for matching `)'")
    return source[start:i], i
