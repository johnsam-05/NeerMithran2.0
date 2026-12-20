"""Write node-pcb.kicad_sch (and the E220 symbol) from design.py."""
import math, os, re, sys, uuid
from pathlib import Path
import design as D

HERE = Path(__file__).resolve().parent.parent
KICAD = Path(os.environ["LOCALAPPDATA"]) / "Programs/KiCad/10.0/share/kicad/symbols"
NAME = "node-pcb"
NS = uuid.UUID("6f3d2c1e-8a51-4a0e-9d2b-0c5e6a7b8c9d")
uid = lambda *k: str(uuid.uuid5(NS, "/".join(map(str, k))))
ROOT = uid("root")
U = 2.54

E220_SYM = '''(symbol "E220-900T22D"
 (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)
 (property "Reference" "U" (at 0 12.7 0) (effects (font (size 1.27 1.27))))
 (property "Value" "E220-900T22D" (at 0 -12.7 0) (effects (font (size 1.27 1.27))))
 (property "Footprint" "neermithran:E220-900T22D" (at 0 0 0) (hide yes) (effects (font (size 1.27 1.27))))
 (property "Datasheet" "https://www.cdebyte.com/products/E220-900T22D" (at 0 0 0) (hide yes) (effects (font (size 1.27 1.27))))
 (property "Description" "Ebyte E220-900T22D LoRa UART module, 868/915 MHz, 22 dBm, SMA" (at 0 0 0) (hide yes) (effects (font (size 1.27 1.27))))
 (symbol "E220-900T22D_0_1" (rectangle (start -7.62 10.16) (end 7.62 -10.16) (stroke (width 0.254) (type default)) (fill (type background))))
 (symbol "E220-900T22D_1_1"
%s))''' % "\n".join(
    f'  (pin {t} line (at -10.16 {7.62 - i * 2.54:g} 0) (length 2.54) (name "{n}" (effects (font (size 1.27 1.27)))) (number "{i + 1}" (effects (font (size 1.27 1.27)))))'
    for i, (n, t) in enumerate([("M0", "input"), ("M1", "input"), ("RXD", "input"), ("TXD", "output"),
                                ("AUX", "output"), ("VCC", "power_in"), ("GND", "power_in")]))


def module(name, desc, left, right):
    """A plain box symbol; left and right are lists of (pin name, number)."""
    n = max(len(left), len(right)); h = n * 2.54
    pin = lambda nm, no, x, i, a: (f'  (pin passive line (at {x} {h - 2.54 - i * 5.08 + (n - 2) * 1.27 * 0:g} {a}) (length 2.54) (name "{nm}" '
                                   f'(effects (font (size 1.27 1.27)))) (number "{no}" (effects (font (size 1.27 1.27)))))')
    pins = [pin(a, b, -12.7, i, 0) for i, (a, b) in enumerate(left)] + [pin(a, b, 12.7, i, 180) for i, (a, b) in enumerate(right)]
    txt = lambda k, v, hide="": f' (property "{k}" "{v}" (at 0 0 0) {hide} (effects (font (size 1.27 1.27))))'
    return (f'(symbol "{name}" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n' + "\n".join(
        [txt("Reference", "U"), txt("Value", name), txt("Footprint", "", "(hide yes)"), txt("Datasheet", "", "(hide yes)"), txt("Description", desc, "(hide yes)")]) +
        f'\n (symbol "{name}_0_1" (rectangle (start -10.16 {h:g}) (end 10.16 {-h:g}) (stroke (width 0.254) (type default)) (fill (type background))))\n'
        f' (symbol "{name}_1_1"\n' + "\n".join(pins) + "))")


OWN = {"E220-900T22D": E220_SYM,
       "TP4056_Module": module("TP4056_Module", "TP4056 lithium charger module with cell protection, 8 V input limit",
                               [("IN+", 1), ("IN-", 2)], [("B+", 3), ("B-", 4), ("OUT+", 5), ("OUT-", 6)]),
       "MT3608_Module": module("MT3608_Module", "MT3608 adjustable booster module, set to 5.2 V",
                               [("VIN+", 1), ("VIN-", 2)], [("VOUT+", 3), ("VOUT-", 4)])}


def block(text, start):
    depth, quoted, j = 0, False, start
    while True:
        c = text[j]
        if c == '"' and text[j - 1] != "\\":
            quoted = not quoted
        if not quoted:
            depth += (c == "(") - (c == ")")
        j += 1
        if depth == 0:
            return text[start:j]


def symbol(lib_id):
    lib, name = lib_id.split(":")
    if lib == "neermithran":
        s = OWN[name]
    else:
        text = (KICAD / f"{lib}.kicad_sym").read_text(encoding="utf-8")
        s = block(text, text.index(f'(symbol "{name}"'))
        base = re.search(r'\(extends "([^"]+)"\)', s)
        if base:
            s = block(text, text.index(f'(symbol "{base[1]}"')).replace(base[1], name)
    pins = {}
    for m in re.finditer(r"\(pin \w+ \w+", s):
        p = block(s, m.start())
        x, y, a = map(float, re.search(r"\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)", p).groups())
        pins[re.search(r'\(number "([^"]+)"', p)[1]] = (x, y, a)
    return s.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1), pins


FONT = "(effects (font (size 1.27 1.27)){})"
out, used = [], {}


def prop(key, value, x, y, a=0, hide=False, just=""):
    h = " (hide yes)" if hide else ""
    j = f" (justify {just})" if just else ""
    return f'  (property "{key}" "{value}" (at {x:g} {y:g} {a:g}){h} {FONT.format(j)})'


def place(lib_id, ref, value, x, y, rot=0, footprint="", ref_at=None, val_at=None, hide_ref=False, hide_val=False, bom="yes"):
    if lib_id not in used:
        used[lib_id] = symbol(lib_id)
    pins = used[lib_id][1]
    rx, ry = ref_at or (0, -5.08)
    vx, vy = val_at or (0, 5.08)
    # text inside a rotated symbol is stored relative to the symbol's angle
    ta = 90 if rot in (90, 270) else 0
    body = [f'(symbol (lib_id "{lib_id}") (at {x:g} {y:g} {rot}) (unit 1) (exclude_from_sim no) (in_bom {bom}) (on_board yes) (dnp no) (uuid "{uid("sym", ref)}")',
            prop("Reference", ref, x + rx, y + ry, ta, hide_ref), prop("Value", value, x + vx, y + vy, ta, hide_val),
            prop("Footprint", footprint, x, y, 0, True), prop("Datasheet", "", x, y, 0, True), prop("Description", "", x, y, 0, True)]
    body += [f'  (pin "{n}" (uuid "{uid("pin", ref, n)}"))' for n in pins]
    body.append(f'  (instances (project "{NAME}" (path "/{ROOT}" (reference "{ref}") (unit 1)))))')
    out.append("\n".join(body))
    a, res = math.radians(rot), {}
    for n, (px, py, pa) in pins.items():
        sx, sy = px, -py
        res[n] = (round(x + sx * math.cos(a) + sy * math.sin(a), 2), round(y - sx * math.sin(a) + sy * math.cos(a), 2),
                  int(pa + rot + 180) % 360)  # direction pointing away from the body
    return res


def wire(x1, y1, x2, y2):
    out.append(f'(wire (pts (xy {x1:g} {y1:g}) (xy {x2:g} {y2:g})) (stroke (width 0) (type default)) (uuid "{uid("w", x1, y1, x2, y2)}"))')


pwr = 0


def attach(net, x, y, d, length=U, hide=False):
    """A short wire from a pin, ending in a power symbol or a net label."""
    global pwr
    dx, dy = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[d]
    ex, ey = x + dx * length, y + dy * length
    wire(x, y, ex, ey)
    if net in ("GND", "+5V"):
        pwr += 1
        rot = (d - 270) % 360 if net == "GND" else (d - 90) % 360
        off = 5.08 if net == "+5V" else 5.08
        if dx:
            off = 6.35
        place(f"power:{net}", f"#PWR{pwr:02d}", net, ex, ey, rot, val_at=(dx * off, dy * off), hide_ref=True, hide_val=hide)
    else:
        j = "left bottom" if d in (0, 90) else "right bottom"
        out.append(f'(label "{net}" (at {ex:g} {ey:g} {d}) {FONT.format(f" (justify {j})")} (uuid "{uid("l", net, ex, ey)}"))')


def part(ref, gx, gy, rot=0, **kw):
    sym, value, fp, nets, _ = D.PARTS[ref]
    pins = place(sym, ref, value, gx * U, gy * U, rot, fp, **kw)
    for n, (x, y, d) in pins.items():
        if n in nets:
            far = sym.startswith("Connector") and nets[n] in ("GND", "+5V")  # keep clear of the labels
            attach(nets[n], x, y, d, 6 * U if far else U, hide=(ref, n) == ("U1", "4"))
        else:
            out.append(f'(no_connect (at {x:g} {y:g}) (uuid "{uid("nc", ref, n)}"))')


def frame(title, x1, y1, x2, y2, note=""):
    out.append(f'(rectangle (start {x1*U:g} {y1*U:g}) (end {x2*U:g} {y2*U:g}) (stroke (width 0.2) (type dash) (color 27 115 133 1)) (fill (type none)) (uuid "{uid("r", title)}"))')
    out.append(f'(text "{title}" (exclude_from_sim no) (at {x1*U+2:g} {y1*U+4:g} 0) (effects (font (size 2.4 2.4) (thickness 0.4) (bold yes) (color 16 48 43 1)) (justify left)) (uuid "{uid("t", title)}"))')
    if note:
        out.append(f'(text "{note}" (exclude_from_sim no) (at {x1*U+2:g} {y2*U-2:g} 0) (effects (font (size 1.5 1.5) (color 90 105 100 1)) (justify left bottom)) (uuid "{uid("n", title)}"))')


def flag(net, gx, gy):
    place("power:PWR_FLAG", f"#FLG{net}", "PWR_FLAG", gx * U, gy * U, 0, val_at=(0, -5.08), hide_ref=True)
    attach(net, gx * U, gy * U, 270)


res = dict(ref_at=(0, -2.54), val_at=(0, 2.54))          # flat resistor text
conn = lambda n: dict(ref_at=(0, -5.08 - 1.27 * (n > 3)), val_at=(0, 5.08 + 2.54 * (n > 3)))

frame("1  POWER INPUT", 5, 5, 51, 27, "5 V from a 12 V to 5 V converter (water node).\\nD1 blocks reversed power and USB back-feed.")
part("J1", 13, 14, 180, ref_at=(0, -5.08), val_at=(0, 5.08))
part("D1", 29, 13, 180, ref_at=(0, -3.81), val_at=(0, 3.81))
part("C1", 42, 14, 0, ref_at=(6.35, -1.27), val_at=(8.89, 1.27))
flag("VIN_5V", 27, 19); flag("GND", 33, 19)

frame("2  CONTROLLER", 54, 5, 99, 45, "Pins match firmware/node/config.h. Plug-in socket, so a faulty Nano can be swapped.")
part("U1", 76, 25, 0, ref_at=(-12.7, -29.21), val_at=(15.24, -29.21))

frame("3  LORA RADIO", 5, 30, 51, 63, "1k + 2k dividers drop 5 V to 3.3 V for the radio.\\nThey also hold M0 and M1 low, so a loose wire cannot change the mode.")
part("U2", 44, 43, 0, ref_at=(0, -12.7), val_at=(0, 12.7))
for i, (a, b) in enumerate([("R3", "R4"), ("R5", "R6"), ("R1", "R2")]):
    part(a, 12, 38 + i * 5, 90, **res); part(b, 26, 38 + i * 5, 90, **res)
part("C2", 44, 55, 0, ref_at=(5.08, -1.27), val_at=(6.35, 1.27))

frame("4  SENSORS", 102, 5, 160, 45, "Tank: use a waterproof JSN-SR04T in the field. I2C is spare for a BMP280 or a DS3231 clock.")
part("J2", 119, 12, 0, **conn(3)); part("C3", 142, 13, 0, ref_at=(5.08, -1.27), val_at=(6.35, 1.27))
part("J3", 119, 20, 0, **conn(3)); part("R7", 141, 21, 90, **res)
part("J4", 119, 28, 0, **conn(4)); part("J6", 119, 37, 0, **conn(4))

frame("5  BATTERY LEVEL", 102, 48, 160, 66, "Halves the battery voltage for analog pin A6. C4 keeps the reading steady.")
part("R8", 118, 56, 90, **res); part("R9", 135, 56, 90, **res); part("C4", 149, 56, 0, ref_at=(5.08, -1.27), val_at=(6.35, 1.27))

frame("6  PUMP AND VALVE RELAYS", 54, 48, 99, 80, "JP1 sets the idle level: 1-2 for relay boards that switch on LOW,\\n2-3 for boards that switch on HIGH.")
part("J5", 89, 56, 0, ref_at=(0, -7.62), val_at=(0, 8.89))
for i, r in enumerate(["R10", "R11", "R12"]):
    part(r, 67, 55 + i * 4, 90, **res)
part("JP1", 89, 70, 0, **conn(3))

frame("8  SOLAR, CHARGER AND BATTERY", 5, 83, 112, 112, "Panel: 5.8 V, 567 mA, 7 V open circuit (the TP4056 limit is 8 V). Set the MT3608 to 5.2 V BEFORE fitting the power jumper.\\nBattery: one cell, or cells in PARALLEL (4.2 V full). Never in series. B- is not GND: the charger's protection sits between them.")
part("J8", 13, 94, 180, ref_at=(0, -5.08), val_at=(0, 5.08))
part("D3", 27, 94, 180, ref_at=(0, -3.81), val_at=(0, 3.81))
part("U3", 45, 94, 0, ref_at=(0, -12.7), val_at=(0, 12.7))
part("J7", 64, 94, 0, ref_at=(0, -3.81), val_at=(0, 6.35))
part("SW1", 79, 89, 0, ref_at=(0, -3.81), val_at=(0, 6.35))
part("U4", 79, 100, 0, ref_at=(0, -7.62), val_at=(0, 7.62))
part("D2", 99, 99, 180, ref_at=(0, -3.81), val_at=(0, 3.81))

frame("7  MOUNTING", 5, 66, 51, 80, "M3 screws")
for i, h in enumerate(D.HOLES):
    place("Mechanical:MountingHole", h, "M3", (12 + i * 10) * U, 73 * U, 0, "MountingHole:MountingHole_3.2mm_M3", bom="no")

libs = "\n".join(s for s, _ in used.values())
sch = f'''(kicad_sch (version 20250610) (generator "eeschema") (generator_version "9.99") (uuid "{ROOT}") (paper "A3")
(title_block (title "NeerMithran universal node board") (date "{D.DATE}") (rev "{D.REV}") (company "Soil node / water node / gateway receiver")
 (comment 1 "Draft for review. Not yet ordered or tested."))
(lib_symbols
{libs})
{chr(10).join(out)}
(sheet_instances (path "/" (page "1")))
)
'''
(HERE / f"{NAME}.kicad_sch").write_text(sch, encoding="utf-8", newline="\n")
(HERE / "neermithran.kicad_sym").write_text(
    f'(kicad_symbol_lib (version 20251024) (generator "neermithran") (generator_version "10.0")\n{chr(10).join(OWN.values())}\n)\n', encoding="utf-8", newline="\n")
(HERE / "sym-lib-table").write_text('(sym_lib_table\n  (version 7)\n  (lib (name "neermithran")(type "KiCad")(uri "${KIPRJMOD}/neermithran.kicad_sym")(options "")(descr "Project parts"))\n)\n', newline="\n")
(HERE / "fp-lib-table").write_text('(fp_lib_table\n  (version 7)\n  (lib (name "neermithran")(type "KiCad")(uri "${KIPRJMOD}/neermithran.pretty")(options "")(descr "Project parts"))\n)\n', newline="\n")
pro = HERE / f"{NAME}.kicad_pro"
if not pro.exists():
    pro.write_text('{"meta":{"filename":"node-pcb.kicad_pro","version":3}}\n', newline="\n")
if __name__ == "__main__":
    print("schematic written")
