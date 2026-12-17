"""Rewrite ordinary Python syntax inside JSX into reactive AST expressions.

PyJSX lowers JSX to plain ``jsx(...)`` calls. This pass runs after that step and
only rewrites syntax inside those calls, so build-time Python outside a view
keeps its normal ``and`` / ``or`` / ``not`` / f-string semantics.
"""

from __future__ import annotations

import ast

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
