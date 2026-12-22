"""The case base: floor, walls, load cell boss, OLED holder, battery ribs, pins, wall holes.

Board fixing: printed pins grow from the plinth top up through every mounting hole
(pin D = hole D - 2 * FIT_CLEARANCE = 2.4) and stick out above the board top by
stake.stake_protrusion. After the board is inserted they are heat-staked into heads
(stake.py). `make_base` returns the as-printed state (the STL); `staked=True` cuts the pins at
the head's underside; only the "after staking" section images use it. The fit check runs on the
as-printed base. The pin positions come from the
Board's holes, so moving a hole in KiCad moves the pin. The cover does not touch the board.
"""
import math

from build123d import (Align, Axis, Box, Cone, Cylinder, Face, Kind, Part, Pos, RectangleRounded, Vector, Wire,
                       chamfer, extrude)

from . import params as P
from .board import Board, lead_pads, to_cad
from .stake import pin_d, pin_top, staked_pin_top


def _box(x0, x1, z0, z1, y0, y1) -> Part:
    """Box between scale x, scale z and height ranges."""
    ya, yb = to_cad(0, z1)[1], to_cad(0, z0)[1]
    return Part(Pos((x0 + x1) / 2, (ya + yb) / 2, y0) * Box(
        x1 - x0, yb - ya, y1 - y0, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def _rounded(x0, x1, z0, z1, y0, y1, r) -> Part:
    ya, yb = to_cad(0, z1)[1], to_cad(0, z0)[1]
    solid = extrude(RectangleRounded(x1 - x0, yb - ya, r), y1 - y0)
    return Part(Pos((x0 + x1) / 2, (ya + yb) / 2, y0) * solid)


def _cyl(x, z, d, y0, y1) -> Part:
    cx, cy = to_cad(x, z)
    return Part(Pos(cx, cy, y0) * Cylinder(d / 2, y1 - y0, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def floor() -> Part:
    """Under the platform (z < STUB_Z[0]) the floor follows the ring's outer outline, so nothing of
    the base sticks out beyond the ring wall (no dust-collecting lip). Forward of that, the junction
    stubs and the console need the full width."""
    s = P.SCALE_SIZE
    back = _rounded(*P.WALL_OUTER_X, P.WALL_OUTER_BACK_Z, P.STUB_Z[0] + 30, 0, P.FLOOR_TOP, P.WALL_OUTER_CORNER_R)
    back &= _box(0, s, 0, P.STUB_Z[0] + 1.0, 0, P.FLOOR_TOP)      # 1.0 overlaps the full-width part
    front = _rounded(0, s, 0, s, 0, P.FLOOR_TOP, P.CORNER_R) & _box(0, s, P.STUB_Z[0], s, 0, P.FLOOR_TOP)
    return Part(back + front)


def plinth(b: Board, p=P) -> Part:
    """Raised floor under the board: the board outline inset by FIT_CLEARANCE, from FLOOR_TOP up to
    BOARD_BOTTOM. The mounting holes are not cut: the stake pins grow out of its top.
    The board lies on it over its whole area (the encoder is pressed)."""
    w = Wire.make_polygon([Vector(*to_cad(x, z)) for x, z in b.outline], close=True)
    face = Face(w.offset_2d(-p.FIT_CLEARANCE, kind=Kind.ARC))
    slab = Part(extrude(face, p.BOARD_BOTTOM - p.FLOOR_TOP + 0.1, dir=Vector(0, 0, 1)))   # 0.1 into the floor so it fuses
    return Part(Pos(0, 0, p.FLOOR_TOP - 0.1) * slab)


def _hull(points):
    """Convex hull (monotone chain) of 2D points, counter-clockwise."""
    pts = sorted(set(points))
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for q in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return lo[:-1] + up[:-1]


def _slot(group: list[tuple], p=P) -> Part:
    """One pocket solid for a group of circles (x, z, diameter): a cylinder, or the convex hull of several."""
    top = p.BOARD_BOTTOM + 1
    if len(group) == 1:
        x, z, d = group[0]
        return _cyl(x, z, d, p.FLOOR_SKIN_MIN, top)
    pts = []
    for x, z, d in group:
        r = d / 2 / math.cos(math.pi / 48)          # circumscribed polygon, never smaller than the circle
        pts += [to_cad(x + r * math.cos(2 * math.pi * k / 48), z + r * math.sin(2 * math.pi * k / 48)) for k in range(48)]
    face = Face(Wire.make_polygon([Vector(x, y) for x, y in _hull(pts)], close=True))
    return Part(Pos(0, 0, p.FLOOR_SKIN_MIN) * extrude(face, top - p.FLOOR_SKIN_MIN, dir=Vector(0, 0, 1)))


def pocket_groups(b: Board, p=P) -> list[list[tuple]]:
    """Pocket circles (x, z, diameter) of every through-hole pad, merged into groups. Circles whose webs are under
    LEAD_POCKET_WEB_MIN merge first; then groups whose solids (convex hulls) are closer than that merge, until no
    two solids are (a hull can reach a third pocket that no single circle of the group is near)."""
    circles = []
    for pads in lead_pads(b, p).values():
        for x, z, drill, size in pads:
            circles.append((x, z, (size or drill + 1.0) + 2 * p.FIT_CLEARANCE))
    groups = [[c] for c in circles]
    while True:
        merged = False
        for i in range(len(groups)):
            for j in range(i):
                near = min(math.hypot(a[0] - c[0], a[1] - c[1]) - (a[2] + c[2]) / 2 for a in groups[i] for c in groups[j])
                if near < p.LEAD_POCKET_WEB_MIN or (near < 12 and _slot(groups[i], p).distance_to(_slot(groups[j], p)) < p.LEAD_POCKET_WEB_MIN - 1e-9):
                    groups[j] += groups.pop(i)
                    merged = True
                    break
            if merged:
                break
        if not merged:
            return groups


def lead_pockets(b: Board, p=P) -> Part | None:
    """Relief pockets under the through-hole pads (CAD only; the PCB is not touched): pad size +
    2 x FIT_CLEARANCE across, from the board bottom down to FLOOR_SKIN_MIN above the base underside
    (LEAD_POCKET_DEPTH deep), so the base bottom stays closed. Pockets whose web would be thinner than
    LEAD_POCKET_WEB_MIN merge into one slot (the convex hull of their circles, see pocket_groups)."""
    shapes = [_slot(g, p) for g in pocket_groups(b, p)]
    return Part(sum(shapes[1:], shapes[0])) if shapes else None


def walls() -> Part:
    """Ring under the platform (rounded at the back) joined to the console shell."""
    z_cut = P.CONSOLE_Z[0]
    ring = _rounded(*P.WALL_OUTER_X, P.WALL_OUTER_BACK_Z, z_cut + 30, P.FLOOR_TOP, P.WALL_TOP, P.WALL_OUTER_CORNER_R)
    ring -= _rounded(*P.WALL_INNER_X, P.WALL_INNER_BACK_Z, z_cut + 30, 0, P.WALL_TOP + 1, P.WALL_INNER_CORNER_R)
    ring &= _box(0, P.SCALE_SIZE, 0, P.RING_END_Z, 0, P.WALL_TOP)
    console = _rounded(0, P.SCALE_SIZE, z_cut - 30, P.SCALE_SIZE, P.FLOOR_TOP, P.CONSOLE_WALL_TOP, P.CORNER_R)
    console &= _box(0, P.SCALE_SIZE, z_cut, P.SCALE_SIZE, 0, P.CONSOLE_WALL_TOP)
    console -= _rounded(*P.CONSOLE_INNER_X, z_cut - 30, P.CONSOLE_INNER_FRONT_Z, 0, P.CONSOLE_WALL_TOP + 1,
                        P.CONSOLE_INNER_CORNER_R)
    # stubs close the slot between the ring end and the console side walls
    for x0, x1, cx0, cx1 in ((0.0, P.WALL_OUTER_X[0], 0.0, P.CONSOLE_INNER_X[0]),
                             (P.WALL_OUTER_X[1], P.SCALE_SIZE, P.CONSOLE_INNER_X[1], P.SCALE_SIZE)):
        console += _box(x0, x1, *P.STUB_Z, P.FLOOR_TOP, P.WALL_TOP)
        console += _box(cx0, cx1, P.STUB_Z[0], z_cut, P.FLOOR_TOP, P.WALL_TOP)
    return Part(ring + console)


def loadcell_boss(p=P) -> Part:
    """Fixed-end boss from the floor up to the cell bottom (the screw holes are cut in make_base)."""
    return Part(_box(*p.LOADCELL_X, *p.LOADCELL_FIXED_BOSS_Z, p.FLOOR_TOP, p.LOADCELL_Y0))


def cone(x: float, z: float, y_wide: float, y_narrow: float, d_wide: float, d_narrow: float) -> Part:
    """Cone with its axis vertical at scale (x, z), wide end at height y_wide, narrow end at y_narrow."""
    cx, cy = to_cad(x, z)
    lo, hi = sorted((y_wide, y_narrow))
    r_lo, r_hi = ((d_wide, d_narrow) if y_wide < y_narrow else (d_narrow, d_wide))
    return Part(Pos(cx, cy, lo) * Cone(r_lo / 2, r_hi / 2, hi - lo, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def base_screw_holes(p=P) -> Part:
    """Countersunk holes for the 2 fixed-end screws, opening at the base underside: a counterbore of CSK_D
    below the cone (wider, BASE_CSK_RELIEF_D, over the first BASE_CSK_RELIEF_H: the elephant foot), the 90 degree cone narrowing upward to SCREW_CLEAR_D, and the clearance hole through
    the floor and the fixed boss (the cell's threads take the screws above the boss)."""
    from .refs import base_screw_xz
    y_cone = p.BASE_SCREW_RECESS - p.CSK_PLAY                      # wide end of the cone (D = CSK_D)
    y_top = y_cone + (p.CSK_D - p.SCREW_CLEAR_D) / 2
    out = []
    for x, z in base_screw_xz(p):
        out += [_cyl(x, z, p.CSK_D, -1, y_cone), _cyl(x, z, p.BASE_CSK_RELIEF_D, -1, p.BASE_CSK_RELIEF_H), cone(x, z, y_cone, y_top, p.CSK_D, p.SCREW_CLEAR_D),
                _cyl(x, z, p.SCREW_CLEAR_D, y_top - 0.1, p.LOADCELL_Y0 + 1)]
    return Part(sum(out[1:], out[0]))


def oled_holder(p=P) -> Part:
    h = _box(*p.OLED_BLOCK_X, *p.OLED_BLOCK_Z, p.FLOOR_TOP, p.OLED_UNDERSIDE)
    for z in p.OLED_PILLAR_Z:
        h += _box(*p.OLED_PILLAR_X, *z, p.FLOOR_TOP, p.OLED_UNDERSIDE)
    for z in p.OLED_PIN_Z:
        h += _cyl(p.OLED_PIN_X, z, p.OLED_PIN_D, p.OLED_UNDERSIDE, p.OLED_UNDERSIDE + p.OLED_PIN_H)
    return Part(h)


def battery_ribs(p=P) -> Part:
    """Ribs on the left, right and front sides, FIT_CLEARANCE off the cell; the back wall is the fourth stop."""
    t, ln, h = p.BATTERY_RIB
    g = p.FIT_CLEARANCE
    (x0, x1), (z0, z1) = p.BATTERY_X, p.BATTERY_Z
    xm, zm = (x0 + x1) / 2, (z0 + z1) / 2
    top = p.FLOOR_TOP + h
    return Part(_box(x0 - g - t, x0 - g, zm - ln / 2, zm + ln / 2, p.FLOOR_TOP, top)
                + _box(x1 + g, x1 + g + t, zm - ln / 2, zm + ln / 2, p.FLOOR_TOP, top)
                + _box(xm - ln / 2, xm + ln / 2, z1 + g, z1 + g + t, p.FLOOR_TOP, top))


def board_pins(b: Board, p=P, staked: bool = False) -> Part:
    """Pins at every board hole: as printed (BOARD_TOP + protrusion) or staked (cut at the head's underside)."""
    pins = None
    for h in b.holes:
        top = staked_pin_top(p) if staked else pin_top(h, p)
        pin = _cyl(h["x"], h["z"], pin_d(h["d"], p), p.BOARD_BOTTOM - 0.1, top)
        if not staked:        # the printed tip is chamfered; a staked pin ends flat under its head
            pin = Part(chamfer(pin.faces().sort_by(Axis.Z)[-1].edges(), p.STAKE_PIN_CHAMFER))
        pins = pin if pins is None else pins + pin
    return Part(pins)


def wall_holes(b: Board, p=P) -> Part:
    uw, uh = p.USB_HOLE
    zc, yc = usb_hole_centre(b, p)
    usb = _box(p.CONSOLE_INNER_X[1] - 1, p.SCALE_SIZE + 1, zc - uw / 2, zc + uw / 2,
               yc - uh / 2, yc + uh / 2)
    lx0, lx1, ly0, ly1 = led_hole_range(b, p)
    led = _box(lx0, lx1, p.CONSOLE_INNER_FRONT_Z - 1, p.SCALE_SIZE + 1, ly0, ly1)
    return Part(usb + led)


def usb_hole_centre(b: Board, p=P) -> tuple[float, float]:
    """(scale z, height) of the USB hole: J2's z, at the middle of its shell."""
    zc = next(f["z"] for f in b.footprints if f["ref"] == "J2")
    return zc, p.BOARD_TOP + p.J2_SHELL[2] / 2


def led_hole_range(b: Board, p=P) -> tuple[float, float, float, float]:
    """(x0, x1, y0, y1) of the LED hole: LED_HOLE_SIZE wide, centred on D2's x."""
    xc = next(f["x"] for f in b.footprints if f["ref"] == p.LED_REF)
    w, h = p.LED_HOLE_SIZE
    return xc - w / 2, xc + w / 2, p.BOARD_TOP, p.BOARD_TOP + h


def catch_boxes(p=P) -> list[dict]:
    """Per cover tab, the scale-coordinate ranges (x0, x1, z0, z1, y0, y1) of the tab finger,
    the bounding box of its catch hook (see hook_solid for the wedge), the wall pocket the hook
    sits in (FIT_CLEARANCE all round) and the wall-top chamfer cut. `wall` is "left" or "front"."""
    g, t, w, hk = p.FIT_CLEARANCE, p.COVER_TAB_T, p.COVER_TAB_W, p.COVER_HOOK
    ytab = (p.COVER_UNDERSIDE - p.COVER_TAB_L, p.COVER_UNDERSIDE + 0.1)
    yh = (ytab[0], ytab[0] + p.COVER_HOOK_H)
    yp = (yh[0] - g, yh[1] + g)
    out = []
    for wall, c in p.COVER_TABS:
        if wall == "left":
            x0 = p.CONSOLE_INNER_X[0]
            z = (c - w / 2, c + w / 2)
            out.append(dict(wall=wall, tab=(x0 + g, x0 + g + t, *z, *ytab), hook=(x0 - hk, x0 + g, *z, *yh),
                            pocket=(x0 - hk - g, x0, z[0] - g, z[1] + g, *yp), chamfer_z=(z[0] - g, z[1] + g)))
        else:  # front
            z1 = p.CONSOLE_INNER_FRONT_Z
            x = (c - w / 2, c + w / 2)
            out.append(dict(wall=wall, tab=(*x, z1 - g - t, z1 - g, *ytab), hook=(*x, z1 - g, z1 + hk, *yh),
                            pocket=(x[0] - g, x[1] + g, z1, z1 + hk + g, *yp), chamfer_x=(x[0] - g, x[1] + g)))
    return out


def _prism(profile, wall: str, lo: float, hi: float) -> Part:
    """Solid from a 2D profile [(u, height)] extruded across the wall's tab width. u is the scale
    coordinate across the wall (x on the left wall, z on the front wall); lo..hi the scale range along it."""
    ya, yb = (lo, hi) if wall == "front" else (to_cad(0, hi)[1], to_cad(0, lo)[1])
    if wall == "left":
        pts = [Vector(u, ya, y) for u, y in profile]
        direction, amount = Vector(0, 1, 0), yb - ya
    else:
        pts = [Vector(ya, to_cad(0, u)[1], y) for u, y in profile]
        direction, amount = Vector(1, 0, 0), yb - ya
    return Part(extrude(Face(Wire.make_polygon(pts, close=True)), amount, dir=direction))


def hook_solid(c: dict, p=P) -> Part:
    """The catch hook of one tab as a wedge: full depth in the top COVER_HOOK_FULL_H of its height (a horizontal
    catch face), a 45 degree lead-in ramp below that, ending at zero depth beyond the tab's outer face
    (it starts where the wall face is, FIT_CLEARANCE out from the tab)."""
    g, hk = p.FIT_CLEARANCE, p.COVER_HOOK
    y0, y1 = c["hook"][4], c["hook"][5]
    if c["wall"] == "left":
        x1 = c["hook"][1]                         # the tab's outer face; the hook points toward -x
        prof = [(x1, y0), (x1 - g, y0), (x1 - g - hk, y0 + hk), (x1 - g - hk, y1), (x1, y1)]
        return _prism(prof, "left", c["hook"][2], c["hook"][3])
    z0, z1 = c["hook"][2], c["hook"][3]            # z0 = tab outer face; outward = toward +z
    prof = [(z0, y0), (z0 + g, y0), (z0 + g + hk, y0 + hk), (z0 + g + hk, y1), (z0, y1)]
    return _prism(prof, "front", c["hook"][0], c["hook"][1])


def catch_pockets(p=P) -> Part:
    """Wall pockets for the hooks and the COVER_CHAMFER x 45 degree chamfer on the wall's inner top edge over each tab."""
    ch, top = p.COVER_CHAMFER, p.CONSOLE_WALL_TOP
    cuts = []
    for c in catch_boxes(p):
        cuts.append(_box(*c["pocket"]))
        if c["wall"] == "left":
            x0 = p.CONSOLE_INNER_X[0]
            prof = [(x0 - ch - 0.1, top + 0.1), (x0 + 0.1, top - ch - 0.1), (x0 + 0.1, top + 0.1)]
            cuts.append(_prism(prof, "left", *c["chamfer_z"]))
        else:
            z1 = p.CONSOLE_INNER_FRONT_Z
            prof = [(z1 + ch + 0.1, top + 0.1), (z1 - 0.1, top - ch - 0.1), (z1 - 0.1, top + 0.1)]
            cuts.append(_prism(prof, "front", *c["chamfer_x"]))
    return Part(sum(cuts[1:], cuts[0]))


def make_base(p, b: Board, staked: bool = False) -> Part:
    fl = Part(floor() + plinth(b, p))
    pockets = lead_pockets(b, p)
    if pockets is not None:
        fl = Part(fl - pockets)
    base = fl + walls() + loadcell_boss(p) + oled_holder(p) + battery_ribs(p) + board_pins(b, p, staked)
    return Part(base - wall_holes(b, p) - catch_pockets(p) - base_screw_holes(p))
