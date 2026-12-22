"""The flat knob on the encoder shaft; it follows SW3 on the board."""
from build123d import Part

from . import params as P
from .base import _cyl
from .board import Board
from .cover import encoder_center


def shaft_top(p=P) -> float:
    return p.BOARD_TOP + p.ENCODER_SHAFT_L


def make_knob(p, b: Board) -> Part:
    """Disc on the shaft; a recess from below clears the bushing, a blind bore takes the shaft."""
    y0 = p.COVER_TOP + p.KNOB_GAP
    y1 = shaft_top(p) + p.KNOB_TOP_OVER_SHAFT
    recess_top = p.BOARD_TOP + p.SW3_BODY_H + p.SW3_BUSHING_H + p.FIT_CLEARANCE
    x, z = encoder_center(b, p)
    knob = _cyl(x, z, p.KNOB_D, y0, y1)
    knob -= _cyl(x, z, p.SW3_BUSHING_D + 2 * p.FIT_CLEARANCE, y0 - 1, recess_top)
    knob -= _cyl(x, z, p.SW3_SHAFT_D, recess_top - 0.1, shaft_top(p))
    return Part(knob)
