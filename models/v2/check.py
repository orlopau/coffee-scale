"""Fit check of the v2 case against the KiCad board.

Usage: uv run python check.py [--pcb PATH] [--out DIR]
Exports the board, builds the parts, finds collisions and the board-to-wall clearance, writes
out/report.md, the STEP/STL files and the PNG views. Exit status 1 on a collision or when the
board-to-wall clearance is below BOARD_WALL_MIN, a platform or reference-body clearance is too
small, a stake head has less than STAKE_PART_CLEAR to a part, the platform has less than PLATFORM_GAP_MIN to a stake head, the cover less than PART_CLEAR_MIN, the as-printed
pins come within PART_CLEAR_MIN of the platform, cover or knob, a height or the board width
is over its limit, D2 / J2 are off their wall holes, a load cell screw has too little thread engagement or
its tip is too close to the floor / out of the cell, a through-hole lead does not fit its pocket, or the
snap tabs are strained over SNAP_STRAIN_MAX.
Exit status 2: the board JSON cannot be turned into a model (message on stderr).
"""
import argparse
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from scale_case import export
from scale_case import params as P
from scale_case.base import _box, board_pins, catch_boxes, lead_pockets, make_base, walls
from scale_case.base import led_hole_range, usb_hole_centre
from scale_case.board import (Board, board_slab, height_for, lead_bodies, lead_pads, load_board, part_boxes,
                               unknown_parts)
from scale_case.cover import encoder_center, make_cover, snap_strain
from scale_case.knob import make_knob
from scale_case.parts3d import _BUILDERS, drawn_parts
from scale_case.platform import make_platform
from scale_case.stake import stake_head, stake_heads, stake_protrusion
from scale_case.refs import base_screws, battery, cell_top, load_cell, oled_module, platform_screws

ROOT = Path(__file__).resolve().parent
DEFAULT_PCB = ROOT.parents[1] / "schematics" / "v2" / "scale-v2.kicad_pcb"


def _in(*names):
    return lambda n, ctx: n in names


# Expected contacts: (case part, target matcher (name, ctx) -> bool, why, max volume mm3).
# They are listed in the report with their volume; an overlap above the cap is a collision,
# and a contact that is no longer touching is listed as missing.
EXPECTED = [
    ("base", _in("slab"), "board lies on the plinth", P.CAP_TOUCH),
    ("base", _in("load cell"), "load cell fixed end on its boss", P.CAP_TOUCH),
    ("platform", _in("platform screws"), "screw heads rest in their countersinks", P.CAP_TOUCH),
    ("base", _in("base screws"), "screw heads rest in their countersinks", P.CAP_TOUCH),
    ("load cell", _in("platform screws", "base screws"), "screws thread into the cell's threaded holes (not modelled in the reference body)", P.CAP_SCREW_THREAD),
    ("platform", _in("load cell"), "platform boss rests on the cell", P.CAP_TOUCH),
    ("base", _in("OLED module"), "OLED module on the holder pins", P.CAP_OLED),
    ("base", lambda n, ctx: bool(re.fullmatch(r"H\d+", n)), "board pins through the mounting holes", P.CAP_PINS),
    ("base", lambda n, ctx: n in ctx["flush_bottom"], "bottom-side flush pad on the plinth", P.CAP_FLUSH),
    ("knob", _in("SW3"), "knob bore on the encoder shaft (SW3 drawn model)", P.CAP_TOUCH),
]


@dataclass
class Hit:
    pair: str
    volume: float
    centre: tuple          # scale (x, z, height)
    why: str = ""


@dataclass
class Result:
    pcb: str
    mtime: str
    collisions: list = field(default_factory=list)
    expected: list = field(default_factory=list)
    clearance: float = 0.0
    clearance_at: tuple = (0, 0)
    gaps: dict = field(default_factory=dict)
    knob_top: float = 0.0
    body_height: float = 0.0
    unknown: list = field(default_factory=list)
    shapes: dict = field(default_factory=dict)
    platform_min: tuple = (0.0, "")        # smallest platform clearance (not the load cell): mm, target
    screws: list = field(default_factory=list)   # per pair: (label, length, recess, engagement, tip clearance, tip rule, minimum clearance)
    snap: tuple = (0.0, 0.0, 0.0)          # (tab length, hook depth, strain %)
    pocket_web: float = 99.0               # thinnest web between two separate lead pockets (mm)
    sweep: tuple = (99.0, "")              # snap tabs swept inward by COVER_HOOK + FIT_CLEARANCE: clearance to the nearest part (mm), its name
    ref_min: tuple = (0.0, "")             # smallest reference-body clearance: mm, "ref / other"
    board_width: float = 0.0
    leads: list = field(default_factory=list)    # (ref, pads, protrusion mm)
    led_off: float = 0.0                   # D2 centre minus LED hole centre (x)
    usb_off: tuple = (0.0, 0.0)            # J2 minus USB hole centre: (z, height)
    mouth_gap: float = 0.0                 # J2 mouth to the inner wall face
    stakes: list = field(default_factory=list)   # (hole ref, printed protrusion mm, nearest part ref, distance mm)
    head_platform_gap: float = 99.0        # platform to the nearest formed stake head
    cover_head_gap: float = 99.0           # cover to the nearest stake head
    pin_gaps: dict = field(default_factory=dict)  # as-printed pins to "platform", "cover", "knob" (mm)
    stake_tall: dict = field(default_factory=dict)  # hole ref -> [(part ref, distance mm, height mm)] tall parts near the head
    ground_gap: float = 0.0                # platform skirt to the table (no feet)


def problems(res: Result) -> list[str]:
    """Why the check fails, one line each; empty = PASS."""
    eps = 1e-6
    out = []
    if res.collisions:
        out.append(f"{len(res.collisions)} collision(s)")
    if res.clearance < P.BOARD_WALL_MIN - eps:
        out.append("board to wall clearance")
    for what, gap in (("base", res.gaps["base"]), ("cover", res.gaps["cover"]), (res.platform_min[1], res.platform_min[0])):
        if gap < P.PLATFORM_GAP_MIN - eps:
            out.append(f"platform to {what} gap {gap:.3f} mm")
    for ref, _, near, d in res.stakes:
        if d < P.STAKE_PART_CLEAR - eps:
            out.append(f"stake head {ref} to {near} clearance {d:.3f} mm")
    if res.head_platform_gap < P.PLATFORM_GAP_MIN - eps:
        out.append(f"platform to stake head gap {res.head_platform_gap:.3f} mm")
    if res.cover_head_gap < P.PART_CLEAR_MIN - eps:
        out.append(f"cover to stake head gap {res.cover_head_gap:.3f} mm")
    for what, gap in res.pin_gaps.items():
        if gap < P.PART_CLEAR_MIN - eps:
            out.append(f"as-printed pins to {what} gap {gap:.3f} mm")
    for label, _, _, engage, tip, rule, tip_min in res.screws:
        if engage < P.SCREW_ENGAGE_MIN - eps:
            out.append(f"{label} screw engagement {engage:.2f} mm")
        if tip < tip_min - eps:
            out.append(f"{label} screw tip {tip:.2f} mm {rule}")
    for ref, _, n in res.leads:
        if n + P.LEAD_MARGIN > P.LEAD_POCKET_DEPTH + eps:
            out.append(f"{ref} leads ({n:g} mm) do not fit the pocket")
    if res.pocket_web < P.LEAD_POCKET_WEB_MIN - eps:
        out.append(f"thinnest web between lead pockets {res.pocket_web:.3f} mm")
    if res.sweep[0] < P.TOUCH:
        out.append(f"snap tab sweep reaches {res.sweep[1]}")
    if res.snap[2] > P.SNAP_STRAIN_MAX + eps:
        out.append(f"snap tab strain {res.snap[2]:.2f} %")
    if res.body_height > P.CASE_MAX_HEIGHT:
        out.append("body height")
    if res.board_width > P.BOARD_WIDTH_MAX:
        out.append("board width")
    if abs(res.led_off) > P.LED_ALIGN_MAX:
        out.append("D2 off the LED hole")
    if max(abs(res.usb_off[0]), abs(res.usb_off[1])) > P.USB_ALIGN_MAX:
        out.append("J2 off the USB hole")
    return out


def exit_code(res: Result) -> int:
    return 1 if problems(res) else 0


def case_parts(b: Board) -> dict:
    """The printable state: the base as printed (long pins), cover, platform, knob. "stake heads"
    (the formed heads after staking) is only used to measure clearances and for the "after staking"
    section images; it is not exported to the STEP or STL files."""
    return {"base": make_base(P, b), "cover": make_cover(P, b), "platform": make_platform(P),
            "knob": make_knob(P, b), "stake heads": stake_heads(b, P)}


def targets(b: Board, table: dict) -> dict:
    t = {"slab": board_slab(b, P), "load cell": load_cell(P), "battery": battery(P),
         "OLED module": oled_module(P), "platform screws": platform_screws(P), "base screws": base_screws(P)}
    t.update(part_boxes(b, table, P))
    t.update({f"{ref} leads": body for ref, body in lead_bodies(b, P).items()})
    return t


REF_BODIES = ("load cell", "battery", "OLED module")
PLATFORM_BOSS_TARGETS = ("load cell", "platform screws")   # touch the platform by design


def to_scale(v) -> tuple:
    return (round(v.X, 2), round(P.SCALE_SIZE - v.Y, 2), round(v.Z, 2))


def _overlap(a, b) -> bool:
    A, B = a.bounding_box(), b.bounding_box()
    return (A.min.X < B.max.X and B.min.X < A.max.X and A.min.Y < B.max.Y and B.min.Y < A.max.Y
            and A.min.Z < B.max.Z and B.min.Z < A.max.Z)


def find_collisions(cases: dict, tgts: dict, ctx: dict):
    """(collisions, expected contacts). An overlap over P.COLLISION_MIN_VOLUME that no EXPECTED
    rule covers, or over its rule's cap, is a collision. Expected contacts are listed even at zero
    volume (touching); one that no longer touches is listed as missing."""
    coll, exp = [], []
    for cn, case in cases.items():
        for tn, tgt in tgts.items():
            rule = next(((w, cap) for c, m, w, cap in EXPECTED if c == cn and m(tn, ctx)), None)
            vol, centre = 0.0, None
            if _overlap(case, tgt):
                r = case & tgt
                if r is not None and r.volume > 1e-9:
                    vol, centre = r.volume, to_scale(r.bounding_box().center())
            if rule is None:
                if vol > P.COLLISION_MIN_VOLUME:
                    coll.append(Hit(f"{cn} / {tn}", vol, centre))
                continue
            why, cap = rule
            if vol > cap:
                coll.append(Hit(f"{cn} / {tn}", vol, centre, f"over the {cap} mm3 cap of an expected contact ({why})"))
            elif vol > 1e-6 or case.distance_to(tgt) < P.TOUCH:
                exp.append(Hit(f"{cn} / {tn}", vol, centre, why))
            else:
                exp.append(Hit(f"{cn} / {tn}", 0.0, None, f"missing (gap {case.distance_to(tgt):.3f} mm): {why}"))
    key = lambda h: -h.volume
    return sorted(coll, key=key), sorted(exp, key=key)


def screw_rows(tgts: dict) -> list:
    """One row per load cell screw pair: (label, length, head recess, thread engagement in the cell, tip clearance,
    what the clearance is to, its minimum). Measured on the reference bodies."""
    top, bottom = cell_top(P), P.LOADCELL_Y0
    plat, base = tgts["platform screws"].bounding_box(), tgts["base screws"].bounding_box()
    return [("platform", P.PLATFORM_SCREW_L, P.SCREW_RECESS, top - max(plat.min.Z, bottom),
             plat.min.Z - P.FLOOR_TOP, "above the floor top", P.SCREW_TIP_FLOOR_MIN),
            ("base", P.BASE_SCREW_L, P.BASE_SCREW_RECESS, min(top, base.max.Z) - bottom,
             top - base.max.Z, "below the cell top", P.SCREW_TIP_CELL_MARGIN)]


def pocket_web(b: Board) -> float:
    """Thinnest web between two separate lead pocket solids (99 when there is at most one)."""
    solids = lead_pockets(b, P).solids() if lead_pads(b, P) else []
    return min((a.distance_to(c) for i, a in enumerate(solids) for c in solids[:i]), default=99.0)


def tab_sweep_clearance(tgts: dict) -> tuple:
    """Each snap tab (with its hook) swept inward by COVER_HOOK + FIT_CLEARANCE, the bend while it snaps in:
    distance to the nearest board, part or reference body (information, and a failure when it touches one)."""
    shift = P.COVER_HOOK + P.FIT_CLEARANCE
    boxes = []
    for c in catch_boxes(P):
        x0, x1, z0, z1, y0, y1 = c["tab"]
        y0 = c["hook"][4]
        boxes.append(_box(x0, x1 + shift, z0, z1, y0, y1) if c["wall"] == "left" else _box(x0, x1, z0 - shift, z1, y0, y1))
    skip = ("platform screws", "base screws")
    return min(((box.distance_to(t), n) for box in boxes for n, t in tgts.items() if n not in skip and not n.endswith(" leads")),
               key=lambda t: t[0])


def board_wall_clearance(b: Board):
    d, on_board, _ = board_slab(b, P).distance_to_with_closest_points(walls())
    return d, to_scale(on_board)[:2]


def run(pcb, out: Path, board_json=None, extra_heights=None, exports=True) -> Result:
    out.mkdir(exist_ok=True, parents=True)
    if board_json is None:
        board_json = out / "board.json"
        r = subprocess.run(["/usr/bin/python3", str(ROOT / "tools" / "export_board.py"), str(pcb), str(board_json)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"board exporter failed ({r.returncode}):\n{r.stderr}")
    b = load_board(board_json)
    with open(ROOT / "heights.toml", "rb") as f:
        table = tomllib.load(f)
    for ref in extra_heights or {}:
        if ref in _BUILDERS and any(f["ref"] == ref for f in b.footprints):
            raise ValueError(f"--extra-height {ref}: {ref} is a drawn part, its height comes from "
                             f"scale_case/params.py; change it there")
    table.setdefault("refs", {}).update(extra_heights or {})
    for h in b.holes:
        fp = next((f["fp"] for f in b.footprints if f["ref"] == h["ref"]), "")
        hh = height_for(h["ref"], fp, table)[0]
        if abs(hh - P.STAKE_HEAD_GAP) > 1e-9:
            raise ValueError(f"mounting hole {h['ref']}: the footprint height in heights.toml ({hh:g} mm) differs from "
                             f"STAKE_HEAD_GAP ({P.STAKE_HEAD_GAP:g} mm); the stake head sits on that prism, make them equal")
    cases, tgts = case_parts(b), targets(b, table)
    flush = {f["ref"] for f in b.footprints
             if f["side"] == "bottom" and height_for(f["ref"], f["fp"], table)[0] <= P.FLUSH_MAX_H}
    res = Result(str(pcb or b.source), b.mtime)
    ctx = {"flush_bottom": flush}
    res.collisions, res.expected = find_collisions(cases, tgts, ctx)
    # reference bodies (bought parts) against the board slab, the parts and their leads
    refs = {n: tgts[n] for n in REF_BODIES}
    others = {n: t for n, t in tgts.items() if n not in REF_BODIES}
    others_clear = {n: t for n, t in others.items() if n not in ("platform screws", "base screws")}
    rc, re_ = find_collisions(refs, others, ctx)
    res.collisions = sorted(res.collisions + rc, key=lambda h: -h.volume)
    res.expected = sorted(res.expected + re_, key=lambda h: -h.volume)
    res.ref_min = min(((r.distance_to(o), f"{rn} / {on}") for rn, r in refs.items() for on, o in others_clear.items()),
                      key=lambda t: t[0])
    res.platform_min = min(((cases["platform"].distance_to(t), n) for n, t in
                            {**tgts, "stake heads": cases["stake heads"]}.items() if n not in PLATFORM_BOSS_TARGETS),
                           key=lambda t: t[0])
    hole_refs = {h["ref"] for h in b.holes}
    part_refs = [f["ref"] for f in b.footprints if f["ref"] not in hole_refs]
    for h in b.holes:
        head = stake_head(h, P)
        d, near = min((head.distance_to(tgts[r]), r) for r in part_refs)
        res.stakes.append((h["ref"], stake_protrusion(h["d"], P), near, d))
    res.stakes.sort()
    for h in b.holes:
        head = stake_head(h, P)
        res.stake_tall[h["ref"]] = sorted(
            ((r, tgts[r].distance_to(head), tgts[r].bounding_box().max.Z - P.BOARD_TOP) for r in part_refs
             if tgts[r].bounding_box().max.Z - P.BOARD_TOP > P.STAKE_TALL_MIN), key=lambda t: t[1])
        res.stake_tall[h["ref"]] = [t for t in res.stake_tall[h["ref"]] if t[1] <= P.STAKE_TOOL_RADIUS]
    res.head_platform_gap = cases["platform"].distance_to(cases["stake heads"])
    res.cover_head_gap = cases["cover"].distance_to(cases["stake heads"])
    pins = board_pins(b, P)
    res.pin_gaps = {n: cases[n].distance_to(pins) for n in ("platform", "cover", "knob")}
    res.ground_gap = cases["platform"].bounding_box().min.Z - cases["base"].bounding_box().min.Z
    res.screws = screw_rows(tgts)
    res.snap = (P.COVER_TAB_L, P.COVER_HOOK, snap_strain(P))
    res.pocket_web = pocket_web(b)
    res.sweep = tab_sweep_clearance(tgts)
    res.board_width = max(x for x, _ in b.outline) - min(x for x, _ in b.outline)
    res.leads = [(ref, len(pads), P.LEAD_PROTRUSION.get(ref, P.LEAD_PROTRUSION_DEFAULT))
                 for ref, pads in lead_pads(b, P).items()]
    led = led_hole_range(b, P)
    d2 = next(f for f in b.footprints if f["ref"] == P.LED_REF)
    res.led_off = d2["x"] - (led[0] + led[1]) / 2
    zc, yc = usb_hole_centre(b, P)
    jb = drawn_parts(b, P)["J2"].bounding_box()
    res.usb_off = ((P.SCALE_SIZE - (jb.min.Y + jb.max.Y) / 2) - zc, (jb.min.Z + jb.max.Z) / 2 - yc)
    res.mouth_gap = P.CONSOLE_INNER_X[1] - jb.max.X
    res.clearance, res.clearance_at = board_wall_clearance(b)
    # the pins are staked before the platform goes on: the platform's gap to the base is measured on the staked base
    # (pins cut under the heads); the heads themselves are measured by head_platform_gap
    res.gaps = {"base": cases["platform"].distance_to(make_base(P, b, staked=True)),
                "cover": cases["platform"].distance_to(cases["cover"])}
    res.knob_top = cases["knob"].bounding_box().max.Z
    res.body_height = max(cases[n].bounding_box().max.Z for n in ("base", "cover", "platform"))
    res.unknown = unknown_parts(b, table)
    write_report(res, out / "report.md")
    if exports:
        write_exports(pcb or b.source, out, b, cases, tgts)
    return res


def _table(rows, head) -> list[str]:
    if not rows:
        return ["none", ""]
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + \
           ["| " + " | ".join(r) + " |" for r in rows] + [""]


def _hit_rows(hits, why=False):
    return [[h.pair, f"{h.volume:.3f}", f"({h.centre[0]}, {h.centre[1]}, {h.centre[2]})" if h.centre else "touching"]
            + ([h.why] if why else []) for h in hits]


def _ok(good: bool) -> str:
    return "OK" if good else "OVER"


def write_report(res: Result, path: Path) -> None:
    why = problems(res)
    depth = P.LEAD_POCKET_DEPTH
    fits = lambda n: n + P.LEAD_MARGIN <= depth + 1e-9
    trim = [f"{r} (estimate {n:g} mm, trim to <= {depth - P.LEAD_MARGIN:g} mm below the board)"
            for r, _, n in res.leads if not fits(n)]
    L = ["# v2 case fit check", "", f"- PCB: {res.pcb}", f"- PCB modified: {res.mtime}", "",
         f"## Result: {'FAIL' if why else 'PASS'}", "",
         f"Collisions over {P.COLLISION_MIN_VOLUME} mm3: {len(res.collisions)}; "
         f"board-to-wall clearance {res.clearance:.2f} mm (minimum {P.BOARD_WALL_MIN}).", ""]
    if why:
        L += ["Failing: " + "; ".join(why) + ".", ""]
    if trim:
        L += ["The pockets under the through-hole pads are "
              f"{depth:g} mm deep ({P.FLOOR_SKIN_MIN:g} mm of floor stays) and a lead needs {P.LEAD_MARGIN:g} mm margin, so these leads must be "
              "trimmed after soldering: " + "; ".join(trim) + ". See THT leads below.", ""]
    L += [
         "## Collisions", "", "Location is (x, z, height) in scale coordinates.", ""]
    L += _table(_hit_rows(res.collisions, True), ["pair", "volume mm3", "bbox centre (x, z, h)", "note"])
    L += ["## Expected contacts", "", "Excluded from the collisions above.", ""]
    L += _table(_hit_rows(res.expected, True), ["pair", "volume mm3", "bbox centre (x, z, h)", "why"])
    L += ["## Numbers", "",
          f"- Board to wall: {res.clearance:.2f} mm at scale (x, z) = {res.clearance_at}",
          f"- Platform to base (pins staked): {res.gaps['base']:.3f} mm {_ok(res.gaps['base'] >= P.PLATFORM_GAP_MIN - 1e-6)}; "
          f"to cover: {res.gaps['cover']:.3f} mm {_ok(res.gaps['cover'] >= P.PLATFORM_GAP_MIN - 1e-6)} "
          f"(minimum {P.PLATFORM_GAP_MIN})",
          f"- Platform skirt to table: {res.ground_gap:.2f} mm (no feet)",
          f"- Body height: {res.body_height:.3f} mm {_ok(res.body_height <= P.CASE_MAX_HEIGHT)} "
          f"(limit {P.CASE_MAX_HEIGHT}); knob top {res.knob_top:.3f} mm (not counted)",
          f"- Platform to the nearest board part or reference body: {res.platform_min[0]:.3f} mm "
          f"({res.platform_min[1]}) {_ok(res.platform_min[0] >= P.PLATFORM_GAP_MIN - 1e-6)} "
          f"(minimum {P.PLATFORM_GAP_MIN}; the load cell and the platform screws are the platform's fixing and excluded)",
          f"- Load cell screws: countersunk M3 (ISO 10642), lengths on hand {P.SCREW_LENGTHS}, directly into the cell's threads "
          f"(engagement minimum {P.SCREW_ENGAGE_MIN:g} mm); hole z {', '.join(f'{z:g}' for z in P.LOADCELL_FIXED_HOLE_Z)} fixed end "
          f"from below, {', '.join(f'{z:g}' for z in P.LOADCELL_FREE_HOLE_Z)} free end from above (estimates)"]
    for label, length, recess, engage, tip, rule, tip_min in res.screws:
        ok = engage >= P.SCREW_ENGAGE_MIN - 1e-6 and tip >= tip_min - 1e-6
        L.append(f"  - {label} pair: 2 x M3 x {length:g}, head recessed {recess:g} mm, engagement {engage:.2f} mm, "
                 f"tip {tip:.2f} mm {rule} (minimum {tip_min:g}): {'OK' if ok else 'FAIL'}")
    L += [f"- Thinnest web between lead pockets: {res.pocket_web:.2f} mm (minimum {P.LEAD_POCKET_WEB_MIN:g}) "
          f"{_ok(res.pocket_web >= P.LEAD_POCKET_WEB_MIN - 1e-6)}",
          f"- Snap tabs swept inward by {P.COVER_HOOK + P.FIT_CLEARANCE:g} mm (the bend while snapping in): nearest part "
          f"{res.sweep[1]} at {res.sweep[0]:.2f} mm {_ok(res.sweep[0] >= P.TOUCH)}"]
    L += [f"- Snap tabs: length {res.snap[0]:g} mm (free length {res.snap[0] - P.COVER_HOOK_H:g} to the top of the hook), hook depth {res.snap[1]:g} mm, strain {res.snap[2]:.2f} % "
          f"(maximum {P.SNAP_STRAIN_MAX:g}) {'OK' if res.snap[2] <= P.SNAP_STRAIN_MAX + 1e-6 else 'FAIL'}; 45 degree lead-in ramp on the hooks "
          f"and {P.COVER_CHAMFER:g} x 45 chamfer on the wall top; worst-case catch overlap "
          f"{P.COVER_HOOK - P.FIT_CLEARANCE:g} mm",
          f"- Reference bodies (load cell, battery, OLED module) to board slab, parts and leads: nearest "
          f"{res.ref_min[1]} at {res.ref_min[0]:.3f} mm (overlaps are in the collisions above)",
          f"- Board width: {res.board_width:.2f} mm (limit {P.BOARD_WIDTH_MAX:g}) "
          f"{_ok(res.board_width <= P.BOARD_WIDTH_MAX)}",
          f"- {P.LED_REF} centre against the LED hole centre: {res.led_off:+.2f} mm in x "
          f"{_ok(abs(res.led_off) <= P.LED_ALIGN_MAX)} (limit {P.LED_ALIGN_MAX})",
          f"- J2 mouth to the inner wall face: {res.mouth_gap:.2f} mm",
          f"- J2 against the USB hole centre: z {res.usb_off[0]:+.2f} mm, height {res.usb_off[1]:+.2f} mm "
          f"{_ok(max(abs(res.usb_off[0]), abs(res.usb_off[1])) <= P.USB_ALIGN_MAX)} (limit {P.USB_ALIGN_MAX})",
          f"- UNKNOWN heights ({len(res.unknown)}, using {P.UNKNOWN_HEIGHT} mm): {', '.join(res.unknown) or 'none'}", ""]
    L += ["## Board fixing", "",
          "Insert the board, stake all four pins from above with a soldering iron (flat or hoof tip with a face of "
          f"at least \u00d8{P.STAKE_HEAD_D:g} mm, or a staking tip; low temperature, PLA about 200 C), pressing gently until "
          "a flat head forms (a conical tip gives a domed, irregular head); then fit the cover and the platform. "
          "The STL and STEP show the printable state (long pins, no heads) and the check runs on it; the heads below "
          "and in the two section images (after staking) are only measured.", ""]
    L += [f"- {ref}: heat-staked: printed pin protrusion {prot:g} mm, head \u00d8{P.STAKE_HEAD_D:g} \u00d7 "
          f"{P.STAKE_HEAD_H:g}, nearest part {near} at {d:.2f} mm, {_ok(d >= P.STAKE_PART_CLEAR - 1e-6)} "
          f"(minimum {P.STAKE_PART_CLEAR:g} for the iron tip)" for ref, prot, near, d in res.stakes]
    for ref, tall in sorted(res.stake_tall.items()):
        L.append(f"- {ref}: parts taller than {P.STAKE_TALL_MIN:g} mm within {P.STAKE_TOOL_RADIUS:g} mm of the head edge "
                 "(iron body above the head, information): "
                 + ("; ".join(f"{r} at {d:.2f} mm, {h:.1f} mm high" for r, d, h in tall) or "none"))
    L += [f"- Platform to the nearest stake head: {res.head_platform_gap:.2f} mm "
          f"{_ok(res.head_platform_gap >= P.PLATFORM_GAP_MIN - 1e-6)} (minimum {P.PLATFORM_GAP_MIN:g}; the platform drops under load)",
          f"- Cover to the nearest stake head: {res.cover_head_gap:.2f} mm "
          f"{_ok(res.cover_head_gap >= P.PART_CLEAR_MIN - 1e-6)} (minimum {P.PART_CLEAR_MIN:g}); the cover has no posts",
          "- As-printed pins to " + ", ".join(
              f"{n} {g:.2f} mm {_ok(g >= P.PART_CLEAR_MIN - 1e-6)}"
              for n, g in res.pin_gaps.items())
          + f" (minimum {P.PART_CLEAR_MIN:g}: staked before the platform and cover are fitted, so no load margin)", ""]
    L += ["## THT leads", "",
          "Through-hole leads stick out below the board, which lies on the plinth. Each pad gets a lead body "
          "(target `<ref> leads`) of the estimated length and a CAD-only relief pocket under it "
          f"({P.LEAD_POCKET_DEPTH:g} mm deep, {P.FLOOR_SKIN_MIN:g} mm of floor left under the pocket). A lead is OK if "
          f"its protrusion plus {P.LEAD_MARGIN:g} mm margin fits. Lead lengths are estimates "
          "(`LEAD_PROTRUSION` in params.py); a longer lead collides with the base.", ""]
    L += _table([[r, str(n), f"{ln:g}", f"{depth:g}", "OK" if fits(ln) else f"trim to <= {depth - P.LEAD_MARGIN:g} mm"]
                 for r, n, ln in res.leads], ["ref", "leads", "protrusion estimate mm", "pocket depth mm", "verdict"])
    path.write_text("\n".join(L))


def write_exports(pcb, out: Path, b: Board, cases: dict, tgts: dict) -> None:
    step = out / "board_kicad.step"
    export.run_kicad_step(pcb, step)
    board = export.board_step_in_cad(step)
    drawn = drawn_parts(b, P)
    refs = {k: tgts[k] for k in REF_BODIES + ("platform screws", "base screws")}
    leads = {k: v for k, v in tgts.items() if k.endswith(" leads")}
    export.write_assembly(out / "scale_v2.step", {"case": {k: v for k, v in cases.items() if k != "stake heads"}, "board": {"board_kicad": board},
                                                   "drawn": drawn, "refs": refs, "leads": leads})
    export.write_stls(out, {k: v for k, v in cases.items() if k != "stake heads"})   # printable state
    z_usb = next(f["z"] for f in b.footprints if f["ref"] == "J2")
    layers = {"base": [cases["base"]], "cover": [cases["cover"]], "platform": [cases["platform"]],
              "knob": [cases["knob"]], "board": [tgts["slab"]], "parts": list(drawn.values()), "refs": list(refs.values())}
    export.top_view(layers, out / "top.png")
    cell_x = sum(P.LOADCELL_X) / 2
    export.section_view(layers, "z", z_usb, out / "sec_usb.png", f"section through J2, z {z_usb:g}")
    z_enc = encoder_center(b, P)[1]
    export.section_view(layers, "z", z_enc, out / "sec_console.png", f"section through the console, z {z_enc:g}")
    export.section_view(layers, "x", cell_x, out / "sec_cell.png", f"section through the load cell, x {cell_x:g}")
    # after staking: pins cut under the heads, heads added (never exported to STEP/STL)
    staked = {**layers, "base": [make_base(P, b, staked=True)], "stake heads": [cases["stake heads"]]}
    zs = sorted(h["z"] for h in b.holes)
    half = len(zs) // 2
    z_back, z_front = sum(zs[:half]) / half, sum(zs[half:]) / (len(zs) - half)
    export.section_view(staked, "z", z_back, out / "sec_back.png",
                        f"after staking: section through the back stake heads, z {z_back:g}")
    export.section_view(staked, "z", z_front, out / "sec_front_fix.png",
                        f"after staking: section through the front stake heads (under the cover), z {z_front:g}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pcb", type=Path, default=DEFAULT_PCB)
    ap.add_argument("--out", type=Path, default=ROOT / "out")
    ap.add_argument("--board-json", type=Path, help="use this exported JSON instead of running the exporter")
    ap.add_argument("--extra-height", action="append", default=[], metavar="REF=H",
                    help="height above the board top for a ref, overriding heights.toml")
    ap.add_argument("--no-exports", action="store_true", help="skip STEP/STL/PNG")
    a = ap.parse_args(argv)
    extra = {k: float(v) for k, v in (s.split("=") for s in a.extra_height)}
    try:
        res = run(None if a.board_json else a.pcb, a.out, a.board_json, extra, not a.no_exports)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print((a.out / "report.md").read_text())
    return exit_code(res)


if __name__ == "__main__":
    sys.exit(main())
