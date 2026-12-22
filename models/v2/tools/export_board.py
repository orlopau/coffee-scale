"""Export the v2 KiCad board to JSON (scale coordinates) for the case CAD.

Usage: /usr/bin/python3 export_board.py <in.kicad_pcb> <out.json>
Scale coordinates: x = X - 50, z = Y - 50 (mm).
"""
import datetime
import json
import math
import os
import sys

import pcbnew

OFFSET = 50.0          # KiCad sheet origin -> scale origin
HOLE_MIN_D = 2.5       # pads with a drill at least this big are mounting holes
PAD_MARGIN = 0.25      # added around the pad box when there is no courtyard
MAX_ARC_ERR = 0.05     # outline arc approximation tolerance
ARC_CHORD_MAX = 1.0    # chords shorter than this are treated as arc pieces


def mm(v):
    return pcbnew.ToMM(v)


def to_scale(pt):
    return [round(mm(pt.x) - OFFSET, 4), round(mm(pt.y) - OFFSET, 4)]


def outline_points(b):
    ps = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(ps, False)
    o = ps.Outline(0)
    pts = [to_scale(o.CPoint(i)) for i in range(o.PointCount())]
    return densify_arcs(pts)


def densify_arcs(pts):
    """pcbnew already flattens arcs to short chords (sagitta < 0.01 mm on R11).
    Subdivide those short chords so vertices follow arcs with <= 0.05 mm gaps
    too; long straight edges are left alone."""
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        out.append(a)
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length > MAX_ARC_ERR * 2 and length < ARC_CHORD_MAX:
            n = int(math.ceil(length / (MAX_ARC_ERR * 2)))
            for k in range(1, n):
                t = k / n
                out.append([round(a[0] + (b[0] - a[0]) * t, 4), round(a[1] + (b[1] - a[1]) * t, 4)])
    return out


def convex_hull(pts):
    pts = sorted(set(map(tuple, pts)))
    if len(pts) < 3:
        return [list(p) for p in pts]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for seq, h in ((pts, lo), (reversed(pts), up)):
        for p in seq:
            while len(h) >= 2 and cross(h[-2], h[-1], p) <= 0:
                h.pop()
            h.append(p)
    return [list(p) for p in lo[:-1] + up[:-1]]


def courtyard_poly(fp):
    """(poly, src) from the courtyard, or None if the footprint has none.
    Several outlines (wire pads) -> convex hull of all, src "courtyard_hull"."""
    layer = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
    ps = fp.GetCourtyard(layer)
    outs = []
    for k in range(ps.OutlineCount()):
        o = ps.Outline(k)
        outs.extend(to_scale(o.CPoint(i)) for i in range(o.PointCount()))
    if len(outs) < 3:
        return None
    if ps.OutlineCount() == 1:
        return outs, "courtyard"
    return convex_hull(outs), "courtyard_hull"


def pads_poly(fp):
    """Bounding box of all pads plus PAD_MARGIN (scale coords), as a rectangle."""
    pads = list(fp.Pads())
    if not pads:
        c = fp.GetPosition()
        x0 = x1 = mm(c.x) - OFFSET
        z0 = z1 = mm(c.y) - OFFSET
    else:
        boxes = [p.GetBoundingBox() for p in pads]
        x0 = min(mm(r.GetLeft()) for r in boxes) - OFFSET
        x1 = max(mm(r.GetRight()) for r in boxes) - OFFSET
        z0 = min(mm(r.GetTop()) for r in boxes) - OFFSET
        z1 = max(mm(r.GetBottom()) for r in boxes) - OFFSET
    m = PAD_MARGIN
    x0, x1, z0, z1 = x0 - m, x1 + m, z0 - m, z1 + m
    return [[round(v, 4) for v in p] for p in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))]


def pad_info(pad):
    """Per pad, parallel to "pads": plated through-hole flag, drill (smaller side, mm; 0 for SMD)
    and the larger pad side (mm). NPTH pads have a drill but are not thru_hole."""
    ds, sz = pad.GetDrillSize(), pad.GetSize()
    return {"thru_hole": pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH,
            "drill": round(mm(min(ds.x, ds.y)), 4),
            "size": round(mm(max(sz.x, sz.y)), 4)}


def export(path):
    b = pcbnew.LoadBoard(path)
    holes, fps = [], []
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        pos = fp.GetPosition()
        for pad in fp.Pads():
            ds = pad.GetDrillSize()
            d = mm(min(ds.x, ds.y))  # slots (SW3 MP) are not round holes
            if d >= HOLE_MIN_D:
                p = pad.GetPosition()
                holes.append({"ref": ref, "x": round(mm(p.x) - OFFSET, 4),
                              "z": round(mm(p.y) - OFFSET, 4), "d": round(d, 4)})
        res = courtyard_poly(fp)
        poly, src = res if res else (pads_poly(fp), "pads")
        fps.append({"ref": ref, "fp": str(fp.GetFPID().GetLibItemName()),
                    "side": "bottom" if fp.IsFlipped() else "top",
                    "x": round(mm(pos.x) - OFFSET, 4), "z": round(mm(pos.y) - OFFSET, 4),
                    "rot": round(fp.GetOrientationDegrees(), 4),
                    "poly": poly, "poly_src": src,
                    "pads": [to_scale(pad.GetPosition()) for pad in fp.Pads()],
                    "pad_info": [pad_info(pad) for pad in fp.Pads()]})
    mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")
    return {"source": os.path.abspath(path), "mtime": mtime,
            "outline": outline_points(b), "holes": holes, "footprints": fps}


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    data = export(argv[1])
    with open(argv[2], "w") as f:
        json.dump(data, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
