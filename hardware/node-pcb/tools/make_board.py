"""Write node-pcb.kicad_pcb from design.py. Run with KiCad's own Python.

Places the parts, routes every net except GND with a small grid router, then
fills both sides with a GND plane.
"""
import heapq, math, os, sys, time
from pathlib import Path
import pcbnew as P
import design as D

HERE = Path(__file__).resolve().parent.parent
LIB = Path(os.environ["LOCALAPPDATA"]) / "Programs/KiCad/10.0/share/kicad/footprints"
mm = P.FromMM
V = lambda x, y: P.VECTOR2I(mm(x), mm(y))
OX, OY = 30.0, 30.0  # board corner on the drawing sheet

# ---- own 3D shapes (VRML, 1 unit = 2.54 mm) and the E220 footprint ------------------


def wrl(path, boxes):
    def one(x1, y1, z1, x2, y2, z2, c):
        s = [(b - a) / 2.54 for a, b in ((x1, x2), (y1, y2), (z1, z2))]
        m = [(a + b) / 5.08 for a, b in ((x1, x2), (y1, y2), (z1, z2))]
        return (f"Transform {{ translation {m[0]:.4f} {-m[1]:.4f} {m[2]:.4f} children Shape {{ appearance Appearance {{ material Material "
                f"{{ diffuseColor {c[0]} {c[1]} {c[2]} specularColor .3 .3 .3 shininess .4 }} }} geometry Box {{ size {s[0]:.4f} {s[1]:.4f} {s[2]:.4f} }} }} }}")
    path.write_text("#VRML V2.0 utf8\n" + "\n".join(b if isinstance(b, str) else one(*b) for b in boxes) + "\n", newline="\n")


BLACK, SILVER, GOLD, BLUE, GREEN = (.06, .06, .07), (.78, .78, .8), (.85, .65, .2), (.03, .2, .5), (.05, .3, .2)
nano = [(-1.27, -1.27, 0, 1.27, 36.83, 8.5, BLACK), (13.97, -1.27, 0, 16.51, 36.83, 8.5, BLACK),
        (-1.27, -3.81, 10.5, 16.51, 39.37, 12.1, BLUE), (3.9, 32.5, 12.1, 11.4, 41.8, 16, SILVER),
        (4, 12, 12.1, 11.2, 19.2, 13.3, BLACK), (5.9, 23.5, 12.1, 9.3, 26.5, 14, SILVER)]
nano += [(x - .3, i * 2.54 - .3, 8.5, x + .3, i * 2.54 + .3, 13, GOLD) for x in (0, 15.24) for i in range(15)]
wrl(HERE / "3d/nano.wrl", nano)
e220 = [(-16.51, -1.27, 0, 1.27, 1.27, 8.5, BLACK), (-18.12, -1.5, 10.5, 2.88, 34.5, 12.1, GREEN),
        (-17.2, 1.8, 12.1, 2.0, 28.4, 14.8, SILVER), (-15.8, 34.5, 8.2, -9.6, 36, 14.4, GOLD), (-15.3, 36, 8.7, -10.1, 47, 13.9, GOLD)]
e220 += [(-i * 2.54 - .3, -.3, 8.5, -i * 2.54 + .3, .3, 12.8, GOLD) for i in range(7)]
wrl(HERE / "3d/e220.wrl", e220)
wrl(HERE / "3d/tp4056.wrl", [(-8.5, -14, .5, 8.5, 14, 2.1, BLUE), (-4.5, -14.8, 2.1, 4.5, -7.5, 5.3, SILVER), (-2.5, -4, 2.1, 2.5, 1, 3.6, BLACK),
                             (-3, 5, 2.1, 0, 8, 3.2, BLACK), (1, 5, 2.1, 5, 8.5, 3.2, BLACK)])
wrl(HERE / "3d/mt3608.wrl", [(-8.5, -18, .5, 8.5, 18, 2.1, BLUE), (-6, -5, 2.1, 1.5, 2.5, 6, BLACK), (3, -5, 2.1, 7.5, 5, 12, (.1, .3, .75)),
                             (4.3, -4, 12, 6.2, -2, 13.5, GOLD), (-4.5, 6, 2.1, 1, 11, 4.5, BLACK), (-4, -13, 2.1, 1, -10, 4, GOLD)])
cell = ("Transform { translation %.4f 0 4.3 rotation 0 0 1 1.5708 children Shape { appearance Appearance { material Material "
        "{ diffuseColor .12 .55 .35 } } geometry Cylinder { radius 3.55 height 25.6 } } }" % (36.25 / 2.54))
wrl(HERE / "3d/18650.wrl", [(-2.5, -10.5, 0, 75.4, 10.5, 2, BLACK), (-2.5, -10.5, 2, 75.4, -9.3, 11, BLACK), (-2.5, 9.3, 2, 75.4, 10.5, 11, BLACK),
                            (-2.5, -9.3, 2, -1, 9.3, 14, BLACK), (73.9, -9.3, 2, 75.4, 9.3, 14, BLACK), cell])


def line(x1, y1, x2, y2, layer, w):
    return f'  (fp_line (start {x1} {y1}) (end {x2} {y2}) (stroke (width {w}) (type solid)) (layer "{layer}"))'


def rect(x1, y1, x2, y2, layer, w):
    return "\n".join([line(x1, y1, x2, y1, layer, w), line(x2, y1, x2, y2, layer, w), line(x2, y2, x1, y2, layer, w), line(x1, y2, x1, y1, layer, w)])


txt = lambda kind, t, x, y, layer, size=1: f'  (property "{kind}" "{t}" (at {x} {y} 0) (layer "{layer}") (effects (font (size {size} {size}) (thickness 0.15))))'
pads = "\n".join(f'  (pad "{i + 1}" thru_hole {"rect" if i == 0 else "circle"} (at {-2.54 * i:g} 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))' for i in range(7))
(HERE / "neermithran.pretty/E220-900T22D.kicad_mod").write_text(f'''(footprint "E220-900T22D" (version 20241229) (generator "neermithran") (layer "F.Cu")
  (descr "Ebyte E220-900T22D / E22-900T22D, 21 x 36 mm, 7-pin 2.54 mm header, SMA at the far end. Sizes from the Ebyte E22-900T22D manual, section 3.")
{txt("Reference", "REF**", -7.62, 3.5, "F.SilkS")}
{txt("Value", "E220-900T22D", -7.62, 17, "F.Fab")}
  (attr through_hole)
{rect(-18.12, -1.5, 2.88, 34.5, "F.SilkS", 0.15)}
{rect(-15.82, 34.5, -9.62, 47, "F.Fab", 0.1)}
{rect(-18.37, -1.75, 3.13, 34.75, "F.CrtYd", 0.05)}
{pads}
  (model "${{KIPRJMOD}}/3d/e220.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))
)
''', encoding="utf-8", newline="\n")



def module_fp(name, w, h, model, desc, pins):
    """A ready-made module that lies flat on the board. Pads are oversized to allow for small differences."""
    pads = "\n".join(f'  (pad "{n}" thru_hole {"rect" if n == 1 else "circle"} (at {x} {y}) (size 2.4 2.4) (drill 1.3) (layers "*.Cu" "*.Mask"))' for n, x, y in pins)
    (HERE / f"neermithran.pretty/{name}.kicad_mod").write_text(f'''(footprint "{name}" (version 20241229) (generator "neermithran") (layer "F.Cu")
  (descr "{desc} PROVISIONAL: hole positions must be measured on the real module before ordering.")
{txt("Reference", "REF**", 0, 0, "F.SilkS")}
{txt("Value", name, 0, 2, "F.Fab")}
  (attr through_hole)
{rect(-w / 2, -h / 2, w / 2, h / 2, "F.SilkS", 0.15)}
{rect(-w / 2 - .25, -h / 2 - .25, w / 2 + .25, h / 2 + .25, "F.CrtYd", 0.05)}
{pads}
  (model "${{KIPRJMOD}}/3d/{model}" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))
)
''', encoding="utf-8", newline="\n")


module_fp("TP4056_Module_17x28mm", 17, 28, "tp4056.wrl", "TP4056 USB charger module with protection, USB at the top.",
          [(1, 6.8, -12.3), (2, -6.8, -12.3), (3, 2.7, 12.3), (4, -2.7, 12.3), (5, 6.8, 12.3), (6, -6.8, 12.3)])
module_fp("MT3608_Module_17x36mm", 17, 36, "mt3608.wrl", "MT3608 booster module, input at the top.",
          [(1, 6.6, -16.2), (2, -6.6, -16.2), (3, 6.6, 16.2), (4, -6.6, 16.2)])

# ---- board, nets and parts ---------------------------------------------------------
out = HERE / "node-pcb.kicad_pcb"
if out.exists():
    out.unlink()
b = P.NewBoard(str(out))
b.SetCopperLayerCount(2)
ds = b.GetDesignSettings()
ds.m_TrackMinWidth, ds.m_MinClearance, ds.m_CopperEdgeClearance = mm(.25), mm(.2), mm(.5)
ds.m_MinResolvedSpokes = 1  # GND is filled on both sides, so one spoke per side is enough
tb = b.GetTitleBlock(); tb.SetTitle("NeerMithran universal node board"); tb.SetRevision(D.REV); tb.SetDate(D.DATE)
nets = {}
for n in sorted({n for p in D.PARTS.values() for n in p[3].values()}):
    # KiCad puts a / in front of nets named by a local label
    nets[n] = P.NETINFO_ITEM(b, n if n in ("GND", "+5V") else "/" + n)
    b.Add(nets[n])


def load(fp):
    lib, name = fp.split(":")
    f = P.FootprintLoad(str(HERE / f"{lib}.pretty" if lib == "neermithran" else LIB / f"{lib}.pretty"), name)
    f.SetFPID(P.LIB_ID(lib, name))
    return f


import make_schematic as S  # same ids, so KiCad links board and schematic
SPARE = {"1": "D1{slash}TX", "2": "D0{slash}RX", "3": "~{RESET}", "16": "D13", "17": "3V3", "18": "AREF", "19": "A0",
         "20": "A1", "21": "A2", "26": "A7", "28": "~{RESET}", "30": "VIN"}
fps = {}
for ref, (sym, value, fp, pins, (x, y, rot)) in D.PARTS.items():
    f = load(fp); f.SetReference(ref); f.SetValue(value)
    f.SetPosition(V(OX + x, OY + y)); f.SetOrientationDegrees(rot)
    f.SetPath(P.KIID_PATH("/" + S.uid("sym", ref)))
    for pad in f.Pads():
        n = pins.get(pad.GetNumber())
        if n:
            pad.SetNet(nets[n])
        elif ref == "U1":  # spare Nano pins, named the way the schematic names them
            free = P.NETINFO_ITEM(b, f"unconnected-(U1-{SPARE[pad.GetNumber()]}-Pad{pad.GetNumber()})")
            b.Add(free); pad.SetNet(free)
    b.Add(f); fps[ref] = f
for ref, (x, y) in D.HOLES.items():
    f = load("MountingHole:MountingHole_3.2mm_M3"); f.SetReference(ref); f.SetValue("M3"); f.SetPosition(V(OX + x, OY + y))
    f.SetPath(P.KIID_PATH("/" + S.uid("sym", ref))); f.Reference().SetVisible(False)
    b.Add(f); fps[ref] = f
m = P.FP_3DMODEL(); m.m_Filename = "${KIPRJMOD}/3d/nano.wrl"
fps["U1"].Models().clear(); fps["U1"].Models().push_back(m)
m = P.FP_3DMODEL(); m.m_Filename = "${KIPRJMOD}/3d/18650.wrl"
fps["BT1"].Models().clear(); fps["BT1"].Models().push_back(m)


def edge(x1, y1, x2, y2, mid=None):
    s = P.PCB_SHAPE(b); s.SetLayer(P.Edge_Cuts); s.SetWidth(mm(.1))
    if mid:
        s.SetShape(P.SHAPE_T_ARC); s.SetArcGeometry(V(OX + x1, OY + y1), V(OX + mid[0], OY + mid[1]), V(OX + x2, OY + y2))
    else:
        s.SetShape(P.SHAPE_T_SEGMENT); s.SetStart(V(OX + x1, OY + y1)); s.SetEnd(V(OX + x2, OY + y2))
    b.Add(s)


W, H, R = D.BOARD_W, D.BOARD_H, 3.0
k = R * (1 - math.sqrt(.5))
edge(R, 0, W - R, 0); edge(W, R, W, H - R); edge(W - R, H, R, H); edge(0, H - R, 0, R)
edge(W - R, 0, W, R, (W - k, k)); edge(W, H - R, W - R, H, (W - k, H - k)); edge(R, H, 0, H - R, (k, H - k)); edge(0, R, R, 0, (k, k))


def text(t, x, y, size=1.0, layer=P.F_SilkS, rot=0, just=0):
    s = P.PCB_TEXT(b); s.SetText(t); s.SetPosition(V(OX + x, OY + y)); s.SetLayer(layer)
    s.SetTextSize(V(size, size)); s.SetTextThickness(mm(max(.15, size * .16))); s.SetTextAngleDegrees(rot)
    s.SetHorizJustify(just); s.SetMirrored(layer == P.B_SilkS)
    b.Add(s)


exec((Path(__file__).parent / "labels.py").read_text(encoding="utf-8"))

for f in b.GetFootprints():
    if f.GetReference()[0] == "D":
        for t in [t for t in f.GraphicalItems() if isinstance(t, P.PCB_TEXT) and t.GetText() == "K" and t.GetLayer() == P.F_SilkS]:
            f.Remove(t)

# ---- grid router -------------------------------------------------------------------
G = .25
NX, NY = int(W / G) + 1, int(H / G) + 1
CLR, VIA, HOLE = .21, .8, .4
pads_l = []  # (net, x1, y1, x2, y2, round)
for f in b.GetFootprints():
    for p in f.Pads():
        bb = p.GetBoundingBox()
        x1, y1, x2, y2 = (P.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()))
        rnd = p.GetShape() in (P.PAD_SHAPE_CIRCLE, P.PAD_SHAPE_OVAL)
        pads_l.append((p.GetNetname().lstrip("/"), x1 - OX, y1 - OY, x2 - OX, y2 - OY, rnd))
segs = []  # (net, layer or None for a via, x1, y1, x2, y2, width)


def pad_dist(p, x, y):
    _, x1, y1, x2, y2, rnd = p
    r = min(x2 - x1, y2 - y1) / 2 if rnd else 0
    dx, dy = max(x1 + r - x, 0, x - x2 + r), max(y1 + r - y, 0, y - y2 + r)
    return math.hypot(dx, dy) - r


def seg_dist(s, x, y):
    _, _, x1, y1, x2, y2, w = s
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / L))
    return math.hypot(x - x1 - t * dx, y - y1 - t * dy) - w / 2


def blocked(net, half):
    """Grid cells a track (or via) of this half width may not use, per layer."""
    grid = [bytearray(NX * NY), bytearray(NX * NY)]
    lim = half + CLR

    def mark(d, box, layers):
        x1, y1, x2, y2 = box
        for j in range(max(0, int((y1 - lim - .1) / G)), min(NY - 1, int((y2 + lim + .1) / G) + 1) + 1):
            for i in range(max(0, int((x1 - lim - .1) / G)), min(NX - 1, int((x2 + lim + .1) / G) + 1) + 1):
                if d(i * G, j * G) < lim:
                    for l in layers:
                        grid[l][j * NX + i] = 1
    for p in pads_l:
        if p[0] != net or not net:
            mark(lambda x, y: pad_dist(p, x, y), p[1:5], (0, 1))
    for s in segs:
        if s[0] != net:
            mark(lambda x, y: seg_dist(s, x, y), (min(s[2], s[4]) - s[6] / 2, min(s[3], s[5]) - s[6] / 2, max(s[2], s[4]) + s[6] / 2, max(s[3], s[5]) + s[6] / 2),
                 (0, 1) if s[1] is None else (s[1],))
    e = half + .5
    for j in range(NY):
        for i in range(NX):
            x, y = i * G, j * G
            if x < e or y < e or x > W - e or y > H - e:
                grid[0][j * NX + i] = grid[1][j * NX + i] = 1
    return grid


STEP = [(1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]


def route(net, width):
    terms = [p for p in pads_l if p[0] == net]
    cen = lambda p: (round((p[1] + p[3]) / 2 / G), round((p[2] + p[4]) / 2 / G))
    if len(terms) < 2:
        return []
    g, gv = blocked(net, width / 2), blocked(net, VIA / 2)
    tree = {(l,) + cen(terms[0]) for l in (0, 1)}
    left, made = terms[1:], []
    while left:
        goals = {(l,) + cen(p): p for p in left for l in (0, 1)}
        gx = [c[1] for c in goals]; gy = [c[2] for c in goals]
        bx = (min(gx), min(gy), max(gx), max(gy))
        h = lambda i, j: max(bx[0] - i, 0, i - bx[2]) + max(bx[1] - j, 0, j - bx[3])
        h2 = lambda i, j: h(i, j) * .7
        cost = {t: 0 for t in tree}; prev = {}
        q = [(h2(t[1], t[2]), t, 0) for t in tree]; heapq.heapify(q); end = None
        while q:
            _, n, dr = heapq.heappop(q)
            if n in goals:
                end = n; break
            c = cost[n]; l, i, j = n
            for di, dj, w in STEP:
                a, o = i + di, j + dj
                if not (0 <= a < NX and 0 <= o < NY) or g[l][o * NX + a]:
                    continue
                w *= 1.0 if (di == 0) == (l == 1) or di * dj else 1.6   # front: mostly across, back: mostly up and down
                turn = .6 if (di, dj) != dr and dr else 0
                k2 = (l, a, o); nc = c + w + turn
                if nc < cost.get(k2, 1e9) - 1e-9:
                    cost[k2] = nc; prev[k2] = n; heapq.heappush(q, (nc + h2(a, o), k2, (di, dj)))
            if not gv[0][j * NX + i] and not gv[1][j * NX + i] and not g[1 - l][j * NX + i]:
                k2 = (1 - l, i, j)
                if c + 14 < cost.get(k2, 1e9):
                    cost[k2] = c + 14; prev[k2] = n; heapq.heappush(q, (c + 14 + h2(i, j), k2, 0))
        if end is None:
            return None
        goal = goals[end]; path = [end]
        while path[-1] in prev:
            path.append(prev[path[-1]])
        tree.update(path); tree.update((l,) + cen(goal) for l in (0, 1)); left.remove(goal)
        a = 0
        for n in range(1, len(path)):
            last = n == len(path) - 1
            if path[n][0] != path[n - 1][0]:
                if not any(pad_dist(p, path[n][1] * G, path[n][2] * G) < 0 for p in terms):
                    made.append((net, None, path[n][1] * G, path[n][2] * G, path[n][1] * G, path[n][2] * G, VIA))
                a = n; continue
            d1 = (path[n][1] - path[n - 1][1], path[n][2] - path[n - 1][2])
            if last or path[n + 1][0] != path[n][0] or (path[n + 1][1] - path[n][1], path[n + 1][2] - path[n][2]) != d1:
                made.append((net, path[n][0], path[a][1] * G, path[a][2] * G, path[n][1] * G, path[n][2] * G, width)); a = n
        # join grid ends to the exact pad centre
        for e in (path[0], path[-1]):
            for p in terms:
                cx, cy = (p[1] + p[3]) / 2, (p[2] + p[4]) / 2
                if cen(p) == e[1:] and (abs(cx - e[1] * G) > 1e-6 or abs(cy - e[2] * G) > 1e-6):
                    made.append((net, e[0], e[1] * G, e[2] * G, cx, cy, width))
    return made


span = {}
for n in nets:
    c = [((p[1] + p[3]) / 2, (p[2] + p[4]) / 2) for p in pads_l if p[0] == n]
    span[n] = max(x for x, _ in c) - min(x for x, _ in c) + max(y for _, y in c) - min(y for _, y in c)
order = sorted((n for n in nets if n != "GND"), key=lambda n: (n != "VIN_5V", n != "+5V", span[n]))
t0 = time.time()
for attempt in range(12):
    segs, failed = [], []
    for n in order:
        r = route(n, D.WIDE.get(n, .3))
        if r is None:
            failed.append(n)
        else:
            segs += r
    print(f"try {attempt + 1}: {len(failed)} not routed {failed} ({time.time() - t0:.0f} s)", flush=True)
    if not failed or time.time() - t0 > 60:
        break
    order = failed + [n for n in order if n not in failed]

for net, l, x1, y1, x2, y2, w in segs:
    if l is None:
        t = P.PCB_VIA(b); t.SetPosition(V(OX + x1, OY + y1)); t.SetDrill(mm(HOLE)); t.SetWidth(mm(VIA))
    else:
        t = P.PCB_TRACK(b); t.SetStart(V(OX + x1, OY + y1)); t.SetEnd(V(OX + x2, OY + y2)); t.SetWidth(mm(w)); t.SetLayer(P.F_Cu if l == 0 else P.B_Cu)
    t.SetNet(nets[net]); b.Add(t)

for layer in (P.F_Cu, P.B_Cu):
    z = P.ZONE(b); z.SetLayer(layer); z.SetNet(nets["GND"]); z.SetLocalClearance(mm(.3)); z.SetMinThickness(mm(.25))
    z.SetThermalReliefGap(mm(.4)); z.SetThermalReliefSpokeWidth(mm(.6)); z.SetIslandRemovalMode(P.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline(); o.NewOutline()
    for x, y in ((.5, .5), (W - .5, .5), (W - .5, H - .5), (.5, H - .5)):
        o.Append(V(OX + x, OY + y))
    b.Add(z)
P.ZONE_FILLER(b).Fill(b.Zones())
P.SaveBoard(str(out), b)
print("board written:", len(segs), "track pieces")
