"""STEP/STL export and the PNG views (top view and three sections) of the fit-check model."""
import copy
import subprocess
from pathlib import Path

from build123d import Box, Compound, ExportSVG, Pos, Unit, export_step, export_stl, import_step

from . import params as P


def run_kicad_step(pcb, out_step: Path) -> None:
    """kicad-cli warns about missing 3D models; only a non-zero exit or a missing file fails."""
    r = subprocess.run(["kicad-cli", "pcb", "export", "step", "--subst-models", "--no-dnp", "-f",
                        "-o", str(out_step), str(pcb)], capture_output=True, text=True)
    if r.returncode != 0 or not out_step.exists():
        raise RuntimeError(f"kicad-cli step export failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")


def board_step_in_cad(path: Path):
    """The KiCad board STEP (KiCad X, -Y, board bottom at 0) moved into the CAD frame."""
    s = import_step(str(path))
    s = Pos(-P.OFFSET, P.SCALE_SIZE + P.OFFSET, P.BOARD_BOTTOM) * s
    s.label = "board_kicad"
    return s


def write_assembly(out: Path, groups: dict[str, dict]) -> None:
    """groups: {group name: {part name: shape}}. One STEP with every part a named child."""
    children = []
    for group, parts in groups.items():
        kids = []
        for name, shape in parts.items():
            shape = copy.copy(shape)
            shape.label = name
            kids.append(shape)
        c = Compound(children=kids, label=group)
        children.append(c)
    asm = Compound(children=children, label="scale_v2")
    export_step(asm, str(out))


def write_stls(out_dir: Path, parts: dict) -> None:
    for name, shape in parts.items():
        export_stl(shape, str(out_dir / f"{name}.stl"))


# colour per view layer; later layers draw on top
_COLOURS = {"base": "#8a8a8a", "cover": "#4a90e2", "platform": "#e8a030", "knob": "#a050c0",
            "stake heads": "#e8d020", "board": "#2a9d4a", "parts": "#20b8b8", "refs": "#d84040"}
_LEGEND = {"base": "base", "cover": "cover", "platform": "platform", "knob": "knob", "stake heads": "stake heads",
           "board": "board", "parts": "parts", "refs": "cell, OLED"}


def top_view(layers: dict, out_png: Path) -> None:
    c = P.SCALE_SIZE / 2
    svg = ExportSVG(unit=Unit.MM, scale=P.VIEW_SCALE, margin=P.VIEW_MARGIN, line_weight=P.VIEW_LINE_W)
    for name in layers:
        svg.add_layer(name, line_color=_COLOURS[name], fill_color=None, line_weight=P.VIEW_LINE_W)
    for name, shapes in layers.items():
        for s in shapes:
            svg.add_shape(list(s.drawing_view((c, c, P.VIEW_DIST), (0, 1, 0), look_at=(c, c, 0)).visible), layer=name)
    svg_path = out_png.with_suffix(".svg")
    svg.write(str(svg_path))
    subprocess.run(["rsvg-convert", "-b", "white", "-o", str(out_png), str(svg_path)], check=True)
    svg_path.unlink()


def _wire_points(wire, per_edge=16):
    pts = []
    for e in wire.edges():
        ps = [e @ (k / per_edge) for k in range(per_edge + 1)]
        if pts and (pts[-1] - ps[0]).length > (pts[-1] - ps[-1]).length:
            ps.reverse()
        pts.extend(ps if not pts else ps[1:])
    return pts


def _cut_polygons(shape, axis: str, at: float):
    """Outlines (outer and inner wires) of the cut faces of `shape` at the plane, as (a, b) pairs:
    a = right on screen, b = up. The cut is a thin slab; faces on its far side are the cut faces."""
    e = P.SECTION_EPS
    big = P.SCALE_SIZE + 10
    slab = Pos(P.SCALE_SIZE / 2, at, 0) * Box(big, 2 * e, 100) if axis == "z" else \
        Pos(at, P.SCALE_SIZE / 2, 0) * Box(2 * e, big, 100)
    r = shape & slab
    polys = []
    if r is None:
        return polys
    for f in r.faces():
        n = f.normal_at()
        c = f.center()
        if axis == "z" and abs(n.Y) > 0.99 and c.Y > at:      # looking from the front (CAD -Y) toward +Y... see below
            wires = [f.outer_wire()] + list(f.inner_wires())
            polys.append([[(p.X, p.Z) for p in _wire_points(w)] for w in wires])
        elif axis == "x" and abs(n.X) > 0.99 and c.X > at:
            wires = [f.outer_wire()] + list(f.inner_wires())
            polys.append([[(P.SCALE_SIZE - p.Y, p.Z) for p in _wire_points(w)] for w in wires])
    return polys


def section_view(layers: dict, axis: str, at_scale: float, out_png: Path, title: str) -> None:
    """Filled cut faces at scale z (axis 'z', seen from the front: x to the right) or scale x
    (axis 'x', seen from the left: scale z to the right). One colour per part group."""
    at = P.SCALE_SIZE - at_scale if axis == "z" else at_scale
    paths, pts = [], []
    for name, shapes in layers.items():
        for s in shapes:
            for poly in _cut_polygons(s, axis, at):
                d = " ".join("M" + " L".join(f"{a:.3f},{-b:.3f}" for a, b in w) + " Z" for w in poly)
                paths.append(f'<path d="{d}" fill="{_COLOURS[name]}" fill-rule="evenodd" '
                             f'stroke="#202020" stroke-width="{P.SECTION_LINE_W}" stroke-linejoin="round"/>')
                pts += [(a, -b) for w in poly for a, b in w]
    m = P.VIEW_MARGIN
    x0, x1 = min(a for a, _ in pts) - m, max(a for a, _ in pts) + m
    y0, y1 = min(b for _, b in pts) - m - 10, max(b for _, b in pts) + m
    # legend: only the layers drawn, 4 per row; the canvas is at least as wide as one row
    cols, colw = 4, 30
    x1 = max(x1, x0 + m + cols * colw)
    shown = [n for n in _LEGEND if n in layers]
    rows = -(-len(shown) // cols)
    y0 -= (rows - 1) * 4
    lg = [f'<text x="{x0 + m}" y="{y0 + 4}" font-size="3.2" font-family="sans-serif">{title}</text>']
    for i, name in enumerate(shown):
        lx, ly = x0 + m + (i % cols) * colw, y0 + 6 + (i // cols) * 4
        lg.append(f'<rect x="{lx}" y="{ly}" width="2.6" height="2.6" fill="{_COLOURS[name]}" stroke="#202020" stroke-width="0.15"/>'
                  f'<text x="{lx + 3.6}" y="{ly + 2.4}" font-size="2.4" font-family="sans-serif">{_LEGEND[name]}</text>')
    w, h = x1 - x0, y1 - y0
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * P.VIEW_SCALE:.0f}" height="{h * P.VIEW_SCALE:.0f}" '
           f'viewBox="{x0:.2f} {y0:.2f} {w:.2f} {h:.2f}"><rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="white"/>'
           + "".join(paths) + "".join(lg) + "</svg>")
    svg_path = out_png.with_suffix(".svg")
    svg_path.write_text(svg)
    subprocess.run(["rsvg-convert", "-b", "white", "-o", str(out_png), str(svg_path)], check=True)
    svg_path.unlink()
