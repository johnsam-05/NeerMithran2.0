# Printed text on the board. Runs inside make_board.py.
text("NeerMithran", 41.5, 5.4, 2.0)
text("Universal node v" + D.REV, 41.5, 8.6, 1.1)

# part names sit on the part outline, with the value next to them
for ref, f in fps.items():
    r = f.Reference()
    if ref[0] == "R":
        x, y = (P.ToMM(v) for v in f.GetBoundingBox(False).GetCenter())
        r.SetVisible(False)
        text(f"{ref} {f.GetValue()}", x - OX, y - OY, .85)
    elif ref[0] in "JH":
        r.SetVisible(False)
for ref, x, y in (("C1", 42.4, 27.5), ("C2", 38.8, 33.5), ("C3", 72.5, 25.2), ("D1", 59, 15.6), ("U2", 19.5, 25), ("U1", 55.6, 45)):
    r = fps[ref].Reference()
    r.SetPosition(V(OX + x, OY + y)); r.SetTextAngleDegrees(0)
text("470uF", 43.4, 25.6, .85); text("1N5819", 59, 20.6, .85)
text("LoRa", 19.5, 22, 1.6); text("ARDUINO NANO", 55.6, 48, 1.1); text("USB", 55.6, 60.5, 1.1)

text("+5V", 66, 12.8, 1.1); text("GND", 60.9, 12.8, 1.1)


def side(title, ref, names):
    """Labels for a connector on the right-hand edge."""
    ys = sorted((P.ToMM(p.GetPosition().y) - OY, int(p.GetNumber())) for p in fps[ref].Pads())
    text(title, 85.6, ys[0][0] - 3.75, 1.0)
    for y, n in ys:
        text(names[n - 1], 81.9, y, .8, just=P.GR_TEXT_H_ALIGN_RIGHT)


side("SOIL", "J2", ["5V", "GND", "SIG"])
side("DHT11", "J3", ["5V", "SIG", "GND"])
side("I2C", "J6", ["5V", "GND", "SDA", "SCL"])
side("BATTERY", "J7", ["BAT", "GND"])


def bottom(title, ref, names):
    xs = sorted((P.ToMM(p.GetPosition().x) - OX, int(p.GetNumber())) for p in fps[ref].Pads())
    text(title, (xs[0][0] + xs[-1][0]) / 2, 62.6, .9)
    for x, n in xs:
        text(names[n - 1], x, 65.6, .8, rot=90)


bottom("RELAYS", "J5", ["5V", "GND", "PUMP", "V1", "V2"])
bottom("TANK", "J4", ["5V", "TRIG", "ECHO", "GND"])

fps["JP1"].Reference().SetVisible(False)
text("RELAY TYPE", 9.5, 48.4, .9)
text("LOW", 11.2, 52.3, .8, just=P.GR_TEXT_H_ALIGN_LEFT); text("HIGH", 11.2, 54.8, .8, just=P.GR_TEXT_H_ALIGN_LEFT)
text("DRAFT v" + D.REV + " " + D.DATE, 20, 22, 1.2, P.B_SilkS)
