"""Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from bullet import conventions, growth, layout, render, tscode
from bullet.conventions import Config
from bullet.gitio import Git
from bullet.model import Builder, union_rows


def _body(name: str, lines: int) -> str:
    out = [f"def {name}(items, limit):", f'    """{name}."""', "    total = 0"]
    for i in range(lines):
        out += [f"    for item in items[{i}:]:", f"        if item > limit + {i}:", f"            total += item * {i + 2}"]
    return "\n".join([*out, "    return total", ""])


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def write(self, files: dict[str, str | None]) -> str:
        for path, text in files.items():
            target = self.root / path
            if text is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(textwrap.dedent(text))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")
        return self.git("rev-parse", "HEAD").strip()


class UnionRows(unittest.TestCase):
    def test_every_line_of_both_sides_gets_one_row_and_unchanged_lines_share_theirs(self):
        base, head = ["a", "b", "c", "d"], ["a", "x", "y", "d", "e"]
        status, text, base_row, head_row = union_rows(base, head, [(2, 2, 2, 2), (4, 0, 5, 1)])
        self.assertEqual(status, "=--++=+")
        self.assertEqual(text, ["a", "b", "c", "x", "y", "d", "e"])
        self.assertEqual(base_row, [0, 1, 2, 5])
        self.assertEqual(head_row, [0, 3, 4, 5, 6])


class Conventions(unittest.TestCase):
    def test_a_path_says_what_kind_of_file_it_is(self):
        self.assertEqual(conventions.kind_of("pkg/core/flow.py"), "code")
        self.assertEqual(conventions.kind_of("tests/core/test_flow.py"), "test")
        self.assertEqual(conventions.kind_of("db/migrations/versions/001_x.py"), "migration")
        self.assertEqual(conventions.kind_of("infra/main.tf"), "config")
        self.assertEqual(conventions.kind_of("README.md"), "doc")

    def test_sensitive_paths_are_read_from_names_with_no_config(self):
        config = Config()
        self.assertEqual(conventions.risk_of("pkg/auth/tokens.py", "code", config)[0], 1)
        self.assertEqual(conventions.risk_of("infra/main.tf", "config", config), (1, "deploy and CI"))
        self.assertEqual(conventions.risk_of(".github/workflows/ci.yml", "config", config)[0], 1)
        self.assertEqual(conventions.risk_of("pkg/core/settings.py", "code", config)[0], 2)
        self.assertEqual(conventions.risk_of("pkg/core/flow.py", "code", config)[0], 0)
        self.assertEqual(conventions.risk_of("tests/auth/test_tokens.py", "test", config)[0], 0)


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        repo = Repo(Path(cls.tmp.name))
        big = "\n\n".join(_body(n, k) for n, k in (("alpha", 3), ("beta", 4), ("gamma", 2), ("delta", 5)))
        cls.base = repo.write(
            {
                "pkg/__init__.py": "",
                "pkg/render.py": "import os\n\n\n" + big,
                "pkg/core/__init__.py": "",
                "pkg/core/flow.py": "from pkg import render\n\n\n" + _body("run", 3),
                "pkg/store/__init__.py": "",
                "pkg/store/disk.py": _body("save", 6),
                "pkg/llm/__init__.py": "",
                "pkg/llm/client.py": "import anthropic\n\n\ndef ask(text):\n    client = anthropic.Anthropic()\n    return client.messages.create(model=MODEL, messages=text)\n\n\nMODEL = \"claude-sonnet-4-5\"\n",
                "pkg/llm/writer.py": "from pkg.llm import client\n\nSTORY_PROMPT = \"Write one line.\"\n\n\ndef write(text):\n    return client.ask(STORY_PROMPT + text)\n\n\ndef plain(text):\n    return text.strip()\n",
                "tests/test_flow.py": "from pkg.core import flow\n\n\ndef test_run():\n    assert flow.run([], 0) == 0\n",
            }
        )
        cls.head = repo.write(
            {
                "pkg/render.py": None,  # split into a package, as git will not say
                "pkg/render/__init__.py": "",
                "pkg/render/first.py": "import os\n\n\n" + _body("alpha", 3),
                "pkg/render/second.py": _body("beta", 4),
                "pkg/render/third.py": _body("gamma", 2) + "\n\n" + _body("fresh", 2),
                "pkg/render/fourth.py": _body("delta", 5).replace("total += item", "total -= item", 1),
                "pkg/core/flow.py": "from pkg import render\nfrom pkg.store import disk\n\n\n" + _body("run", 3).replace("return total", "return total + 1"),
                "pkg/core/twin.py": _body("save", 6).replace("def save(items, limit)", "def keep(things, cap)").replace("items", "things").replace("limit", "cap"),
                "tests/test_flow.py": "from pkg.core import flow\n\n\ndef test_run():\n    assert flow.run([], 0) == 1\n",
            }
        )
        git = Git(cls.tmp.name)
        cls.built = Builder(git, cls.base, cls.head, Config()).build()
        cls.people = [a["name"] for a in cls.built["authors"]]
        git.close()
        cls.files = {f.path: f for f in cls.built["files"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def status(self, path: str, name: str) -> str:
        return next(b.status for b in self.files[path].blocks if b.name == name)

    def test_a_file_split_is_seen_as_moves_not_as_deletes_and_adds(self):
        self.assertEqual(self.files["pkg/render.py"].status, "D")  # git reports one delete and four adds
        for path, name in (("pkg/render/first.py", "alpha"), ("pkg/render/second.py", "beta"), ("pkg/render/third.py", "gamma")):
            self.assertEqual(self.status(path, name), "moved")
        moved_out = [b for b in self.files["pkg/render.py"].blocks if b.status == "moved_out"]
        self.assertEqual(len(moved_out), 4)
        self.assertFalse(any(b.status == "removed" and b.kind == "function" for b in self.files["pkg/render.py"].blocks))

    def test_a_moved_function_that_was_also_edited_says_so(self):
        delta = next(b for b in self.files["pkg/render/fourth.py"].blocks if b.name == "delta")
        self.assertEqual((delta.status, delta.edited), ("moved", True))
        self.assertEqual(delta.link.file.path, "pkg/render.py")

    def test_new_changed_and_copied_are_told_apart(self):
        self.assertEqual(self.status("pkg/render/third.py", "fresh"), "added")
        self.assertEqual(self.status("pkg/core/flow.py", "run"), "changed")
        twin = next(b for b in self.files["pkg/core/twin.py"].blocks if b.name == "keep")
        self.assertEqual(twin.status, "copied")  # same code as save(), names aside
        self.assertEqual(twin.link.name, "save")

    def test_an_untouched_file_is_part_of_the_picture(self):
        self.assertEqual(self.files["pkg/store/disk.py"].status, "=")
        self.assertEqual(self.status("pkg/store/disk.py", "save"), "unchanged")

    def test_a_first_import_between_two_packages_is_reported(self):
        edge = next(e for e in self.built["edges"] if (e["from"], e["to"]) == ("pkg/core", "pkg/store"))
        self.assertEqual((edge["before"], edge["after"]), (0, 1))

    def test_a_changed_test_that_imports_a_module_marks_it(self):
        self.assertTrue(self.files["pkg/core/flow.py"].tested)
        self.assertFalse(self.files["pkg/render/third.py"].tested)

    def test_the_same_change_gives_the_same_picture(self):
        meta = {"repo": "r", "slug": None, "pr": None, "base": self.base, "head": self.head, "title": "t", "made": "", "version": "0"}
        one = render.payload(self.built["files"], self.built["edges"], meta)
        two = render.payload(self.built["files"], self.built["edges"], meta)
        self.assertEqual(json.dumps(one, sort_keys=True), json.dumps(two, sort_keys=True))
        page = render.html(one)
        data = page.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", data)
        self.assertEqual(json.loads(data)["const"], layout.CONSTANTS)

    def test_every_block_knows_who_wrote_most_of_it(self):
        self.assertEqual(self.people, ["t"])
        fresh = next(b for b in self.files["pkg/render/third.py"].blocks if b.name == "fresh")
        self.assertEqual((fresh.author, fresh.author_share), ("t", 100))
        self.assertEqual(self.files["pkg/store/disk.py"].author, "t")

    def test_code_that_meets_a_model_is_marked_by_what_it_does(self):
        client, writer = self.files["pkg/llm/client.py"], self.files["pkg/llm/writer.py"]
        level = lambda rec, name: next(b.ai for b in rec.blocks if b.name == name)
        self.assertEqual((client.ai, level(client, "ask")), (2, 2))  # uses the SDK
        self.assertIn("names a model", client.ai_tags)
        self.assertEqual(level(writer, "write"), 2)  # uses a prompt, through this repo's own client
        self.assertEqual(level(writer, "plain"), 0)  # same file, no model anywhere near
        self.assertEqual(self.files["pkg/store/disk.py"].ai, 0)

    def test_a_folder_the_change_created_is_named_once_at_its_top(self):
        self.assertEqual(self.built["new_dirs"], [{"p": "pkg/render", "files": 5, "lines": self.built["new_dirs"][0]["lines"]}])
        self.assertEqual(self.files["pkg/core/twin.py"].status, "A")  # a new file in a folder that was already there

    def test_a_removed_block_keeps_its_place_in_the_layout(self):
        gone = self.files["pkg/render.py"]
        self.assertEqual(gone.status, "D")
        self.assertGreater(gone.rows, 0)
        placed = layout.build([f for f in self.built["files"] if f.touched])
        self.assertIn(gone.index, placed["place"])

    def test_code_comes_first_and_tests_last_and_the_most_imported_package_leads(self):
        rank = layout.ranks(self.built["files"], self.built["unit_fanin"])
        units = [a["unit"] for a in layout.build(self.built["files"], (), rank)["areas"]]
        self.assertEqual(units[-1], "tests")
        self.assertLess(units.index("pkg/store"), units.index("pkg/core"))  # core imports store, nothing imports core


FORMAT = """\
export function format(cents: number, sign = "$"): string {
  const whole = Math.floor(cents / 100);
  const rest = String(cents % 100).padStart(2, "0");
  if (whole > 999) {
    return sign + whole.toLocaleString() + "." + rest;
  }
  return sign + whole + "." + rest;
}
"""
TAX = """\
export function withTax(cents: number, rate: number): number {
  const tax = Math.round(cents * rate);
  return cents + tax;
}
"""
CART = """\
import { useState } from "react";
import { format } from "./price";

/** The basket. */
export const Cart = ({ items }: { items: number[] }) => {
  const [open, setOpen] = useState(false);
  const onAdd = () => {
    setOpen(true);
  };
  const sum = items.reduce((a, b) => a + b, 0);
  return <button onClick={onAdd}>{format(sum)}</button>;
};
"""


@unittest.skipUnless(tscode.READY, "tree-sitter is not installed")
class TypeScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        repo = Repo(Path(cls.tmp.name))
        cls.base = repo.write(
            {
                "tsconfig.json": '{\n  // aliases\n  "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["./src/*"] } },\n}\n',
                "vite.config.ts": "export default { plugins: [] };\n",
                "src/features/cart/price.ts": TAX + "\n" + FORMAT,
                "src/features/cart/Cart.tsx": CART,
                "src/features/cart/Cart.test.tsx": 'import { Cart } from "./Cart";\n\ntest("shows the sum", () => {\n  expect(Cart).toBeDefined();\n});\n',
                "src/lib/api.ts": "export const api = {\n  get(id: string) {\n    return fetch(`/items/${id}`);\n  },\n  save: async (item: unknown) => {\n    await fetch(\"/items\", { method: \"POST\", body: JSON.stringify(item) });\n  },\n};\n",
            }
        )
        cls.head = repo.write(
            {
                "src/features/cart/price.ts": TAX.replace("return cents + tax;", "return cents + tax + 1;"),
                "src/features/cart/Cart.tsx": CART.replace('"./price"', '"@/lib/format"'),
                "src/features/cart/Cart.test.tsx": 'import { Cart } from "./Cart";\n\ntest("shows the sum", () => {\n  expect(Cart).toBeTruthy();\n});\n',
                "src/lib/format.ts": FORMAT,
                "src/lib/ask.ts": 'import Anthropic from "@anthropic-ai/sdk";\n\nexport async function ask(text: string) {\n  const client = new Anthropic();\n  return client.messages.create({ model: "claude-sonnet-4-5", max_tokens: 100, messages: [{ role: "user", content: text }] });\n}\n',
                "src/features/checkout/Checkout.tsx": 'import { api } from "@/lib/api";\nimport { ask } from "@/lib/ask";\n\nexport function Checkout() {\n  const pay = async () => {\n    await api.save({});\n    await ask("thanks");\n  };\n  return <button onClick={pay}>Pay</button>;\n}\n',
            }
        )
        git = Git(cls.tmp.name)
        cls.built = Builder(git, cls.base, cls.head, Config()).build(cache=False)
        git.close()
        cls.files = {f.path: f for f in cls.built["files"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def blocks(self, path: str) -> dict[str, str]:
        return {b.name: b.status for b in self.files[path].blocks if b.kind in ("function", "method", "class")}

    def test_a_typescript_file_is_read_into_its_functions(self):
        self.assertEqual(self.blocks("src/features/cart/Cart.tsx"), {"Cart": "unchanged", "Cart.onAdd": "unchanged"})
        self.assertEqual(self.blocks("src/lib/api.ts"), {"api": "unchanged", "api.get": "unchanged", "api.save": "unchanged"})
        self.assertEqual(self.blocks("src/features/cart/Cart.test.tsx"), {"shows the sum": "changed"})
        cart = next(b for b in self.files["src/features/cart/Cart.tsx"].blocks if b.name == "Cart")
        self.assertEqual(cart.lines, (4, 12))  # the comment right above belongs to it

    def test_paths_say_what_a_typescript_file_is(self):
        kinds = {path: rec.kind for path, rec in self.files.items()}
        self.assertEqual((kinds["src/features/cart/Cart.tsx"], kinds["src/features/cart/Cart.test.tsx"], kinds["vite.config.ts"]), ("code", "test", "config"))
        self.assertEqual((self.files["src/features/cart/Cart.tsx"].unit, self.files["src/lib/api.ts"].unit), ("features/cart", "lib"))

    def test_a_moved_and_a_changed_function_are_told_apart(self):
        self.assertEqual(self.blocks("src/lib/format.ts"), {"format": "moved"})
        self.assertEqual(self.blocks("src/features/cart/price.ts"), {"withTax": "changed", "format": "moved_out"})

    def test_imports_follow_relative_paths_and_aliases(self):
        firsts = {(e["from"], e["to"]) for e in self.built["edges"] if e["before"] == 0}
        self.assertEqual(firsts, {("features/cart", "lib"), ("features/checkout", "lib")})
        self.assertTrue(self.files["src/features/cart/Cart.tsx"].tested)

    def test_code_that_meets_a_model_is_marked_in_typescript_too(self):
        self.assertEqual((self.files["src/lib/ask.ts"].ai, self.files["src/features/checkout/Checkout.tsx"].ai, self.files["src/lib/api.ts"].ai), (2, 1, 0))


class Growth(unittest.TestCase):
    def test_every_step_of_the_main_line_gives_the_lines_and_who_added_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            repo.write({"pkg/__init__.py": "", "pkg/a.py": _body("alpha", 3), "README.md": "not code\n"})
            repo.git("checkout", "-q", "-b", "feat")
            (Path(tmp) / "pkg" / "b.py").write_text(_body("beta", 4))
            repo.git("add", "-A")
            repo.git("-c", "user.name=other", "commit", "-q", "-m", "b")
            repo.git("checkout", "-q", "main")
            repo.git("merge", "-q", "--no-ff", "feat", "-m", "Merge pull request #7 from x/feat\n\nAdd beta")
            git = Git(tmp)
            found = growth.history(git, repo.git("rev-parse", "HEAD").strip(), Config())
            git.close()
        first, second = found["steps"]
        a, b = len(_body("alpha", 3).splitlines()), len(_body("beta", 4).splitlines())
        self.assertEqual((found["units"], found["people"]), (["pkg"], ["t", "other"]))
        self.assertEqual((first["u"], second["u"]), ([[0, a, [[0, a]]]], [[0, b, [[1, b]]]]))  # the merge's lines are its writer's, not the merger's
        self.assertEqual(second["s"], "#7 Add beta")


class Served(unittest.TestCase):
    def test_a_picture_is_served_by_address_and_the_saved_view_is_kept(self):
        from bullet.server import App

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "shop").mkdir()
            repo = Repo(Path(tmp) / "shop")
            first = repo.write({"pkg/__init__.py": "", "pkg/a.py": _body("alpha", 3)})
            second = repo.write({"pkg/a.py": _body("alpha", 4), "pkg/b.py": _body("beta", 2)})
            app = App(Path(tmp) / "data", [str(Path(tmp) / "shop")])
            app.token = ""
            status, kind, page = app.handle("GET", f"/shop/compare/{first}..{second}")
            self.assertEqual((status, kind), (200, "text/html"))
            data = json.loads(page.decode().split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0])
            self.assertEqual(sorted(f["p"] for f in data["files"] if f["st"] != "="), ["pkg/a.py", "pkg/b.py"])
            self.assertEqual(data["meta"]["api"], "/api/view/shop")
            status, _, page = app.handle("GET", "/shop")  # the repo alone: nothing changed in it
            whole = json.loads(page.decode().split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0])
            self.assertEqual((status, [f for f in whole["files"] if f["st"] != "="]), (200, []))
            self.assertEqual(app.handle("GET", "/api/view/shop")[2], b"null")
            view = json.dumps({"places": {"pkg": [40, 60]}, "labels": []}).encode()
            self.assertEqual(app.handle("PUT", "/api/view/shop", view)[0], 204)
            self.assertEqual(app.handle("GET", "/api/view/shop")[2], view)
            self.assertEqual(app.handle("GET", "/nothing")[0], 404)
            self.assertFalse((Path(tmp) / "shop" / ".git" / "refs" / "seed").exists())  # the clone it was given is left alone


if __name__ == "__main__":
    unittest.main()
