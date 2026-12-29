"""Write the model and its layouts into one self-contained HTML page."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import layout
from .model import KIND, STATUS, FileRec

HERE = Path(__file__).parent / "viewer"


def _file(rec: FileRec, people: dict[str, int]) -> dict:
    blocks = []
    for b in rec.blocks:
        before = b.before or (-1, -1)
        after = b.after or (-1, -1)
        link = b.link
        blocks.append(
            [
                KIND[b.kind],
                b.name,
                STATUS[b.status],
                before[0],
                before[1],
                after[0],
                after[1],
                b.tdepth,
                b.nesting,
                b.plus,
                b.minus,
                link.file.index if link is not None else -1,
                link.index if link is not None else -1,
                1 if b.edited else 0,
                b.params,
                people.get(b.author, -1),
                b.author_share,
                b.ai,
            ]
        )
    out = {
        "p": rec.path,
        "st": rec.status,
        "k": rec.kind,
        "u": rec.unit,
        "n": rec.rows,
        "ln": rec.lines,
        "r": rec.risk,
        "rn": rec.risk_name,
        "t": -1 if rec.tested is None else int(rec.tested),
        "fi": rec.fan_in,
        "a": rec.plus,
        "d": rec.minus,
        "au": people.get(rec.author, -1),
        "ap": rec.author_share,
        "ai": rec.ai,
        "B": blocks,
    }
    if rec.ai_tags:
        out["ait"] = rec.ai_tags
    if rec.ai_changed:
        out["aic"] = rec.ai_changed
    if rec.old_path:
        out["op"] = rec.old_path
    if rec.bulk:
        out["x"] = 1
    if rec.touched:
        out["h"] = hashlib.sha256(rec.path.encode()).hexdigest()
        out["v"] = rec.version
    if rec.row_status:
        out["R"] = {"s": rec.row_status, "i": rec.indents, "l": rec.lengths, "t": rec.text}
    return out


def payload(
    files: list[FileRec],
    edges: list[dict],
    meta: dict,
    unit_fanin: dict[str, int] | None = None,
    authors: list[dict] | None = None,
    new_dirs: list[dict] | None = None,
) -> dict:
    touched = [f for f in files if f.touched]
    have = {f.unit for f in touched}
    stubs = sorted(
        {
            (unit.split("/")[0] if "/" in unit or unit != "(root)" else "(root)", unit)
            for edge in edges
            for unit in (edge["from"], edge["to"])
            if unit not in have
        }
    )
    rank = layout.ranks(files, unit_fanin or {})
    layouts = {"pr": layout.build(touched, stubs, rank)}
    if len(files) > len(touched):
        layouts["repo"] = layout.build(files, (), rank)
    return {
        "meta": meta,
        "const": layout.CONSTANTS,
        "files": [_file(f, {a["name"]: i for i, a in enumerate(authors or [])}) for f in files],
        "authors": authors or [],
        "new_dirs": new_dirs or [],
        "edges": edges,
        "layouts": layouts,
    }


def html(data: dict) -> str:
    page = (HERE / "viewer.html").read_text()
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    title = data["meta"].get("title", "")
    for mark, value in (
        ("__TITLE__", title.replace("&", "&amp;").replace("<", "&lt;")),
        ("/*__CSS__*/", (HERE / "viewer.css").read_text()),
        ("/*__JS__*/", (HERE / "viewer.js").read_text()),
        ("__DATA__", blob),
    ):
        page = page.replace(mark, value, 1)
    return page
