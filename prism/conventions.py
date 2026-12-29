"""What a path means in a project, read from its structure, names and extensions."""

from __future__ import annotations

import fnmatch
import re
import tomllib
from dataclasses import dataclass, field

TEST_DIRS = {"tests", "test", "testing", "__tests__", "__mocks__", "e2e", "cypress"}
CODE_EXT = {"py", "ts", "tsx", "mts", "cts", "js", "jsx", "mjs", "cjs"}
DOC_EXT = {"md", "rst", "txt", "adoc"}
CONFIG_EXT = {"toml", "yaml", "yml", "json", "ini", "cfg", "tf", "tfvars", "env", "lock", "conf"}

ACCESS = {
    "auth", "authn", "authz", "authentication", "authorization", "oauth", "oauth2", "sso", "saml",
    "login", "logout", "signin", "signup", "password", "passwords", "passwd", "permission",
    "permissions", "security", "crypto", "cryptography", "secret", "secrets", "credential",
    "credentials", "jwt", "acl", "rbac", "mfa", "otp", "apikey", "apikeys",
}  # fmt: skip
MONEY = {"billing", "payment", "payments", "stripe", "paypal", "invoice", "invoices", "checkout"}
ADMIN = {"admin", "superuser", "sudo"}
DEPLOY = {"terraform", "helm", "k8s", "kubernetes", "deploy", "deployment", "deployments"}
SETTINGS = {"settings", "config", "configuration", "conf", "constants", "defaults"}
DATA_MODEL = {"models", "schema", "schemas"}
DEPENDENCIES = {
    "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock",
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
}  # fmt: skip


@dataclass
class Config:
    roots: list[str] = field(default_factory=lambda: [""])
    unit_depth: int = 2
    risk: list[tuple[int, str, list[str]]] = field(default_factory=list)  # tier, name, globs
    replace_defaults: bool = False
    authors: dict[str, str] = field(default_factory=dict)  # a second name of a person -> the name to show
    ai_sdks: list[str] = field(default_factory=list)  # more packages that call a model, beside the built-in list
    ai_hosts: list[str] = field(default_factory=list)  # more addresses of model services

    @classmethod
    def load(cls, path: str | None) -> Config:
        if not path:
            return cls()
        with open(path, "rb") as handle:
            raw = tomllib.load(handle)
        return cls(
            roots=[*raw.get("roots", []), ""],
            unit_depth=int(raw.get("unit_depth", 2)),
            risk=[(int(r.get("tier", 1)), r["name"], list(r["globs"])) for r in raw.get("risk", [])],
            replace_defaults=bool(raw.get("replace_defaults", False)),
            authors=dict(raw.get("authors", {})),
            ai_sdks=list(raw.get("ai", {}).get("sdks", [])),
            ai_hosts=list(raw.get("ai", {}).get("hosts", [])),
        )


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def kind_of(path: str) -> str:
    parts = path.split("/")
    name = parts[-1]
    ext = _ext(name)
    in_tests = any(p in TEST_DIRS for p in parts[:-1])
    if ext == "py" and (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"):
        return "test"
    if in_tests or (ext in CODE_EXT and re.search(r"\.(test|spec)\.[a-z]+$", name)):
        return "test"
    if "migrations" in parts[:-1] or "alembic" in parts[:-1] or ext == "sql":
        return "migration"
    if ext in DOC_EXT or parts[0] == "docs":
        return "doc"
    if ext in CODE_EXT and re.search(r"\.config\.[a-z]+$", name):
        return "config"
    if ext in CODE_EXT:
        return "code"
    if ext in CONFIG_EXT or name.startswith(("Dockerfile", "docker-compose", "Makefile")) or parts[0] == ".github":
        return "config"
    return "other"


def _words(path: str) -> tuple[set[str], set[str], str]:
    """Words of the folders, words of the file name, the file's stem."""
    parts = path.split("/")
    stem = parts[-1].rsplit(".", 1)[0].lower()
    folders = {w for part in parts[:-1] for w in re.split(r"[^a-z0-9]+", part.lower()) if w}
    return folders, {w for w in re.split(r"[^a-z0-9]+", stem) if w}, stem


def _glob(path: str, pattern: str) -> bool:
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])


def risk_of(path: str, kind: str, config: Config) -> tuple[int, str]:
    """(tier, reason): tier 1 is dangerous ground, tier 2 worth a note, 0 nothing."""
    best: tuple[int, str] = (0, "")
    for tier, name, globs in config.risk:
        if any(_glob(path, g) for g in globs) and (best[0] == 0 or tier < best[0]):
            best = (tier, name)
    if config.replace_defaults or best[0] == 1 or kind in ("test", "doc"):
        return best
    parts = path.split("/")
    name = parts[-1]
    folders, file_words, stem = _words(path)
    every = folders | file_words
    if every & ACCESS:
        return 1, "sign-in and access"
    if every & MONEY:
        return 1, "money"
    if kind == "migration":
        return 1, "database migration"
    if (
        path.startswith((".github/workflows/", ".circleci/"))
        or name in (".gitlab-ci.yml", "Jenkinsfile", "Procfile")
        or name.startswith(("Dockerfile", "docker-compose"))
        or _ext(name) in ("tf", "tfvars")
        or every & DEPLOY
    ):
        return 1, "deploy and CI"
    if every & ADMIN:
        return 1, "admin"
    if best[0]:
        return best
    if stem in SETTINGS or folders & {"config", "settings", "conf"}:
        return 2, "settings"
    if name in DEPENDENCIES or re.fullmatch(r"(requirements|constraints)[\w.-]*\.txt", name):
        return 2, "dependencies"
    if stem in DATA_MODEL:
        return 2, "data model"
    return 0, ""


def detect_roots(paths: list[str], config: Config) -> list[str]:
    roots = [r for r in config.roots if r]
    for candidate in ("src/", "lib/"):
        if candidate not in roots and any(p.startswith(candidate) and p.endswith(".py") for p in paths):
            roots.append(candidate)
    if "src/" not in roots and any(p.startswith("src/") and _ext(p) in CODE_EXT for p in paths):
        roots.append("src/")
    return [*roots, ""]


def strip_root(path: str, roots: list[str]) -> str:
    for root in roots:
        if root and path.startswith(root):
            return path[len(root) :]
    return path


def place(path: str, roots: list[str], depth: int = 2) -> tuple[str, str]:
    """(band, unit): the top-level folder, and the package a file belongs to."""
    parts = strip_root(path, roots).split("/")
    if len(parts) == 1:
        return "(root)", "(root)"
    band = parts[0]
    if len(parts) <= depth:
        return band, band
    return band, "/".join(parts[:depth])


def module_of(path: str, roots: list[str]) -> str | None:
    """A file's name as other files import it: dotted for Python, the path without its extension otherwise."""
    if not path.endswith(".py"):
        return path.rsplit(".", 1)[0] if _ext(path) in CODE_EXT else None
    parts = strip_root(path, roots)[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts or not all(p.isidentifier() for p in parts):
        return None
    return ".".join(parts)
