"""Fast logic tests for what check.py relies on. The geometry itself is checked by check.py on the real board."""
import dataclasses
import json
import math

import pytest
from build123d import Box, Pos

import check
from scale_case import params as P
from scale_case.base import catch_boxes, hook_solid, lead_pockets, pocket_groups
from scale_case.board import Board, height_for, unknown_parts
from scale_case.cover import snap_strain
from scale_case.refs import base_screws, platform_screws
from scale_case.stake import pin_d, stake_protrusion


def _ok() -> check.Result:
    """A result with every measured value comfortably inside its limit."""
    return dataclasses.replace(
        check.Result("p", "t"), clearance=2.0, gaps={"base": 1.6, "cover": 1.6}, platform_min=(2.0, "X"),
        ref_min=(1.0, "a / b"), board_width=99.9, body_height=14.0, head_platform_gap=2.0, cover_head_gap=2.0,
        pin_gaps={"platform": 1.0, "cover": 1.0, "knob": 1.0}, stakes=[("H1", 6.5, "R1", 2.0)],
        screws=[("platform", 8, 0.8, 3.5, 4.0, "above the floor top", 0.5),
                ("base", 8, 0.2, 5.2, 0.8, "below the cell top", 0.5)],
        leads=[("SW3", 7, 2.3)], snap=(7.0, 0.8, 2.49))


# --- problems() and the OK/OVER markers
def test_clean_result_has_no_problems():
    assert check.problems(_ok()) == [] and check.exit_code(_ok()) == 0


@pytest.mark.parametrize("change, text", [
    ({"collisions": [check.Hit("a / b", 1.0, (0, 0, 0))]}, "collision"),
    ({"clearance": 1.2}, "board to wall"),
    ({"gaps": {"base": 1.4, "cover": 1.6}}, "platform to base"),
    ({"gaps": {"base": 1.6, "cover": 1.4}}, "platform to cover"),
    ({"platform_min": (1.4, "C9")}, "platform to C9"),
    ({"stakes": [("H1", 6.5, "R1", 0.9)]}, "stake head H1"),
    ({"head_platform_gap": 1.4}, "platform to stake head"),
    ({"cover_head_gap": 0.4}, "cover to stake head"),
    ({"pin_gaps": {"platform": 0.4, "cover": 1.0, "knob": 1.0}}, "pins to platform"),
    ({"pin_gaps": {"platform": 1.0, "cover": 0.4, "knob": 1.0}}, "pins to cover"),
    ({"pin_gaps": {"platform": 1.0, "cover": 1.0, "knob": 0.4}}, "pins to knob"),
    ({"screws": [("platform", 8, 0.8, 3.4, 4.0, "above the floor top", 0.5)]}, "platform screw engagement"),
    ({"screws": [("platform", 8, 0.8, 3.5, 0.4, "above the floor top", 0.5)]}, "platform screw tip"),
    ({"screws": [("base", 8, 0.2, 5.2, 0.4, "below the cell top", 0.5)]}, "base screw tip"),
    ({"leads": [("SW3", 7, 2.4)]}, "SW3 leads"),
    ({"snap": (7.0, 0.8, 2.6)}, "snap tab strain"),
    ({"body_height": 15.1}, "body height"),
    ({"board_width": 100.1}, "board width"),
    ({"led_off": 0.6}, "LED hole"),
    ({"usb_off": (0.0, 0.6)}, "USB hole"),
    ({"usb_off": (-0.6, 0.0)}, "USB hole"),
    ({"pocket_web": 0.7}, "web between lead pockets"),
    ({"sweep": (0.0, "C20")}, "sweep reaches C20"),
])
def test_every_fail_branch_fails(change, text):
    res = dataclasses.replace(_ok(), **change)
    assert any(text in w for w in check.problems(res)), check.problems(res)
    assert check.exit_code(res) == 1


def test_values_exactly_on_the_limit_pass():
    res = dataclasses.replace(_ok(), clearance=P.BOARD_WALL_MIN, head_platform_gap=P.PLATFORM_GAP_MIN,
                              leads=[("SW3", 7, P.LEAD_POCKET_DEPTH - P.LEAD_MARGIN)], snap=(7.0, 0.8, P.SNAP_STRAIN_MAX))
    assert check.problems(res) == []


def test_ok_marker():
    assert check._ok(True) == "OK" and check._ok(False) == "OVER"


def test_report_marks_failures(tmp_path):
    res = dataclasses.replace(_ok(), head_platform_gap=1.0, leads=[("SW3", 7, 2.5)])
    check.write_report(res, tmp_path / "r.md")
    text = (tmp_path / "r.md").read_text()
    assert "## Result: FAIL" in text and "Platform to the nearest stake head: 1.00 mm OVER" in text
    assert "| SW3 | 7 | 2.5 | 2.6 | trim to <= 2.3 mm |" in text
    check.write_report(_ok(), tmp_path / "ok.md")
    assert "## Result: PASS" in (tmp_path / "ok.md").read_text()


# --- expected-contact caps
def _box(x, size=2.0):
    return Pos(x, 0, 0) * Box(size, size, size)


def test_capped_pair_over_cap_is_collision():
    coll, exp = check.find_collisions({"base": _box(0)}, {"load cell": _box(1.0)}, {"flush_bottom": set()})
    assert [c.pair for c in coll] == ["base / load cell"] and not exp          # 4 mm3 overlap, cap 0.01


def test_touching_expected_contact_is_listed():
    coll, exp = check.find_collisions({"base": _box(0)}, {"load cell": _box(2.0)}, {"flush_bottom": set()})
    assert not coll and exp[0].pair == "base / load cell" and exp[0].volume == 0


def test_missing_expected_contact_is_listed():
    coll, exp = check.find_collisions({"base": _box(0)}, {"load cell": _box(5.0)}, {"flush_bottom": set()})
    assert not coll and "missing (gap 3.000 mm)" in exp[0].why


def test_unlisted_overlap_is_a_collision_and_small_one_is_not():
    coll, _ = check.find_collisions({"cover": _box(0)}, {"slab": _box(1.0)}, {"flush_bottom": set()})
    assert [c.pair for c in coll] == ["cover / slab"]
    coll, _ = check.find_collisions({"cover": _box(0)}, {"slab": _box(1.999)}, {"flush_bottom": set()})
    assert not coll                                                             # 0.004 mm3 under COLLISION_MIN_VOLUME


def test_thread_cap_is_one_pair():
    assert P.CAP_SCREW_THREAD == pytest.approx(2 * math.pi * 1.5 ** 2 * P.LOADCELL_SIZE[2])
    assert check.PLATFORM_BOSS_TARGETS == ("load cell", "platform screws")


# --- stake pins
def test_protrusion_formula_and_pin_d():
    d = 3.2
    assert pin_d(d) == pytest.approx(d - 2 * P.FIT_CLEARANCE)
    r, c = pin_d(d) / 2, P.STAKE_PIN_CHAMFER
    need = (math.pi * (P.STAKE_HEAD_D / 2) ** 2 * P.STAKE_HEAD_H
            + math.pi * ((d / 2) ** 2 - r ** 2) * (P.BOARD_TOP - P.BOARD_BOTTOM)) * P.STAKE_VOLUME_MARGIN
    area, loss = math.pi * r ** 2, math.pi * c ** 2 * (r - c / 3)
    prot = stake_protrusion(d)
    assert prot * area - loss >= need                                           # enough material
    assert (prot - P.STAKE_PROTRUSION_STEP) * area - loss < need                # rounded up by one step at most
    assert prot / P.STAKE_PROTRUSION_STEP == pytest.approx(round(prot / P.STAKE_PROTRUSION_STEP))
    assert stake_protrusion(2.7) > stake_protrusion(3.2) > stake_protrusion(4.2)


# --- screws
def _pairs():
    return {r[0]: r for r in check.screw_rows({"platform screws": platform_screws(P), "base screws": base_screws(P)})}


def test_screw_choice_is_the_smallest_recess_and_longest_fitting_length():
    top, y0 = P.LOADCELL_Y0 + P.LOADCELL_SIZE[2], P.LOADCELL_Y0
    fits = [(length, r / 10) for length in P.SCREW_LENGTHS for r in range(0, 11)
            if top - (P.PLATFORM_TOP - r / 10 - length) >= P.SCREW_ENGAGE_MIN - 1e-9
            and P.PLATFORM_TOP - r / 10 - length - P.FLOOR_TOP >= P.SCREW_TIP_FLOOR_MIN]
    assert min(r for _, r in fits) == pytest.approx(P.SCREW_RECESS) and (P.PLATFORM_SCREW_L, P.SCREW_RECESS) in fits
    assert P.SCREW_RECESS <= P.SCREW_RECESS_MAX
    ok = [length for length in P.SCREW_LENGTHS
          if top - (P.BASE_SCREW_RECESS + length) >= P.SCREW_TIP_CELL_MARGIN
          and P.BASE_SCREW_RECESS + length - y0 >= P.SCREW_ENGAGE_MIN]
    assert max(ok) == P.BASE_SCREW_L and 0 <= P.BASE_SCREW_RECESS <= P.BASE_SCREW_RECESS_MAX


def test_screw_rows_measure_engagement_and_tips():
    rows = _pairs()
    _, length, recess, engage, tip, _, _ = rows["platform"]
    assert (length, recess) == (P.PLATFORM_SCREW_L, P.SCREW_RECESS)
    assert engage == pytest.approx(9.0 - (P.PLATFORM_TOP - P.SCREW_RECESS - length)) and engage >= P.SCREW_ENGAGE_MIN - 1e-9
    assert tip == pytest.approx(P.PLATFORM_TOP - P.SCREW_RECESS - length - P.FLOOR_TOP)
    _, length, recess, engage, tip, _, _ = rows["base"]
    assert engage == pytest.approx(P.BASE_SCREW_RECESS + length - P.LOADCELL_Y0) and tip == pytest.approx(9.0 - (P.BASE_SCREW_RECESS + length))
    assert not check.problems(dataclasses.replace(_ok(), screws=list(rows.values())))


def test_screw_rows_catch_a_too_long_and_a_too_short_screw(monkeypatch):
    monkeypatch.setattr(P, "PLATFORM_SCREW_L", 14)
    long_ = dataclasses.replace(_ok(), screws=list(_pairs().values()))
    assert any("platform screw tip" in w for w in check.problems(long_))
    monkeypatch.setattr(P, "PLATFORM_SCREW_L", 6)
    short = dataclasses.replace(_ok(), screws=list(_pairs().values()))
    assert any("platform screw engagement" in w for w in check.problems(short))


# --- snap hooks
def test_strain_uses_the_free_length_to_the_top_of_the_hook():
    l_eff = P.COVER_TAB_L - P.COVER_HOOK_H                                       # the full-depth part slides down the wall
    assert snap_strain(P) == pytest.approx(1.5 * P.COVER_TAB_T * P.COVER_HOOK / l_eff ** 2 * 100)
    assert snap_strain(P) <= P.SNAP_STRAIN_MAX
    shorter = round(P.COVER_TAB_L - 0.1, 1) - P.COVER_HOOK_H
    assert 1.5 * P.COVER_TAB_T * P.COVER_HOOK / shorter ** 2 * 100 > P.SNAP_STRAIN_MAX     # COVER_TAB_L is the smallest


def test_catch_overlap_and_wall_behind_the_pocket():
    assert P.COVER_HOOK_H == pytest.approx(P.COVER_HOOK_FULL_H + P.COVER_HOOK) and P.COVER_CHAMFER == P.COVER_HOOK
    for c in catch_boxes(P):
        x0, x1, z0, z1 = c["pocket"][:4]
        hx0, hx1, hz0, hz1 = c["hook"][:4]
        left = c["wall"] == "left"
        along_pocket, along_hook = ((z1 - z0), (hz1 - hz0)) if left else ((x1 - x0), (hx1 - hx0))
        slack = (along_pocket - along_hook) / 2                                  # the cover can shift this far along the wall
        assert P.COVER_HOOK - slack >= P.COVER_CATCH_OVERLAP_MIN - 1e-9          # worst-case overlap on the perpendicular wall
        depth = (x1 - x0) if left else (z1 - z0)
        assert depth == pytest.approx(P.COVER_HOOK + P.FIT_CLEARANCE)
        behind = (x0 - P.CONSOLE_OUTER_X[0]) if left else (P.CONSOLE_Z[1] - z1)  # console wall left behind the pocket
        assert behind >= P.CONSOLE_WALL_MIN - 1e-9
        assert x0 < P.CONSOLE_INNER_X[1] - 10                                    # none on the USB wall


def test_hook_is_a_wedge_with_a_horizontal_catch_face():
    c = catch_boxes(P)[0]                                                       # left wall: depth along x
    h = hook_solid(c, P)
    y0 = c["hook"][4]

    def depth(y):
        bb = (h & Pos(0, 0, y) * Box(1e3, 1e3, 0.02)).bounding_box()
        return bb.max.X - bb.min.X
    g, hk = P.FIT_CLEARANCE, P.COVER_HOOK
    assert depth(y0 + 0.02) == pytest.approx(g, abs=0.05)                        # only the bridge to the tab at the bottom
    assert depth(y0 + 0.02) < depth(y0 + 0.4) < depth(y0 + hk + 0.1)
    assert depth(y0 + hk + 0.1) == pytest.approx(g + hk, abs=0.01)
    assert depth(y0 + P.COVER_HOOK_H - 0.05) == pytest.approx(g + hk, abs=0.01)  # horizontal catch face: full depth above the ramp
    assert depth(y0 + 0.4) == pytest.approx(g + 0.4, abs=0.05)                  # 45 degrees


# --- lead verdict and pocket merging
def test_lead_verdict_uses_the_margin():
    ok = lambda n: not any("leads" in w for w in check.problems(dataclasses.replace(_ok(), leads=[("X", 1, n)])))
    assert ok(P.LEAD_POCKET_DEPTH - P.LEAD_MARGIN) and not ok(P.LEAD_POCKET_DEPTH - P.LEAD_MARGIN + 0.1)
    assert P.LEAD_POCKET_DEPTH == pytest.approx(P.BOARD_BOTTOM - P.FLOOR_SKIN_MIN)


def _board(pads):
    """Board with one thru-hole footprint whose pads are (x, z, drill, size)."""
    fp = dict(ref="J9", fp="X", side="top", x=0, z=0, rot=0, poly=[], pads=[[x, z] for x, z, _, _ in pads],
              pad_info=[dict(thru_hole=True, drill=d, size=s) for _, _, d, s in pads])
    return Board(outline=[], holes=[], footprints=[fp], mtime="t", source="s")


def test_close_pockets_merge_and_far_ones_do_not():
    row = _board([(50 + 2.54 * i, 50, 1.0, 1.7) for i in range(4)] + [(70, 50, 1.0, 1.7)])
    groups = sorted(len(g) for g in pocket_groups(row, P))
    assert groups == [1, 4]                                                     # a 1x4 header becomes one slot, the far pad stays
    solids = lead_pockets(row, P).solids()
    assert len(solids) == 2
    assert solids[0].distance_to(solids[1]) >= P.LEAD_POCKET_WEB_MIN
    bb = lead_pockets(row, P).bounding_box()
    assert (bb.min.Z, bb.max.Z) == pytest.approx((P.FLOOR_SKIN_MIN, P.BOARD_BOTTOM + 1))


def test_merging_iterates_until_no_two_solids_are_close():
    """C is 0.94 from the nearest circle of A+B (no circle merge) but 0.7 from their slot: it must join them."""
    pitch, pad = 2.54, (1.0, 1.7)
    boards = _board([(50, 50, *pad), (50 + pitch, 50, *pad), (50 + pitch / 2, 53.2, *pad)])
    assert [len(g) for g in pocket_groups(boards, P)] == [3]
    solids = lead_pockets(boards, P).solids()
    assert len(solids) == 1


def test_pockets_just_over_the_web_limit_stay_apart():
    d = 1.7 + 2 * P.FIT_CLEARANCE
    apart = _board([(50, 50, 1.0, 1.7), (50 + d + P.LEAD_POCKET_WEB_MIN + 0.01, 50, 1.0, 1.7)])
    assert [len(g) for g in pocket_groups(apart, P)] == [1, 1]
    near = _board([(50, 50, 1.0, 1.7), (50 + d + P.LEAD_POCKET_WEB_MIN - 0.01, 50, 1.0, 1.7)])
    assert [len(g) for g in pocket_groups(near, P)] == [2]


# --- errors from check.run (raised before any geometry is built)
def _write_board(tmp_path, holes=(), footprints=()):
    d = dict(outline=[[0, 0], [10, 0], [10, 10]], holes=list(holes), footprints=list(footprints), mtime="t", source="s")
    path = tmp_path / "b.json"
    path.write_text(json.dumps(d))
    return path


def _fp(ref, fp):
    return dict(ref=ref, fp=fp, side="top", x=5, z=5, rot=0, poly=[[4, 4], [6, 4], [6, 6]], pads=[])


def test_extra_height_on_a_drawn_ref_is_an_error(tmp_path, capsys):
    path = _write_board(tmp_path, footprints=[_fp("J2", "USB")])
    with pytest.raises(ValueError, match="J2 is a drawn part"):
        check.run(None, tmp_path, board_json=path, extra_heights={"J2": 5.0}, exports=False)
    assert check.main(["--board-json", str(path), "--extra-height", "J2=9", "--no-exports", "--out", str(tmp_path)]) == 2
    assert "drawn part" in capsys.readouterr().err


def test_mounting_hole_height_must_match_stake_head_gap(tmp_path):
    path = _write_board(tmp_path, holes=[dict(ref="H1", x=5, z=5, d=3.2)], footprints=[_fp("H1", "MountingHole_3.2mm")])
    with pytest.raises(ValueError, match="STAKE_HEAD_GAP"):
        check.run(None, tmp_path, board_json=path, extra_heights={"H1": 0.3}, exports=False)


# --- part heights
def test_height_table_lookup(tmp_path):
    table = {"refs": {"J2": 3.26}, "patterns": {"SOT-23": 1.2}}
    assert height_for("J2", "SOT-23", table) == (3.26, True)                     # refs win over patterns
    assert height_for("Q1", "SOT-23", table) == (1.2, True)
    assert height_for("X9", "New", table) == (P.UNKNOWN_HEIGHT, False)
    assert unknown_parts(_board([]), table) == ["J9"]


# --- params invariants (pure arithmetic)
def test_height_invariants():
    assert P.BOARD_BOTTOM == pytest.approx(P.FLOOR_TOP + P.BOARD_PLINTH) and P.BOARD_TOP == pytest.approx(P.BOARD_BOTTOM + 1.2)
    assert P.PLATFORM_TOP == pytest.approx(P.COVER_TOP) and P.COVER_TOP <= P.CASE_MAX_HEIGHT
    assert P.PLATFORM_UNDERSIDE == pytest.approx(10.5 + P.STACK_RAISE) and P.COVER_UNDERSIDE == pytest.approx(11.5 + P.STACK_RAISE)
    assert P.WALL_TOP == pytest.approx(7.5 + P.STACK_RAISE) and P.OLED_UNDERSIDE == pytest.approx(9.8 + P.STACK_RAISE)
    assert P.PLATFORM_UNDERSIDE - P.WALL_TOP >= P.PLATFORM_VERTICAL_GAP_MIN
    assert P.STACK_RAISE * 10 == pytest.approx(round(P.STACK_RAISE * 10))
    assert P.LEAD_POCKET_DEPTH == pytest.approx(2.6) and P.FLOOR_SKIN_MIN == 0.4


def test_tolerances_and_derived_positions():
    assert (P.FIT_CLEARANCE, P.PLATFORM_GAP_MIN, P.BOARD_WALL_MIN, P.PART_CLEAR_MIN) == (0.4, 1.5, 1.3, 0.5)
    assert P.PLATFORM_FRONT_Z == pytest.approx(P.CONSOLE_Z[0] - P.PLATFORM_GAP_MIN)
    assert P.PLATFORM_SKIRT_END_Z == pytest.approx(P.STUB_Z[0] - P.PLATFORM_GAP_MIN)
    assert P.WALL_OUTER_X[0] - P.PLATFORM_SKIRT_IN_X >= 1.2                      # skirt thickness
    cx, cz = P.BOARD_TAB_CORNER
    assert P.RING_END_Z == pytest.approx(cz - P.BOARD_WALL_MIN)
    assert math.hypot(P.WALL_OUTER_X[1] - cx, cz - P.STUB_Z[1]) >= P.BOARD_WALL_MIN - 1e-9


def test_no_inserts_or_pan_head_params():
    for name in ("LOADCELL_INSERT_D", "LOADCELL_INSERT_DEPTH", "LOADCELL_INSERT_Z", "SCREW_HEAD_D", "SCREW_CB_D", "SCREW_L"):
        assert not hasattr(P, name), name
    assert P.LOADCELL_FREE_HOLE_Z == pytest.approx((26.5, 34.5))
