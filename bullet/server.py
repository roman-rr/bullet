"""Serve pictures by address: /<repo>/pull/<number>, /<repo>/compare/<base>..<head>, /<repo>.

A repo is named by a path to a clone on this machine, or by owner/name on GitHub. The server never writes
to a clone it was given: it keeps its own bare copy under the data folder and fetches into that.
Pictures are cached by the two commits they show. The one saved view of each repo is kept in SQLite.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, growth, render
from .conventions import Config
from .gitio import Git, GitError
from .model import Builder

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$")
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Bullet</title>
<body style="font:15px/1.6 -apple-system,sans-serif;background:#0b0c0e;color:#c9d1d9;max-width:680px;margin:60px auto;padding:0 20px">
<style>a{{color:#56b4e9}} input{{font:inherit;background:#14171b;color:inherit;border:1px solid #343a43;border-radius:6px;padding:4px 8px;width:90px}}
button{{font:inherit;background:#1b1f24;color:inherit;border:1px solid #343a43;border-radius:6px;padding:4px 10px}} li{{margin:10px 0}}</style>
<h2 style="letter-spacing:.08em">Bullet</h2>{body}</body></html>"""


def _build() -> str:
    """A short name for this exact code, so a picture drawn by older code is not served after a change."""
    digest = hashlib.blake2b(digest_size=6)
    for path in sorted(Path(__file__).parent.rglob("*")):
        if path.is_file() and path.suffix in (".py", ".js", ".css", ".html"):
            digest.update(path.read_bytes())
    return digest.hexdigest()


BUILD = _build()
# files the page may ask for by name; today one, the library that draws the charts of a description
STATIC = Path(os.environ.get("BULLET_STATIC") or Path(__file__).resolve().parent.parent / "static")
STATIC_FILES = {"mermaid.min.js": "text/javascript"}


def _token() -> str:
    """A GitHub token: from the environment, or from gh when it is installed and signed in."""
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    try:
        done = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


@dataclass
class Repo:
    name: str
    slug: str | None  # owner/name on GitHub
    seed: str | None  # a clone on this machine to copy from and to follow
    mirror: Path
    lock: threading.Lock = field(default_factory=threading.Lock)

    def git(self, *args: str, auth: str = "", check: bool = True) -> str:
        cmd = ["git", "-C", str(self.mirror)]
        if auth:
            basic = base64.b64encode(f"x-access-token:{auth}".encode()).decode()
            cmd += ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]
        done = subprocess.run([*cmd, *args], capture_output=True, text=True)
        if check and done.returncode != 0:
            raise GitError(f"git {args[0]}: {done.stderr.strip().splitlines()[-1] if done.stderr.strip() else 'failed'}")
        return done.stdout

    def ensure(self, token: str) -> None:
        """Make the server's own bare copy, once."""
        if (self.mirror / "HEAD").exists():
            return
        self.mirror.parent.mkdir(parents=True, exist_ok=True)
        if self.seed:
            subprocess.run(["git", "clone", "--quiet", "--bare", self.seed, str(self.mirror)], check=True, capture_output=True)
            if self.slug:
                self.git("remote", "set-url", "origin", f"https://github.com/{self.slug}.git")
        else:
            subprocess.run(["git", "init", "--quiet", "--bare", str(self.mirror)], check=True, capture_output=True)
            self.git("remote", "add", "origin", f"https://github.com/{self.slug}.git")
            self.git("fetch", "--quiet", "origin", "+refs/heads/*:refs/heads/*", auth=token)

    def refresh(self, token: str, pull: int | None = None) -> str:
        """Bring in new commits. Returns a note when GitHub could not be reached."""
        note = ""
        if self.seed:
            self.git("fetch", "--quiet", self.seed, "+refs/heads/*:refs/seed/*", check=False)
        if self.slug:
            specs = ["+refs/heads/*:refs/heads/*"]
            if pull is not None:
                specs.append(f"+refs/pull/{pull}/head:refs/pull/{pull}/head")
            try:
                self.git("fetch", "--quiet", "origin", *specs, auth=token)
            except GitError as exc:
                note = str(exc)
        return note

    def commit(self, name: str) -> str | None:
        for candidate in (name, f"refs/seed/{name}", f"refs/heads/{name}"):
            out = self.git("rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}", check=False).strip()
            if out:
                return out
        return None

    def default_branch(self) -> str:
        for name in ("main", "master"):
            if self.commit(name):
                return name
        return self.git("symbolic-ref", "--short", "HEAD", check=False).strip() or "main"


class App:
    def __init__(self, data: Path, sources: list[str]):
        self.data = data
        self.token = _token()
        self.repos: dict[str, Repo] = {}
        for source in sources:
            self.add(source)
        data.mkdir(parents=True, exist_ok=True)
        self.db_lock = threading.Lock()
        with self._db() as db:
            db.execute("create table if not exists views (repo text primary key, body text not null, saved_at text not null)")

    def add(self, source: str) -> None:
        """`source` is a path to a clone, or owner/name on GitHub."""
        path = Path(source).expanduser()
        if path.exists():
            url = subprocess.run(["git", "-C", str(path), "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
            hit = SLUG.search(url)
            name = path.resolve().name
            self.repos[name] = Repo(name, hit.group(1) if hit else None, str(path.resolve()), self.data / "mirrors" / f"{name}.git")
        elif re.fullmatch(r"[\w.-]+/[\w.-]+", source):
            name = source.split("/", 1)[1]
            seed = Path("/seed") / name  # in a container, a clone can be mounted here to save the first download
            self.repos[name] = Repo(name, source, str(seed) if seed.exists() else None, self.data / "mirrors" / f"{name}.git")
        else:
            raise SystemExit(f"bullet: {source!r} is neither a clone on this machine nor owner/name")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.data / "bullet.db")

    # -- GitHub ---------------------------------------------------------------

    def _api(self, path: str) -> dict | None:
        request = urllib.request.Request(f"https://api.github.com{path}", headers={"Accept": "application/vnd.github+json", "User-Agent": "bullet"})
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return json.load(answer)
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None

    # -- pictures ---------------------------------------------------------------

    def picture(self, repo: Repo, base: str, head: str, meta: dict, fresh: bool = False) -> bytes:
        cached = self.data / "pictures" / repo.name / f"{base[:12]}-{head[:12]}-{BUILD}.html"
        if cached.exists() and not fresh:
            return cached.read_bytes()
        git = Git(str(repo.mirror))
        try:
            settings = self.data / f"{repo.name}.toml"
            config = Config.load(str(settings) if settings.exists() else None)
            built = Builder(git, base, head, config).build(cache=self.data / "cache" / f"{repo.name}-blame2.json")
        finally:
            git.close()
        meta = {
            "repo": repo.name,
            "slug": repo.slug,
            "pr": None,
            "base": base,
            "head": head,
            "title": repo.name,
            "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "version": __version__,
            "api": f"/api/view/{repo.name}",  # the page keeps its saved view here, not in the browser
            **meta,
        }
        data = render.payload(built["files"], built["edges"], meta, built["unit_fanin"], built["authors"], built["new_dirs"])
        page = render.html(data).encode()
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(page)
        return page

    def growth(self, repo: Repo) -> bytes:
        """The repo's packages after every step of its main line, for the page's Growth mode."""
        head = repo.commit(repo.default_branch())
        if not head:
            raise GitError("the repo has no commits yet")
        cached = self.data / "pictures" / repo.name / f"growth-{head[:12]}-{BUILD}.json"
        if cached.exists():
            return cached.read_bytes()
        git = Git(str(repo.mirror))
        try:
            settings = self.data / f"{repo.name}.toml"
            found = growth.history(git, head, Config.load(str(settings) if settings.exists() else None))
        finally:
            git.close()
        out = json.dumps(found, separators=(",", ":")).encode()
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(out)
        return out

    @staticmethod
    def _pull_facts(number: int, facts: dict) -> dict:
        """What the page shows of a pull request: its title, who opened it, where it goes, its description."""
        return {
            "number": number,
            "title": facts["title"],
            "url": facts["html_url"],
            "body": facts.get("body") or "",
            "author": (facts.get("user") or {}).get("login", ""),
            "state": "merged" if facts.get("merged_at") else facts.get("state", ""),
            "base": (facts.get("base") or {}).get("ref", ""),
            "branch": (facts.get("head") or {}).get("ref", ""),
            "labels": [label["name"] for label in facts.get("labels") or []],
            "opened": facts.get("created_at", ""),
        }

    def pull(self, repo: Repo, number: int, fresh: bool) -> bytes:
        note = repo.refresh(self.token, number)
        facts = self._api(f"/repos/{repo.slug}/pulls/{number}") if repo.slug else None
        head = repo.commit(f"refs/pull/{number}/head") or (repo.commit(facts["head"]["sha"]) if facts else None)
        if not head:
            raise GitError(f"pull request {number} was not found" + (f" ({note})" if note else ". A private repo needs a GitHub token."))
        if facts:
            base = repo.commit(facts["base"]["sha"]) or repo.commit(facts["base"]["ref"])
            pr = self._pull_facts(number, facts)
        else:
            base = repo.commit(repo.default_branch())
            pr = {"number": number, "title": "", "url": f"https://github.com/{repo.slug}/pull/{number}" if repo.slug else ""}
        if not base:
            raise GitError(f"the base of pull request {number} is not in the copy of the repo")
        merge_base = repo.git("merge-base", base, head).strip()
        if merge_base == head and not facts:
            raise GitError(f"pull request {number} is already merged; finding where it started needs a GitHub token")
        return self.picture(repo, merge_base, head, {"pr": pr, "title": f"{repo.name} #{number} {pr['title']}"}, fresh)

    def compare(self, repo: Repo, left: str, right: str, fresh: bool) -> bytes:
        repo.refresh(self.token)
        base, head = repo.commit(left), repo.commit(right)
        if not base or not head:
            raise GitError(f"unknown commit or branch in {left}..{right}")
        return self.picture(repo, repo.git("merge-base", base, head).strip(), head, {"title": f"{repo.name} {left}..{right}"}, fresh)

    def whole(self, repo: Repo, fresh: bool) -> bytes:
        repo.refresh(self.token)
        head = repo.commit(repo.default_branch())
        if not head:
            raise GitError("the repo has no commits yet")
        return self.picture(repo, head, head, {"title": f"{repo.name} at {head[:8]}"}, fresh)

    # -- requests ---------------------------------------------------------------

    def index(self) -> bytes:
        items = []
        for repo in self.repos.values():
            where = f"github.com/{repo.slug}" if repo.slug else repo.seed
            items.append(
                f'<li><a href="/{repo.name}"><b>{repo.name}</b></a> <span style="color:#7d8794">{where}</span><br>'
                f'<form onsubmit="location.href=\'/{repo.name}/pull/\'+this.n.value;return false">'
                f'pull request <input name="n" inputmode="numeric" placeholder="number"> <button>Open</button></form></li>'
            )
        hint = "" if self.token else '<p style="color:#e69f00">No GitHub token: pull requests of private repos cannot be fetched.</p>'
        body = f"<p>Open a repo for its whole picture, or a pull request by its number.</p><ul>{''.join(items)}</ul>{hint}"
        return PAGE.format(body=body).encode()

    def handle(self, method: str, path: str, body: bytes = b"") -> tuple[int, str, bytes]:
        path, _, query = path.partition("?")
        fresh = "fresh=1" in query
        parts = [p for p in path.split("/") if p]
        try:
            if not parts:
                return 200, "text/html", self.index()
            if parts[0] == "favicon.ico":
                return 204, "text/plain", b""
            if parts[0] == "api" and len(parts) == 3 and parts[1] == "view" and parts[2] in self.repos:
                return self.view(method, parts[2], body)
            if parts[0] == "static" and len(parts) == 2 and parts[1] in STATIC_FILES:
                found = STATIC / parts[1]
                return (200, STATIC_FILES[parts[1]], found.read_bytes()) if found.is_file() else (404, "text/plain", b"not here")
            if parts[0] == "api" and len(parts) == 4 and parts[1] == "pull" and parts[2] in self.repos and parts[3].isdigit():
                # a description is edited without a new commit, so the page asks for it again when it is opened
                facts = self._api(f"/repos/{self.repos[parts[2]].slug}/pulls/{parts[3]}") if self.repos[parts[2]].slug else None
                if not facts:
                    return 502, "application/json", b"null"
                return 200, "application/json", json.dumps(self._pull_facts(int(parts[3]), facts)).encode()
            if parts[0] == "api" and len(parts) == 3 and parts[1] == "growth" and parts[2] in self.repos:
                with self.repos[parts[2]].lock:
                    self.repos[parts[2]].ensure(self.token)
                    return 200, "application/json", self.growth(self.repos[parts[2]])
            repo = self.repos.get(parts[0])
            if repo is None:
                return 404, "text/html", PAGE.format(body=f"<p>No repo named {parts[0]!r} here. <a href='/'>See the list.</a></p>").encode()
            with repo.lock:
                repo.ensure(self.token)
                if len(parts) == 1:
                    return 200, "text/html", self.whole(repo, fresh)
                if len(parts) == 3 and parts[1] in ("pull", "pr") and parts[2].isdigit():
                    return 200, "text/html", self.pull(repo, int(parts[2]), fresh)
                if len(parts) >= 3 and parts[1] == "compare" and ".." in "/".join(parts[2:]):
                    left, right = "/".join(parts[2:]).split("..", 1)
                    return 200, "text/html", self.compare(repo, left, right.lstrip("."), fresh)
            return 404, "text/html", PAGE.format(body="<p>Addresses: /repo, /repo/pull/123, /repo/compare/base..head</p>").encode()
        except (GitError, subprocess.CalledProcessError) as exc:
            return 502, "text/html", PAGE.format(body=f"<p>{str(exc).replace('<', '&lt;')}</p><p><a href='/'>Back</a></p>").encode()

    def view(self, method: str, name: str, body: bytes) -> tuple[int, str, bytes]:
        """The one saved view of a repo: where each package stands, and the notes above the parts."""
        with self.db_lock, self._db() as db:
            if method == "PUT":
                json.loads(body)  # refuse what is not JSON
                db.execute(
                    "insert into views values (?, ?, ?) on conflict(repo) do update set body = excluded.body, saved_at = excluded.saved_at",
                    (name, body.decode(), datetime.datetime.now().isoformat(timespec="seconds")),
                )
                return 204, "application/json", b""
            row = db.execute("select body from views where repo = ?", (name,)).fetchone()
            return 200, "application/json", (row[0] if row else "null").encode()


def serve(sources: list[str], data: Path, host: str, port: int) -> None:
    app = App(data, sources)

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            try:
                status, kind, payload = app.handle(method, self.path, self.rfile.read(length) if length else b"")
            except ValueError:
                status, kind, payload = 400, "text/plain", b"bad request"
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "max-age=604800" if kind == "text/javascript" and status == 200 else "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802
            self._answer("GET")

        def do_PUT(self) -> None:  # noqa: N802
            self._answer("PUT")

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            print(f"{self.address_string()} {format % args}", flush=True)

    print(f"Bullet on http://{host}:{port}/  repos: {', '.join(app.repos) or 'none'}  token: {'yes' if app.token else 'no'}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
