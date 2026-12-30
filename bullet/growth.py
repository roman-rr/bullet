"""How a repo grew: the lines of code in every package after each step on its main line, and who added them."""

from __future__ import annotations

import re
from collections import Counter

from . import conventions
from .conventions import Config
from .gitio import Git

RECORD, FIELD = "\x1e", "\x1f"
RENAME = re.compile(r"^(.*)\{(.*) => (.*)\}(.*)$")


def _paths(shown: str) -> tuple[str | None, str]:
    """(old path, new path) from the way --numstat writes a file, a rename included."""
    found = RENAME.match(shown)
    if found:
        head, old, new, tail = found.groups()
        return (head + old + tail).replace("//", "/"), (head + new + tail).replace("//", "/")
    if " => " in shown:
        old, new = shown.split(" => ", 1)
        return old, new
    return None, shown


def _is_code(path: str) -> bool:
    return path.rsplit(".", 1)[-1].lower() in conventions.CODE_EXT if "." in path.rsplit("/", 1)[-1] else False


def _log(git: Git, *args: str) -> list[tuple[list[str], list[tuple[int, int, str | None, str]]]]:
    """Commits oldest first: (sha, time, author, subject, body), and (added, deleted, old path, path) per code file."""
    raw = git.text("log", "--reverse", "--numstat", "-M", f"--format={RECORD}%H{FIELD}%ct{FIELD}%an{FIELD}%s{FIELD}%b{FIELD}", *args)
    out = []
    for record in raw.split(RECORD)[1:]:
        *fields, rest = record.split(FIELD)
        files = []
        for row in rest.splitlines():
            parts = row.split("\t", 2)
            if len(parts) != 3 or parts[0] == "-":  # a blank line, or a binary file
                continue
            old, new = _paths(parts[2])
            if _is_code(new) or (old is not None and _is_code(old)):
                files.append((int(parts[0]), int(parts[1]), old, new))
        out.append((fields, files))
    return out


def history(git: Git, head: str, config: Config) -> dict:
    """Every step of the main line: when, what, and how each package's lines and their writers changed."""
    roots = conventions.detect_roots(list(git.tree(head)), config)
    alias = config.authors

    def unit_of(path: str) -> str:
        return conventions.place(path, roots, config.unit_depth)[1]

    # who wrote what a merge brought in: every commit belongs to the first step of the main line that holds it
    parents = {line.split()[0]: line.split()[1:] for line in git.text("rev-list", "--parents", head).splitlines() if line}
    chain = git.text("rev-list", "--first-parent", "--reverse", head).split()
    on_chain = set(chain)
    owner: dict[str, int] = {}
    for i, sha in enumerate(chain):
        owner[sha] = i
        stack = list(parents.get(sha, [])[1:])
        while stack:
            commit = stack.pop()
            if commit in owner or commit in on_chain:
                continue
            owner[commit] = i
            stack.extend(parents.get(commit, []))
    wrote: list[Counter] = [Counter() for _ in chain]  # (path, author) -> lines added, per step
    for (sha, _when, author, *_), files in _log(git, "--no-merges", head):
        step = owner.get(sha)
        if step is None:
            continue
        author = alias.get(author, author)
        for added, _deleted, _old, path in files:
            if added:
                wrote[step][(path, author)] += added

    people: dict[str, int] = {}
    units: dict[str, int] = {}
    lines: Counter = Counter()  # path -> lines now
    by: dict[str, Counter] = {}  # path -> author -> lines added to it
    steps = []
    for i, ((sha, when, author, subject, body), files) in enumerate(_log(git, "--first-parent", "--diff-merges=first-parent", head)):
        merged = alias.get(author, author)
        title = subject
        if subject.startswith("Merge pull request") and body.strip():
            number = re.search(r"#(\d+)", subject)
            title = (f"#{number.group(1)} " if number else "") + body.strip().splitlines()[0]
        size: Counter = Counter()  # unit -> change of its lines
        share: Counter = Counter()  # (unit, author) -> change of the lines that author added
        mix = Counter()
        for (_path, name), count in wrote[i].items():
            mix[name] += count
        for added, deleted, old, path in files:
            if old is not None and old != path:  # the file moved: its lines and their writers go with it
                moved, writers = lines.pop(old, 0), by.pop(old, Counter())
                if _is_code(old):
                    size[unit_of(old)] -= moved
                    for name, count in writers.items():
                        share[(unit_of(old), name)] -= count
                if _is_code(path):
                    lines[path] += moved
                    size[unit_of(path)] += moved
                    by.setdefault(path, Counter()).update(writers)
                    for name, count in writers.items():
                        share[(unit_of(path), name)] += count
            if not _is_code(path):
                continue
            unit = unit_of(path)
            lines[path] += added - deleted
            size[unit] += added - deleted
            if added:
                # the step's lines in this file, split as the commits it holds wrote them
                own = {name: count for (p, name), count in wrote[i].items() if p == path} or dict(mix) or {merged: 1}
                total = sum(own.values())
                for name, count in own.items():
                    part = added * count / total
                    by.setdefault(path, Counter())[name] += part
                    share[(unit, name)] += part
            if lines[path] <= 0:  # the file is gone, and what was written in it
                for name, count in by.pop(path, Counter()).items():
                    share[(unit, name)] -= count
                lines.pop(path, None)
        changed = []
        for unit in sorted({*size, *(u for u, _ in share)}):
            writers = [[people.setdefault(name, len(people)), round(count)] for (u, name), count in share.items() if u == unit and round(count)]
            if size[unit] or writers:
                changed.append([units.setdefault(unit, len(units)), size[unit], writers])
        steps.append({"t": int(when), "c": sha[:10], "s": title[:120], "w": people.setdefault(max(mix, key=lambda name: mix[name]) if mix else merged, len(people)), "u": changed})
    return {"head": head, "units": list(units), "people": list(people), "steps": steps}
