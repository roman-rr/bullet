"""Read a repository through git objects only: no checkout, nothing written."""

from __future__ import annotations

import json
import re
import subprocess

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class GitError(RuntimeError):
    pass


class Git:
    def __init__(self, repo: str):
        self.repo = repo
        self._cat: subprocess.Popen | None = None

    def run(self, *args: str, check: bool = True) -> bytes:
        cmd = ["git", "-C", self.repo, "-c", "core.quotepath=off", *args]
        done = subprocess.run(cmd, capture_output=True)
        if check and done.returncode != 0:
            raise GitError(f"git {' '.join(args)}: {done.stderr.decode(errors='replace').strip()}")
        return done.stdout

    def text(self, *args: str, check: bool = True) -> str:
        return self.run(*args, check=check).decode("utf-8", errors="replace")

    def commit(self, name: str) -> str | None:
        out = self.run("rev-parse", "--verify", "--quiet", f"{name}^{{commit}}", check=False)
        return out.decode().strip() or None

    def merge_base(self, a: str, b: str) -> str:
        return self.text("merge-base", a, b).strip()

    def tree(self, rev: str) -> dict[str, str]:
        """path -> blob sha for every regular file at a commit."""
        files: dict[str, str] = {}
        for entry in self.run("ls-tree", "-r", "-z", rev).split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, sha = meta.decode().split()
            if kind == "blob" and mode != "120000":
                files[path.decode("utf-8", errors="replace")] = sha
        return files

    def changes(self, base: str, head: str) -> list[tuple[str, str | None, str | None]]:
        """(status, old path, new path); status is A, M, D or R."""
        raw = self.run("diff-tree", "-r", "-M", "-z", "--no-commit-id", "--name-status", base, head)
        parts = [p.decode("utf-8", errors="replace") for p in raw.split(b"\0") if p]
        out: list[tuple[str, str | None, str | None]] = []
        i = 0
        while i < len(parts):
            code = parts[i][0]
            if code in "RC":
                old, new = parts[i + 1], parts[i + 2]
                out.append(("R" if code == "R" else "A", old if code == "R" else None, new))
                i += 3
            else:
                path = parts[i + 1]
                out.append((code, None if code == "A" else path, None if code == "D" else path))
                i += 2
        return out

    def hunks(self, base: str, head: str) -> tuple[dict[str, list[tuple[int, int, int, int]]], set[str]]:
        """Per file (new path, or old path when deleted): hunks as (old start, old count, new start, new count)."""
        raw = self.text("diff", "-U0", "-M", "--no-color", "--no-ext-diff", base, head)
        result: dict[str, list[tuple[int, int, int, int]]] = {}
        binary: set[str] = set()
        old = new = None
        key: str | None = None
        skip = 0
        for line in raw.split("\n"):
            if skip:
                if not line.startswith("\\"):
                    skip -= 1
                continue
            if line.startswith("diff --git "):
                old = new = key = None
            elif line.startswith("rename from "):
                old = line[12:]
            elif line.startswith("rename to "):
                new = line[10:]
                key = new
                result.setdefault(key, [])
            elif line.startswith("--- "):
                name = line[4:].rstrip("\t")
                old = None if name == "/dev/null" else name[2:]
            elif line.startswith("+++ "):
                name = line[4:].rstrip("\t")
                new = None if name == "/dev/null" else name[2:]
                key = new or old
                if key is not None:
                    result.setdefault(key, [])
            elif line.startswith("Binary files "):
                found = re.match(r"Binary files (?:a/(.*?)|/dev/null) and (?:b/(.*?)|/dev/null) differ", line)
                if found:
                    binary.add(found.group(2) or found.group(1))
            else:
                hit = HUNK.match(line)
                if hit and key is not None:
                    a, b, c, d = (int(g) if g is not None else 1 for g in hit.groups())
                    result[key].append((a, b, c, d))
                    skip = b + d
        return result, binary

    def blob(self, sha: str) -> bytes:
        if self._cat is None:
            self._cat = subprocess.Popen(
                ["git", "-C", self.repo, "cat-file", "--batch"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
        stdin, stdout = self._cat.stdin, self._cat.stdout
        assert stdin is not None and stdout is not None
        stdin.write(sha.encode() + b"\n")
        stdin.flush()
        header = stdout.readline().split()
        if len(header) < 3:
            raise GitError(f"no object {sha}")
        size = int(header[2])
        data = stdout.read(size)
        stdout.read(1)
        return data

    def close(self) -> None:
        if self._cat is not None:
            if self._cat.stdin is not None:
                self._cat.stdin.close()
            self._cat.wait()
            self._cat = None

    def slug(self) -> str | None:
        url = self.text("remote", "get-url", "origin", check=False).strip()
        hit = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
        return hit.group(1) if hit else None


def pull_request(repo: str, number: int) -> dict:
    """Ask GitHub for a PR's commits, title and description. Read-only."""
    fields = "number,title,url,baseRefOid,headRefOid,mergeCommit,state,body,author,labels,baseRefName,headRefName,createdAt"
    done = subprocess.run(
        ["gh", "pr", "view", str(number), "--json", fields], cwd=repo, capture_output=True, text=True
    )
    if done.returncode != 0:
        raise GitError(f"gh pr view {number}: {done.stderr.strip()}")
    found = json.loads(done.stdout)
    found.update(
        author=(found.get("author") or {}).get("login", ""),
        labels=[label["name"] for label in found.get("labels") or []],
        state=found.get("state", "").lower(),
        base=found.pop("baseRefName", ""),
        branch=found.pop("headRefName", ""),
        opened=found.pop("createdAt", ""),
    )
    return found
