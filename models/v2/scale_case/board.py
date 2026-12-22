"""The v2 board and its parts as build123d solids, read from the exporter JSON.

Scale coordinates (x right, z front) become CAD coordinates with to_cad:
X = x, Y = 120 - z, Z = height above the base underside.
"""
import json
from dataclasses import dataclass
from fnmatch import fnmatch

from build123d import Align, Cylinder, Part, Plane, Polygon, Pos, extrude

from . import params as P


def to_cad(x: float, z: float) -> tuple[float, float]:
    return (x, P.SCALE_SIZE - z)


@dataclass
class Board:
    outline: list
    holes: list
    footprints: list
    mtime: str
    source: str


def load_board(path) -> Board:
    with open(path) as f:
        d = json.load(f)
    return Board(d["outline"], d["holes"], d["footprints"], d["mtime"], d["source"])


def height_for(ref: str, fp: str, table: dict) -> tuple[float, bool]:
    """Height above the board top and whether the table knows it. Refs win."""
    refs = table.get("refs", {})
    if ref in refs:
        return (refs[ref], True)
    for pattern, h in table.get("patterns", {}).items():
        if fnmatch(fp, pattern):
            return (h, True)
    return (P.UNKNOWN_HEIGHT, False)


def _prism(poly, z0: float, z1: float) -> Part:
    pts = [to_cad(x, z) for x, z in poly]
    solid = extrude(Polygon(*pts, align=None), z1 - z0)
    # the face normal depends on the winding, so place by the bounding box
    return Part(Pos(0, 0, z0 - solid.bounding_box().min.Z) * solid)


def board_slab(b: Board, p=None) -> Part:
    p = p or P
    slab = _prism(b.outline, p.BOARD_BOTTOM, p.BOARD_TOP)
    for h in b.holes:
        x, y = to_cad(h["x"], h["z"])
        cyl = Pos(x, y, p.BOARD_BOTTOM - 1) * Cylinder(h["d"] / 2, p.BOARD_TOP - p.BOARD_BOTTOM + 2,
                                                      align=(Align.CENTER, Align.CENTER, Align.MIN))
        slab = slab - cyl
    return Part(slab)


def part_boxes(b: Board, table: dict, p=None) -> dict[str, Part]:
    """One prism per footprint: above the board top, or below the board bottom
    for bottom-side parts. `p` is the params module (None = scale_case.params).
    Parts with a drawn model (parts3d) use it instead of the box."""
    from .parts3d import drawn_parts
    p = p or P
    drawn = drawn_parts(b, p)
    boxes = {}
    for f in b.footprints:
        if f["ref"] in drawn:
            boxes[f["ref"]] = drawn[f["ref"]]
            continue
        h, _ = height_for(f["ref"], f["fp"], table)
        if f["side"] == "bottom":
            boxes[f["ref"]] = _prism(f["poly"], p.BOARD_BOTTOM - h, p.BOARD_BOTTOM)
        else:
            boxes[f["ref"]] = _prism(f["poly"], p.BOARD_TOP, p.BOARD_TOP + h)
    return boxes


def lead_pads(b: Board, p=None) -> dict[str, list]:
    """Through-hole leads per ref: [(x, z, drill, pad size)] of the plated pads with a drill of
    at least THT_MIN_DRILL (thermal vias have no lead). Needs the exporter's pad_info."""
    p = p or P
    out = {}
    for f in b.footprints:
        for (x, z), i in zip(f["pads"], f.get("pad_info", [])):
            if i["thru_hole"] and i["drill"] >= p.THT_MIN_DRILL:
                out.setdefault(f["ref"], []).append((x, z, i["drill"], i["size"]))
    return out


def lead_bodies(b: Board, p=None) -> dict[str, Part]:
    """One body per THT ref: a cylinder (drill, at least LEAD_D_MIN) per pad from the board
    bottom down by the ref's protrusion estimate (params.LEAD_PROTRUSION)."""
    p = p or P
    bodies = {}
    for ref, pads in lead_pads(b, p).items():
        length = p.LEAD_PROTRUSION.get(ref, p.LEAD_PROTRUSION_DEFAULT)
        cyls = []
        for x, z, drill, _ in pads:
            cx, cy = to_cad(x, z)
            cyls.append(Pos(cx, cy, p.BOARD_BOTTOM - length) * Cylinder(
                max(drill, p.LEAD_D_MIN) / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN)))
        bodies[ref] = Part(sum(cyls[1:], cyls[0]))
    return bodies


def unknown_parts(b: Board, table: dict) -> list[str]:
    return [f["ref"] for f in b.footprints if not height_for(f["ref"], f["fp"], table)[1]]
