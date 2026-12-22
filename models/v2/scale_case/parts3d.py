"""Drawn models of the parts that have no KiCad 3D model, placed on the board.

Everything is built in scale coordinates (x, z) and converted with to_cad.
Dimensions live in params.py.
"""
import math

from build123d import Align, Box, Cylinder, Part, Pos

from . import params as P
from .board import Board, to_cad


def _local(f, lx, lz):
    """Footprint-local offset -> scale-coordinate position (KiCad rotation)."""
    a = math.radians(f["rot"])
    return (f["x"] + lx * math.cos(a) + lz * math.sin(a),
            f["z"] - lx * math.sin(a) + lz * math.cos(a))


def _swap(f) -> bool:
    return round(f["rot"] / 90) % 2 != 0


def _box(x, z, sx, sz, y0, h) -> Part:
    cx, cy = to_cad(x, z)
    return Part(Pos(cx, cy, y0) * Box(sx, sz, h, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def _cyl(x, z, d, y0, h) -> Part:
    cx, cy = to_cad(x, z)
    return Part(Pos(cx, cy, y0) * Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def _local_box(f, lx, lz, sx, sz, y0, h) -> Part:
    """Box centred on a footprint-local point, sizes along the local axes."""
    x, z = _local(f, lx, lz)
    return _box(x, z, *((sz, sx) if _swap(f) else (sx, sz)), y0, h)


def j2(f, p) -> Part:
    w, d, h = p.J2_SHELL
    # centre is half a shell depth behind the mouth face
    return _local_box(f, 0, p.J2_MOUTH_LOCAL_Y - d / 2, w, d, p.BOARD_TOP, h)


def sw3(f, p) -> Part:
    sx, sz = _local(f, *p.SW3_SHAFT_LOCAL)
    bx, bz, bh = p.SW3_BODY
    top = p.BOARD_TOP
    body = _local_box(f, *p.SW3_SHAFT_LOCAL, bx, bz, top, bh)
    bushing = _cyl(sx, sz, p.SW3_BUSHING_D, top + bh, p.SW3_BUSHING_H)
    shaft = _cyl(sx, sz, p.SW3_SHAFT_D, top + bh + p.SW3_BUSHING_H,
                 p.ENCODER_SHAFT_L - bh - p.SW3_BUSHING_H)
    return Part(body + bushing + shaft)


def tact_switch(f, p) -> Part:
    w, d, h = p.SW1_BODY
    body = _box(f["x"], f["z"], w, d, p.BOARD_TOP, h)
    cap = _cyl(f["x"], f["z"], p.SW1_CAP_D, p.BOARD_TOP + h, p.SW1_CAP_H)
    return Part(body + cap)


def j1(f, p) -> Part:
    w, d, h = p.J1_BODY
    return _local_box(f, 0, 0, w, d, p.BOARD_TOP, h)  # centred on the origin, inside the courtyard


def bz1(f, p) -> Part:
    w, d, h = p.BZ1_BODY
    return _box(f["x"], f["z"], w, d, p.BOARD_TOP, h)


def u5(f, p) -> Part:
    w, d, h = p.U5_BODY
    return _local_box(f, 0, 0, w, d, p.BOARD_TOP, h)


def wire_stubs(f, p) -> Part:
    d = p.WIRE_STUB_D[f["ref"]]
    stubs = [_cyl(x, z, d, p.BOARD_TOP, p.WIRE_STUB_H) for x, z in f["pads"]]
    return Part(sum(stubs[1:], stubs[0]))


_BUILDERS = {"J1": j1, "J2": j2, "SW1": tact_switch, "SW2": tact_switch, "SW3": sw3,
             "BZ1": bz1, "U5": u5, "J3": wire_stubs, "J4": wire_stubs, "J5": wire_stubs, "J6": wire_stubs}


def drawn_parts(b: Board, p=None) -> dict[str, Part]:
    """Drawn model per ref (those present on the board), placed at the footprint."""
    p = p or P
    return {f["ref"]: _BUILDERS[f["ref"]](f, p) for f in b.footprints if f["ref"] in _BUILDERS}
