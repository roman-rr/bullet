"""Which reader understands a file, by its extension."""

from __future__ import annotations

from . import pycode, tscode


def for_path(path: str | None):
    """The module that reads this file's language, or None when the file is drawn as one block."""
    if not path:
        return None
    if path.endswith(".py"):
        return pycode
    if tscode.READY and path.endswith(tscode.EXT):
        return tscode
    return None
