"""Build a small made-up project and nine changes to it, each with one planted structural fault
(and one clean change as a control). Draw each with Bullet. The reader looks at the pictures and
says what is wrong; the answers are written to a separate file.

    python3 tools/quiz.py            # writes local/quiz/case-A.html ... and local/quiz/answers.md
"""

from __future__ import annotations

import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "local" / "quiz"
NOUNS = ["order", "total", "items", "price", "user", "row", "rows", "result", "count", "batch", "entry", "limit",
         "offset", "page", "key", "value", "amount", "stock", "cart", "parcel", "label", "query", "match", "score"]  # fmt: skip
VERBS = ["load", "save", "check", "build", "send", "parse", "merge", "apply", "fetch", "rank", "clean", "price",
         "group", "split", "format", "resolve", "collect", "filter", "render", "count"]  # fmt: skip
PACKAGES = ["api", "auth", "billing", "catalog", "core", "db", "notify", "orders", "search", "shipping"]


class Maker:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)

    def var(self) -> str:
        return self.rng.choice(NOUNS)

    def call(self) -> str:
        return f"{self.rng.choice(VERBS)}_{self.rng.choice(NOUNS)}({self.var()})"

    def body(self, lines: int, depth: int, indent: int = 1) -> list[str]:
        out: list[str] = []
        rng = self.rng
        while len(out) < lines:
            left = lines - len(out)
            pad = "    " * indent
            if left >= 4 and indent <= depth and rng.random() < 0.42:
                head = rng.choice(
                    [f"if {self.var()} > {rng.randint(1, 9)}:", f"for {self.var()} in {self.var()}:",
                     f"if not {self.var()}:", f"while {self.var()} < {rng.randint(3, 30)}:"]  # fmt: skip
                )
                out.append(pad + head)
                out += self.body(rng.randint(2, max(2, min(left - 1, 7))), depth, indent + 1)
            else:
                out.append(
                    pad
                    + rng.choice(
                        [f"{self.var()} = {self.call()}", f"{self.var()} = {self.var()} + {rng.randint(1, 99)}",
                         self.call(), f"{self.var()}.append({self.var()})",
                         f"{self.var()} = [{self.var()} for {self.var()} in {self.var()}]"]  # fmt: skip
                    )
                )
        return out

    def function(self, name: str, lines: int, depth: int = 2) -> str:
        params = self.rng.sample(NOUNS, self.rng.randint(1, 3))
        body = self.body(max(2, lines - 3), depth)
        return "\n".join([f"def {name}({', '.join(params)}):", f'    """{name.replace("_", " ").capitalize()}."""', *body, f"    return {params[0]}"])

    def arrow(self, name: str, depth: int) -> str:
        """A function that nests `depth` levels deep."""
        lines = [f"def {name}(rows, limit):", "    result = []"]
        for level in range(depth):
            pad = "    " * (level + 1)
            lines.append(pad + (f"for row{level} in rows:" if level % 2 == 0 else f"if row{level - 1} > limit + {level}:"))
            lines.append(pad + f"    {self.var()} = {self.call()}")
        pad = "    " * (depth + 1)
        lines += [pad + f"result.append({self.call()})", pad + f"{self.var()} = {self.call()}", "    return result"]
        return "\n".join(lines)

    def name(self, used: set[str]) -> str:
        while True:
            name = f"{self.rng.choice(VERBS)}_{self.rng.choice(NOUNS)}"
            if name not in used:
                used.add(name)
                return name

    def module(self, doc: str, sizes: list[int], imports: list[str] | tuple = (), depth: int = 2, prefix: str = "") -> str:
        used: set[str] = set()
        parts = [f'"""{doc}"""', "", *imports, ""] if imports else [f'"""{doc}"""', ""]
        for size in sizes:
            parts += ["", self.function(prefix + self.name(used), size, depth), ""]
        return "\n".join(parts) + "\n"


def baseline(m: Maker) -> dict[str, str]:
    files: dict[str, str] = {"shop/__init__.py": ""}
    topics = {"api": ["routes", "schemas", "errors"], "auth": ["tokens", "sessions", "permissions"],
              "billing": ["invoices", "payments", "tax"], "catalog": ["products", "prices", "stock"],
              "core": ["utils", "clock", "text"], "db": ["session", "models", "queries"],
              "notify": ["mail", "push", "templates"], "orders": ["service", "cart", "status", "refunds"],
              "search": ["index", "rank", "query"], "shipping": ["rates", "labels", "tracking"]}  # fmt: skip
    for package, modules in topics.items():
        files[f"shop/{package}/__init__.py"] = ""
        for module in modules:
            sizes = [m.rng.randint(8, 22) for _ in range(m.rng.randint(4, 7))]
            imports = [] if package == "core" else ["from shop.core import utils"]
            if package in ("api", "orders"):
                imports.append("from shop.db import session")
            files[f"shop/{package}/{module}.py"] = m.module(f"{package}: {module}.", sizes, imports)
        tests = [m.rng.randint(6, 12) for _ in range(5)]
        files[f"tests/{package}/test_{modules[0]}.py"] = m.module(f"Tests for {package}.", tests, [f"from shop.{package} import {modules[0]}"], depth=1, prefix="test_")
    files["db/migrations/versions/0001_first.py"] = 'def upgrade():\n    op.create_table("orders")\n\n\ndef downgrade():\n    op.drop_table("orders")\n'
    files["infra/terraform/main.tf"] = "\n".join(f'resource "aws_thing" "r{i}" {{\n  name = "shop-{i}"\n  size = {i + 1}\n}}\n' for i in range(12))
    files[".github/workflows/deploy.yml"] = "name: deploy\non: [push]\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n" + "".join(f"      - run: make step{i}\n" for i in range(10))
    files["pyproject.toml"] = '[project]\nname = "shop"\nversion = "1.0"\ndependencies = ["fastapi", "sqlalchemy"]\n'
    files["README.md"] = "# shop\n\nA made-up project for Bullet's quiz.\n"
    return files


def append(text: str, more: str) -> str:
    return text.rstrip("\n") + "\n\n\n" + more.rstrip("\n") + "\n"


def cases(base: dict[str, str]) -> dict[str, tuple[str, dict[str, str]]]:
    """letter -> (what was planted, files changed)."""
    out: dict[str, tuple[str, dict[str, str]]] = {}

    m = Maker(11)  # the same feature, built cleanly: a control
    clean = {"shop/reviews/__init__.py": ""}
    for module in ("model", "store", "rating", "moderation"):
        clean[f"shop/reviews/{module}.py"] = m.module(f"reviews: {module}.", [m.rng.randint(9, 20) for _ in range(5)], ["from shop.core import utils"])
    clean["tests/reviews/test_rating.py"] = m.module("Tests for reviews.", [8, 10, 7, 9, 11, 8], ["from shop.reviews import rating"], depth=1, prefix="test_")
    clean["shop/api/routes.py"] = append(base["shop/api/routes.py"].replace("from shop.core import utils", "from shop.core import utils\nfrom shop.reviews import rating", 1), m.function("list_reviews", 14))
    out["B"] = ("Control: nothing planted. A new package of four small modules, its tests, one route.", clean)

    m = Maker(12)
    god = {"shop/orders/service.py": append(append(base["shop/orders/service.py"], m.function("handle_review_flow", 330, depth=3)), m.function("review_helper", 95, depth=3)),
           "tests/orders/test_service.py": append(base["tests/orders/test_service.py"], m.function("test_review_flow", 9, depth=1))}  # fmt: skip
    out["C"] = ("One function of about 330 lines and one of 95, added to an existing module. Needs splitting.", god)

    m = Maker(13)
    scattered: dict[str, str] = {}
    for package, module in (("api", "routes"), ("api", "schemas"), ("auth", "permissions"), ("billing", "invoices"), ("catalog", "products"),
                            ("catalog", "stock"), ("db", "models"), ("db", "queries"), ("notify", "mail"), ("notify", "templates"),
                            ("orders", "status"), ("orders", "cart"), ("search", "index"), ("shipping", "labels")):  # fmt: skip
        path = f"shop/{package}/{module}.py"
        scattered[path] = append(base[path], m.function(f"review_{module}_{m.rng.choice(VERBS)}", m.rng.randint(7, 15)))
    out["A"] = ("One feature spread as a small piece in 14 modules of 9 packages, with no home of its own and no tests.", scattered)

    m = Maker(14)
    body = m.function("normalise_rating", 26)
    pasted: dict[str, str] = {}
    for n, (package, module) in enumerate((("orders", "service"), ("catalog", "products"), ("search", "rank"), ("notify", "mail"))):
        twin = body.replace("normalise_rating", f"normalise_{module}_rating")
        for old in ("rows", "result", "total", "items", "count", "price"):  # the pasted copy, variables renamed
            twin = re.sub(rf"(?<![\w.]){old}(?![\w(])", f"{old}{n}", twin)
        pasted[f"shop/{package}/{module}.py"] = append(base[f"shop/{package}/{module}.py"], twin + "\n\n\n" + m.function(f"use_{module}_rating", 8))
    out["D"] = ("The same 26-line function pasted into four packages with its variables renamed, instead of one shared helper. Marks on shows the copies.", pasted)

    m = Maker(15)
    danger = {"shop/orders/status.py": append(base["shop/orders/status.py"], m.function("mark_reviewed", 12)),
              "infra/terraform/main.tf": base["infra/terraform/main.tf"].replace('size = 4', 'size = 64').replace('name = "shop-7"', 'name = "shop-7"\n  public = true'),
              ".github/workflows/deploy.yml": base[".github/workflows/deploy.yml"].replace("      - run: make step3\n", "").replace("make step9", "make step9 --force"),
              "shop/auth/tokens.py": append(base["shop/auth/tokens.py"], m.function("skip_check_for_reviews", 9)),
              "db/migrations/versions/0002_reviews.py": 'def upgrade():\n    op.drop_column("orders", "total")\n    op.create_table("reviews")\n\n\ndef downgrade():\n    op.drop_table("reviews")\n'}  # fmt: skip
    out["E"] = ("A small feature that also touches infrastructure (terraform), the deploy workflow, auth tokens and a migration that drops a column.", danger)

    m = Maker(16)
    used: set[str] = set()
    rubble = "\n\n\n".join(m.function(m.name(used), m.rng.randint(4, 6), depth=0) for _ in range(34))
    dump = {"shop/core/utils.py": append(base["shop/core/utils.py"], rubble)}
    for package, module in (("orders", "refunds"), ("billing", "tax"), ("search", "query"), ("shipping", "rates"), ("notify", "push")):
        dump[f"shop/{package}/{module}.py"] = append(base[f"shop/{package}/{module}.py"], m.function(f"review_{module}", 7))
    out["F"] = ("34 unrelated little helpers dumped into core/utils.py: a junk drawer. The module more than doubles.", dump)

    m = Maker(17)
    tangle = {"shop/core/utils.py": append(
        base["shop/core/utils.py"].replace('"""core: utils."""', '"""core: utils."""\n\nfrom shop.api import routes\nfrom shop.billing import invoices\nfrom shop.orders import service\nfrom shop.search import index\nfrom shop.shipping import rates', 1),
        "\n\n\n".join(m.function(f"review_{n}", 9) for n in ("route", "invoice", "order", "index", "rate")))}  # fmt: skip
    out["G"] = ("The lowest package (core) starts importing five higher packages: the dependency direction is turned upside down.", tangle)

    m = Maker(18)
    deep = {"shop/reviews/__init__.py": "",
            "shop/reviews/engine.py": '"""reviews: engine."""\n\nfrom shop.core import utils\n\n\n' + "\n\n\n".join([m.arrow("score_reviews", 8), m.arrow("moderate_reviews", 7), m.function("load_reviews", 12), m.arrow("merge_reviews", 9)]) + "\n",
            "tests/reviews/test_engine.py": m.module("Tests for reviews.", [8, 9, 7], ["from shop.reviews import engine"], depth=1, prefix="test_")}  # fmt: skip
    out["H"] = ("Three functions nested 7 to 9 levels deep in a new module.", deep)

    m = Maker(19)
    huge = {"shop/reviews/__init__.py": "",
            "shop/reviews/everything.py": m.module("reviews: everything.", [m.rng.randint(9, 24) for _ in range(62)], ["from shop.core import utils", "from shop.db import session"]),
            "tests/reviews/test_everything.py": m.module("Tests for reviews.", [8, 9], ["from shop.reviews import everything"], depth=1, prefix="test_")}  # fmt: skip
    out["I"] = ("One new module of about 1,100 lines and 62 functions, where the control has four small ones. Needs splitting.", huge)
    return out


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def write(repo: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="bullet-quiz-")) / "shop"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "quiz@example.com")
    git(work, "config", "user.name", "quiz")
    base = baseline(Maker(7))
    write(work, base)
    answers = ["# Bullet quiz: what was planted", ""]
    for letter, (planted, files) in sorted(cases(base).items()):
        git(work, "checkout", "-q", "-B", f"case-{letter}", "main")
        write(work, files)
        page = OUT / f"case-{letter}.html"
        subprocess.run([sys.executable, "-m", "bullet", str(work), f"main..case-{letter}", "--out", str(page)], check=True, cwd=ROOT, capture_output=True)
        answers.append(f"- **{letter}**: {planted}")
        print(page)
    (OUT / "answers.md").write_text("\n".join(answers) + "\n")
    letters = sorted(cases(base))
    links = "".join(f'<li><a href="case-{x}.html">Case {x}</a></li>' for x in letters)
    (OUT / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Bullet quiz</title>"
        "<body style='font:15px/1.6 -apple-system,sans-serif;background:#0b0c0e;color:#c9d1d9;max-width:640px;margin:60px auto'>"
        "<h2>Bullet quiz</h2><p>Nine changes to the same small project. One is clean. Each of the others has one thing "
        "wrong with its structure, or touches something that deserves care. Look at each picture and say what you would "
        "ask the author to change. Keys: B flips before and after, C turns colours off, M shows marks, 2 shows the whole project.</p>"
        f"<ul>{links}</ul><p>The answers are in answers.md, in this folder.</p>"
        "<style>a{color:#56b4e9}</style>"
    )
    shutil.rmtree(work.parent, ignore_errors=True)
    print(OUT / "answers.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
