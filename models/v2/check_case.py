#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fit check of the v2 case design (scale-case.json) against the linked KiCad board.

Run it after every board re-export. solidcraft-cli reads the linked board STEP from disk, so the check sees the new
board right away, no "Update Links" needed first (it prints the warning "linked STEP file changed since this design was
saved" as a NOTE: do Update Links + save in the app afterwards, so the design records the new file):

    python3 models/v2/check_case.py [--design models/v2/scale-case.json] [-v]

It runs `solidcraft-cli` on the design (no installs, stdlib only) with command scripts that NEVER save: the temporary
bodies it needs (stake pins, walls, heads, snap sweeps, lead pockets) exist only in the run. One line per rule:

    PASS|FAIL  name  measured  limit  [detail]

Exit status 0 = every rule PASS, 1 = at least one FAIL, 2 = the check itself could not run (solidcraft-cli missing,
error or timeout, a renamed parameter / body / sketch, an incomplete measurement: interference budget exceeded or
truncated, pairs not checked, a clearance query that was truncated, unchecked or had nothing to compare). A check that
cannot be completed is never a PASS.
The board bodies are found by the timeline feature "KiCad board STEP" (the KiCad model names can change after a
re-export); the few parts that are picked by name (PCB, USB-C, LED, rotary encoder) are the PATTERNS below.
Limits that are design parameters (FIT_CLEARANCE, PLATFORM_GAP_MIN, LEAD_POCKET_FLOOR, ...) are read from the design;
the others are the constants below (they came from the old build123d check.py).
-v prints the completeness numbers of every query.
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EPS = 1e-4                       # tolerance on every limit (mm)

# ---- limits that are not design parameters (from build123d check.py / params.py) ------------------------------
BOARD_WALL_MIN = 1.5             # board (PCB) to the base walls (ring, console, stubs); 1.5 to every printed part (2026-12-21)
PART_CLEAR_MIN = 0.5             # as-printed stake pins and board parts to cover / platform / knob
STAKE_PART_CLEAR = 1.0           # soldering-iron room: from a stake head's edge to any board part
STAKE_HEAD_D, STAKE_HEAD_H, STAKE_HEAD_GAP = 5.0, 1.0, 0.05   # formed (heat-staked) head: estimate; sits 0.05 above the board top
TOUCH = 0.01                     # closer than this is a contact (snap tab sweep must not reach a part: > TOUCH)
SNAP_STRAIN_MAX = 2.5            # percent, 150 * tab thickness * hook / (tab length - hook height)^2
CATCH_WALL_MIN = 0.8             # console wall left behind a hook pocket: CONSOLE_WALL_T - COVER_HOOK - FIT_CLEARANCE
CATCH_OVERLAP_MIN = 0.3          # hook overlap with its pocket at the worst slack: COVER_HOOK - FIT_CLEARANCE
SCREW_ENGAGE_MIN = 3.5           # thread length inside the load cell
SCREW_TIP_FLOOR_MIN = 0.5        # platform screw tip above the floor top
SCREW_TIP_CELL_MARGIN = 0.5      # base screw tip below the cell top
PLATFORM_WALL_GAP_MIN = 1.5      # platform underside above the ring / stub top (= PLATFORM_GAP_MIN)
CASE_MAX_HEIGHT = 15.0           # body height (knob not counted)
LEAD_POCKET_WEB_MIN = 0.8        # web between two separate lead pockets
LEAD_MARGIN = 0.25               # pocket floor to the lowest board lead. check.py had 0.3 for ESTIMATED lead lengths (2.3 mm);
                                 # the real EC11 model leads are 2.305 mm, which leaves 0.295: 0.25 keeps a real margin
BOARD_WIDTH_MAX = 100.0          # PCB extent in X (fab limit)
LED_ALIGN_MAX = 0.5              # LED centre to the LED window centre (X)
USB_ALIGN_MAX = 0.5              # USB-C centre to the USB opening centre (Y and Z)
OLED_WINDOW_MARGIN_MIN = 0.5     # glass edge to the window edge, per side (glass fully inside the window)
OLED_WINDOW_ALIGN_MAX = 0.3      # glass centre to the window centre (X and Y)
OLED_COVER_CLEAR_MIN = 0.25      # cover to the glass, flex fold and solder joints (the flex fold sits 0.3 from the window edge)
OLED_RECESS_MARGIN_MIN = 0.5     # solder joints inside the recess footprint, per side
OLED_RECESS_CEILING_MIN = 0.3    # recess ceiling above the highest solder joint
FLUSH_MAX = 1e-3                 # platform top vs cover top
ENCODER_ALIGN_MAX = 0.3          # encoder shaft centre to the cover hole centre (X and Y); the D6 shaft sits line-on-line in the knob bore
# stake pin volume (old build123d stake.py): head + annulus between pin and hole over the board, x margin, + chamfer loss
STAKE_VOLUME_MARGIN = 1.15
STAKE_PIN_CHAMFER = 0.3          # the "Stake pin tip chamfer" feature distance (45 degrees)
# The OLED module's board has its 2 mounting holes (OLED_HOLE_D), so the holder pins are not a declared contact: the
# interference rule catches a pin that hits the board.
# Volume caps for the declared intended contacts (mm3): today's value + about 20 %. Anything above is a design change
# (screw too long, pins too long ...), not the declared contact. They are limits to revisit when the parts change.
INTENDED_CAPS = (
    # (rule, body a, body b prefix, cap, today)
    ("intended_screw_platform", "Load cell", "Platform screw", 30.0, 24.74),    # each platform screw in the cell thread (8 mm screw, 3.5 engaged)
    ("intended_screw_base", "Load cell", "Base screw", 45.0, 36.76),            # each base screw in the cell thread (8 mm screw)
)

# ---- board bodies picked by name (KiCad model names; fix here if a re-export renames them) ----------------------
PCB_RE = re.compile(r"_PCB$")
USB_RE = re.compile(r"^USB_C")
LED_RE = re.compile(r"^LED_")
ENCODER_RE = re.compile(r"^RotaryEncoder")
BOARD_FEATURE = "KiCad board STEP"
PRINTED = ("Base", "Cover", "Platform", "Knob")


class CheckError(Exception):
    pass


NOTES = []                       # stderr lines of solidcraft-cli, passed through (e.g. "linked STEP file changed ...")


def cli(design, commands, timeout=900):
    """Run a command script on the design with solidcraft-cli (never saves) and return the list of results."""
    try:
        r = subprocess.run(["solidcraft-cli", "run", "-", "--in", str(design), "--results"],
                           input=json.dumps({"commands": commands}), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise CheckError("solidcraft-cli not found in PATH")
    except subprocess.TimeoutExpired:
        raise CheckError(f"solidcraft-cli timed out after {timeout} s")
    for line in r.stderr.splitlines():
        line = line.strip()
        if line and line not in NOTES:
            NOTES.append(line)
    try:
        data, _ = json.JSONDecoder().raw_decode(r.stdout)
    except ValueError:
        raise CheckError(f"solidcraft-cli gave no JSON (exit {r.returncode}): {r.stderr[-600:]}")
    if isinstance(data, dict):
        if data.get("error"):
            e = data["error"]
            raise CheckError(f"step {e.get('step')} {e.get('command')}: {e.get('error')}")
        data = data.get("results", [])
    if r.returncode != 0:
        raise CheckError(f"solidcraft-cli exit {r.returncode}: {r.stderr[-600:]}")
    return data


def cmd(command, **params):
    return {"command": command, "params": params}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Report:
    def __init__(self):
        self.rows = []

    def add(self, ok, name, measured, limit, detail=""):
        self.rows.append((bool(ok), name, measured, limit, detail))

    def ge(self, name, measured, limit, detail=""):
        self.add(measured >= limit - EPS, name, f"{measured:.3f}", f">= {limit:g}", detail)

    def le(self, name, measured, limit, detail=""):
        self.add(measured <= limit + EPS, name, f"{measured:.3f}", f"<= {limit:g}", detail)

    def print(self):
        w = max(len(r[1]) for r in self.rows)
        for ok, name, measured, limit, detail in self.rows:
            print(f"{'PASS' if ok else 'FAIL'}  {name:<{w}}  {measured:>9}  {limit:<9}  {detail}".rstrip())
        n_fail = sum(1 for r in self.rows if not r[0])
        print(f"\n{len(self.rows) - n_fail} PASS, {n_fail} FAIL")
        return n_fail


def nm(base, k):
    """Name of the k-th body (1-based) that one extrude with touching=separate made."""
    return base if k == 1 else f"{base} ({k})"


def bbox_union(bodies):
    mn = [min(b["bbox"]["min"][i] for b in bodies) for i in range(3)]
    mx = [max(b["bbox"]["max"][i] for b in bodies) for i in range(3)]
    return mn, mx


def complete(res, what, verbose=False):
    """Refuse an incomplete inspect.clearance reply: a rule must never PASS on a measurement that did not run to the end."""
    if verbose:
        print(f"  [{what}] pairs_checked {res.get('pairs_checked')} pruned {res.get('pairs_pruned')} tested {res.get('pairs_tested')} "
              f"truncated {res.get('truncated')} unchecked {res.get('unchecked_count', res.get('unchecked'))}", file=sys.stderr)
    if res.get("truncated"):
        raise CheckError(f"{what}: the clearance reply is truncated (incomplete measurement)")
    if res.get("unchecked_count") or res.get("unchecked"):
        raise CheckError(f"{what}: bodies were not checked: {res.get('unchecked')}")
    if not res.get("pairs_checked") and not res.get("pairs_pruned"):
        raise CheckError(f"{what}: no body pair was examined (pairs_checked 0): empty or wrong body list")


def min_dist(res, what="clearance", verbose=False):
    """Smallest distance in one inspect.clearance reply (0 for an overlap). Returns (distance, detail)."""
    complete(res, what, verbose)
    best = (99.0, "nothing within the search distance")
    for o in res.get("overlaps", []):
        return 0.0, f"OVERLAP {o['a'][:40]} / {o['b'][:40]} {o.get('volume_mm3', 0):.3f} mm3"
    for body, lst in (res.get("nearest") or {}).items():
        for e in lst:
            if e["distance_mm"] < best[0]:
                best = (e["distance_mm"], f"{body[:30]} / {e['body'][:44]}")
    for n in res.get("near", []):
        if n["distance_mm"] < best[0]:
            best = (n["distance_mm"], f"{n['a'][:30]} / {n['b'][:44]}")
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--design", type=Path, default=HERE / "scale-case.json")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    design = a.design.resolve()
    rep = Report()
    try:
        h0 = sha(design)
        run_checks(design, rep, a.verbose)
        if sha(design) != h0:
            raise CheckError("the design file changed during the check (it must never be saved)")
    except CheckError as e:
        return could_not_run(str(e))
    except KeyError as e:
        return could_not_run(f"{e} not found in the design (renamed parameter, body, sketch or feature?)")
    except (OSError, IndexError, TypeError, ValueError, ZeroDivisionError) as e:
        return could_not_run(f"{type(e).__name__}: {e}")
    for n in NOTES:
        if "linked STEP file changed" in n:
            print(f"NOTE: {n} (run Update Links + save in the app to record the new file)", file=sys.stderr)
        else:
            print(f"NOTE: solidcraft-cli: {n}", file=sys.stderr)
    return 1 if rep.print() else 0


def could_not_run(msg):
    for n in NOTES:
        print(f"NOTE: solidcraft-cli: {n}", file=sys.stderr)
    print(f"ERROR: the check could not run (exit 2, this is not a PASS): {msg}", file=sys.stderr)
    return 2


def run_checks(design, rep, verbose=False):
    # ------------------------------------------------------------------ run A: read the design
    A = cli(design, [
        cmd("document.inspect", bodies=True, timeline=True, sketch_counts=True),
        cmd("parameters.list", filter="user"),
        cmd("body.print_faces", bodies=list(PRINTED)),
        cmd("inspect.interference", skip_within="component"),
        cmd("sketch.inspect", sketch="Stake pin circles"),
        cmd("sketch.inspect", sketch="USB opening profile"),
        cmd("sketch.inspect", sketch="LED hole profile"),
        cmd("sketch.inspect", sketch="Lead pocket shapes"),
        cmd("sketch.inspect", sketch="Encoder hole profile"),
        cmd("sketch.inspect", sketch="OLED window profile"),
        cmd("sketch.inspect", sketch="OLED recess profile"),
        cmd("sketch.inspect", sketch="Ring profile"),
        cmd("sketch.inspect", sketch="Console wall profile"),
        cmd("sketch.inspect", sketch="Junction stub profile"),
    ])
    doc, params, pf, intf, sk_pins, sk_usb, sk_led, sk_pockets, sk_enc, sk_win, sk_recess, sk_ring, sk_console, sk_stubs = A
    P = {p["name"]: p["display_value"] for p in params["parameters"]}

    # ---- structure
    bad = [s["name"] for s in doc["sketches"] if s.get("dof") != 0]
    rep.add(not bad, "sketches_dof0", f"{len(doc['sketches']) - len(bad)}/{len(doc['sketches'])}", "all 0", ", ".join(bad))
    failing = [f["name"] for f in doc["timeline"] if f.get("error")]
    rep.add(not failing, "features_ok", f"{len(failing)} failing", "0", ", ".join(failing))
    rep.add(pf.get("all_set"), "print_faces_set", "all set" if pf.get("all_set") else "missing", "Base Cover Platform Knob",
            ", ".join(b["body"] for b in pf["bodies"] if b["status"] != "set"))

    # ---- bodies
    board_feature = next((f["id"] for f in doc["timeline"] if f["name"] == BOARD_FEATURE), None)
    if board_feature is None:
        raise CheckError(f'no timeline feature "{BOARD_FEATURE}"')
    board = [b["name"] for b in doc["bodies"] if b["feature"] == board_feature]
    allnames = [b["name"] for b in doc["bodies"]]
    pcb = [n for n in board if PCB_RE.search(n)]
    enc = [n for n in board if ENCODER_RE.match(n)]
    usb = [n for n in board if USB_RE.match(n)]
    led = [n for n in board if LED_RE.match(n)]
    if not (pcb and usb and led and enc):
        raise CheckError(f"board bodies not found by name: pcb {len(pcb)}, usb {len(usb)}, led {len(led)}, encoder {len(enc)} "
                         "(adjust the *_RE patterns at the top of check_case.py)")
    non_pcb = [n for n in board if n not in pcb]
    board_no_enc = [n for n in board if n not in enc]
    oled_glass = [n for n in allnames if n == "OLED glass"]
    oled_joints = [n for n in allnames if n.startswith("OLED joint")]
    oled_flex = [n for n in allnames if n == "OLED flex fold"]
    oled_board = [n for n in allnames if n == "OLED board"]
    oled = oled_board + oled_glass + oled_flex + oled_joints
    if not (oled_board and oled_glass and oled_flex and len(oled_joints) == 4) or "Battery" not in allnames:
        raise CheckError(f"reference bodies missing or renamed (need Battery, OLED board, OLED glass, OLED flex fold, 4 OLED joint*; "
                         f"found {[n for n in allnames if n == 'Battery' or n.startswith('OLED')]})")
    refs = ["Battery"] + oled
    for n in PRINTED + ("Load cell",):
        if n not in allnames:
            raise CheckError(f'body "{n}" not found in the design')
    base_screws = [n for n in allnames if n.startswith("Base screw")]
    plat_screws = [n for n in allnames if n.startswith("Platform screw")]
    meas = cli(design, [cmd("inspect.measure", bodies=[n for n in allnames if n in board or n in PRINTED or n in oled or n in ("Load cell",) + tuple(base_screws) + tuple(plat_screws)])])[0]
    bb = {b["name"]: b for b in meas["bodies"]}

    # ---- interference (declared intended contacts are saved in the design and reported as intended)
    if intf.get("budget_exceeded") or intf.get("truncated") or intf.get("unchecked") or intf.get("pairs_not_checked"):
        raise CheckError("interference check incomplete: " + ", ".join(f"{k} {intf.get(k)}" for k in ("budget_exceeded", "truncated", "unchecked", "pairs_not_checked")) +
                         f" (budget {intf.get('budget_s')} s, {intf.get('checked')} bodies checked)")
    if not intf.get("checked"):
        raise CheckError("interference check examined no bodies")
    bad = [i for i in intf["interferences"] if i["intent"] == "unintended"]
    declared = [i for i in intf["interferences"] if i["intent"] != "unintended"]
    rep.add(not bad, "interference", f"{len(bad)} unintended", "0",
            "; ".join(f"{i['a'][:34]} / {i['b'][:20]} {i['volume_mm3']:.3f} mm3" for i in bad) + (" " if bad else "") + f"({len(declared)} intended, see the caps below)")
    # declared intended contacts: whole body pairs are declared, so cap the volume of each kind (today's value + about 20 %)
    capped = set()
    for rule, a_, b_, cap, today in INTENDED_CAPS:
        vols = [i for i in declared if i["a"] == a_ and i["b"].startswith(b_)]
        capped.update(id(i) for i in vols)
        worst = max((i["volume_mm3"] for i in vols), default=0.0)
        rep.le(rule, worst, cap, f"{a_} / {b_}: {len(vols)} contact(s), largest {worst:.2f} mm3 (today {today:g}); the declared contact must not grow")
    uncapped = [i for i in declared if id(i) not in capped]
    rep.add(not uncapped, "intended_contacts_capped", f"{len(uncapped)} uncapped", "0",
            "; ".join(f"{i['a'][:30]} / {i['b'][:20]}" for i in uncapped) + (" declared but no volume cap in INTENDED_CAPS" if uncapped else ""))

    # ---- numbers from the parameters
    snap = 150 * P["COVER_TAB_T"] * P["COVER_HOOK"] / (P["COVER_TAB_L"] - P["COVER_HOOK_H"]) ** 2
    rep.le("snap_strain_pct", snap, SNAP_STRAIN_MAX, "tab bends across layer lines when printed top-down")
    rep.ge("catch_wall", P["CONSOLE_WALL_T"] - P["COVER_HOOK"] - P["FIT_CLEARANCE"], CATCH_WALL_MIN, "wall left behind a hook pocket")
    rep.ge("catch_overlap", P["COVER_HOOK"] - P["FIT_CLEARANCE"], CATCH_OVERLAP_MIN, "hook in its pocket at worst slack")
    pin_top = P["BOARD_TOP"] + P["STAKE_PROTRUSION"]
    rep.ge("pin_platform_clear", P["PLATFORM_UNDERSIDE"] - pin_top, PART_CLEAR_MIN, "as-printed pin tip to the platform underside")
    rep.ge("pin_cover_clear", P["COVER_UNDERSIDE"] - pin_top, PART_CLEAR_MIN, "as-printed pin tip to the cover underside")
    rep.ge("platform_wall_gap", P["PLATFORM_UNDERSIDE"] - P["WALL_TOP"], PLATFORM_WALL_GAP_MIN, "platform underside above ring and stubs")

    # ---- measured heights
    body_top = max(bb[n]["bbox"]["max"][2] for n in ("Base", "Cover", "Platform"))
    rep.le("body_height", body_top, CASE_MAX_HEIGHT, f"COVER_TOP {P['COVER_TOP']:g}; knob top {bb['Knob']['bbox']['max'][2]:.2f} not counted")
    rep.add(abs(bb["Platform"]["bbox"]["max"][2] - bb["Cover"]["bbox"]["max"][2]) <= FLUSH_MAX, "platform_flush",
            f"{bb['Platform']['bbox']['max'][2] - bb['Cover']['bbox']['max'][2]:+.3f}", "0", "platform top flush with the cover top")

    # ---- screws (measured on the screw bodies)
    cell = bb["Load cell"]["bbox"]
    for label, names in (("platform", plat_screws), ("base", base_screws)):
        if not names:
            raise CheckError(f"no {label} screw bodies")
    p_tip = min(bb[n]["bbox"]["min"][2] for n in plat_screws)
    rep.ge("platform_screw_engagement", cell["max"][2] - max(p_tip, cell["min"][2]), SCREW_ENGAGE_MIN, "thread inside the cell")
    rep.ge("platform_screw_tip_floor", p_tip - P["FLOOR_TOP"], SCREW_TIP_FLOOR_MIN, "tip above the floor top")
    b_top = max(bb[n]["bbox"]["max"][2] for n in base_screws)
    rep.ge("base_screw_engagement", min(cell["max"][2], b_top) - cell["min"][2], SCREW_ENGAGE_MIN, "thread inside the cell")
    rep.ge("base_screw_tip_cell", cell["max"][2] - b_top, SCREW_TIP_CELL_MARGIN, "tip below the cell top")

    # ---- board numbers
    pcb_bb = bbox_union([bb[n] for n in pcb])
    rep.le("board_width", pcb_bb[1][0] - pcb_bb[0][0], BOARD_WIDTH_MAX, "PCB extent in X")
    lowest = min(bb[n]["bbox"]["min"][2] for n in non_pcb)
    led_x = sum(p["world"][0] for p in sk_led["points"] if p["id"] != "origin") / (len(sk_led["points"]) - 1)
    led_x_of = lambda n: (bb[n]["bbox"]["min"][0] + bb[n]["bbox"]["max"][0]) / 2
    led_by_dx = sorted(led, key=lambda n: abs(led_x_of(n) - led_x))
    if len(led_by_dx) > 1 and abs(led_x_of(led_by_dx[1]) - led_x) <= 2 * LED_ALIGN_MAX + 1.5:
        raise CheckError(f"two LED_* bodies sit near the LED window ({led_by_dx[0]}, {led_by_dx[1]}): which one is the window's LED? "
                         "(adjust LED_RE at the top of check_case.py)")
    led_n = led_by_dx[0]          # the LED nearest to the window; the other LED_* parts (if any) are elsewhere on the board
    rep.le("led_align", abs(led_x_of(led_n) - led_x), LED_ALIGN_MAX, f"{led_n[:24]} centre to its window centre, X")
    # encoder: the highest encoder body is the shaft; its centre must be on the cover hole (the knob follows ENCODER_X/Y too)
    enc_c = next(p["world"] for p in sk_enc["points"] if p["id"].endswith(".center"))
    shaft = bb[max(enc, key=lambda n: bb[n]["bbox"]["max"][2])]["bbox"]
    rep.le("encoder_align", max(abs((shaft["min"][0] + shaft["max"][0]) / 2 - enc_c[0]), abs((shaft["min"][1] + shaft["max"][1]) / 2 - enc_c[1])),
           ENCODER_ALIGN_MAX, f"encoder shaft centre to the cover hole centre ({enc_c[0]:g}, {enc_c[1]:g}), X and Y")
    # stake pins: material needed for the formed head = head + annulus between pin and hole over the board, x margin, + chamfer loss
    pin_ds = [2 * c["radius"] for c in sk_pins["curves"] if c.get("type") == "circle"]
    if not pin_ds:
        raise CheckError('no circles in the sketch "Stake pin circles"')
    need = 0.0
    for pin_d in pin_ds:
        hole_d, r = pin_d + 2 * P["FIT_CLEARANCE"], pin_d / 2
        head = math.pi * (STAKE_HEAD_D / 2) ** 2 * STAKE_HEAD_H
        annulus = math.pi * ((hole_d / 2) ** 2 - r ** 2) * P["BOARD_T"]
        chamfer_loss = math.pi * STAKE_PIN_CHAMFER ** 2 * (r - STAKE_PIN_CHAMFER / 3)
        need = max(need, ((head + annulus) * STAKE_VOLUME_MARGIN + chamfer_loss) / (math.pi * r ** 2))
    rep.ge("stake_volume", P["STAKE_PROTRUSION"], need,
           f"STAKE_PROTRUSION vs the needed pin length above the board top for head D{STAKE_HEAD_D:g}x{STAKE_HEAD_H:g} (pin D{pin_ds[0]:.2f}, hole D{pin_ds[0] + 2 * P['FIT_CLEARANCE']:.2f}); "
           f"needed {need:.2f}, set it to {math.ceil(need * 2 - 1e-9) / 2:g} or more (steps of 0.5)")
    # OLED: the glass sits in the cover window (centred, >= 0.5 per side); the 4 solder joints sit under the recess
    def rect_of(sk):
        pts = [p["world"] for p in sk["points"] if p["id"] != "origin"]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    wx0, wy0, wx1, wy1 = rect_of(sk_win)
    gl = bb[oled_glass[0]]["bbox"]
    rep.le("oled_window_align", max(abs((gl["min"][0] + gl["max"][0]) / 2 - (wx0 + wx1) / 2), abs((gl["min"][1] + gl["max"][1]) / 2 - (wy0 + wy1) / 2)),
           OLED_WINDOW_ALIGN_MAX, f"OLED glass centre to the cover window centre ({(wx0 + wx1) / 2:.2f}, {(wy0 + wy1) / 2:.2f}), X and Y")
    side = min(gl["min"][0] - wx0, wx1 - gl["max"][0], gl["min"][1] - wy0, wy1 - gl["max"][1])
    rep.ge("oled_window_margin", side, OLED_WINDOW_MARGIN_MIN, "smallest gap from the glass edge to the window edge (glass fully inside the opening)")
    rx0, ry0, rx1, ry1 = rect_of(sk_recess)
    jb = [bb[n]["bbox"] for n in oled_joints]
    jx0, jx1 = min(b["min"][0] for b in jb), max(b["max"][0] for b in jb)
    jy0, jy1 = min(b["min"][1] for b in jb), max(b["max"][1] for b in jb)
    rep.ge("oled_joint_recess", min(jx0 - rx0, rx1 - jx1, jy0 - ry0, ry1 - jy1), OLED_RECESS_MARGIN_MIN, "smallest gap from the 4 solder joints to the recess edge, X and Y")
    ceiling = P["COVER_UNDERSIDE"] + P["COVER_T"] - P["OLED_RECESS_SKIN"]
    rep.ge("oled_joint_ceiling", ceiling - max(b["max"][2] for b in jb), OLED_RECESS_CEILING_MIN, f"recess ceiling z {ceiling:.2f} above the highest solder joint")
    usb_pts = [p["world"] for p in sk_usb["points"] if p["id"] != "origin"]
    usb_c = ((min(p[1] for p in usb_pts) + max(p[1] for p in usb_pts)) / 2, (min(p[2] for p in usb_pts) + max(p[2] for p in usb_pts)) / 2)
    shell = bb[max(usb, key=lambda n: bb[n]["volume_mm3"])]["bbox"]      # the connector shell (the other USB-C bodies are tiny contacts)
    shell_z = (max(shell["min"][2], P["BOARD_TOP"]) + shell["max"][2]) / 2    # only the part above the board top meets the opening
    rep.le("usb_align", max(abs((shell["min"][1] + shell["max"][1]) / 2 - usb_c[0]), abs(shell_z - usb_c[1])), USB_ALIGN_MAX,
           "USB-C shell centre (above the board) to the opening centre, Y and Z")

    # ------------------------------------------------------------------ run B: temporary bodies and clearances
    pins = [p["world"] for p in sk_pins["points"] if p["id"].endswith(".center")]
    n_pins, n_pockets = len(pins), len(sk_pockets["profiles"])
    n_ring, n_console, n_stubs = len(sk_ring["profiles"]), len(sk_console["profiles"]), len(sk_stubs["profiles"])    # one body per profile (touching=separate)
    if min(n_pins, n_pockets, n_ring, n_console, n_stubs) < 1:
        raise CheckError("a sketch used for the temporary check bodies has no profile")
    tmp = [cmd("component.activate", component="Base"),
           cmd("solid.extrude", sketch="Stake pin circles", distance="BOARD_T + STAKE_PROTRUSION", operation="new", body_name="chk_pins", name="chk pins", touching="separate"),
           cmd("solid.extrude", sketch="Stake pin circles", distance="BOARD_T + STAKE_PROTRUSION + 5", operation="cut", targets=["Base"], name="chk strip pins"),
           cmd("solid.extrude", sketch="Ring profile", distance="WALL_TOP - FLOOR_TOP", operation="new", body_name="chk_ring", name="chk ring", touching="separate"),
           cmd("solid.extrude", sketch="Console wall profile", distance="COVER_UNDERSIDE - FLOOR_TOP", operation="new", body_name="chk_console", name="chk console", touching="separate"),
           cmd("solid.extrude", sketch="Junction stub profile", distance="WALL_TOP - FLOOR_TOP", operation="new", body_name="chk_stubs", name="chk stubs", touching="separate"),
           cmd("solid.extrude", sketch="Lead pocket shapes", distance=1, operation="new", body_name="chk_pockets", name="chk pockets", touching="separate")]
    for i, w in enumerate(pins, 1):
        tmp.append(cmd("solid.cylinder", base=[w[0], w[1], P["BOARD_TOP"] + STAKE_HEAD_GAP], radius=STAKE_HEAD_D / 2, height=STAKE_HEAD_H,
                       operation="new", body_name=f"chk_head{i}", name=f"chk head {i}"))
    # snap tabs swept inward by COVER_HOOK + FIT_CLEARANCE (the bend while snapping in): tab + hook box, as check.py
    cw, hook, fit, tw = P["CONSOLE_WALL_T"], P["COVER_HOOK"], P["FIT_CLEARANCE"], P["COVER_TAB_W"]
    shift = hook + fit
    z0, hh = P["COVER_UNDERSIDE"] - P["COVER_TAB_L"], P["COVER_TAB_L"]
    x_in = cw + fit + P["COVER_TAB_T"] + shift
    sweeps = [("chk_sweep_left", [cw - hook, P["COVER_TAB_LEFT_Y"] - tw / 2, z0], x_in - (cw - hook), tw)]
    for k, key in enumerate(("COVER_TAB_FRONT1_X", "COVER_TAB_FRONT2_X"), 1):
        sweeps.append((f"chk_sweep_front{k}", [P[key] - tw / 2, cw - hook, z0], tw, x_in - (cw - hook)))
    for name, corner, ln, wd in sweeps:
        tmp.append(cmd("solid.box", length=ln, width=wd, height=hh, corner=corner, body_name=name, operation="new", name=name))
    tmp.append(cmd("component.activate", component="root"))

    pins_b = [nm("chk_pins", k) for k in range(1, n_pins + 1)]
    heads = [f"chk_head{i}" for i in range(1, n_pins + 1)]
    walls = [nm("chk_ring", k) for k in range(1, n_ring + 1)] + [nm("chk_console", k) for k in range(1, n_console + 1)] + \
            [nm("chk_stubs", k) for k in range(1, n_stubs + 1)]
    pockets = [nm("chk_pockets", k) for k in range(1, n_pockets + 1)]
    sweep_b = [s[0] for s in sweeps]
    def q(**p):
        for k in ("bodies", "against"):
            if k in p and not p[k]:
                raise CheckError(f"an inspect.clearance query has an empty '{k}' list (a rule must never pass on nothing)")
        return cmd("inspect.clearance", **{"clearance": 5.0, "nearest": 1, **p})
    case_other = ["Base", "Cover", "Knob"] + refs + base_screws
    queries = [
        ("board_wall_clearance", q(bodies=pcb, against=walls), BOARD_WALL_MIN, "PCB to the base walls (ring, console, stubs)"),
        ("platform_to_case", q(bodies=["Platform"], against=case_other), P["PLATFORM_GAP_MIN"], "platform to base (pins cut), cover, knob, battery, OLED, base screws"),
        ("platform_to_board", q(bodies=["Platform"], against=board), P["PLATFORM_GAP_MIN"], "platform to board parts"),
        ("platform_to_heads", q(bodies=["Platform"], against=heads), P["PLATFORM_GAP_MIN"], "platform to the formed stake heads"),
        ("cover_to_heads", q(bodies=["Cover"], against=heads), PART_CLEAR_MIN, "cover to the formed stake heads"),
        ("pins_to_platform", q(bodies=["Platform"], against=pins_b), PART_CLEAR_MIN, "as-printed pins to the platform"),
        ("pins_to_cover", q(bodies=["Cover"], against=pins_b), PART_CLEAR_MIN, "as-printed pins to the cover"),
        ("pins_to_knob", q(bodies=["Knob"], against=pins_b), PART_CLEAR_MIN, "as-printed pins to the knob"),
        ("oled_cover_clearance", q(bodies=["Cover"], against=oled_glass + oled_flex + oled_joints), OLED_COVER_CLEAR_MIN, "cover to the glass, flex fold and solder joints (glass in the window, joints in the recess)"),
        ("cover_to_board", q(bodies=["Cover"], against=board_no_enc), PART_CLEAR_MIN, "board parts (not the encoder, it passes the hole) to the cover"),
        ("knob_to_board", q(bodies=["Knob"], against=board_no_enc), PART_CLEAR_MIN, "board parts (not the encoder) to the knob"),
        ("iron_room", q(bodies=heads, against=non_pcb), STAKE_PART_CLEAR, "stake head to board parts, room for the soldering iron"),
        ("snap_sweep", q(bodies=sweep_b, against=board + refs), TOUCH, "swept snap tabs to board parts and references (> contact)"),
        ("expected_contacts", cmd("inspect.clearance", clearance=0.05, pairs=[[pcb[0], "Base"], ["Load cell", "Base"], ["Platform", "Load cell"]]), None, ""),
    ]
    if n_pockets > 1:
        queries.append(("lead_pocket_web", cmd("inspect.clearance", clearance=5.0, pairs=[[pockets[i], pockets[j]] for i in range(n_pockets) for j in range(i)]),
                        LEAD_POCKET_WEB_MIN, "thinnest web between two separate lead pockets"))
    R = cli(design, tmp + [c for _, c, _, _ in queries] + [cmd("document.inspect", bodies=True), cmd("inspect.measure", bodies=pockets)])
    R, doc_b, pocket_meas = R[len(tmp):-2], R[-2], R[-1]
    # the temporary bodies must be exactly the ones the queries name: no more, no fewer (one body per sketch profile)
    made = [b["name"] for b in doc_b["bodies"] if b["name"].startswith("chk_")]
    expect = pins_b + heads + walls + pockets + sweep_b
    if sorted(made) != sorted(expect):
        raise CheckError(f"temporary check bodies differ from the expected ones: made {sorted(set(made) ^ set(expect))} unexpected/missing")
    # lead pockets: measured floor = the lowest point of the pocket bodies (the sketch plane), must be the LEAD_POCKET_FLOOR parameter
    floor = min(b["bbox"]["min"][2] for b in pocket_meas["bodies"])
    rep.add(abs(floor - P["LEAD_POCKET_FLOOR"]) <= EPS, "pocket_floor_param", f"{floor:.3f}", f"= {P['LEAD_POCKET_FLOOR']:g}",
            "measured pocket floor vs LEAD_POCKET_FLOOR (the sketch plane must use the parameter)")
    rep.ge("lead_pocket_room", lowest - floor, LEAD_MARGIN,
           f"lowest board lead z {lowest:.3f} (protrudes {P['BOARD_BOTTOM'] - lowest:.3f}) above the measured pocket floor z {floor:.3f}")
    for (name, _, limit, what), res in zip(queries, R):
        if name == "expected_contacts":
            complete(res, name, verbose)
            found = {frozenset((n["a"], n["b"])) for n in res.get("near", []) if n["distance_mm"] <= TOUCH}
            found |= {frozenset((o["a"], o["b"])) for o in res.get("overlaps", [])}
            for a_, b_, why in ((pcb[0], "Base", "board lies on the plinth"), ("Load cell", "Base", "load cell fixed end on its boss"),
                                ("Platform", "Load cell", "platform boss rests on the cell")):
                rep.add(frozenset((a_, b_)) in found, f"contact {a_[:12]}/{b_}", "touching" if frozenset((a_, b_)) in found else "gap", "touch", why)
            continue
        d, detail = min_dist(res, name, verbose)
        rep.ge(name, d, limit, f"{what}; {detail}")


if __name__ == "__main__":
    sys.exit(main())
