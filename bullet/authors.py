"""Who wrote each line, from git blame. Slow the first time, then read from a cache kept beside the pictures.

Lines moved inside a file, or moved or copied from another file changed in the same commit, stay with the person
who wrote them (-M -C). Looking through every commit for copies (-C -C) costs twenty times more and finds little."""

from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HEAD = re.compile(r"^([0-9a-f]{40}) \d+ (\d+) (\d+)$")
VERSION = 2  # of the cache: raise it when the way of asking git changes


def _blame(repo: str, rev: str, path: str) -> list[list]:
    """[[first line, number of lines, author], ...] for one file."""
    done = subprocess.run(
        ["git", "-C", repo, "blame", "-w", "-M", "-C", "--incremental", rev, "--", path], capture_output=True
    )
    if done.returncode != 0:
        return []
    names: dict[str, str] = {}
    groups: list[list] = []
    sha = ""
    for line in done.stdout.decode("utf-8", errors="replace").split("\n"):
        hit = HEAD.match(line)
        if hit:
            sha = hit.group(1)
            groups.append([int(hit.group(2)), int(hit.group(3)), sha])
        elif line.startswith("author ") and sha:
            names[sha] = line[7:]
    return [[first, count, names.get(commit, "?")] for first, count, commit in groups]


def lines_by_author(
    repo: str, rev: str, files: dict[str, str], cache: Path | None, aliases: dict[str, str]
) -> dict[str, list[str]]:
    """path -> the author of each line (index 0 is line 1). `files` maps path to blob sha."""
    known: dict[str, list[list]] = {}
    if cache and cache.exists():
        try:
            stored = json.loads(cache.read_text())
            known = stored.get("blobs", {}) if stored.get("v") == VERSION else {}
        except (ValueError, OSError):
            known = {}
    missing = [path for path, sha in files.items() if f"{sha}:{path}" not in known]
    if missing:
        with ThreadPoolExecutor(8) as pool:
            for path, groups in zip(missing, pool.map(lambda p: _blame(repo, rev, p), missing)):
                known[f"{files[path]}:{path}"] = groups
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            keep = {f"{sha}:{path}" for path, sha in files.items()}
            cache.write_text(json.dumps({"v": VERSION, "blobs": {k: v for k, v in known.items() if k in keep}}))
    out: dict[str, list[str]] = {}
    for path, sha in files.items():
        groups = known.get(f"{sha}:{path}") or []
        size = max((first + count - 1 for first, count, _ in groups), default=0)
        authors = [""] * size
        for first, count, name in groups:
            name = aliases.get(name, name)
            for line in range(first - 1, first - 1 + count):
                authors[line] = name
        out[path] = authors
    return out


def majority(authors: list[str], first: int, last: int) -> tuple[str, int]:
    """(who wrote most of lines first..last, their share in percent)."""
    part = [a for a in authors[first - 1 : last] if a]
    if not part:
        return "", 0
    counts: dict[str, int] = {}
    for name in part:
        counts[name] = counts.get(name, 0) + 1
    name = max(sorted(counts), key=lambda n: counts[n])
    return name, round(100 * counts[name] / len(part))
