"""Turn two commits into one model of the change."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import conventions, pycode, readers, tscode
from .conventions import Config
from .gitio import Git

BULK_ROWS = 4000  # a file with more changed-view rows than this is drawn as one short block
BULK_SHOWN = 120
LINE_CHARS = 300

STATUS = {"unchanged": 0, "changed": 1, "added": 2, "removed": 3, "moved": 4, "moved_out": 5, "copied": 6, "was": 7}
KIND = {"function": 0, "method": 1, "class": 2, "imports": 3, "module": 4, "file": 5}
COPY_MIN_STATEMENTS = 5
MOVE_MIN_STATEMENTS = 3


@dataclass
class Block:
    kind: str
    name: str
    status: str = "unchanged"
    before: tuple[int, int] | None = None  # rows [start, end) in the file's column
    after: tuple[int, int] | None = None
    tdepth: int = 0
    nesting: int = 0
    plus: int = 0
    minus: int = 0
    link: Block | None = None  # where it moved from or to, or what it copies
    params: int = 0
    lines: tuple[int, int] | None = None  # first and last line in the new file
    author: str = ""
    author_share: int = 0
    ai: int = 0  # 2 calls a model or carries what it reads, 1 one import away
    edited: bool = False
    score: float = 0.0
    file: FileRec | None = field(default=None, repr=False)
    symbol: pycode.Symbol | None = field(default=None, repr=False)
    index: int = -1


@dataclass
class FileRec:
    path: str
    old_path: str | None
    status: str  # A M D R or = (untouched)
    kind: str
    band: str
    unit: str
    module: str | None
    rows: int = 0
    lines: int = 0
    blocks: list[Block] = field(default_factory=list)
    row_status: str = ""
    indents: list[int] = field(default_factory=list)
    lengths: list[int] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    risk: int = 0
    risk_name: str = ""
    tested: bool | None = None
    fan_in: int = 0
    plus: int = 0
    minus: int = 0
    author: str = ""
    author_share: int = 0
    ai: int = 0
    ai_tags: list[str] = field(default_factory=list)
    ai_changed: list[str] = field(default_factory=list)  # signs on lines this change wrote
    version: str = ""  # of a changed file: its content at head (at base when deleted)
    head_row: list[int] = field(default_factory=list, repr=False)
    parse: str = "na"
    bulk: bool = False
    index: int = -1

    @property
    def touched(self) -> bool:
        return self.status != "="


def decode(data: bytes) -> str | None:
    if b"\0" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace")


def union_rows(base: list[str], head: list[str], hunks: list[tuple[int, int, int, int]]):
    """One column for both versions: every line of either side gets a row."""
    status: list[str] = []
    text: list[str] = []
    base_row = [0] * len(base)
    head_row = [0] * len(head)
    i = j = 0  # 0-based next line of base and head
    for a, b, _c, d in hunks:
        stop = (a - 1) if b else a
        while i < stop and i < len(base) and j < len(head):
            base_row[i] = head_row[j] = len(status)
            status.append("=")
            text.append(head[j])
            i += 1
            j += 1
        for _ in range(b):
            if i < len(base):
                base_row[i] = len(status)
                status.append("-")
                text.append(base[i])
                i += 1
        for _ in range(d):
            if j < len(head):
                head_row[j] = len(status)
                status.append("+")
                text.append(head[j])
                j += 1
    while i < len(base) and j < len(head):
        base_row[i] = head_row[j] = len(status)
        status.append("=")
        text.append(head[j])
        i += 1
        j += 1
    while i < len(base):
        base_row[i] = len(status)
        status.append("-")
        text.append(base[i])
        i += 1
    while j < len(head):
        head_row[j] = len(status)
        status.append("+")
        text.append(head[j])
        j += 1
    return "".join(status), text, base_row, head_row


def _span(rows: list[int], start: int, end: int) -> tuple[int, int] | None:
    """Lines start..end (1-based, inclusive) as rows [first, last + 1)."""
    if not rows or start < 1:
        return None
    end = min(end, len(rows))
    if end < start:
        return None
    return rows[start - 1], rows[end - 1] + 1


class Builder:
    def __init__(self, git: Git, base: str, head: str, config: Config):
        self.git = git
        self.base = base
        self.head = head
        self.config = config
        self.files: list[FileRec] = []
        self.by_path: dict[str, FileRec] = {}
        self._fast: dict[tuple, pycode.Parsed] = {}
        self._detail: dict[tuple, pycode.Parsed] = {}
        self._alias: dict[int, list] = {}
        self._text: dict[str, str | None] = {}
        self.unit_fanin: dict[str, int] = {}

    # -- reading ---------------------------------------------------------------

    def text(self, sha: str) -> str | None:
        if sha not in self._text:
            self._text[sha] = decode(self.git.blob(sha))
        return self._text[sha]

    def _read(self, store: dict, path: str, sha: str, detail: bool) -> pycode.Parsed:
        reader, key = readers.for_path(path), (sha, path.rsplit(".", 1)[-1])
        if key not in store:
            source = self.text(sha) if reader else None
            store[key] = reader.parse(source, detail=detail, path=path) if source is not None else pycode.Parsed(ok=False)
        return store[key]

    def fast(self, path: str, sha: str) -> pycode.Parsed:
        return self._read(self._fast, path, sha, False)

    def detail(self, path: str, sha: str) -> pycode.Parsed:
        return self._read(self._detail, path, sha, True)

    # -- the model ---------------------------------------------------------------

    def build(self, *, whole_repo: bool = True, cache=None) -> dict:
        """`cache`: a file for the blame cache, None for no cache, False to skip authorship."""
        git = self.git
        self.head_tree = git.tree(self.head)
        self.base_tree = git.tree(self.base)
        self.roots = conventions.detect_roots(list(self.head_tree), self.config)
        changes = git.changes(self.base, self.head)
        hunks, binary = git.hunks(self.base, self.head)

        removed: list[Block] = []
        added: list[Block] = []
        for status, old, new in changes:
            self._touched_file(status, old, new, hunks.get(new or old or "", []), binary, removed, added)
        self._match_moves(removed, added)
        if whole_repo:
            touched = {f.path for f in self.files}
            for path in sorted(self.head_tree):
                if path not in touched and readers.for_path(path):
                    self._untouched_file(path)
        self._copies(added)
        for rec in self.files:
            rec.blocks.sort(key=lambda b: (b.tdepth, (b.after or b.before or (0, 0))[0]))
        self.files.sort(key=lambda f: f.path)
        for i, rec in enumerate(self.files):
            rec.index = i
            for j, block in enumerate(rec.blocks):
                block.index = j
        edges = self._imports()
        self._ai()
        return {
            "files": self.files,
            "edges": edges,
            "unit_fanin": self.unit_fanin,
            "authors": self._authors(cache),
            "new_dirs": self._new_dirs(),
        }

    def _new_dirs(self) -> list[dict]:
        """Folders this change created: the highest folder on a new file's path that held nothing before."""
        before: set[str] = set()
        for path in self.base_tree:
            parts = path.split("/")
            for i in range(1, len(parts)):
                before.add("/".join(parts[:i]))
        found: dict[str, list[int]] = {}
        for rec in self.files:
            if rec.status not in ("A", "R"):
                continue
            parts = rec.path.split("/")
            for i in range(1, len(parts)):
                folder = "/".join(parts[:i])
                if folder not in before:
                    entry = found.setdefault(folder, [0, 0])
                    entry[0] += 1
                    entry[1] += rec.lines
                    break
        return [{"p": folder, "files": n, "lines": lines} for folder, (n, lines) in sorted(found.items())]

    def _ai(self) -> None:
        """Mark the files and blocks that call a model, carry what a model reads, or stand one import away."""
        import ast

        from . import aisigns

        sdks = aisigns.SDKS | set(self.config.ai_sdks)
        hosts = (*aisigns.HOSTS, *self.config.ai_hosts)
        modules = {m: p for p in self.head_tree if (m := conventions.module_of(p, self.roots))}

        def resolve(dotted: str) -> str | None:
            parts = dotted.split(".")
            while parts:
                if ".".join(parts) in modules:
                    return modules[".".join(parts)]
                parts.pop()
            return None

        code = [f for f in self.files if readers.for_path(f.path) and f.path in self.head_tree and f.kind != "test"]
        known, alias = set(modules), self._aliases(self.head_tree)
        js_sdks = aisigns.JS_SDKS | set(self.config.ai_sdks)
        sdk_names: dict[str, set[str]] = {}
        callers: set[str] = set()
        hinted: set[str] = set()
        for rec in code:
            python = rec.path.endswith(".py")
            parsed = self.fast(rec.path, self.head_tree[rec.path])
            names = set()
            for imp in parsed.imports:
                if (imp.level == 0 and aisigns.is_sdk(imp.module, sdks)) if python else aisigns.is_js_sdk(imp.module, js_sdks):
                    names.update(imp.bound)
            sdk_names[rec.path] = names
            source = self.text(self.head_tree[rec.path]) or ""
            if aisigns.HINT.search(source) or "prompt" in rec.path.rsplit("/", 1)[-1].lower():
                hinted.add(rec.path)
            # JavaScript can call an address with no import at all; Python needs a client
            reaches_out = not python or any(imp.level == 0 and imp.module.split(".")[0] in aisigns.CLIENTS for imp in parsed.imports)
            if names or (reaches_out and any(host in source for host in hosts)):
                callers.add(rec.path)
        for rec in code:
            python = rec.path.endswith(".py")
            parsed = self.fast(rec.path, self.head_tree[rec.path])
            package = rec.module if rec.path.endswith("/__init__.py") else (rec.module or "").rpartition(".")[0]
            near: set[str] = set()
            for imp in parsed.imports:
                if not python:
                    target = modules.get(tscode.resolve(imp.module, rec.path, known, alias) or "")
                    if target in callers and target != rec.path:
                        near.update(imp.bound)
                    continue
                base = imp.module
                if imp.level:
                    up = package.split(".") if package else []
                    up = up[: len(up) - (imp.level - 1)] if imp.level > 1 else up
                    base = ".".join([*up, imp.module] if imp.module else up)
                if not imp.names:
                    if resolve(base) in callers and resolve(base) != rec.path:
                        near.update(imp.bound)
                    continue
                for name, local in zip(imp.names, imp.bound):
                    target = resolve(f"{base}.{name}" if base else name)
                    if target in callers and target != rec.path:
                        near.add(local)
            if not (sdk_names[rec.path] or near or rec.path in hinted):
                continue
            source = self.text(self.head_tree[rec.path]) or ""
            try:
                if python:
                    found = aisigns.hits(ast.parse(source), sdk_names[rec.path], near, hosts)
                else:
                    found = tscode.signs(source, rec.path, sdk_names[rec.path], near, hosts)
            except (SyntaxError, ValueError, RecursionError):
                continue
            if "prompt" in rec.path.rsplit("/", 1)[-1].lower():
                found.append((1, 10**9, 2, aisigns.PROMPT))
            if not found:
                continue
            rec.ai = max(level for _, _, level, _ in found)
            rec.ai_tags = sorted({what for _, _, _, what in found})
            for block in rec.blocks:
                if block.lines and block.after is not None:
                    first, last = block.lines
                    block.ai = max((level for a, b, level, _ in found if a <= last and b >= first), default=0)
            if rec.touched and rec.head_row and rec.row_status:
                written = {
                    what
                    for a, b, level, what in found
                    if level == 2 and any(rec.row_status[rec.head_row[line - 1]] == "+" for line in range(a, min(b, len(rec.head_row)) + 1))
                }
                rec.ai_changed = sorted(written)
        for rec in self.files:  # prompts kept outside Python: a template or a text file named for it
            if not readers.for_path(rec.path) and "prompt" in rec.path.lower() and rec.kind != "test":
                rec.ai, rec.ai_tags = 2, [aisigns.PROMPT]
                rec.ai_changed = [aisigns.PROMPT] if rec.touched and rec.status != "D" else []
                for block in rec.blocks:
                    block.ai = 2

    def _authors(self, cache) -> list[dict]:
        """Give every block and file the person who wrote most of it; return the people, most lines first."""
        if cache is False:
            return []
        from . import authors

        wanted = {f.path: self.head_tree[f.path] for f in self.files if f.path in self.head_tree and not f.bulk}
        by_line = authors.lines_by_author(self.git.repo, self.head, wanted, cache, self.config.authors)
        totals: dict[str, int] = {}
        for rec in self.files:
            lines = by_line.get(rec.path)
            if not lines:
                continue
            for name in lines:
                if name:
                    totals[name] = totals.get(name, 0) + 1
            rec.author, rec.author_share = authors.majority(lines, 1, len(lines))
            for block in rec.blocks:
                if block.lines and block.after is not None:
                    block.author, block.author_share = authors.majority(lines, *block.lines)
                elif block.kind == "file" and block.after is not None:
                    block.author, block.author_share = rec.author, rec.author_share
        return [{"name": name, "lines": count} for name, count in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))]

    def _new_file(self, path: str, old: str | None, status: str) -> FileRec:
        kind = conventions.kind_of(path)
        band, unit = conventions.place(path, self.roots, self.config.unit_depth)
        tier, reason = conventions.risk_of(path, kind, self.config)
        rec = FileRec(
            path=path,
            old_path=old if old != path else None,
            status=status,
            kind=kind,
            band=band,
            unit=unit,
            module=conventions.module_of(path, self.roots),
            risk=tier,
            risk_name=reason,
        )
        self.files.append(rec)
        self.by_path[path] = rec
        return rec

    def _untouched_file(self, path: str) -> None:
        rec = self._new_file(path, None, "=")
        sha = self.head_tree[path]
        source = self.text(sha) or ""
        rec.lines = rec.rows = source.count("\n") + (1 if source and not source.endswith("\n") else 0)
        parsed = self.fast(path, sha)
        rec.parse = "ok" if parsed.ok else "error"
        for sym in parsed.symbols:
            span = (sym.start - 1, min(sym.end, rec.rows))
            rec.blocks.append(
                Block(sym.kind, sym.qual, before=span, after=span, tdepth=sym.tdepth, nesting=sym.nesting, params=sym.params, file=rec, symbol=sym, lines=(sym.start, sym.end))
            )
        for run in parsed.runs:
            span = (run.start - 1, min(run.end, rec.rows))
            rec.blocks.append(Block(run.kind, run.kind, before=span, after=span, file=rec, lines=(run.start, run.end)))

    def _touched_file(self, status, old, new, hunks, binary, removed, added) -> None:
        path = new or old
        rec = self._new_file(path, old, status)
        base_sha = self.base_tree.get(old) if old else None
        head_sha = self.head_tree.get(new) if new else None
        rec.version = (head_sha or base_sha or "")[:12]
        base_text = self.text(base_sha) if base_sha else ""
        head_text = self.text(head_sha) if head_sha else ""
        if path in binary or base_text is None or head_text is None:
            rec.bulk = True
            rec.rows = 12
            rec.parse = "binary"
            self._file_block(rec, status)
            return
        base_lines = base_text.splitlines()
        head_lines = head_text.splitlines()
        row_status, text, base_row, head_row = union_rows(base_lines, head_lines, hunks)
        rec.lines = len(head_lines) if new else len(base_lines)
        rec.plus = row_status.count("+")
        rec.minus = row_status.count("-")
        reader = readers.for_path(path)
        if len(row_status) > BULK_ROWS and not reader:
            rec.bulk = True
            rec.rows = BULK_SHOWN
            self._file_block(rec, status)
            return
        rec.rows = len(row_status)
        rec.row_status = row_status
        rec.head_row = head_row
        rec.text = [line[:LINE_CHARS] for line in text]
        rec.indents, rec.lengths = pycode.line_shapes(text)
        if not reader:
            self._file_block(rec, status)
            return

        # a file that changed its language with its name has no "before" to match against
        before = self.detail(old, base_sha) if base_sha and readers.for_path(old) is reader else pycode.Parsed(ok=True)
        after = self.detail(new, head_sha) if head_sha else pycode.Parsed(ok=True)
        if not (before.ok and after.ok):
            rec.parse = "error"
            self._file_block(rec, status)
            return
        rec.parse = "ok"

        old_syms = {s.qual: s for s in before.symbols}
        blocks: list[Block] = []
        for sym in after.symbols:
            was = old_syms.pop(sym.qual, None)
            block = Block(sym.kind, sym.qual, tdepth=sym.tdepth, nesting=sym.nesting, params=sym.params, file=rec, symbol=sym)
            block.after = _span(head_row, sym.start, sym.end)
            block.lines = (sym.start, sym.end)
            if was is None:
                block.status = "added"
                added.append(block)
            else:
                block.before = _span(base_row, was.start, was.end)
                block.status = "unchanged" if was.own == sym.own else "changed"
            blocks.append(block)
        for sym in old_syms.values():
            block = Block(sym.kind, sym.qual, status="removed", tdepth=sym.tdepth, nesting=sym.nesting, params=sym.params, file=rec, symbol=sym)
            block.before = _span(base_row, sym.start, sym.end)
            blocks.append(block)
            removed.append(block)

        # each changed row goes to the innermost symbol that holds it
        n = rec.rows
        owner_after: list[Block | None] = [None] * n
        owner_before: list[Block | None] = [None] * n
        for block in sorted(blocks, key=lambda b: b.tdepth):
            if block.after:
                for r in range(*block.after):
                    owner_after[r] = block
            if block.before:
                for r in range(*block.before):
                    owner_before[r] = block
        for r, mark in enumerate(row_status):
            holder = owner_after[r] if mark == "+" else owner_before[r] if mark == "-" else None
            if holder is not None:
                if mark == "+":
                    holder.plus += 1
                else:
                    holder.minus += 1
        for block in blocks:
            if block.status == "unchanged" and (block.plus or block.minus):
                has_children = any(
                    other is not block and other.name.startswith(block.name + ".") for other in blocks
                )
                if not has_children:
                    block.status = "changed"
                    block.edited = True  # comments or layout only

        # module-level runs, each side on its own
        for run in after.runs:
            span = _span(head_row, run.start, run.end)
            if span is None:
                continue
            marks = row_status[span[0] : span[1]]
            kept = marks.replace("-", "")
            state = "added" if kept and set(kept) == {"+"} else "changed" if set(marks) - {"="} else "unchanged"
            block = Block(run.kind, run.kind, status=state, after=span, file=rec, lines=(run.start, run.end))
            block.plus, block.minus = marks.count("+"), marks.count("-")
            blocks.append(block)
        for run in before.runs:
            span = _span(base_row, run.start, run.end)
            if span is None:
                continue
            marks = row_status[span[0] : span[1]].replace("+", "")
            state = "removed" if marks and set(marks) == {"-"} else "was"
            blocks.append(Block(run.kind, run.kind, status=state, before=span, file=rec))
        rec.blocks = blocks

    def _file_block(self, rec: FileRec, status: str) -> None:
        span = (0, rec.rows)
        state = {"A": "added", "D": "removed"}.get(status, "changed")
        rec.blocks.append(
            Block(
                "file",
                rec.path.rsplit("/", 1)[-1],
                status=state,
                before=None if status == "A" else span,
                after=None if status == "D" else span,
                plus=rec.plus,
                minus=rec.minus,
                file=rec,
            )
        )

    # -- moves and copies ---------------------------------------------------------------

    @staticmethod
    def _pair(source: Block, target: Block, edited: bool, score: float) -> None:
        source.status = "moved_out"
        target.status = "moved"
        source.link, target.link = target, source
        target.edited = source.edited = edited
        target.score = source.score = score

    def _match_moves(self, removed: list[Block], added: list[Block]) -> None:
        def order(block: Block):
            return (block.file.path, (block.after or block.before)[0])

        def nearest(target: Block, candidates: list[Block]) -> Block:
            folder = target.file.path.rsplit("/", 1)[0]
            return min(
                candidates,
                key=lambda c: (c.name != target.name, not c.file.path.startswith(folder), order(c)),
            )

        # an identical body somewhere else
        def body(block: Block) -> tuple:
            return (readers.for_path(block.file.path), block.kind == "class", block.symbol.full)

        by_body: dict[tuple, list[Block]] = {}
        for block in removed:
            by_body.setdefault(body(block), []).append(block)
        for target in sorted(added, key=order):
            free = [c for c in by_body.get(body(target), []) if c.status == "removed"]
            if not free:
                continue
            same_name = [c for c in free if c.name == target.name]
            if same_name:
                self._pair(nearest(target, same_name), target, False, 1.0)
            elif target.symbol.statements >= MOVE_MIN_STATEMENTS:
                self._pair(nearest(target, free), target, False, 1.0)

        # a similar body: moved or renamed, then edited
        left = [b for b in removed if b.status == "removed"]
        right = [b for b in added if b.status == "added"]
        if not left or not right:
            return
        lang = {id(b): readers.for_path(b.file.path) for b in (*left, *right)}
        shapes = {id(b): lang[id(b)].shingles(b.symbol.node) for b in (*left, *right)}
        pairs: list[tuple[bool, float, tuple, tuple, Block, Block]] = []
        for source in left:
            s_set, s_len = shapes[id(source)]
            for target in right:
                if (source.kind == "class") != (target.kind == "class") or lang[id(source)] is not lang[id(target)]:
                    continue
                t_set, t_len = shapes[id(target)]
                both = len(s_set & t_set)
                if not both:
                    continue
                score = both / (len(s_set) + len(t_set) - both)
                floor = 0.8 if min(s_len, t_len) < 30 else 0.5
                if score >= floor:
                    pairs.append((source.name != target.name, -score, order(source), order(target), source, target))
        for _, neg, _, _, source, target in sorted(pairs, key=lambda p: p[:4]):
            if source.status == "removed" and target.status == "added":
                self._pair(source, target, True, round(-neg, 2))

    def _copies(self, added: list[Block]) -> None:
        """A new symbol whose code equals an existing one, local names and literal values aside."""
        fresh = [
            b
            for b in added
            if b.status == "added" and b.file.kind == "code" and b.symbol.statements >= COPY_MIN_STATEMENTS
        ]
        if not fresh:
            return
        def shape(block: Block) -> tuple:
            # a pasted copy keeps its number of lines and its nesting; cheap to compare across the whole repo
            return (readers.for_path(block.file.path), block.kind == "class", block.symbol.end - block.symbol.start, block.symbol.nesting)

        wanted = {shape(b) for b in fresh}
        pool: dict[tuple, list[Block]] = {}
        for rec in self.files:
            if rec.kind != "code":
                continue
            for block in rec.blocks:
                sym = block.symbol
                if sym is None or block.after is None:
                    continue
                key = shape(block)
                if key in wanted:
                    pool.setdefault(key, []).append(block)

        hashes: dict[int, str] = {}

        def digest(block: Block) -> str:
            if id(block) not in hashes:
                node, reader = block.symbol.node, readers.for_path(block.file.path)
                if node is None:  # an untouched file was read without its trees
                    again = self.detail(block.file.path, self.head_tree[block.file.path])
                    node = next((s.node for s in again.symbols if s.qual == block.name), None)
                if node is None:
                    hashes[id(block)] = f"?{id(block)}"
                elif block.kind == "class":  # a class's field names are its meaning: only an identical one is a copy
                    hashes[id(block)] = reader.same_hash(node)
                else:
                    hashes[id(block)] = reader.copy_hash(node)
            return hashes[id(block)]

        for block in sorted(fresh, key=lambda b: (b.file.path, b.after[0])):
            key = shape(block)
            mine = digest(block)
            for other in sorted(pool.get(key, []), key=lambda b: (b.status == "added", b.file.path, b.after[0])):
                if other is block or other.status in ("copied", "moved") or other.name.startswith(block.name + "."):
                    continue
                if other.status == "added" and (other.file.path, other.after[0]) > (block.file.path, block.after[0]):
                    continue  # of two new twins, the later one is the copy
                if digest(other) == mine:
                    block.status = "copied"
                    block.link = other
                    break

    # -- imports ---------------------------------------------------------------

    def _edges(self, tree: dict[str, str]) -> tuple[dict[tuple[str, str], bool], dict[str, str]]:
        """(importing module, imported module) -> True when every such import sits inside a function; and module -> path."""
        modules = {name: path for path in tree if (name := conventions.module_of(path, self.roots))}
        known = set(modules)
        alias = self._aliases(tree)

        def resolve(dotted: str) -> str | None:
            parts = dotted.split(".")
            while parts:
                name = ".".join(parts)
                if name in known:
                    return name
                parts.pop()
            return None

        edges: dict[tuple[str, str], bool] = {}
        for name, path in modules.items():
            parsed = self.fast(path, tree[path])
            if not parsed.ok:
                continue
            python = path.endswith(".py")
            package = name if path.endswith("/__init__.py") else name.rpartition(".")[0]
            for imp in parsed.imports:
                if not python:
                    targets = {tscode.resolve(imp.module, path, known, alias)}
                else:
                    base = imp.module
                    if imp.level:
                        up = package.split(".") if package else []
                        up = up[: len(up) - (imp.level - 1)] if imp.level > 1 else up
                        base = ".".join([*up, imp.module] if imp.module else up)
                    targets = {resolve(f"{base}.{n}") if base else resolve(n) for n in imp.names} if imp.names else {resolve(base)}
                for target in targets:
                    if target and target != name:
                        key = (name, target)
                        edges[key] = edges.get(key, True) and imp.lazy
        return edges, modules

    def _aliases(self, tree: dict[str, str]) -> list:
        """The import aliases a tree's tsconfig files declare."""
        if id(tree) not in self._alias:
            configs = [p for p in tree if p.count("/") <= 2 and re.fullmatch(r"(tsconfig[^/]*|jsconfig)\.json", p.rsplit("/", 1)[-1])]
            self._alias[id(tree)] = tscode.aliases({p: self.text(tree[p]) or "" for p in configs})
        return self._alias[id(tree)]

    def _imports(self) -> list[dict]:
        before, before_paths = self._edges(self.base_tree)
        after, after_paths = self._edges(self.head_tree)
        by_module = {f.module: f for f in self.files if f.module}

        def home(module: str, paths: dict[str, str]) -> tuple[str, str]:
            rec = by_module.get(module)
            if rec is not None:
                return rec.unit, rec.kind
            path = paths.get(module, module)
            return conventions.place(path, self.roots, self.config.unit_depth)[1], conventions.kind_of(path)

        importers: dict[str, set[str]] = {}
        used_by: dict[str, set[str]] = {}
        for (src, dst), _lazy in after.items():
            src_unit, src_kind = home(src, after_paths)
            if src_kind != "test":
                importers.setdefault(dst, set()).add(src)
                dst_unit = home(dst, after_paths)[0]
                if dst_unit != src_unit:
                    used_by.setdefault(dst_unit, set()).add(src_unit)
        self.unit_fanin = {unit: len(users) for unit, users in used_by.items()}
        tests_touched = {f.module for f in self.files if f.touched and f.kind == "test" and f.status != "D" and f.module}
        tested_modules = {dst for (src, dst) in after if src in tests_touched}
        for rec in self.files:
            if rec.module:
                rec.fan_in = len(importers.get(rec.module, ()))
            if rec.touched and rec.kind == "code" and rec.status != "D" and rec.module:
                if any(b.status in ("changed", "added", "moved", "copied") for b in rec.blocks):
                    rec.tested = rec.module in tested_modules

        pairs: dict[tuple[str, str], dict] = {}

        def count(edges, paths, side: str) -> None:
            for (src, dst), lazy in edges.items():
                src_unit, src_kind = home(src, paths)
                dst_unit, _ = home(dst, paths)
                if src_unit == dst_unit or src_kind == "test":
                    continue
                pair = pairs.setdefault((src_unit, dst_unit), {"before": 0, "after": 0, "mods": []})
                pair[side] += 1
                other = after if side == "before" else before
                if (src, dst) not in other:
                    pair["mods"].append([src, dst, "-" if side == "before" else "+", lazy])

        count(before, before_paths, "before")
        count(after, after_paths, "after")
        return [
            {"from": src, "to": dst, **pair}
            for (src, dst), pair in sorted(pairs.items())
            if pair["mods"]
        ]
