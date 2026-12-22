# NeerMithran universal node board (draft v0.3)

One 88 x 100 mm, two-layer board for every unit. Fit only the parts each job needs.
**Draft: not yet ordered, built or tested.**

| Unit | Fit |
|---|---|
| All | Nano, E220, R1-R6, C1, C2 |
| Soil node | + J2, C3, J3, R7, and the solar set: J8, D3, U3, J7, SW1, U4, D2, R8, R9, C4 |
| Water node | + J1, D1, J4, J5, R10-R12, JP1 |
| Gateway receiver | nothing more; powered and read over the Nano's USB |

Open `node-pcb.kicad_pro` in KiCad 10. The relay module is a separate board
joined by cable. The water node runs from one 5 V 2 A adapter: no 12 V anywhere.
Its two pumps use the RELAYS plug pins PUMP (D8, pump 1) and V1 (D11, pump 2). The
new relay module switches on LOW, so fit the JP1 jumper on the +5V side.

## Solar and battery path

panel -> D3 -> TP4056 charger -> battery plug (J7) -> POWER jumper -> MT3608 booster -> D2 -> 5 V

- Panel in hand: Greenlight Planet SK-303, 5.8 V, 567 mA, 3.3 W, 7 V open circuit.
  Its voltage suits the charger. The TP4056 allows 8 V at most, so **never connect a 9 V or 12 V panel**.
- The TP4056 module must be the six-pad type **with protection** (IN+ IN- B+ B- OUT+ OUT-).
- Set the MT3608 to 5.2 V with a multimeter **before** fitting the POWER jumper.
  Some of these boosters arrive set much higher, which would destroy the Nano and radio.
- The battery sits off the board on plug J7: one 18650 cell, or several in **parallel**
  (4.2 V full). **Never in series:** 8.4 V destroys the charger, and the 5.8 V panel
  could not charge it. Two in parallel store the same energy as two in series.
- Parallel cells must be the same model and age, and at the same voltage (within
  about 0.05 V) when they are first joined.
- The charger has no reverse-battery protection: check J7's + and - with a multimeter
  before plugging in. Ready-made leads are sometimes wired the other way round.
- The charger module normally asks for 1 A, more than this panel gives (0.57 A).
  If charging keeps starting and stopping in the sun test, change its current-setting
  resistor (RPROG, usually 1.2k) to 2.4k, about 0.5 A.
- The module does not watch the cell's temperature: keep the box shaded and ventilated,
  and the cell away from the charger.
- B- is not ground. The protection circuit sits between them.

New pins the firmware does not use yet: D11 and D12 (valves 1 and 2), D2 (radio
AUX), A6 (battery level, half the real voltage), A4/A5 (I2C).

## Before ordering

The hole positions of these parts are **provisional**. Measure the real ones, correct
`tools/make_board.py` and `tools/design.py`, then check a 1:1 paper print:

- TP4056 and MT3608 modules: no maker's drawing was found, and sellers' sizes differ.
- E220: outline taken from the manual of its sister module, the E22-900T22D.

**Also match every pad to the label printed on the real module**, with the module the
same way up as it will be fitted. Which side is + is a guess for the TP4056 and
MT3608; a swapped or mirrored module would reverse or short the cell.

Test the same circuit on perfboard first, including charging in real sun.

## Rebuild

`tools/design.py` holds the parts, connections and positions. `make_board.py`
(run first) and `make_schematic.py`, run with KiCad's `python.exe`, overwrite the
`.kicad_pcb` and `.kicad_sch`, so hand edits made in KiCad are lost if they are run again.
