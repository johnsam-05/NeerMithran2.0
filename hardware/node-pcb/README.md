# NeerMithran universal node board (draft v0.1)

One 92 x 75 mm, two-layer board for every unit. Fit only the parts each job needs.
**Draft: not yet ordered, built or tested.**

| Unit | Fit |
|---|---|
| All | Nano, E220, R1-R6, C1, C2 |
| Soil node | + D1, J1, J2, C3, J3, R7, J7, R8, R9 |
| Water node | + D1, J1, J4, J5, R10-R12, JP1 |
| Gateway receiver | nothing more; powered and read over the Nano's USB |

Open `node-pcb.kicad_pro` in KiCad 10. The relay module, solar charger and
12 V to 5 V converter are separate boards joined by cable: no 12 V on this board.

New pins the firmware does not use yet: D11 and D12 (valves 1 and 2), D2 (radio
AUX), A6 (battery level, half the real voltage), A4/A5 (I2C).

## Before ordering
- Print the board at 1:1 and lay the real Nano, E220 and connectors on it. The
  E220 outline comes from the manual of the E22-900T22D, its sister module.
- Test the same circuit on perfboard first.

## Rebuild
`tools/design.py` holds the parts, connections and positions. `make_schematic.py`
and `make_board.py` (run with KiCad's `python.exe`) overwrite the `.kicad_sch`
and `.kicad_pcb`, so hand edits made in KiCad are lost if they are run again.
