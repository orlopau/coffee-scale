"""Heat-staked board fixing: printed pins through every mounting hole, melted flat into heads.

After the board is inserted, the pin tips are pressed flat with a soldering iron (a flat or hoof
tip with a face of at least the head diameter, or a staking tip; low temperature, PLA about 200 C)
until a rivet head forms. A conical tip gives a domed, irregular head. The base is printed (and its
STL and STEP exported) with the long as-printed pins; the fit check runs on that printable state.
The staked state (pins cut to the head's underside plus `stake_heads`) is only used to measure the
head clearances and for the "after staking" section images.
"""
import math

from build123d import Align, Cylinder, Part, Pos

from . import params as P
from .board import Board, to_cad


def pin_d(hole_d: float, p=P) -> float:
    """Printed pin diameter: the hole with FIT_CLEARANCE all round."""
    return hole_d - 2 * p.FIT_CLEARANCE


def stake_protrusion(hole_d: float, p=P) -> float:
    """How far the printed pin sticks out above BOARD_TOP before staking: the material of the
    head (a cylinder) plus the annulus between pin and hole over the board thickness, with
    STAKE_VOLUME_MARGIN, plus the volume the tip chamfer removes, divided by the pin cross-section,
    rounded UP to STAKE_PROTRUSION_STEP."""
    head = math.pi * (p.STAKE_HEAD_D / 2) ** 2 * p.STAKE_HEAD_H
    annulus = math.pi * ((hole_d / 2) ** 2 - (pin_d(hole_d, p) / 2) ** 2) * (p.BOARD_TOP - p.BOARD_BOTTOM)
    r, c = pin_d(hole_d, p) / 2, p.STAKE_PIN_CHAMFER
    chamfer_loss = math.pi * c ** 2 * (r - c / 3)       # 45 degree ring cut off the tip
    length = ((head + annulus) * p.STAKE_VOLUME_MARGIN + chamfer_loss) / (math.pi * r ** 2)
    return math.ceil(length / p.STAKE_PROTRUSION_STEP - 1e-9) * p.STAKE_PROTRUSION_STEP


def pin_top(hole: dict, p=P) -> float:
    """Height of the as-printed pin top at a board hole."""
    return p.BOARD_TOP + stake_protrusion(hole["d"], p)


def staked_pin_top(p=P) -> float:
    """Height where the staked pin ends: the head's underside."""
    return p.BOARD_TOP + p.STAKE_HEAD_GAP


def stake_head(hole: dict, p=P) -> Part:
    """The formed head at one hole: STAKE_HEAD_D x STAKE_HEAD_H, STAKE_HEAD_GAP above the board top
    (on the solder mask; the holes are NPTH without a pad)."""
    x, y = to_cad(hole["x"], hole["z"])
    return Part(Pos(x, y, staked_pin_top(p)) * Cylinder(
        p.STAKE_HEAD_D / 2, p.STAKE_HEAD_H, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def stake_heads(b: Board, p=P) -> Part:
    """Formed heads at every board hole."""
    heads = [stake_head(h, p) for h in b.holes]
    return Part(sum(heads[1:], heads[0]))
