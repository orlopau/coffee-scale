# Scale v2 case: fit-check model

build123d model of the case for the flat 120 x 120 scale, checked against the KiCad board.

## Setup and run

    uv sync --python 3.12
    uv run python check.py [--pcb PATH] [--out DIR] [--board-json FILE] [--extra-height REF=H]... [--no-exports]
    uv run pytest
    /usr/bin/python3 -m unittest tools/test_export_board.py     # the exporter (needs pcbnew)

The default PCB is `../../schematics/v2/scale-v2.kicad_pcb`. The check reads the last saved
file (the report shows its modification time), never KiCad's unsaved state. It only reads the
PCB; it needs `/usr/bin/python3` with `pcbnew`, `kicad-cli` and `rsvg-convert`.
Exit status is 1 when the check fails (collision, board-to-wall clearance below 1.3 mm, platform or
reference-body clearance, a stake head too close to a part, the cover too close to a stake head, the
as-printed pins too close to the platform, cover or knob, height or board width over its limit, D2 or J2 off their wall holes, a
load cell screw with too little thread engagement or its tip too close to the floor or out of the cell, a through-hole lead
that does not fit its pocket, snap tabs strained over 2.5 %, lead pockets closer than 0.8 mm to each other, a swept snap tab reaching a part) and 2 when the board cannot be modelled (message on stderr), for example when the MountingHole height in
`heights.toml` differs from `STAKE_HEAD_GAP`.

The pytest suite is a set of fast logic tests (under 2 seconds): the pass/fail rules, expected-contact caps,
screw, snap and lead selection, pocket merging and parameter arithmetic, on small synthetic inputs. It does not build
the case. After KiCad edits run `check.py`: it does the geometric checks on the real board.

Options: `--board-json FILE` uses an already exported board instead of running the exporter;
`--extra-height REF=H` overrides a part's height above the board (not allowed for drawn parts, which
take their size from `params.py`); `--no-exports` skips STEP/STL/PNG; `--out DIR` sets the output folder.

The board lies on a plinth (`BOARD_PLINTH`, 1.5 mm, the board outline inset by `FIT_CLEARANCE`) so the through-hole
leads below it need no trimming. Leads (`LEAD_PROTRUSION` in `params.py`, estimates) are checked against CAD-only
pockets in the plinth (pockets closer than `LEAD_POCKET_WEB_MIN` merge into slots), `LEAD_POCKET_DEPTH` (2.6 mm) deep with 0.4 mm of floor left under them. A lead is OK if its
protrusion plus `LEAD_MARGIN` fits; longer leads show up as collisions with the base and in the report's "THT leads"
section, which says which refs to trim and to what length.

## Load cell screws, tolerances

No heat-set inserts: the TAL220F has threaded M3 holes. The fixed end is screwed from below through the base and the
fixed boss straight into the cell, the platform from above into the free end, all with countersunk M3 screws
(ISO 10642, 6 or 8 mm long including the head; `SCREW_LENGTHS`). The printed countersinks are 90 degree cones with
D 7.0 and 3.6 mm clearance holes; the platform heads are recessed `SCREW_RECESS`, the base heads `BASE_SCREW_RECESS`.
The report has one line per pair: length, thread engagement (at least `SCREW_ENGAGE_MIN`), tip clearance.

The printer is old, so `FIT_CLEARANCE` is 0.4, `PLATFORM_GAP_MIN` 1.5, `BOARD_WALL_MIN` 1.3 and `PART_CLEAR_MIN` 0.5.
The upper stack (platform, cover, walls, OLED) is `STACK_RAISE` higher than with the board on the floor; the as-printed
the platform is limited by the board part J1; the as-printed pins do not limit it, they are staked before the platform is fitted (0.5 mm to them is enough). The cover snap hooks are wedges with a 45 degree lead-in ramp and the console wall
top is chamfered over each tab; the hook is 0.8 deep (worst-case catch overlap 0.4) and `COVER_TAB_L` keeps the cantilever strain, measured to the top of the hook (the full-depth part slides down the wall), under `SNAP_STRAIN_MAX`. The report also gives the clearance of the tabs swept inward by the bend while snapping in. The base countersinks have a 0.3 mm relief (`BASE_CSK_RELIEF_*`) for the elephant foot; the head's cone seat above it is unchanged.

## Board fixing (heat staking)

The board lies on the base plinth and is held by printed pins through all four mounting holes
(positions from the board's holes; the holes are NPTH without a pad). Assembly: insert the board, stake all
four pins from above with a soldering iron (a flat or hoof tip with a face of at least 5 mm, or a staking
tip; low temperature, PLA about 200 C), pressing gently until a flat head forms (a conical tip gives a
domed, irregular head); then fit the cover and the platform. The cover has no hold-down posts and does not
touch the board. The printed pin tips are chamfered (`STAKE_PIN_CHAMFER`) so the board threads on easily.

The pin protrusion above the board top is computed per hole (`scale_case/stake.py`: head volume plus the
pin-to-hole annulus, times `STAKE_VOLUME_MARGIN`, plus the chamfer volume, over the pin cross-section,
rounded up to 0.5 mm). `scale_v2.step` and `base.stl` are the printable state: the base as printed with the
long pins and no heads, and the check runs on that state (the long pins against parts, platform, cover and
knob). The formed heads ("stake heads") only exist for measuring and in the two section images
`sec_back.png` and `sec_front_fix.png`, which are titled "after staking". The report's "Board fixing"
section lists the protrusion per hole, the distance from each head to the nearest part (at least
`STAKE_PART_CLEAR` for the iron tip) and the tall parts near each head (information). The head sits on the
solder mask; `STAKE_HEAD_GAP` must equal the MountingHole height in `heights.toml` (checked). The base has
no lip under the platform: the floor follows the ring's outer outline there, and the platform skirt hangs
`PLATFORM_GROUND_GAP` (3 mm) above the table (no feet).

## Outputs (`out/`, git-ignored)

- `report.md`: PASS/FAIL, collisions, expected contacts, clearances, heights, UNKNOWN heights.
  Locations are scale coordinates (x, z, height).
- `board.json`: the exported board (outline, holes, footprints).
- `scale_v2.step`: assembly with named children (case parts, KiCad board, drawn parts, reference bodies).
- `board_kicad.step`: the board from kicad-cli (its missing-model warnings are expected).
- `base.stl`, `cover.stl`, `platform.stl`, `knob.stl`: the printable parts (the base as printed, with the long pins).
- `top.png`, `sec_usb.png` (z 99.5), `sec_console.png` (z 106), `sec_cell.png` (x 60): views.
- `sec_back.png` (through the back pins and heads, z of H1/H2) and `sec_front_fix.png` (through the front
  pins and heads under the cover, z of H3/H4): after staking, heads in yellow.

## Changing things

- A case dimension: edit `scale_case/params.py` (every dimension lives there; estimates are marked).
- A part height above the board: edit `heights.toml` (refs win over patterns). Parts missing
  there use 3.0 mm and are listed as UNKNOWN. Parts with a drawn model (`scale_case/parts3d.py`)
  use its dimensions from `params.py` instead.
- Expected contacts that are not collisions: the `EXPECTED` table in `check.py`.
