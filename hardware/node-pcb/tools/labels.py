# Printed text on the board. Runs inside make_board.py.
text("NeerMithran", 17, 82.3, 1.8)
text("Universal node v" + D.REV, 17, 85, 1.0)

LEFT, RIGHT = P.GR_TEXT_H_ALIGN_LEFT, P.GR_TEXT_H_ALIGN_RIGHT
for ref, f in fps.items():
    r = f.Reference()
    if ref[0] == "R":  # part name and value sit on the resistor outline
        c = f.GetBoundingBox(False).GetCenter()
        r.SetVisible(False)
        text(f"{ref} {f.GetValue()}", P.ToMM(c.x) - OX, P.ToMM(c.y) - OY, .85)
    elif ref[0] in "JHS" or ref == "BT1":
        r.SetVisible(False)
for ref, x, y in (("C1", 35.5, 42.2), ("C2", 45.4, 39.5), ("C3", 75.7, 71.4), ("C4", 75.7, 67.7), ("D1", 56.6, 22.9), ("D2", 54.8, 41.9), ("D3", 53, 22.9),
                  ("U2", 19.5, 25), ("U1", 55.6, 70), ("U3", 42, 13), ("U4", 68, 31)):
    r = fps[ref].Reference()
    if ref in ("C3", "C4"):
        r.SetTextSize(V(.85, .85))
    r.SetPosition(V(OX + x, OY + y)); r.SetTextAngleDegrees(90 if ref[0] == "D" else 0)
text("470uF", 35.5, 43.9, .85)
text("LoRa", 19.5, 22, 1.6); text("ARDUINO NANO", 55.6, 73, 1.1); text("USB", 55.6, 85.5, 1.1)
text("TP4056", 42, 16, 1.3); text("USB", 42, 8, 1.0)
text("MT3608", 68, 34, 1.3); text("SET TO 5.2V FIRST", 68, 36.5, .9)
text("18650", 88.2, 45, 2.2); text("CHECK + AND -", 88.2, 49, 1.2); text("+", 88.2, 17, 3); text("-", 88.2, 78, 3)

text("-  SOLAR  +", 59, 12.9, 1.0); text("-  5V IN  +", 71.1, 12.9, 1.0)
text("POWER", 45.9, 35.3, .9, rot=90)


def bottom(title, ref, names):
    xs = sorted((P.ToMM(p.GetPosition().x) - OX, int(p.GetNumber())) for p in fps[ref].Pads())
    text(title, (xs[0][0] + xs[-1][0]) / 2, 87.6, .9)
    for x, n in xs:
        text(names[n - 1], x, 90.6, .8, rot=90)


bottom("RELAYS", "J5", ["5V", "GND", "PUMP", "V1", "V2"])
bottom("TANK", "J4", ["5V", "TRIG", "ECHO", "GND"])
bottom("SOIL", "J2", ["5V", "GND", "SIG"])
for p in fps["J3"].Pads():  # close to the battery holder, so no room for a title above
    text(["5V", "SIG", "GND"][int(p.GetNumber()) - 1], P.ToMM(p.GetPosition().x) - OX, 90.6, .8, rot=90)
text("DHT11", 88.8, 95, .9, rot=90)
for p in fps["J6"].Pads():
    text(["5V", "GND", "SDA", "SCL"][int(p.GetNumber()) - 1], 9.2, P.ToMM(p.GetPosition().y) - OY, .8, just=LEFT)
text("I2C", 5, 51.6, 1.0)

fps["JP1"].Reference().SetVisible(False)
text("RELAY TYPE", 10, 68.8, .9)
text("LOW", 12.2, 72.8, .8, just=LEFT); text("HIGH", 12.2, 75.3, .8, just=LEFT)
text("DRAFT v" + D.REV + " " + D.DATE, 20, 22, 1.2, P.B_SilkS)
