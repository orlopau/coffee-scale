"""Every dimension of the v2 case model, in mm (scale coordinates, see board.py)."""
import math

# Scale and board
SCALE_SIZE = 120.0
CORNER_R = 15.0            # scale outline corner radius
OFFSET = 50.0              # KiCad sheet origin -> scale origin

# Fits
FIT_CLEARANCE = 0.4        # printed fits (old, inaccurate printer)
BOARD_WALL_MIN = 1.3
PLATFORM_GAP_MIN = 1.5     # platform to anything except its boss
PART_CLEAR_MIN = 0.5       # minimum clearance of the as-printed pins to platform, cover and knob (no load margin: staked before they are fitted), and of the cover to a stake head

# Heights above the base underside
FLOOR_TOP = 1.5
BOARD_PLINTH = 1.5         # raised floor under the board: room under it for the THT leads
BOARD_BOTTOM = FLOOR_TOP + BOARD_PLINTH   # 3.0; the board lies on the plinth
BOARD_TOP = BOARD_BOTTOM + 1.2            # 4.2
# The whole upper stack (platform, cover, console walls, ring walls, OLED) sits STACK_RAISE higher than
# it did with the board on the floor (platform underside 10.5, cover underside 11.5, WALL_TOP 7.5,
# OLED_UNDERSIDE 9.8). Smallest multiple of 0.1 for which every check passes. It is limited by J1 (the tallest
# part under the platform, top at BOARD_TOP + 6.0 = 10.2), which must stay PLATFORM_GAP_MIN below the platform;
# one step less fails that gap. The as-printed stake pins do not limit it: they are staked before the platform
# and cover are fitted, so they only need PART_CLEAR_MIN to them. The body height COVER_TOP stays under
# CASE_MAX_HEIGHT.
STACK_RAISE = 1.2
PLATFORM_UNDERSIDE = 10.5 + STACK_RAISE
COVER_UNDERSIDE = 11.5 + STACK_RAISE
CASE_MAX_HEIGHT = 15.0     # the knob is reported but not counted

# Base walls under the platform
WALL_OUTER_X = (3.0, 117.0)
WALL_OUTER_BACK_Z = 3.0
WALL_OUTER_CORNER_R = 12.0
WALL_INNER_X = (5.0, 115.0)
WALL_INNER_BACK_Z = 5.0
WALL_INNER_CORNER_R = 10.0
# The ring ends short of the console so it keeps BOARD_WALL_MIN from the board's right tab corner
# (board.json outline, pinned by a test). A stub joins it to the console side wall and closes the slot;
# the stub's top corner at x = WALL_OUTER_X[1] also keeps BOARD_WALL_MIN (diagonal) from the corner.
BOARD_TAB_CORNER = (116.5, 94.0)
RING_END_Z = BOARD_TAB_CORNER[1] - BOARD_WALL_MIN                       # 92.7
STUB_Z = (92.0, math.floor((BOARD_TAB_CORNER[1] - math.sqrt(
    BOARD_WALL_MIN ** 2 - (WALL_OUTER_X[1] - BOARD_TAB_CORNER[0]) ** 2)) * 10 + 1e-9) / 10)   # (92.0, 92.8)

# Console
CONSOLE_Z = (93.5, 120.0)
CONSOLE_OUTER_X = (0.0, SCALE_SIZE)      # console outer faces (the left and right walls; the front wall's is CONSOLE_Z[1])
CONSOLE_INNER_X = (2.0, 118.0)
CONSOLE_INNER_FRONT_Z = 118.0
CONSOLE_INNER_CORNER_R = 13.0

# Base walls: height above the base underside
WALL_TOP = 7.5 + STACK_RAISE             # under the platform (leaves 3.0 = PLATFORM_VERTICAL_GAP_MIN + 1.5)
CONSOLE_WALL_TOP = COVER_UNDERSIDE

# Board fixing: printed pins from the floor through every mounting hole (D = hole D - 2 x FIT_CLEARANCE),
# heat-staked from above into rivet heads after the board is in (see scale_case/stake.py).
# The as-printed pin top is BOARD_TOP + stake_protrusion(hole D); the staked state is a flat head.
STAKE_HEAD_D = 5.0                       # estimate; formed head diameter
STAKE_HEAD_H = 1.0                       # estimate; formed head height
STAKE_VOLUME_MARGIN = 1.15               # extra pin material over the head + hole annulus volume (flash, voids)
STAKE_PROTRUSION_STEP = 0.5              # the protrusion is rounded UP to a multiple of this
STAKE_PART_CLEAR = 1.0                   # room for the iron tip: from a head's edge to any part body
STAKE_HEAD_GAP = 0.05                    # head underside above BOARD_TOP. The holes are NPTH without a pad: the head sits on the
                                         # solder mask, and the only body it touches is the 0.05 mm courtyard prism of the MountingHole
                                         # footprint (heights.toml "MountingHole*"); check.py asserts both values match
STAKE_PIN_CHAMFER = 0.3                  # 45 degree chamfer on the printed pin tips, so the board threads on easily
STAKE_TALL_MIN = 2.0                     # parts taller than this (above the board top) are listed near each head
STAKE_TOOL_RADIUS = 4.0                  # ... when closer than this to the head edge (the iron body above the head)


# Load cell TAL220F
LOADCELL_SIZE = (9.3, 45.0, 6.0)         # x, z, y
LOADCELL_X = (55.35, 64.65)
LOADCELL_Z = (23.75, 68.75)
LOADCELL_FIXED_BOSS_Z = (55.25, 68.75)
LOADCELL_PLATFORM_BOSS_Z = (23.75, 37.25)
LOADCELL_Y0 = 3.0                        # estimate; cell bottom = fixed boss top (free end 1.5 above the floor)
LOADCELL_FIXED_HOLE_Z = (58.0, 66.0)     # estimate; the cell's threaded M3 holes at the fixed end, centres at x 60
# estimate; the free-end holes mirror the fixed-end ones about the cell's middle: z 26.5 and 34.5
LOADCELL_FREE_HOLE_Z = tuple(LOADCELL_Z[0] + LOADCELL_Z[1] - z for z in reversed(LOADCELL_FIXED_HOLE_Z))

# Battery LP503562
BATTERY_SIZE = (35.0, 62.0, 5.0)         # x, z, y (thickness)
# Nominal x 78.7..114, z 6..68.3 puts the back-right corner 2.7 into the R10 wall
# corner. Shifted 5.8 toward -x so it clears the corner by 0.55 (centre (105, 15), r 9.45).
BATTERY_X = (72.9, 107.9)
BATTERY_Z = (6.0, 68.3)
BATTERY_RIB = (1.5, 15.0, 2.5)           # locating ribs: thickness, length, height above the floor

# OLED module and holder (estimate: not measured)
OLED_X = (37.0, 80.9)                    # estimate
OLED_Z = (94.7, 118.0)                   # estimate
OLED_UNDERSIDE = 9.8 + STACK_RAISE       # estimate (9.8 before the stack was raised); the display keeps its depth under the window
OLED_PILLAR_X = (37.0, 42.0)             # estimate
OLED_PILLAR_Z = ((112.9, 115.9), (96.9, 99.9))  # estimate
OLED_BLOCK_X = (74.2, 80.9)              # estimate
OLED_BLOCK_Z = (96.0, 118.0)             # estimate
OLED_PIN_D = 1.6
OLED_PIN_H = 1.2
OLED_PIN_X = 77.0                        # estimate
OLED_PIN_Z = (98.9, 113.9)               # estimate
OLED_THICKNESS = 1.5                     # estimate
OLED_WINDOW = (37.6, 18.9)               # estimate

# Knob
KNOB_D = 20.0
SW3_BODY_H = 6.5
SW3_SHAFT_D = 6.0
ENCODER_SHAFT_L = 15.0                   # shaft length above the board top; LCSC C470754 has 20

# Drawn parts (no KiCad 3D model); all heights above the board top
J2_SHELL = (8.94, 7.3, 3.26)             # along z, along the mouth axis (x), height
J2_MOUTH_LOCAL_Y = 3.65                  # mouth face offset from the origin, local y
SW3_BODY = (13.4, 12.4, SW3_BODY_H)      # local x, local y; (13.4 along scale z), height
SW3_SHAFT_LOCAL = (7.5, 2.5)             # shaft centre from pin A, in the footprint's frame
SW3_BUSHING_D = 7.0
SW3_BUSHING_H = 5.0                      # above the body
SW1_BODY = (5.1, 5.1, 1.5)               # estimate; TS-1187A
SW1_CAP_D = 2.5
SW1_CAP_H = 0.3
J1_BODY = (7.95, 9.0, 6.0)               # estimate; width along x, depth along z, height. Opening faces -z (MP side)
U5_BODY = (18.0, 25.5, 3.1)             # estimate; ESP32-S3-WROOM-1 local x, local y (F.Fab 25.5 along x at rot 90), height; no antenna keep-out
BZ1_BODY = (7.5, 7.5, 2.5)               # estimate; MLT-7525
WIRE_STUB_H = 4.0                        # estimate; the soldered wire can bend
WIRE_STUB_D = {"J3": 1.0, "J4": 1.0, "J5": 2.3, "J6": 2.3}

# Holes in the walls
USB_HOLE = (9.6, 3.8)                    # width along z, height
# The LED hole is centred on D2 (x from the board), starts at the board top, FIT_CLEARANCE is
# not added: the hole is the visible window.
LED_HOLE_SIZE = (3.0, 2.4)               # width along x, height above the board top
LED_REF = "D2"

# Cover (console lid): sits on the console walls, held by printed snap tabs
COVER_T = 1.6
COVER_TOP = COVER_UNDERSIDE + COVER_T
# (wall, position along it: z on the left wall, x on the front wall). Nothing on the right
# wall, which holds the USB-C hole.
COVER_TABS = (("left", 100.0), ("front", 28.0), ("front", 90.0))
COVER_TAB_W = 4.0                        # along the wall
COVER_TAB_T = 0.8                        # thickness, FIT_CLEARANCE off the wall
SNAP_STRAIN_MAX = 2.5                    # % ; strain = 1.5 * tab thickness * hook depth / L_eff^2, L_eff = COVER_TAB_L - ramp height
# COVER_HOOK is 0.8: the pocket slack along the wall (FIT_CLEARANCE) can shift the cover until a hook on the perpendicular
# wall overlaps its pocket by only COVER_HOOK - FIT_CLEARANCE = 0.4 (at least 0.3 is required).
COVER_HOOK = 0.8                         # catch depth into the wall pocket
COVER_HOOK_FULL_H = 0.5                  # the top of the hook keeps full depth (horizontal catch face)
COVER_HOOK_H = COVER_HOOK_FULL_H + COVER_HOOK   # 1.3 at the tab bottom: below the full part a 45 degree lead-in ramp of height COVER_HOOK
COVER_CHAMFER = COVER_HOOK               # 45 degree chamfer on the console wall's inner top edge over each tab (as deep as the ramp)
COVER_CATCH_OVERLAP_MIN = 0.3
# Once the ramp has passed the wall face, the full-depth part of the hook slides down the straight wall and the tab is
# forced to the full COVER_HOOK deflection with contact at its top edge: L_eff = COVER_TAB_L - COVER_HOOK_H.
# Smallest multiple of 0.1 with strain <= SNAP_STRAIN_MAX: L_eff >= sqrt(1.5 * 0.8 * 0.8 / 0.025) = 6.20, so L = 7.5
# (7.4 gives 2.6 %). The cover prints top-down, so the tab bends across the layer lines: keep the margin.
# The tabs and wall pockets reach down to COVER_UNDERSIDE - 7.5 and collide with nothing; the tab swept inward by
# COVER_HOOK + FIT_CLEARANCE (the bend while snapping in) reaches no part either (check.py).
COVER_TAB_L = 7.5                        # hang below the cover underside
CONSOLE_WALL_MIN = 0.8                   # console wall left behind a hook pocket (pocket depth = COVER_HOOK + FIT_CLEARANCE)

# Platform
PLATFORM_T = 2.6                         # estimate; top flush with the cover top
PLATFORM_TOP = PLATFORM_UNDERSIDE + PLATFORM_T
PLATFORM_FRONT_Z = CONSOLE_Z[0] - PLATFORM_GAP_MIN         # 92.0, keeps PLATFORM_GAP_MIN from the console
PLATFORM_SKIRT_END_Z = STUB_Z[0] - PLATFORM_GAP_MIN        # 90.5, keeps PLATFORM_GAP_MIN from the junction stubs
PLATFORM_VERTICAL_GAP_MIN = 1.5          # platform underside above the wall top (it drops under load)
PLATFORM_GROUND_GAP = 3.0                # skirt bottom above the base underside: gap to the table without feet (feet make it larger)
PLATFORM_SKIRT_IN_X = WALL_OUTER_X[0] - PLATFORM_GAP_MIN   # skirt inner face, PLATFORM_GAP_MIN outside the ring (skirt 1.5 thick)
PLATFORM_SKIRT_IN_R = WALL_OUTER_CORNER_R + PLATFORM_GAP_MIN

# Load cell screws: countersunk M3 (ISO 10642), no inserts: the TAL220F has threaded M3 holes.
# Fixed end: 2 screws from the base underside through base and fixed boss into the cell.
# Free end: 2 screws from the platform top through slab and boss into the cell.
# The screw length includes the head.
SCREW_D = 3.0
SCREW_CLEAR_D = 3.6                      # clearance hole through base, slab and bosses (old printer)
CSK_HEAD_D = 6.72                        # ISO 10642 M3 head diameter (max), 90 degree cone
CSK_HEAD_H = 1.86                        # (CSK_HEAD_D - SCREW_D) / 2 for the 90 degree cone
CSK_D = 7.0                              # countersink cone top diameter in the printed part (0.14 mm radial play on the head)
CSK_PLAY = (CSK_D - CSK_HEAD_D) / 2      # head top sits this far below the cone's top (same cone angle)
BASE_CSK_RELIEF_H = 0.3                  # base countersink: relief for the elephant foot over the first 0.3 mm above the underside ...
BASE_CSK_RELIEF_D = CSK_D + 0.6          # ... of this diameter (the head's cone seat above it stays)
LEAD_POCKET_WEB_MIN = 0.8                # pockets closer than this to each other merge into one slot
SCREW_LENGTHS = (6, 8)                   # on hand
SCREW_ENGAGE_MIN = 3.5                   # thread length inside the cell (0.5 pitch: 7 turns); ISO 10642 length tolerance about +-0.3 plus the tip chamfer
SCREW_TIP_FLOOR_MIN = 0.5                # platform screw tip above the floor top (a screw touching the floor would short the weighing)
SCREW_TIP_CELL_MARGIN = 0.5              # base screw tip below the cell top (the tip must not poke out of the cell)
# Platform pair: head top at PLATFORM_TOP - SCREW_RECESS, so the tip is at PLATFORM_TOP - SCREW_RECESS - L and the
# engagement is cell top (9.0) - tip. Length 6 would need a recess of 2.8 (more than SCREW_RECESS_MAX); length 8
# needs 0.8 for an engagement of 3.5 (that limits SCREW_RECESS; it rises 0.1 with every 0.1 of STACK_RAISE) and
# its tip is then 4.0 above the floor top (minimum SCREW_TIP_FLOOR_MIN).
PLATFORM_SCREW_L = 8
SCREW_RECESS = 0.8                       # head top below PLATFORM_TOP; smallest multiple of 0.1 with engagement >= SCREW_ENGAGE_MIN
SCREW_RECESS_MAX = 1.0
# Base pair: head top (wide end) BASE_SCREW_RECESS above the base underside. The longest length whose tip stays
# SCREW_TIP_CELL_MARGIN below the cell top (9.0): 8 gives a tip at 8.2 (0.8 below the cell top, engagement 5.2).
BASE_SCREW_L = 8
BASE_SCREW_RECESS = 0.2                  # the allowed maximum: heads never stand proud of the bed side, which also takes up elephant foot
BASE_SCREW_RECESS_MAX = 0.2

# Knob (the shaft top is BOARD_TOP + ENCODER_SHAFT_L)
KNOB_GAP = 0.5                           # knob bottom above the cover top
KNOB_TOP_OVER_SHAFT = 0.5                # knob top above the shaft top

# Through-hole leads below the board (the board lies on the plinth)
FLOOR_SKIN_MIN = 0.4                     # floor left under a relief pocket (the base bottom stays closed)
LEAD_POCKET_DEPTH = BOARD_BOTTOM - FLOOR_SKIN_MIN   # 2.6, from the board bottom (plinth top) down
LEAD_MARGIN = 0.3                        # a lead is OK if its protrusion + LEAD_MARGIN fits the pocket depth
THT_MIN_DRILL = 0.5                      # smaller plated holes (thermal vias) have no lead
LEAD_D_MIN = 0.8                         # lead body diameter is the drill, at least this
LEAD_PROTRUSION_DEFAULT = 1.5            # estimate; lead length below the board
LEAD_PROTRUSION = {                      # estimates, per ref
    "SW3": 2.3,                          # estimate; EC11 pins
    "J4": 1.8,                           # estimate; 1x04 pin header
    "J2": 1.0,                           # estimate; USB-C shell legs
    "J3": 0.5,                           # estimate; solder blob, wire trimmed
    "J5": 0.5,                           # estimate
    "J6": 0.5,                           # estimate
}
BOARD_WIDTH_MAX = 100.0                  # the PCB's x extent (fab limit)

# Part height table
UNKNOWN_HEIGHT = 3.0

# Fit check (check.py)
COLLISION_MIN_VOLUME = 0.01              # mm^3; larger overlaps are collisions
TOUCH = 0.01                             # mm; closer than this is a contact
LED_ALIGN_MAX = 0.5                      # D2 off the LED hole centre (mm)
USB_ALIGN_MAX = 0.5                      # J2 off the USB hole centre, in z and in height (mm)
FLUSH_MAX_H = 0.1                        # bottom-side parts up to this height sit flush on the plinth
# Largest overlap (mm^3) an expected contact may have before it counts as a collision
CAP_TOUCH = 0.01
CAP_SCREW_THREAD = 2 * math.pi * (SCREW_D / 2) ** 2 * LOADCELL_SIZE[2]   # one pair in the cell's threaded holes (not modelled in the reference body). A shank through the whole cell overlaps exactly this much, so the cap cannot be exceeded; the tip rules (SCREW_TIP_*) are what catch a pair sunk too deep
CAP_PINS = 0.5                           # staked pin tops in the mounting-hole boxes (0.226 today)
CAP_OLED = 6.0                           # OLED module on the holder pins (4.83 today)
CAP_FLUSH = 0.4                          # flush pads on the plinth (0.243 today)

# Views (export.py)
VIEW_DIST = 500.0                        # camera distance of the top view
VIEW_SCALE = 7.0                         # pixels per mm
VIEW_MARGIN = 4.0                        # mm
VIEW_LINE_W = 0.5                        # top view line weight, mm
SECTION_LINE_W = 0.35                    # section outline weight, mm
SECTION_EPS = 0.005                      # half thickness of the slab that makes the cut face
