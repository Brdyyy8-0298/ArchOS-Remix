"""AST parser for Bash-like pipelines, redirections, conditionals, loops, and functions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from archos.core.exceptions import ShellSyntaxError
from archos.shell.lexer import Token, TokenType, WordPart


@dataclass
class Redirection:
    op: str  # ">", ">>", "<", "2>", "2>>", "2>&1", "&>"
    target_parts: list[WordPart] = field(default_factory=list)


@dataclass
class SimpleCommand:
    assignments: list[tuple[str, list[WordPart]]] = field(default_factory=list)
    words: list[list[WordPart]] = field(default_factory=list)
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class Pipeline:
    commands: list[ASTNode]


@dataclass
class ListNode:
    first: ASTNode
    rest: list[tuple[str, ASTNode]] = field(default_factory=list)  # op in (";", "&&", "||")


@dataclass
class SubshellNode:
    body: ASTNode
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class BraceGroupNode:
    body: ASTNode
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class IfNode:
    branches: list[tuple[ASTNode, ASTNode]]
    else_body: ASTNode | None = None
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class ForNode:
    var_name: str
    items: list[list[WordPart]]
    body: ASTNode
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class WhileNode:
    condition: ASTNode
    body: ASTNode
    until: bool = False
    redirections: list[Redirection] = field(default_factory=list)


@dataclass
class FunctionDefNode:
    name: str
    body: ASTNode


ASTNode = (
    SimpleCommand
    | Pipeline
    | ListNode
    | SubshellNode
    | BraceGroupNode
    | IfNode
    | ForNode
    | WhileNode
    | FunctionDefNode
)


_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
_REDIR_TOKENS = {
    TokenType.REDIR_OUT: ">",
    TokenType.REDIR_APP: ">>",
    TokenType.REDIR_IN: "<",
    TokenType.REDIR_ERR: "2>",
    TokenType.REDIR_ERR_APP: "2>>",
    TokenType.REDIR_ERR_TO_OUT: "2>&1",
    TokenType.REDIR_BOTH: "&>",
}


class Parser:
    """Recursive-descent parser for Bash-inspired command syntax."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.peek()
        if tok.kind != TokenType.EOF:
            self.pos += 1
        return tok

    def skip_newlines(self) -> None:
        while self.peek().kind == TokenType.NEWLINE:
            self.advance()

    def parse(self) -> ASTNode | None:
        self.skip_newlines()
        if self.peek().kind == TokenType.EOF:
            return None
        node = self.parse_compound_list(stop_words=set(), stop_tokens={TokenType.EOF})
        return node

    def parse_compound_list(
        self,
        stop_words: set[str],
        stop_tokens: set[TokenType],
    ) -> ASTNode:
        self.skip_newlines()
        items: list[tuple[str, ASTNode]] = []
        first = self.parse_and_or()
        pending_op = ""

        while True:
            tok = self.peek()
            if tok.kind in stop_tokens:
                break
            if tok.kind == TokenType.WORD and tok.value in stop_words and tok.parts and all(p.quoted == "" for p in tok.parts):
                break
            if tok.kind in (TokenType.SEMI, TokenType.NEWLINE):
                self.advance()
                self.skip_newlines()
                nxt = self.peek()
                if nxt.kind in stop_tokens:
                    break
                if nxt.kind == TokenType.WORD and nxt.value in stop_words and all(p.quoted == "" for p in nxt.parts):
                    break
                node = self.parse_and_or()
                items.append((";", node))
            else:
                break

        if not items:
            return first
        return ListNode(first=first, rest=items)

    def parse_and_or(self) -> ASTNode:
        first = self.parse_pipeline()
        rest: list[tuple[str, ASTNode]] = []
        while self.peek().kind in (TokenType.AND_IF, TokenType.OR_IF):
            op_tok = self.advance()
            self.skip_newlines()
            rhs = self.parse_pipeline()
            rest.append((op_tok.value, rhs))
        if not rest:
            return first
        return ListNode(first=first, rest=rest)

    def parse_pipeline(self) -> ASTNode:
        cmds = [self.parse_command()]
        while self.peek().kind == TokenType.PIPE:
            self.advance()
            self.skip_newlines()
            cmds.append(self.parse_command())
        if len(cmds) == 1:
            return cmds[0]
        return Pipeline(cmds)

    def parse_command(self) -> ASTNode:
        tok = self.peek()
        if tok.kind == TokenType.LPAREN:
            return self.parse_subshell()

        if tok.kind == TokenType.WORD and all(p.quoted == "" for p in tok.parts):
            if tok.value == "{":
                return self.parse_brace_group()
            if tok.value == "if":
                return self.parse_if()
            if tok.value == "for":
                return self.parse_for()
            if tok.value in ("while", "until"):
                return self.parse_while(until=(tok.value == "until"))
            if tok.value == "function":
                return self.parse_function_keyword()
            # Check `name () { ... }`
            if self.peek(1).kind == TokenType.LPAREN and self.peek(2).kind == TokenType.RPAREN:
                return self.parse_function_parens()

        return self.parse_simple_command()

    def _parse_redirections(self) -> list[Redirection]:
        redirs: list[Redirection] = []
        while self.peek().kind in _REDIR_TOKENS:
            op_tok = self.advance()
            op = _REDIR_TOKENS[op_tok.kind]
            if op == "2>&1":
                redirs.append(Redirection(op=op))
                continue
            target = self.peek()
            if target.kind != TokenType.WORD:
                raise ShellSyntaxError(f"syntax error near unexpected token `{target.value or 'newline'}'")
            self.advance()
            redirs.append(Redirection(op=op, target_parts=target.parts))
        return redirs

    def parse_simple_command(self) -> SimpleCommand:
        cmd = SimpleCommand()
        while True:
            tok = self.peek()
            if tok.kind in _REDIR_TOKENS:
                cmd.redirections.extend(self._parse_redirections())
                continue
            if tok.kind != TokenType.WORD:
                break

            # Assignment before any command word
            if not cmd.words and tok.parts and tok.parts[0].quoted == "":
                m = _ASSIGN_RE.match(tok.value)
                if m and "=" in tok.parts[0].text:
                    self.advance()
                    var_name = m.group(1)
                    # Split out `VAR=` prefix from parts
                    val_parts = _strip_assign_prefix(tok.parts, len(var_name) + 1)
                    cmd.assignments.append((var_name, val_parts))
                    continue

            self.advance()
            cmd.words.append(tok.parts)

        if not cmd.words and not cmd.assignments and not cmd.redirections:
            tok = self.peek()
            raise ShellSyntaxError(f"syntax error near unexpected token `{tok.value or tok.kind.value}'")
        return cmd

    def parse_subshell(self) -> SubshellNode:
        self.advance()  # (
        body = self.parse_compound_list(stop_words=set(), stop_tokens={TokenType.RPAREN})
        if self.peek().kind != TokenType.RPAREN:
            raise ShellSyntaxError("syntax error: expected `)'")
        self.advance()
        redirs = self._parse_redirections()
        return SubshellNode(body=body, redirections=redirs)

    def parse_brace_group(self) -> BraceGroupNode:
        self.advance()  # {
        body = self.parse_compound_list(stop_words={"}"}, stop_tokens={TokenType.EOF})
        if not (self.peek().kind == TokenType.WORD and self.peek().value == "}"):
            raise ShellSyntaxError("syntax error: expected `}'")
        self.advance()
        redirs = self._parse_redirections()
        return BraceGroupNode(body=body, redirections=redirs)

    def parse_if(self) -> IfNode:
        self.advance()  # if
        branches: list[tuple[ASTNode, ASTNode]] = []
        cond = self.parse_compound_list(stop_words={"then"}, stop_tokens={TokenType.EOF})
        self._expect_keyword("then")
        body = self.parse_compound_list(stop_words={"elif", "else", "fi"}, stop_tokens={TokenType.EOF})
        branches.append((cond, body))

        while self.peek().kind == TokenType.WORD and self.peek().value == "elif":
            self.advance()
            e_cond = self.parse_compound_list(stop_words={"then"}, stop_tokens={TokenType.EOF})
            self._expect_keyword("then")
            e_body = self.parse_compound_list(stop_words={"elif", "else", "fi"}, stop_tokens={TokenType.EOF})
            branches.append((e_cond, e_body))

        else_body = None
        if self.peek().kind == TokenType.WORD and self.peek().value == "else":
            self.advance()
            else_body = self.parse_compound_list(stop_words={"fi"}, stop_tokens={TokenType.EOF})

        self._expect_keyword("fi")
        redirs = self._parse_redirections()
        return IfNode(branches=branches, else_body=else_body, redirections=redirs)

    def parse_for(self) -> ForNode:
        self.advance()  # for
        var_tok = self.advance()
        if var_tok.kind != TokenType.WORD or not var_tok.value.isidentifier():
            raise ShellSyntaxError(f"syntax error: invalid loop variable `{var_tok.value}'")
        items: list[list[WordPart]] = []
        if self.peek().kind == TokenType.WORD and self.peek().value == "in":
            self.advance()
            while self.peek().kind == TokenType.WORD:
                if self.peek().value == "do" and all(p.quoted == "" for p in self.peek().parts):
                    break
                items.append(self.advance().parts)
        if self.peek().kind in (TokenType.SEMI, TokenType.NEWLINE):
            self.advance()
        self.skip_newlines()
        self._expect_keyword("do")
        body = self.parse_compound_list(stop_words={"done"}, stop_tokens={TokenType.EOF})
        self._expect_keyword("done")
        redirs = self._parse_redirections()
        return ForNode(var_name=var_tok.value, items=items, body=body, redirections=redirs)

    def parse_while(self, until: bool = False) -> WhileNode:
        self.advance()  # while / until
        cond = self.parse_compound_list(stop_words={"do"}, stop_tokens={TokenType.EOF})
        self._expect_keyword("do")
        body = self.parse_compound_list(stop_words={"done"}, stop_tokens={TokenType.EOF})
        self._expect_keyword("done")
        redirs = self._parse_redirections()
        return WhileNode(condition=cond, body=body, until=until, redirections=redirs)

    def parse_function_parens(self) -> FunctionDefNode:
        name_tok = self.advance()
        self.advance()  # (
        self.advance()  # )
        self.skip_newlines()
        body = self.parse_command()
        return FunctionDefNode(name=name_tok.value, body=body)

    def parse_function_keyword(self) -> FunctionDefNode:
        self.advance()  # function
        name_tok = self.advance()
        if name_tok.kind != TokenType.WORD:
            raise ShellSyntaxError("syntax error: expected function name")
        if self.peek().kind == TokenType.LPAREN:
            self.advance()
            if self.peek().kind != TokenType.RPAREN:
                raise ShellSyntaxError("syntax error: expected `)'")
            self.advance()
        self.skip_newlines()
        body = self.parse_command()
        return FunctionDefNode(name=name_tok.value, body=body)

    def _expect_keyword(self, kw: str) -> None:
        self.skip_newlines()
        tok = self.peek()
        if tok.kind != TokenType.WORD or tok.value != kw or not all(p.quoted == "" for p in tok.parts):
            raise ShellSyntaxError(f"syntax error: expected `{kw}', got `{tok.value or tok.kind.value}'")
        self.advance()


def _strip_assign_prefix(parts: list[WordPart], prefix_len: int) -> list[WordPart]:
    """Remove `VAR=` from the start of WordPart list."""
    out: list[WordPart] = []
    remaining = prefix_len
    for p in parts:
        if remaining >= len(p.text):
            remaining -= len(p.text)
            continue
        if remaining > 0:
            out.append(WordPart(p.text[remaining:], quoted=p.quoted))
            remaining = 0
        else:
            out.append(p)
    return out


def parse_script(source: str) -> ASTNode | None:
    from archos.shell.lexer import tokenize

    tokens = tokenize(source)
    return Parser(tokens).parse()
