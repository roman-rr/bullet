"""Read one TypeScript or JavaScript file with tree-sitter: its symbols, module-level runs and imports."""

from __future__ import annotations

import json
import posixpath
import re

from .pycode import Import, Parsed, Run, Symbol, _digest, line_shapes  # noqa: F401  (the same records as the Python reader)

try:
    import tree_sitter_typescript as _grammar
    from tree_sitter import Language, Parser

    _PARSERS = {False: Parser(Language(_grammar.language_typescript())), True: Parser(Language(_grammar.language_tsx()))}
    READY = True
except ImportError:  # the Python reader works without it
    READY = False

EXT = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
JSX_EXT = (".tsx", ".jsx", ".js", ".mjs", ".cjs")  # plain JavaScript may hold JSX; a .ts file may not
FUNCS = {"arrow_function", "function_expression", "function", "generator_function"}
FUNC_DECLS = {"function_declaration", "generator_function_declaration"}
CLASSES = {"class_declaration", "abstract_class_declaration", "class"}
TYPES = {"interface_declaration", "type_alias_declaration", "enum_declaration"}
WRAPS = {"as_expression", "satisfies_expression", "parenthesized_expression", "non_null_expression"}
DEEPER = {"for_statement", "for_in_statement", "while_statement", "do_statement", "try_statement"}
COUNTED = {"lexical_declaration", "variable_declaration", "jsx_element", "jsx_self_closing_element"}
LOCAL = {"identifier", "shorthand_property_identifier", "shorthand_property_identifier_pattern"}
LITERAL = {"string_fragment", "number", "template_chars", "regex_pattern", "jsx_text"}
TYPE_MIN_LINES = 3  # a shorter type reads as a constant: it stays module-level code
NAME_CHARS = 60  # of a block named by a string, as a test is
MAX_LINE = 5000  # a longer line is a built or minified file, not something a person wrote


def _text(node) -> str:
    return node.text.decode("utf-8", errors="replace")


def _unwrap(node):
    while node is not None and node.type in WRAPS:
        node = node.named_children[0] if node.named_children else None
    return node


def _function_in(value):
    """The function a name is bound to: the value itself, or the first argument of a call (`memo(() => ..)`)."""
    value = _unwrap(value)
    if value is None:
        return None
    if value.type in FUNCS:
        return value
    if value.type == "call_expression":
        args = value.child_by_field_name("arguments")
        first = args.named_children[0] if args is not None and args.named_children else None
        return _function_in(first) if first is not None and first.type in (*FUNCS, "call_expression") else None
    return None


def _members(container):
    """(name, node, function) for every function an object or a class body holds."""
    out = []
    for child in container.named_children:
        name = child.child_by_field_name("name") or child.child_by_field_name("key")
        if name is None:
            continue
        if child.type == "method_definition":
            out.append((_text(name), child, child))
        elif child.type in ("pair", "public_field_definition", "field_definition"):
            fn = _function_in(child.child_by_field_name("value"))
            if fn is not None:
                out.append((_text(name), child, fn))
    return out


def _walk(node):
    """Every node under and including this one."""
    cursor, depth = node.walk(), 0
    while True:
        yield cursor.node
        if cursor.goto_first_child():
            depth += 1
            continue
        while not cursor.goto_next_sibling():
            if depth == 0:
                return
            cursor.goto_parent()
            depth -= 1
            if depth == 0:
                return


def tokens(node, *, stop: dict[int, str] | None = None, drop: frozenset[int] = frozenset(), rename: dict[str, int] | None = None, literals: bool = False) -> list[str]:
    """The words of a node's code, comments left out. `stop`: nested symbols, each replaced by its name."""
    out: list[str] = []
    cursor, depth = node.walk(), 0
    while True:
        cur = cursor.node
        down = False
        if depth and stop and cur.id in stop:
            out.append(f"<def {stop[cur.id]}>")
        elif cur.type == "comment" or cur.id in drop:
            pass
        elif cur.child_count == 0:
            word = " ".join(_text(cur).split())
            if word:
                if literals and cur.type in LITERAL:
                    word = "<lit>"
                elif rename is not None and cur.type in LOCAL and word in rename:
                    word = f"<n{rename[word]}>"
                out.append(word)
        else:
            down = cursor.goto_first_child()
        if down:
            depth += 1
            continue
        while not cursor.goto_next_sibling():
            if depth == 0:
                return out
            cursor.goto_parent()
            depth -= 1
            if depth == 0:
                return out


def same_hash(node) -> str:
    return _digest("\x1f".join(tokens(node)))


def copy_hash(node) -> str:
    """Equal for two symbols that differ only in local names and literal values."""
    local: dict[str, int] = {}
    for sub in _walk(node):
        holder = None
        if sub.type == "variable_declarator":
            holder = sub.child_by_field_name("name")
        elif sub.type in ("formal_parameters", "catch_clause"):
            holder = sub if sub.type == "formal_parameters" else sub.child_by_field_name("parameter")
        elif sub.type == "arrow_function":
            holder = sub.child_by_field_name("parameter")
        if holder is None:
            continue
        for leaf in _walk(holder):
            if leaf.type in LOCAL:
                local.setdefault(_text(leaf), len(local))
    return _digest("\x1f".join(tokens(node, rename=local, literals=True)))


def shingles(node, size: int = 5) -> tuple[frozenset[int], int]:
    toks = tokens(node)
    if len(toks) < size:
        return frozenset({hash(tuple(toks))}), len(toks)
    return frozenset(hash(tuple(toks[i : i + size])) for i in range(len(toks) - size + 1)), len(toks)


def _nesting(node, level: int, named: set[int]) -> int:
    """Deepest block nesting; a callback written in place is one level, a named function inside is left out."""
    deepest = level
    for child in node.named_children:
        if child.id in named:
            continue
        kind = child.type
        if kind == "if_statement":
            deepest = max(deepest, _if(child, level, named))
        elif kind in DEEPER or kind in FUNCS or kind in FUNC_DECLS or kind == "method_definition":
            deepest = max(deepest, _nesting(child, level + 1, named))
        elif kind == "switch_statement":
            deepest = max(deepest, _nesting(child, level + 2, named))
        elif child.named_child_count:
            deepest = max(deepest, _nesting(child, level, named))
    return deepest


def _if(node, level: int, named: set[int]) -> int:
    deepest = level + 1
    for child in node.named_children:
        if child.type == "else_clause":
            inner = child.named_children[0] if child.named_children else None
            if inner is not None and inner.type == "if_statement":  # an else-if stays on its if's level
                deepest = max(deepest, _if(inner, level, named))
            else:
                deepest = max(deepest, _nesting(child, level + 1, named))
        else:
            deepest = max(deepest, _nesting(child, level + 1, named))
    return deepest


def _params(fn) -> int:
    params = fn.child_by_field_name("parameters")
    if params is None:
        return 1 if fn.child_by_field_name("parameter") is not None else 0
    return sum(1 for p in params.named_children if p.type != "comment" and not _text(p).startswith("this"))


def _statements(node) -> int:
    return sum(1 for sub in _walk(node) if sub is not node and (sub.type.endswith("_statement") or sub.type in COUNTED))


def _first_line(node) -> int:
    """The node's first line, with the comment that stands right above it on lines of its own."""
    row, prev = node.start_point[0], node.prev_named_sibling
    while prev is not None and prev.type == "comment" and prev.end_point[0] + 1 == row:
        before = prev.prev_named_sibling
        if before is not None and before.end_point[0] == prev.start_point[0]:
            break  # it closes the line before: that line's comment, not this symbol's
        row, prev = prev.start_point[0], before
    return row + 1


def _named_call(stmt):
    """(name, function) of a call statement that names a block: `test("loads", () => ..)`, `app.get("/x", ..)`."""
    call = stmt.named_children[0] if stmt.type == "expression_statement" and stmt.named_children else None
    if call is not None and call.type == "await_expression":
        call = call.named_children[0] if call.named_children else None
    if call is None or call.type != "call_expression":
        return None
    args = call.child_by_field_name("arguments")
    parts = args.named_children if args is not None else []
    if len(parts) < 2 or parts[0].type not in ("string", "template_string"):
        return None
    fn = next((a for a in parts[1:] if a.type in FUNCS), None)
    name = " ".join(_text(parts[0])[1:-1].split())[:NAME_CHARS]
    return (name, fn) if fn is not None and name else None


def parse(source: str, *, detail: bool = False, path: str = "") -> Parsed:
    """detail=True also hashes every symbol and keeps its tree, for matching."""
    if not READY:
        return Parsed(ok=False, error="tree-sitter is not installed")
    if any(len(line) > MAX_LINE for line in source.splitlines()):
        return Parsed(ok=False, error="a built file")
    try:
        tree = _PARSERS[path.endswith(JSX_EXT)].parse(source.encode("utf-8"))
    except (ValueError, RecursionError) as exc:
        return Parsed(ok=False, error=f"{type(exc).__name__}: {exc}")
    root = tree.root_node
    parsed = Parsed(ok=True)
    seen: dict[str, int] = {}
    found: list[tuple] = []  # symbol, its statement, its declaration, its function, the node of its name
    named: set[int] = set()
    loose: list = []

    def add(name: str, kind: str, outer, decl, fn, prefix: str, tdepth: int, name_node) -> str:
        qual = f"{prefix}{name}"
        seen[qual] = seen.get(qual, 0) + 1
        if seen[qual] > 1:
            qual = f"{qual}#{seen[qual]}"
        sym = Symbol(qual=qual, kind=kind, start=_first_line(outer), end=outer.end_point[0] + 1, tdepth=tdepth, statements=0, nesting=0, params=0, own="", full="")
        found.append((sym, outer, decl, fn, name_node))
        named.add(outer.id)
        return qual

    def declared(stmt, top: bool, calls: bool) -> list[tuple]:
        """What one statement declares: (name, kind, statement, declaration, function, members, name node)."""
        outer, inner = stmt, stmt
        if stmt.type == "export_statement":
            decl, value = stmt.child_by_field_name("declaration"), stmt.child_by_field_name("value")
            if decl is None and value is not None:  # export default <expression>
                fn, plain = _function_in(value), _unwrap(value)
                if fn is not None:
                    return [("default", "function", outer, value, fn, None, None)]
                if plain is not None and plain.type in CLASSES:
                    return [("default", "class", outer, plain, None, plain.child_by_field_name("body"), None)]
                if plain is not None and plain.type == "object" and _members(plain):
                    return [("default", "class", outer, plain, None, plain, None)]
                return []
            inner = decl or stmt
        kind, name = inner.type, inner.child_by_field_name("name")
        if kind in FUNC_DECLS:
            return [(_text(name) if name is not None else "default", "function", outer, inner, inner, None, name)]
        if kind in CLASSES:
            return [(_text(name) if name is not None else "default", "class", outer, inner, None, inner.child_by_field_name("body"), name)]
        if kind in TYPES and top and name is not None and outer.end_point[0] - outer.start_point[0] + 1 >= TYPE_MIN_LINES:
            return [(_text(name), "class", outer, inner, None, None, name)]
        if kind in ("lexical_declaration", "variable_declaration"):
            out = []
            parts = [c for c in inner.named_children if c.type == "variable_declarator"]
            for part in parts:
                name, value = part.child_by_field_name("name"), part.child_by_field_name("value")
                if name is None or name.type != "identifier":
                    continue
                whole = outer if len(parts) == 1 else part
                fn = _function_in(value)
                if fn is not None:
                    body = fn.child_by_field_name("body")
                    # inside a function a one-line arrow is that function's own code, as a lambda is in Python
                    if top or (body is not None and body.type == "statement_block"):
                        out.append((_text(name), "function", whole, part, fn, None, name))
                    continue
                plain = _unwrap(value)
                if top and plain is not None and plain.type == "object" and _members(plain):
                    out.append((_text(name), "class", whole, part, None, plain, name))
            return out
        if calls:
            call = _named_call(stmt)
            if call is not None:
                return [(call[0], "function", outer, outer, call[1], None, None)]
        return []

    def scan(block, prefix: str, tdepth: int, top: bool, calls: bool) -> None:
        for stmt in block.named_children:
            if stmt.type == "comment":
                continue
            items = declared(stmt, top, calls)
            if not items:
                if top:
                    loose.append(stmt)
                inside(stmt, prefix, tdepth)
                continue
            if top:
                flush()
            for name, kind, outer, decl, fn, members, name_node in items:
                qual = add(name, kind, outer, decl, fn, prefix, tdepth, name_node)
                if members is not None:
                    for m_name, m_node, m_fn in _members(members):
                        m_qual = add(m_name, "method", m_node, m_node, m_fn, f"{qual}.", tdepth + 1, m_node.child_by_field_name("name") or m_node.child_by_field_name("key"))
                        body = m_fn.child_by_field_name("body")
                        if body is not None and body.type == "statement_block":
                            scan(body, f"{m_qual}.", tdepth + 2, False, False)
                elif fn is not None:
                    body = fn.child_by_field_name("body")
                    if body is not None and body.type == "statement_block":
                        scan(body, f"{qual}.", tdepth + 1, False, decl is outer and outer.type == "expression_statement")

    def inside(node, prefix: str, tdepth: int) -> None:
        """Blocks under a statement that is not a symbol (an if, a loop, a try): names declared there count too."""
        for child in node.named_children:
            if child.type == "statement_block":
                scan(child, prefix, tdepth, False, False)
            elif child.type not in FUNCS and child.type not in CLASSES and child.named_child_count:
                inside(child, prefix, tdepth)

    def flush() -> None:
        if loose:
            imports_only = all(s.type == "import_statement" or (s.type == "export_statement" and s.child_by_field_name("source") is not None) for s in loose)
            parsed.runs.append(Run(kind="imports" if imports_only else "module", start=loose[0].start_point[0] + 1, end=loose[-1].end_point[0] + 1))
            loose.clear()

    scan(root, "", 0, True, True)
    flush()

    outers = {outer.id: sym.qual for sym, outer, *_ in found}
    for sym, outer, decl, fn, name_node in found:
        if fn is not None:
            sym.nesting = _nesting(fn, 0, named)
            sym.params = _params(fn)
        if detail:
            sym.statements = _statements(decl)
            sym.own = _digest("\x1f".join(tokens(outer, stop=outers)))
            sym.full = _digest("\x1f".join(tokens(decl, drop=frozenset({name_node.id}) if name_node is not None else frozenset())))
            sym.node = decl
    parsed.symbols = [sym for sym, *_ in found]

    for stmt in root.named_children:
        source_node = stmt.child_by_field_name("source") if stmt.type in ("import_statement", "export_statement") else None
        if source_node is None:
            continue
        names: list[str] = []
        bound: list[str] = []
        for sub in _walk(stmt) if stmt.type == "import_statement" else ():
            if sub.type == "import_specifier":
                name, alias = sub.child_by_field_name("name"), sub.child_by_field_name("alias")
                if name is not None:
                    names.append(_text(name))
                    bound.append(_text(alias or name))
            elif sub.type == "namespace_import":
                bound.extend(_text(c) for c in sub.named_children if c.type == "identifier")
            elif sub.type == "import_clause":
                for c in sub.named_children:
                    if c.type == "identifier":  # the default import
                        names.append("default")
                        bound.append(_text(c))
        parsed.imports.append(Import(_spec(source_node), tuple(names), 0, False, tuple(bound)))
    if "import(" in source or "require(" in source:
        for sub in _walk(root):
            if sub.type != "call_expression":
                continue
            callee, args = sub.child_by_field_name("function"), sub.child_by_field_name("arguments")
            if callee is None or args is None or not (callee.type == "import" or _text(callee) == "require"):
                continue
            first = args.named_children[0] if args.named_children else None
            if first is not None and first.type == "string":
                parsed.imports.append(Import(_spec(first), (), 0, True, ()))
    return parsed


def _spec(string_node) -> str:
    return "".join(_text(c) for c in string_node.named_children) or _text(string_node).strip("'\"`")


def module_of(path: str) -> str | None:
    """A file's name as other files import it: its path without the extension."""
    if not path.endswith(EXT):
        return None
    return path.rsplit(".", 1)[0]


def aliases(configs: dict[str, str]) -> list[tuple[str, str, bool]]:
    """(prefix, folder, exact) for every import alias the tsconfig files declare, e.g. ("@/", "src/", False)."""
    out: list[tuple[str, str, bool]] = []
    for path in sorted(configs):
        text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", configs[path], flags=re.S)
        try:
            options = json.loads(re.sub(r",(\s*[}\]])", r"\1", text)).get("compilerOptions") or {}
        except (ValueError, AttributeError):
            continue
        home = posixpath.join(posixpath.dirname(path), options.get("baseUrl", "."))
        for key, targets in (options.get("paths") or {}).items():
            if not targets or not isinstance(targets[0], str):
                continue
            star = key.endswith("*")
            target = posixpath.normpath(posixpath.join(home, targets[0].rstrip("*")))
            out.append((key[:-1] if star else key, "" if target == "." else target + ("/" if star else ""), not star))
        if "baseUrl" in options:  # a bare name may also be a path from baseUrl
            base = posixpath.normpath(home)
            out.append(("", "" if base == "." else base + "/", False))
    return out


def resolve(spec: str, importer: str, known: set[str], alias: list[tuple[str, str, bool]]) -> str | None:
    """The file of this repo an import names, or None for a package from outside."""
    if spec.startswith("."):
        targets = [posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))]
    else:
        targets = [folder + spec[len(prefix) :] for prefix, folder, exact in alias if (spec == prefix if exact else spec.startswith(prefix))]
    for target in targets:
        target = posixpath.normpath(target)
        stem = re.sub(r"\.(tsx?|jsx?|mjs|cjs|mts|cts)$", "", target)
        for candidate in (target, stem, f"{target}/index", f"{stem}/index"):
            if candidate in known:
                return candidate
    return None


def signs(source: str, path: str, sdk_names: set[str], near_names: set[str], hosts: tuple[str, ...]) -> list[tuple[int, int, int, str]]:
    """(first line, last line, level, what) for every sign of a model or an agent in one file."""
    from . import aisigns

    if not READY:
        return []
    root = _PARSERS[path.endswith(JSX_EXT)].parse(source.encode("utf-8")).root_node
    imports = {row for stmt in root.named_children if stmt.type == "import_statement" for row in range(stmt.start_point[0], stmt.end_point[0] + 1)}
    out: list[tuple[int, int, int, str]] = []
    for node in _walk(root):
        kind, row = node.type, node.start_point[0]
        if kind == "string_fragment":
            value = _text(node)
            if 3 < len(value) <= 300:
                if any(host in value for host in hosts):
                    out.append((row + 1, node.end_point[0] + 1, 2, aisigns.CALLS))
                elif len(value) <= 120 and aisigns.MODEL_ID.search(value):
                    out.append((row + 1, node.end_point[0] + 1, 2, aisigns.MODEL))
            continue
        if kind not in ("identifier", "property_identifier", "shorthand_property_identifier") or row in imports:
            continue
        word, plain, holder = _text(node), kind != "property_identifier", node.parent
        if plain and word in sdk_names:
            out.append((row + 1, row + 1, 2, aisigns.CALLS))
        elif "prompt" in word.lower():
            # a thing named for a prompt is one whole: the declaration, the function, the pair
            label = holder.child_by_field_name("name") or holder.child_by_field_name("key") if holder is not None else None
            whole = holder if label is not None and label.id == node.id else node
            out.append((whole.start_point[0] + 1, whole.end_point[0] + 1, 2, aisigns.PROMPT))
        elif plain and word in near_names:
            out.append((row + 1, row + 1, 1, aisigns.NEAR))
        elif aisigns.JS_TOOL.fullmatch(word):
            callee = holder if holder is not None and holder.type == "member_expression" else node
            call = callee.parent
            if call is not None and call.type == "call_expression" and (called := call.child_by_field_name("function")) is not None and called.id == callee.id:
                out.append((call.start_point[0] + 1, call.end_point[0] + 1, 2, aisigns.AGENT_TOOL))
    return out
