"""Derive the 15 mm shaft EC11 model from the 20 mm one (EC11E15244B2, LCSC C470754).

EC11 shaft lengths are measured from the top of the body (4.5 above the board), so the 20 mm
model's shaft ends at 24.5 and a 15 mm one at 19.5. The shaft is cut 5 mm shorter; the D flat
starts at the same height, so only the free end gets shorter (its top chamfer is lost).

    uv run python tools/shorten_encoder.py
"""
from pathlib import Path

from build123d import Align, Box, Pos, export_step, import_step

DIR = Path(__file__).resolve().parents[3] / "schematics" / "v2" / "scale-v2.3dshapes"
SRC = DIR / "RotaryEncoder_EC11_C470754.step"
DST = DIR / "RotaryEncoder_EC11_15mm_shaft.step"
BODY_TOP = 4.5          # above the board top, measured on the source model
SHAFT_L = 15.0          # from the body top

if __name__ == "__main__":
    src = import_step(SRC)
    keep = Pos(0, 0, -50) * Box(100, 100, 50 + BODY_TOP + SHAFT_L, align=(Align.CENTER, Align.CENTER, Align.MIN))
    out = src & keep
    export_step(out, DST)
    bb = out.bounding_box()
    print(f"{DST.name}: z {bb.min.Z:.2f}..{bb.max.Z:.2f}")
