"""Read one Python file: its symbols, module-level runs, imports and line shapes."""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field

DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
NESTERS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Match)
if hasattr(ast, "TryStar"):
    NESTERS = (*NESTERS, ast.TryStar)
TOKEN = re.compile(r"\w+|[^\w\s]")


@dataclass
class Symbol:
    qual: str
    kind: str  # function | method | class
    start: int  # first line, decorators included (1-based)
    end: int
    tdepth: int  # how deep it sits inside other symbols
    statements: int
    nesting: int  # deepest block nesting inside it
    params: int
    own: str  # hash of its own code, nested symbols left out
    full: str  # hash of all its code, its name left out
    node: object | None = field(default=None, repr=False)  # the reader's own tree of it


@dataclass
class Run:
    kind: str  # imports | module
    start: int
    end: int


@dataclass
class Import:
    module: str
    names: tuple[str, ...]
    level: int
    lazy: bool  # inside a function body
    bound: tuple[str, ...] = ()  # the local names the import gives: one per name, or one for a plain import


@dataclass
class Parsed:
    ok: bool
    symbols: list[Symbol] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    imports: list[Import] = field(default_factory=list)
    error: str = ""


def _is_docstring(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def dump(root: ast.AST, *, own: bool = False, rename: dict[str, int] | None = None, literals: bool = False) -> str:
    """A position-free text of a symbol's code. Its own name and docstrings are left out."""
    out: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, ast.AST):
            if node is not root and own and isinstance(node, DEFS):
                out.append(f"<def {node.name}>")
                return
            if literals and isinstance(node, ast.Constant):
                out.append(f"<{type(node.value).__name__}>")
                return
            if rename is not None:
                if isinstance(node, ast.Name) and node.id in rename:
                    out.append(f"<n{rename[node.id]}>")
                    return
                if isinstance(node, ast.arg) and node.arg in rename:
                    out.append(f"<n{rename[node.arg]}>")
                    return
            out.append(type(node).__name__)
            out.append("(")
            for name, value in ast.iter_fields(node):
                if name in ("ctx", "type_comment"):
                    continue
                if name == "name" and node is root:
                    continue
                if name == "body" and isinstance(node, (*DEFS, ast.Module)) and value and _is_docstring(value[0]):
                    value = value[1:]
                out.append(name)
                out.append("=")
                walk(value)
            out.append(")")
        elif isinstance(node, list):
            out.append("[")
            for item in node:
                walk(item)
                out.append(",")
            out.append("]")
        else:
            out.append(repr(node))

    walk(root)
    return "".join(out)


def _digest(text: str) -> str:
    return hashlib.blake2b(text.encode(), digest_size=10).hexdigest()


def same_hash(node: ast.AST) -> str:
    return _digest(dump(node))


def copy_hash(node: ast.AST) -> str:
    """Equal for two symbols that differ only in local names and literal values."""
    local: dict[str, int] = {}
    for sub in ast.walk(node):
        name = None
        if isinstance(sub, ast.arg):
            name = sub.arg
        elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
            name = sub.id
        if name is not None and name not in local:
            local[name] = len(local)
    return _digest(dump(node, rename=local, literals=True))


def tokens(node: ast.AST) -> list[str]:
    return TOKEN.findall(ast.unparse(node))


def shingles(node: ast.AST, size: int = 5) -> tuple[frozenset[int], int]:
    toks = tokens(node)
    if len(toks) < size:
        return frozenset({hash(tuple(toks))}), len(toks)
    return frozenset(hash(tuple(toks[i : i + size])) for i in range(len(toks) - size + 1)), len(toks)


def _nesting(body: list[ast.stmt], level: int = 0) -> int:
    deepest = level
    for stmt in body:
        if isinstance(stmt, DEFS):
            continue
        if isinstance(stmt, NESTERS):
            inner: list[list[ast.stmt]] = []
            if isinstance(stmt, ast.Match):
                inner = [case.body for case in stmt.cases]
                deepest = max(deepest, *(_nesting(part, level + 2) for part in inner)) if inner else deepest
                continue
            inner.append(stmt.body)
            if isinstance(stmt, ast.If):
                orelse = stmt.orelse
                # an elif stays on its if's level
                if len(orelse) == 1 and isinstance(orelse[0], ast.If):
                    deepest = max(deepest, _nesting(orelse, level))
                else:
                    inner.append(orelse)
            else:
                inner.append(getattr(stmt, "orelse", []))
            inner.append(getattr(stmt, "finalbody", []))
            for handler in getattr(stmt, "handlers", []):
                inner.append(handler.body)
            for part in inner:
                if part:
                    deepest = max(deepest, _nesting(part, level + 1))
    return deepest


def _params(node: ast.FunctionDef | ast.AsyncFunctionDef, in_class: bool) -> int:
    args = node.args
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    if in_class and names and names[0] in ("self", "cls"):
        names = names[1:]
    return len(names) + (args.vararg is not None) + (args.kwarg is not None)


def _statements(node: ast.AST) -> int:
    return sum(1 for sub in ast.walk(node) if isinstance(sub, ast.stmt)) - 1


def parse(source: str, *, detail: bool = False, path: str = "") -> Parsed:
    """detail=True also hashes every symbol and keeps its tree, for matching."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return Parsed(ok=False, error=f"{type(exc).__name__}: {exc}")

    parsed = Parsed(ok=True)
    seen: dict[str, int] = {}

    def symbols(body: list[ast.stmt], prefix: str, tdepth: int, in_class: bool) -> None:
        for stmt in body:
            if isinstance(stmt, DEFS):
                qual = f"{prefix}{stmt.name}"
                seen[qual] = seen.get(qual, 0) + 1
                if seen[qual] > 1:
                    qual = f"{qual}#{seen[qual]}"
                is_class = isinstance(stmt, ast.ClassDef)
                start = min([stmt.lineno, *(d.lineno for d in stmt.decorator_list)])
                parsed.symbols.append(
                    Symbol(
                        qual=qual,
                        kind="class" if is_class else ("method" if in_class else "function"),
                        start=start,
                        end=stmt.end_lineno or stmt.lineno,
                        tdepth=tdepth,
                        statements=_statements(stmt) if detail else 0,
                        nesting=0 if is_class else _nesting(stmt.body),
                        params=0 if is_class else _params(stmt, in_class),
                        own=_digest(dump(stmt, own=True)) if detail else "",
                        full=_digest(dump(stmt)) if detail else "",
                        node=stmt if detail else None,
                    )
                )
                symbols(stmt.body, f"{qual}.", tdepth + 1, is_class)
            else:
                for name in ("body", "orelse", "finalbody"):
                    inner = getattr(stmt, name, None)
                    if isinstance(inner, list) and inner and isinstance(inner[0], ast.stmt):
                        symbols(inner, prefix, tdepth, in_class)
                for handler in getattr(stmt, "handlers", []):
                    symbols(handler.body, prefix, tdepth, in_class)
                for case in getattr(stmt, "cases", []):
                    symbols(case.body, prefix, tdepth, in_class)

    symbols(tree.body, "", 0, False)

    # module-level code between the symbols, as runs of consecutive statements
    current: list[ast.stmt] = []

    def flush() -> None:
        if current:
            only_imports = all(isinstance(s, (ast.Import, ast.ImportFrom)) or _is_docstring(s) for s in current)
            has_import = any(isinstance(s, (ast.Import, ast.ImportFrom)) for s in current)
            parsed.runs.append(
                Run(
                    kind="imports" if only_imports and has_import else "module",
                    start=current[0].lineno,
                    end=current[-1].end_lineno or current[-1].lineno,
                )
            )
            current.clear()

    for stmt in tree.body:
        if isinstance(stmt, DEFS):
            flush()
        else:
            current.append(stmt)
    flush()

    def imports(body: list[ast.stmt], lazy: bool) -> None:
        # only statements can hold an import, so expressions are never walked
        for stmt in body:
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    parsed.imports.append(Import(alias.name, (), 0, lazy, (alias.asname or alias.name.split(".")[0],)))
            elif isinstance(stmt, ast.ImportFrom):
                parsed.imports.append(
                    Import(stmt.module or "", tuple(a.name for a in stmt.names), stmt.level, lazy, tuple(a.asname or a.name for a in stmt.names))
                )
            else:
                inner_lazy = lazy or isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
                for name in ("body", "orelse", "finalbody"):
                    inner = getattr(stmt, name, None)
                    if isinstance(inner, list) and inner and isinstance(inner[0], ast.stmt):
                        imports(inner, inner_lazy)
                for handler in getattr(stmt, "handlers", ()):
                    imports(handler.body, inner_lazy)
                for case in getattr(stmt, "cases", ()):
                    imports(case.body, inner_lazy)

    imports(tree.body, False)
    return parsed


def line_shapes(lines: list[str]) -> tuple[list[int], list[int]]:
    """Indent and visible length of every line, each capped at 250."""
    indents: list[int] = []
    lengths: list[int] = []
    for line in lines:
        body = line.expandtabs(4).rstrip()
        stripped = body.lstrip()
        indents.append(min(len(body) - len(stripped), 250))
        lengths.append(min(len(stripped), 250))
    return indents, lengths
