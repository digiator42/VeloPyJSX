"""Rewrite ordinary Python syntax inside JSX into reactive AST expressions.

PyJSX lowers JSX to plain ``jsx(...)`` calls. This pass runs after that step and
only rewrites syntax inside those calls, so build-time Python outside a view
keeps its normal ``and`` / ``or`` / ``not`` / f-string semantics.
"""

from __future__ import annotations

import ast
import textwrap

from .ast import VeloError

_FMT = "__velo_fmt"
_COND = "__velo_cond"
_CMP = "__velo_cmp"
_AND = "__velo_and"
_OR = "__velo_or"
_NOT = "__velo_not"


def _call(name: str, args: list[ast.expr]) -> ast.Call:
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=args, keywords=[])


def _compare_name(op: ast.cmpop) -> str:
    if isinstance(op, ast.Eq):
        return "eq"
    if isinstance(op, ast.NotEq):
        return "ne"
    if isinstance(op, ast.Lt):
        return "lt"
    if isinstance(op, ast.LtE):
        return "le"
    if isinstance(op, ast.Gt):
        return "gt"
    if isinstance(op, ast.GtE):
        return "ge"
    if isinstance(op, ast.In):
        return "in"
    if isinstance(op, ast.NotIn):
        return "not_in"
    if isinstance(op, ast.Is):
        return "eq"
    if isinstance(op, ast.IsNot):
        return "ne"
    raise VeloError(f"unsupported comparison {type(op).__name__}")


class _ReactiveSugar(ast.NodeTransformer):
    def __init__(self) -> None:
        self._jsx_depth = 0

    def visit_Call(self, node: ast.Call) -> ast.AST:
        is_jsx = isinstance(node.func, ast.Name) and node.func.id == "jsx"
        if is_jsx:
            self._jsx_depth += 1
        try:
            return self.generic_visit(node)
        finally:
            if is_jsx:
                self._jsx_depth -= 1

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        if not self._jsx_depth:
            return self.generic_visit(node)

        parts: list[ast.expr] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(ast.Constant(value=value.value))
                continue
            if isinstance(value, ast.FormattedValue):
                if value.conversion not in (-1, 115):
                    raise VeloError(
                        "reactive f-strings only support plain {value} (no !r or !a)"
                    )
                spec = value.format_spec
                if spec is not None and not (
                    isinstance(spec, ast.JoinedStr) and not spec.values
                ):
                    raise VeloError(
                        "reactive f-strings do not support format specs; use fmt(...)"
                    )
                parts.append(self.visit(value.value))
                continue
            parts.append(self.visit(value))
        return _call(_FMT, parts)

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        node = self.generic_visit(node)
        if not self._jsx_depth:
            return node
        name = _AND if isinstance(node.op, ast.And) else _OR
        return _call(name, list(node.values))

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        node = self.generic_visit(node)
        if not self._jsx_depth:
            return node
        needs_rewrite = len(node.ops) > 1 or any(
            isinstance(op, (ast.In, ast.NotIn, ast.Is, ast.IsNot))
            for op in node.ops
        )
        if not needs_rewrite:
            return node

        parts: list[ast.expr] = []
        left = node.left
        for op, right in zip(node.ops, node.comparators):
            parts.append(
                _call(
                    _CMP,
                    [ast.Constant(value=_compare_name(op)), left, right],
                )
            )
            left = right
        return parts[0] if len(parts) == 1 else _call(_AND, parts)

    def visit_IfExp(self, node: ast.IfExp) -> ast.AST:
        node = self.generic_visit(node)
        if not self._jsx_depth:
            return node
        return _call(_COND, [node.test, node.body, node.orelse])

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        node = self.generic_visit(node)
        if not self._jsx_depth or not isinstance(node.op, ast.Not):
            return node
        return _call(_NOT, [node.operand])


def rewrite(code: str) -> str:
    """Lower JSX-region Python sugar to calls the built module provides."""

    tree = _ReactiveSugar().visit(ast.parse(code))
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _skip_string(source: str, start: int) -> int:
    quote = source[start]
    size = len(source)
    if source.startswith(quote * 3, start):
        end = start + 3
        while end < size:
            if source.startswith(quote * 3, end):
                return end + 3
            end += 2 if source[end] == "\\" else 1
        return size
    end = start + 1
    while end < size:
        if source[end] == "\\":
            end += 2
        elif source[end] == quote or source[end] == "\n":
            return end + 1
        else:
            end += 1
    return size


def _matching_brace(source: str, opening: int) -> int | None:
    depth = 0
    index = opening
    size = len(source)
    while index < size:
        char = source[index]
        if char in "'\"":
            index = _skip_string(source, index)
            continue
        if char == "#":
            while index < size and source[index] != "\n":
                index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def _is_event_name(name: str) -> bool:
    lowered = name.lower()
    if lowered.startswith("on:") or lowered.startswith("on-"):
        return True
    return name.startswith("on") and len(name) > 2 and name[2].isupper()


def _event_braces(source: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    index = 0
    size = len(source)
    while index < size:
        char = source[index]
        if char in "'\"":
            index = _skip_string(source, index)
            continue
        if char == "#":
            while index < size and source[index] != "\n":
                index += 1
            continue
        if char.isalpha() or char == "_":
            end = index
            while end < size and (source[end].isalnum() or source[end] in "_:-"):
                end += 1
            name = source[index:end]
            cursor = end
            while cursor < size and source[cursor] in " \t":
                cursor += 1
            if cursor < size and source[cursor] == "=":
                cursor += 1
                while cursor < size and source[cursor] in " \t\r\n":
                    cursor += 1
                if cursor < size and source[cursor] == "{" and _is_event_name(name):
                    closing = _matching_brace(source, cursor)
                    if closing is not None:
                        spans.append((cursor, closing))
                        index = closing + 1
                        continue
            index = end
            continue
        index += 1
    return spans


def rewrite_event_blocks(source: str) -> str:
    """Lower a multi-statement ``on:`` block to an ordered action tuple.

    JSX braces hold one expression, so PyJSX copies a block of expression
    statements verbatim into a dict value and Python rejects it. Rewriting those
    statements into a tuple makes the bridge's existing action list handle them.
    """

    spans = _event_braces(source)
    if not spans:
        return source

    pieces: list[str] = []
    last = 0
    for opening, closing in spans:
        body = textwrap.dedent(source[opening + 1 : closing])
        try:
            tree = ast.parse(body, mode="exec")
        except SyntaxError:
            continue
        if len(tree.body) < 2:
            continue
        if any(not isinstance(stmt, ast.Expr) for stmt in tree.body):
            raise VeloError("an on: block may only contain expressions, one per line")

        replacement = "(" + ", ".join(
            ast.unparse(stmt.value) for stmt in tree.body
        ) + ",)"
        pieces.append(source[last : opening + 1])
        pieces.append(replacement)
        last = closing
    pieces.append(source[last:])
    return "".join(pieces)
