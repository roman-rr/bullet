"""Where everything sits. Positions come from paths and source order only: same code, same picture."""

from __future__ import annotations

from .model import FileRec

CW = 120  # column width: one unit per character
GAP = 14  # between columns
RH = 2  # height of one line of code
H = 300  # lines in one column
HDR = 8  # rows kept for a file's name
FGAP = 5  # rows between two files
PAD = 20
AREA_HDR = 30
AREA_GAP = 70
BAND_HDR = 64
BAND_GAP = 110
ASPECT = 1.7
TITLE = 260  # room above an area for its name
ROW_GAP = 30  # between two rows of columns inside one area
FLOOR_GAP = 330  # between two floors of the building
SNAP = 20  # a dragged area lands on multiples of this
MIN_SEG = 3  # an area starts at the end of a row only if this many of its columns fit
AREA_H = AREA_HDR + H * RH + PAD

CONSTANTS = {"CW": CW, "GAP": GAP, "RH": RH, "H": H, "HDR": HDR, "PAD": PAD, "AREA_HDR": AREA_HDR, "BAND_HDR": BAND_HDR, "AREA_H": AREA_H,
             "AREA_GAP": AREA_GAP, "BAND_GAP": BAND_GAP, "ASPECT": ASPECT,
             "TITLE": TITLE, "ROW_GAP": ROW_GAP, "FLOOR_GAP": FLOOR_GAP, "SNAP": SNAP}  # fmt: skip


GROUP_FILES = 3  # a sub-folder with at least this many files starts its own column and gets a label


def _flow(files: list[FileRec], unit: str) -> tuple[dict[int, int], int, list[dict]]:
    """Files run down a column and on into the next. A file that does not fit starts a new column."""
    folder_of = {f.index: f.path.rsplit("/", 1)[0] if "/" in f.path else "" for f in files}
    size: dict[str, int] = {}
    for folder in folder_of.values():
        size[folder] = size.get(folder, 0) + 1
    starts: dict[int, int] = {}
    groups: list[dict] = []
    q = 0
    last: str | None = None
    for rec in files:
        folder = folder_of[rec.index]
        big = size[folder] >= GROUP_FILES and folder != unit and folder.startswith(unit + "/")
        need = HDR + rec.rows
        used = q % H
        fresh = folder != last and (big or (groups and groups[-1]["open"]))
        if used and (used + need > H or fresh):
            q += H - used
        if folder != last:
            if groups and groups[-1]["open"]:
                groups[-1]["open"] = False
            if big:
                groups.append({"name": folder[len(unit) + 1 :], "c0": q // H, "c1": q // H, "open": True})
        last = folder
        starts[rec.index] = q
        q += need + FGAP
        if groups and groups[-1]["open"]:
            groups[-1]["c1"] = (q - FGAP - 1) // H
    for group in groups:
        del group["open"]
    return starts, max(1, -(-q // H)), groups


KIND_ORDER = {"code": 0, "other": 1, "migration": 2, "config": 3, "doc": 4, "test": 5}


def ranks(files: list[FileRec], unit_fanin: dict[str, int]) -> dict:
    """The default order: code first and tests last; inside a folder, the packages most others import come first."""
    rows: dict[str, int] = {}
    kinds: dict[str, dict[str, int]] = {}
    for rec in files:
        rows[rec.band] = rows.get(rec.band, 0) + rec.rows
        by_kind = kinds.setdefault(rec.band, {})
        by_kind[rec.kind] = by_kind.get(rec.kind, 0) + rec.rows + 1
    bands = {}
    for band, by_kind in kinds.items():
        main = max(sorted(by_kind), key=lambda k: by_kind[k])
        bands[band] = [KIND_ORDER.get(main, 1), -rows[band], band]
    return {"band": bands, "unit": unit_fanin}


def build(files: list[FileRec], stubs: list[tuple[str, str]] | tuple = (), rank: dict | None = None) -> dict:
    """Areas in their default order, and where each file starts inside its area. The page does the placing."""
    rank = rank or ranks(files, {})
    groups: dict[tuple[str, str], list[FileRec]] = {}
    for rec in sorted(files, key=lambda f: f.path):
        groups.setdefault((rec.band, rec.unit), []).append(rec)
    for key in stubs:
        groups.setdefault(key, [])

    def order(key: tuple[str, str]):
        band, unit = key
        return (rank["band"].get(band, [1, 0, band]), -rank["unit"].get(unit, 0), unit)

    areas: list[dict] = []
    place: dict[int, list[int]] = {}
    for band, unit in sorted(groups, key=order):
        members = groups[(band, unit)]
        starts, cols, folders = _flow(members, unit) if members else ({}, 0, [])
        short = unit[len(band) + 1 :] if unit.startswith(band + "/") else ("top level" if unit == "(root)" else unit)
        for file_index, start in starts.items():
            place[file_index] = [len(areas), start]
        areas.append(
            {
                "unit": unit,
                "band": band,
                "name": short,
                "cols": cols,
                "stub": not members,
                "groups": folders,
                "files": [f.index for f in members],
                "used_by": rank["unit"].get(unit, 0),
                "floor": rank["band"].get(band, [1, 0, band])[0],
            }
        )
    return {"areas": areas, "place": place}
