"""Reference bodies of bought parts. Fit checks only, never printed."""
from build123d import Align, Box, Cone, Cylinder, Part, Pos

from . import params as P
from .board import to_cad


def _box(x, z, y, sx, sz, sy) -> Part:
    """Box with scale x/z minimum corner (x, z..z+sz) and bottom height y."""
    return Part(Pos(x, P.SCALE_SIZE - z - sz, y) * Box(sx, sz, sy, align=Align.MIN))


def load_cell(p=P) -> Part:
    return _box(p.LOADCELL_X[0], p.LOADCELL_Z[0], p.LOADCELL_Y0, *p.LOADCELL_SIZE[:2], p.LOADCELL_SIZE[2])


def battery(p=P) -> Part:
    return _box(p.BATTERY_X[0], p.BATTERY_Z[0], p.FLOOR_TOP, p.BATTERY_X[1] - p.BATTERY_X[0],
                p.BATTERY_Z[1] - p.BATTERY_Z[0], p.BATTERY_SIZE[2])


def oled_module(p=P) -> Part:
    return _box(p.OLED_X[0], p.OLED_Z[0], p.OLED_UNDERSIDE, p.OLED_X[1] - p.OLED_X[0],
                p.OLED_Z[1] - p.OLED_Z[0], p.OLED_THICKNESS)


def screw_xz(p=P):
    """(x, z) of the platform screws: the cell's centre line, the two free-end holes."""
    x = sum(p.LOADCELL_X) / 2
    return [(x, z) for z in p.LOADCELL_FREE_HOLE_Z]


def base_screw_xz(p=P):
    """(x, z) of the base screws: the cell's centre line, the two fixed-end holes."""
    x = sum(p.LOADCELL_X) / 2
    return [(x, z) for z in p.LOADCELL_FIXED_HOLE_Z]


def platform_head_top(p=P) -> float:
    """Height of the platform screw heads' top (wide) face."""
    return p.PLATFORM_TOP - p.SCREW_RECESS


def cell_top(p=P) -> float:
    return p.LOADCELL_Y0 + p.LOADCELL_SIZE[2]


def _csk_screw(x: float, z: float, y_head: float, length: float, up: bool, p) -> Part:
    """Countersunk M3 (ISO 10642) reference body: 90 degree cone head with its wide face at y_head, shank
    of SCREW_D, total length (head included). `up` = the screw points up (head below)."""
    cx, cy = to_cad(x, z)
    sign = 1 if up else -1
    shank_len = length - p.CSK_HEAD_H
    y_neck = y_head + sign * p.CSK_HEAD_H                        # where the cone meets the shank
    lo_h, hi_h = sorted((y_head, y_neck))
    r_lo, r_hi = ((p.CSK_HEAD_D, p.SCREW_D) if up else (p.SCREW_D, p.CSK_HEAD_D))
    head = Pos(cx, cy, lo_h) * Cone(r_lo / 2, r_hi / 2, p.CSK_HEAD_H, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lo_s = y_neck if up else y_neck - shank_len
    shank = Pos(cx, cy, lo_s) * Cylinder(p.SCREW_D / 2, shank_len, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Part(head + shank)


def platform_screws(p=P) -> Part:
    """2 x countersunk M3, head top SCREW_RECESS below the platform top, pointing down into the cell's free end."""
    out = [_csk_screw(x, z, platform_head_top(p), p.PLATFORM_SCREW_L, False, p) for x, z in screw_xz(p)]
    return Part(sum(out[1:], out[0]))


def base_screws(p=P) -> Part:
    """2 x countersunk M3, head top BASE_SCREW_RECESS above the base underside, pointing up through base and boss into the cell."""
    out = [_csk_screw(x, z, p.BASE_SCREW_RECESS, p.BASE_SCREW_L, True, p) for x, z in base_screw_xz(p)]
    return Part(sum(out[1:], out[0]))
