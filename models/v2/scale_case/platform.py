"""Weighing platform: slab with R15 back corners, a skirt outside the base walls and a boss
onto the load cell's free end,
screwed to it from above (2 x countersunk M3 straight into the cell's threads: clearance hole, 90 degree
countersink and a CSK_D counterbore SCREW_RECESS deep). It touches nothing else (>= PLATFORM_GAP_MIN)."""
from build123d import Part

from . import params as P
from .base import _box, _cyl, _rounded, cone
from .refs import cell_top as _cell_top, platform_head_top, screw_xz


def make_platform(p=P) -> Part:
    zf, s = p.PLATFORM_FRONT_Z, p.SCALE_SIZE
    slab = _rounded(0, s, 0, zf + 30, p.PLATFORM_UNDERSIDE, p.PLATFORM_TOP, p.CORNER_R)
    slab &= _box(0, s, 0, zf, p.PLATFORM_UNDERSIDE, p.PLATFORM_TOP)
    xi = p.PLATFORM_SKIRT_IN_X
    skirt = _rounded(0, s, 0, zf + 30, p.PLATFORM_GROUND_GAP, p.PLATFORM_UNDERSIDE + 0.1, p.CORNER_R)
    skirt -= _rounded(xi, s - xi, xi, zf + 30, p.PLATFORM_GROUND_GAP - 1, p.PLATFORM_UNDERSIDE + 1,
                      p.PLATFORM_SKIRT_IN_R)
    skirt &= _box(0, s, 0, p.PLATFORM_SKIRT_END_Z, p.PLATFORM_GROUND_GAP, p.PLATFORM_UNDERSIDE + 0.1)
    cell_top = _cell_top(p)
    boss = _box(*p.LOADCELL_X, *p.LOADCELL_PLATFORM_BOSS_Z, cell_top, p.PLATFORM_UNDERSIDE + 0.1)
    top = slab + skirt + boss
    for x, z in screw_xz(p):
        y_cone = platform_head_top(p) + p.CSK_PLAY                  # cone top (D = CSK_D); the head sits CSK_PLAY below
        y_neck = y_cone - (p.CSK_D - p.SCREW_CLEAR_D) / 2
        top -= _cyl(x, z, p.SCREW_CLEAR_D, cell_top - 1, y_neck + 0.1)
        top -= cone(x, z, y_cone, y_neck, p.CSK_D, p.SCREW_CLEAR_D)
        top -= _cyl(x, z, p.CSK_D, y_cone, p.PLATFORM_TOP + 1)
    return Part(top)
