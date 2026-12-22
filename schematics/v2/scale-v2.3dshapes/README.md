# 3D models of the parts without a model in KiCad's library

STEP models of the exact LCSC parts, from LCSC/EasyEDA via `easyeda2kicad` 1.0.1 (2026-12-19).
Stored with Git LFS (`*.step` in `.gitattributes`). The footprints reference them as
`${KIPRJMOD}/scale-v2.3dshapes/<file>`, so the project needs nothing outside this folder.

| File | Part | LCSC |
|---|---|---|
| RotaryEncoder_EC11_C470754.step | Alps EC11E15244B2, EC11 encoder with switch, 20 mm shaft (top 24.5 above the board) | C470754 |
| USB_C_HRO_TYPE-C-31-M-12_C165948.step | HRO TYPE-C-31-M-12 | C165948 |
| SW_Push_XKB_TS-1187A_C318884.step | XKB TS-1187A | C318884 |
| Buzzer_MLT-7525_C95299.step | MLT-7525 | C95299 |
| RotaryEncoder_EC11_15mm_shaft.step | EC11 with switch, 15 mm shaft: derived from the C470754 model by `models/v2/tools/shorten_encoder.py` (shaft top 19.5 above the board) | - |

The shaft length of an EC11 is measured from the top of its body (4.5 above the board).
The models are placed relative to EasyEDA's footprint origin; the offset and rotation in each
KiCad footprint align them with KiCad's pads.
