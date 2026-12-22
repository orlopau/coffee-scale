"""Console cover: lid on the console walls with OLED window and encoder hole.

Held to the base by three printed snap tabs (COVER_TABS: one on the left wall, two on the
front wall; none on the right wall, which has the USB-C hole). Each tab is a 4.0 (wide) x 0.8 finger
hanging from the cover underside, FIT_CLEARANCE off the inner wall face, with a 0.8 mm hook
(1.3 tall) at its bottom: a wedge whose lower 0.8 is a 45 degree lead-in ramp (zero depth at the tab
bottom) and whose top 0.5 has full depth, so the catch face is horizontal. The hook snaps into a
matching pocket in the inner wall face (base.catch_boxes, FIT_CLEARANCE all round), which stops the
cover from lifting; the wall's inner top edge is chamfered 0.8 x 45 over each tab so the hook slides in.
The tab is long enough for a cantilever strain of at most SNAP_STRAIN_MAX.

The cover does not touch the board: the heat-staked pins (stake.py) hold it down.
"""
from build123d import Part

from . import params as P
from .base import _box, _cyl, _rounded, catch_boxes, hook_solid
from .board import Board
from .parts3d import _local


def encoder_center(b: Board, p=P) -> tuple[float, float]:
    f = next(f for f in b.footprints if f["ref"] == "SW3")
    return _local(f, *p.SW3_SHAFT_LOCAL)


def _boxes(key, p) -> Part:
    parts = [_box(*c[key]) for c in catch_boxes(p)]
    return Part(sum(parts[1:], parts[0]))


def hooks(p=P) -> Part:
    """The catch hooks: wedges with a 45 degree lead-in ramp on the underside (base.hook_solid)."""
    parts = [hook_solid(c, p) for c in catch_boxes(p)]
    return Part(sum(parts[1:], parts[0]))


def snap_strain(p=P) -> float:
    """Cantilever strain in percent when the hook deflects by its depth: 1.5 * t * hook / L_eff^2. After the ramp the
    hook's full-depth part slides down the straight wall, so the load acts at the hook's top edge: L_eff is the tab
    length minus the hook height."""
    l_eff = p.COVER_TAB_L - p.COVER_HOOK_H
    return 1.5 * p.COVER_TAB_T * p.COVER_HOOK / l_eff ** 2 * 100


def make_cover(p, b: Board) -> Part:
    z0 = p.CONSOLE_Z[0]
    cover = _rounded(0, p.SCALE_SIZE, z0 - 30, p.SCALE_SIZE, p.COVER_UNDERSIDE, p.COVER_TOP, p.CORNER_R)
    cover &= _box(0, p.SCALE_SIZE, z0, p.SCALE_SIZE, p.COVER_UNDERSIDE, p.COVER_TOP)
    cover += _boxes("tab", p) + hooks(p)
    wx, wz = p.OLED_WINDOW
    cx, cz = sum(p.OLED_X) / 2, sum(p.OLED_Z) / 2
    cover -= _box(cx - wx / 2, cx + wx / 2, cz - wz / 2, cz + wz / 2, p.COVER_UNDERSIDE - 1, p.COVER_TOP + 1)
    ex, ez = encoder_center(b, p)
    # the SW3 bushing (D 7.0) passes through the cover, so the hole is bushing-sized, not shaft-sized
    cover -= _cyl(ex, ez, p.SW3_BUSHING_D + 2 * p.FIT_CLEARANCE, p.COVER_UNDERSIDE - 1, p.COVER_TOP + 1)
    return Part(cover)
