"""bullet <repo> <PR number | base..head>: write one HTML picture of a change."""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

from . import __version__, render
from .conventions import Config
from .gitio import Git, GitError, pull_request
from .model import Builder


def resolve(git: Git, repo: str, what: str) -> tuple[str, str, dict]:
    """(merge base, head, PR facts) for a PR number or a base..head range."""
    if ".." in what:
        left, right = what.split("..", 1)
        base, head = git.commit(left), git.commit(right)
        if not base or not head:
            raise GitError(f"unknown commit in {what!r}")
        return git.merge_base(base, head), head, {}
    pr = pull_request(repo, int(what.lstrip("#")))
    head = git.commit(pr["headRefOid"])
    base = git.commit(pr["baseRefOid"])
    merge = git.commit((pr.get("mergeCommit") or {}).get("oid") or "")
    if not head and merge:  # the branch is gone locally: the merge commit holds the same tree
        head, base = merge, git.commit(f"{merge}^1")
    if not head or not base:
        raise GitError(f"PR {what}: its commits are not in this clone; fetch them first")
    return git.merge_base(base, head), head, {"number": pr["number"], "title": pr["title"], "url": pr["url"]}


def serve(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bullet serve", description="Serve pictures at /<repo>/pull/<number> and /<repo>.")
    parser.add_argument("--repo", action="append", default=[], help="a clone on this machine, or owner/name on GitHub; repeatable")
    parser.add_argument("--data", help="where copies of repos, pictures and saved views are kept (default: local/serve)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8642)
    args = parser.parse_args(argv)
    import os

    from .server import serve as run

    sources = args.repo or [s for s in os.environ.get("BULLET_REPOS", "").split(",") if s.strip()]
    if not sources:
        parser.error("name at least one repo: --repo <path or owner/name>, or BULLET_REPOS")
    data = Path(args.data or os.environ.get("BULLET_DATA") or Path(__file__).resolve().parent.parent / "local" / "serve")
    run([s.strip() for s in sources], data, args.host, args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "serve":
        return serve(argv[1:])
    parser = argparse.ArgumentParser(prog="bullet", description=__doc__)
    parser.add_argument("repo", help="path to a git clone")
    parser.add_argument("change", help="a PR number, or base..head")
    parser.add_argument("--config", help="optional TOML with extra rules for this repo")
    parser.add_argument("--out", help="where to write the HTML (default: local/out/)")
    parser.add_argument("--json", action="store_true", help="also write the model as JSON beside the HTML")
    parser.add_argument("--pr-only", action="store_true", help="leave the rest of the repo out")
    parser.add_argument("--no-authors", action="store_true", help="skip reading who wrote each line")
    parser.add_argument("--open", action="store_true", help="open the page when done")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 12):
        parser.error("Bullet needs Python 3.12 or newer to read current Python syntax")

    repo = str(Path(args.repo).resolve())
    local = Path(__file__).resolve().parent.parent / "local"
    config = args.config or (str(local / f"{Path(repo).name}.toml") if (local / f"{Path(repo).name}.toml").exists() else None)
    cache = False if args.no_authors else local / "cache" / f"{Path(repo).name}-blame2.json"
    git = Git(repo)
    started = time.time()
    try:
        base, head, pr = resolve(git, repo, args.change)
        built = Builder(git, base, head, Config.load(config)).build(whole_repo=not args.pr_only, cache=cache)
        slug = git.slug()
    except GitError as exc:
        print(f"bullet: {exc}", file=sys.stderr)
        return 2
    finally:
        git.close()

    name = Path(repo).name
    label = f"#{pr['number']} {pr['title']}" if pr else f"{base[:8]}..{head[:8]}"
    meta = {
        "repo": name,
        "slug": slug,
        "pr": pr or None,
        "base": base,
        "head": head,
        "title": f"{name} {label}",
        "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "version": __version__,
    }
    data = render.payload(built["files"], built["edges"], meta, built["unit_fanin"], built["authors"], built["new_dirs"])
    stem = f"{name}-pr{pr['number']}" if pr else f"{name}-{base[:8]}-{head[:8]}"
    out = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "local" / "out" / f"{stem}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render.html(data))
    if args.json:
        out.with_suffix(".json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    touched = sum(1 for f in built["files"] if f.touched)
    print(f"{out}  ({touched} files in the change, {len(built['files'])} drawn, {time.time() - started:.1f} s)")
    if args.open:
        subprocess.run(["open", str(out)], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
