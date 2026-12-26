"""Shapes for `eda.step draw <Value>`: one function per kind of package, named by `[model] draw` (docs/CLI.md section 17).

A shape is called as shape(name, dim, pads) and returns the STEP text, drawn in the footprint's own frame (x right, y up, the
board surface at z = 0), so the footprint needs no offset or turn.
  dim(key)    the nominal size in mm of the part's mechanical row <key>: its typ, else the middle of min and max, else the one
              limit printed. `[model] <key> = "<param key>"` names another row. dim.has(key): whether the part has that row.
  pads        {pad number: [(x, y, width, height), ...]} of the footprint, y up: where the terminals stand.
Every size comes from a row. What the maker's drawing shows without a number is a DRAWING CHOICE: a constant with its reason,
"measured" when it was scaled off the drawing. It shapes the picture and is not datasheet data.
"""

import math
import re

from .step_draw import CERAMIC, METAL, TIN, Writer, rounded, stacked_frame

BLACK, DARK, GOLD, LID = (0.10, 0.10, 0.10), (0.18, 0.18, 0.20), (0.83, 0.68, 0.30), (0.80, 0.78, 0.70)
WHITE = (0.92, 0.92, 0.90)
LENS = (0.95, 0.93, 0.80)
RED = (0.75, 0.10, 0.10)
MARK, GREEN, YELLOW = (0.60, 0.60, 0.60), (0.20, 0.75, 0.25), (0.95, 0.80, 0.15)
# DRAWING CHOICES, mm, for every shape
SKIN = 0.01     # moulding stays this far inside its metal, so that the metal shows on the outside
FLOOR = 0.02    # underside of a body above the board, so that the terminals are what stands on it
BEND_STEPS = 5  # flat steps in a lead's quarter bend; 2 on a package of more than 48 leads, to keep the file small
INK = 0.01      # thickness of the pin 1 mark; its top is the package height


# ---- helpers ----

def rect(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def circle(x, y, r, n=24):
    return [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def slab(w, name, outline, z0, z1, rgb, top=None, holes=(), put=lambda x, y, z: (x, y, z)):
    """An outline in x, y from z0 to z1; `top`: another outline at z1 (sloped sides); `put` places it elsewhere."""
    def at(ring, z):
        return [put(x, y, z) for x, y in ring]
    w.solid(name, at(outline, z0), at(top or outline, z1), rgb, [(at(h, z0), at(h, z1)) for h in holes])


def box(w, name, x0, x1, y0, y1, z0, z1, rgb, put=lambda x, y, z: (x, y, z)):
    slab(w, name, rect(x0, x1, y0, y1), z0, z1, rgb, put=put)


def strip(w, name, path, x0, x1, rgb):
    """An outline in y, z drawn out along x."""
    w.solid(name, [(x0, y, z) for y, z in path], [(x1, y, z) for y, z in path], rgb)


def bent(points, t, r, bend=BEND_STEPS):
    """The outline of a strip of thickness t along a centre line, each corner bent to the centre radius r. Where r leaves no inside radius
    the corner stays sharp."""
    left, right = [], []
    for i, p in enumerate(points):
        a, b = points[max(i - 1, 0)], points[min(i + 1, len(points) - 1)]
        into, out = ([(q[k] - o[k]) / (math.dist(o, q) or 1) for k in (0, 1)] for o, q in ((a, p), (p, b)))
        if i in (0, len(points) - 1):
            into = out = into if i else out
        turn = math.atan2(into[0] * out[1] - into[1] * out[0], into[0] * out[0] + into[1] * out[1])
        sharp, steps = not turn or r < 0.6 * t, 1 if not turn or r < 0.6 * t else bend
        for j in range(1 if sharp else steps + 1):
            f = turn * (0.5 if sharp else j / steps)
            nx, ny = -into[1] * math.cos(f) - into[0] * math.sin(f), into[0] * math.cos(f) - into[1] * math.sin(f)  # left of the way
            if sharp:
                x, y, half = *p, t / 2 / math.cos(turn / 2)
            else:                                          # from the bend's centre, on the side it turns to
                side, reach = math.copysign(1, turn), math.tan(abs(turn) / 2) * r
                cx, cy = p[0] - into[0] * reach - into[1] * side * r, p[1] - into[1] * reach + into[0] * side * r
                x, y, half = cx - side * r * nx, cy - side * r * ny, t / 2
            left.append((x + nx * half, y + ny * half))
            right.append((x - nx * half, y - ny * half))
    ring = left + right[::-1]                              # where one bend runs straight into the next they share a point
    return [p for p, q in zip(ring, ring[-1:] + ring[:-1]) if math.dist(p, q) > 1e-6]


def body(w, outline, inner, z0, height, corner, r, rgb=BLACK):
    """A moulded body from z0 to the package height, with a round pin 1 mark at `corner`; `inner` is its top outline."""
    slab(w, "body", outline, z0, height - INK, rgb, top=inner)
    slab(w, "pin 1 mark", circle(*corner, r), height - INK, height, MARK)


def sign(v):
    return 1 if v > 0 else -1


def thermal_pad(pads):
    """The number of the pad that lies under the middle of the part, or None."""
    return next((n for n, places in pads.items() for x, y, pw, ph in places if n.isdigit() and int(n) > 2
                 and abs(x) < pw / 2 and abs(y) < ph / 2 and len(pads) > 4), None)


def lead_sides(pads):
    """{pad number: (axis the lead points along, 0 x or 1 y; its sign; position along the row)} without the thermal pad."""
    ep, out = thermal_pad(pads), {}
    for n, places in pads.items():
        if n != ep and n.isdigit():
            x, y, pw, ph = places[0]
            out[n] = (0, sign(x), y) if pw > ph else (1, sign(y), x)
    return out


# ---- chip parts ----

def chip_capacitor(name, dim, pads):
    """A chip capacitor: ceramic between two plated ends. Rows: length, width, thickness_t, dim_e (the plated end)."""
    w, x, y, t, e = Writer(), dim("length") / 2, dim("width") / 2, dim("thickness_t"), dim("dim_e")
    r, thin = 0.10, 0.03                                   # rounded edges; plating over the ceramic
    w.prism("ceramic", 0, rounded(-y + thin, y - thin, thin, t - thin, r - thin), -x + e, x - e, CERAMIC)
    for lo, hi, tag in ((-x, -x + e, "1"), (x - e, x, "2")):
        w.prism(f"termination {tag}", 0, rounded(-y, y, 0, t, r), lo, hi, TIN)
    return w.text(name)


def chip_resistor(name, dim, pads):
    """A chip resistor: ceramic, a dark resistor coat on top, plated ends. Rows: dim_l, dim_w, dim_t, dim_a (end on top), dim_b (end below)."""
    w, x, y, t, a, b = Writer(), dim("dim_l") / 2, dim("dim_w") / 2, *map(dim, ("dim_t", "dim_a", "dim_b"))
    thin = 0.02                                            # plating over the ceramic
    box(w, "ceramic", -x + thin, x - thin, -y, y, thin, t - thin, WHITE)
    box(w, "coat", -x + a, x - a, -y + 0.05, y - 0.05, t - thin, t - thin / 2, BLACK)
    for s, tag in ((-1, "1"), (1, "2")):                   # a clip round the end: top, end face, underside
        path = [(x - b, 0), (x, 0), (x, t), (x - a, t), (x - a, t - thin), (x - thin, t - thin), (x - thin, thin), (x - b, thin)]
        w.solid(f"termination {tag}", *[[(s * u, v, z) for u, z in path] for v in (-y, y)], TIN)
    return w.text(name)


def j_bend(name, dim, pads):
    """A moulded diode with leads bent under it (SMA, SMB, SMC). Rows: dim_g (over the leads), dim_b (body length), dim_c (body width),
    dim_d (height), dim_a (lead width), dim_e (foot length). The band is at pad 1, the cathode."""
    w, g, b, c, h, a, e = Writer(), *(dim(k) / 2 for k in ("dim_g", "dim_b", "dim_c")), dim("dim_d"), dim("dim_a") / 2, dim("dim_e")
    t, low, lean, zm = 0.20, 0.15, 0.10, h / 2             # lead metal, gap under the body, mould draft, where the leads leave (drawn)
    for s, tag in ((-1, "1"), (1, "2")):
        x, r = g - t / 2, min(g - t / 2 - b, zm / 2, e - t / 2, 2 * t)
        path = bent([(g - e, t / 2), (x, t / 2), (x, zm + t / 2), (b - 0.2, zm + t / 2)], t, r)
        w.solid(f"lead {tag}", *[[(s * u, v, z) for u, z in path] for v in (-a, a)], TIN)
    full, small = rect(-b, b, -c, c), rect(-b + lean, b - lean, -c + lean, c - lean)
    slab(w, "body, lower half", small, low, zm, BLACK, top=full)
    slab(w, "body, upper half", full, zm, h - INK, BLACK, top=small)
    s = sign(pads["1"][0][0])
    box(w, "cathode band", *sorted((s * (b - lean - 0.2), s * (b - lean - 0.7))), -c + lean, c - lean, h - INK, h, MARK)
    return w.text(name)


def molded_inductor(name, dim, pads):
    """A moulded power inductor on two flat terminals. Rows: width (along the axis through the terminals), length (across it), height,
    term_w (along the axis), term_l (across it), term_gap (between them)."""
    w, x, y, h = Writer(), dim("width") / 2, dim("length") / 2, dim("height")
    gap, tw, tl, t, cut = dim("term_gap") / 2, dim("term_w"), dim("term_l") / 2, 0.10, 0.3   # terminal metal, corner cut (drawn)
    on_x = abs(pads["1"][0][0]) > abs(pads["1"][0][1])
    turn = lambda ring: ring if on_x else [(v, -u) for u, v in ring]                          # noqa: E731
    ring = [(-x + cut, -y), (x - cut, -y), (x, -y + cut), (x, y - cut), (x - cut, y), (-x + cut, y), (-x, y - cut), (-x, -y + cut)]
    slab(w, "body", turn(ring), FLOOR, h, DARK)
    for s, tag in ((-1, "1"), (1, "2")):
        slab(w, f"terminal {tag}", turn(rect(*sorted((s * gap, s * (gap + tw))), -tl, tl)), 0, t, TIN)
    return w.text(name)


def kelvin_strip(name, dim, pads):
    """A metal strip resistor with four terminals. Rows: dim_l, dim_w, dim_h, dim_t (terminal length), dim_a (width of the sense
    finger), dim_b (width of the slot beside it). The sense fingers stand at pads 2 and 3."""
    w, x, y, h, t, a, b = Writer(), dim("dim_l") / 2, dim("dim_w") / 2, *map(dim, ("dim_h", "dim_t", "dim_a", "dim_b"))
    slot, lift, inset = 0.4 * t, 0.10, 0.02                # slot depth (measured, not printed); element above the board, inside the edges
    for pad, tag in (("2", "1 and 2"), ("3", "3 and 4")):
        px, py = pads[pad][0][:2]
        s, q = sign(px), sign(py)
        end = [(s * x, q * y), (s * x, q * (y - a)), (s * (x - slot), q * (y - a)), (s * (x - slot), q * (y - a - b)),
               (s * x, q * (y - a - b)), (s * x, -q * y), (s * (x - t), -q * y), (s * (x - t), q * y)]
        slab(w, f"terminals {tag}", end, 0, h, TIN)
    box(w, "element", -x + t, x - t, -y + inset, y - inset, lift, h - inset, BLACK)
    return w.text(name)


def ceramic_can(name, dim, pads):
    """A ceramic base with a metal lid and four pads underneath. Rows: dim_l, dim_w, height, term_l, term_w, term_gap_l, term_gap_w."""
    w, x, y, h = Writer(), dim("dim_l") / 2, dim("dim_w") / 2, dim("height")
    lid_t, lid_in, cut = 0.20, 0.22, 0.10                  # lid height, lid inside the base, corner notches (all measured)
    base = [(-x + cut, -y), (x - cut, -y), (x, -y + cut), (x, y - cut), (x - cut, y), (-x + cut, y), (-x, y - cut), (-x, -y + cut)]
    slab(w, "base", base, FLOOR, h - lid_t, DARK)
    slab(w, "lid", rounded(-x + lid_in, x - lid_in, -y + lid_in, y - lid_in, 0.15), h - lid_t, h - INK, LID)
    gx, gy, tl, tw = dim("term_gap_l") / 2, dim("term_gap_w") / 2, dim("term_l"), dim("term_w")
    for n in "1234":
        sx, sy = (sign(c) for c in pads[n][0][:2])
        ring = [(sx * gx, sy * gy), (sx * (gx + tl), sy * gy), (sx * (gx + tl), sy * (gy + tw)), (sx * gx, sy * (gy + tw))]
        if n == "1":                                       # pin 1 has a cut corner, inside, on the maker's bottom view
            ring[:1] = [(sx * gx, sy * (gy + 0.2)), (sx * (gx + 0.2), sy * gy)]
            slab(w, "pin 1 mark", circle(sx * (x - 0.6), sy * (y - 0.6), 0.10), h - INK, h, DARK)
        slab(w, f"pad {n}", ring, 0, 2 * FLOOR, GOLD)
    return w.text(name)


# ---- moulded packages ----

def chip_led(name, dim, pads):
    """A chip LED: a moulded lens on a small board with plated, notched ends. Rows: dim_l, dim_w, height, base_h (the board), lens_l,
    term_gap (between the terminals underneath), term_w, notch_r. The mark is on the corner at pad 1, the cathode."""
    w, x, y, h, base = Writer(), dim("dim_l") / 2, dim("dim_w") / 2, dim("height"), dim("base_h")
    lens, gap, tw, r = dim("lens_l") / 2, dim("term_gap") / 2, dim("term_w") / 2, dim("notch_r")
    foil, lean, n = 0.03, 0.05, 8                          # plating, mould draft of the lens (drawn), sides of a notch
    notch = [(x - r * math.sin(math.pi * k / n), r * math.cos(math.pi * k / n)) for k in range(n + 1)]    # from +y to -y
    half = lambda inner, wide: [(inner, -wide), (x, -wide), *reversed(notch), (x, wide), (inner, wide)]  # noqa: E731
    left = [(-u, -v) for u, v in half(0, y)]
    slab(w, "board", half(0, y)[1:-1] + left[1:-1], foil, base - foil, WHITE)
    for s, tag in ((sign(pads["1"][0][0]), "1"), (sign(pads["2"][0][0]), "2")):
        turn = lambda ring: [(s * u, s * v) for u, v in ring]  # noqa: E731, B023
        slab(w, f"terminal {tag}", turn(half(gap, tw)), 0, foil, GOLD)
        slab(w, f"plating {tag}", turn(half(lens - lean, y)), base - foil, base, GOLD)
    full, small = rect(-lens, lens, -y, y), rect(-lens + lean, lens - lean, -y + lean, y - lean)
    slab(w, "lens", full, base, h, LENS, top=small)
    s, c = sign(pads["1"][0][0]), 0.8 * (x - lens)
    slab(w, "cathode mark", [(s * x, -y), (s * x, -y + c), (s * (x - c), -y)], base, base + INK, BLACK)
    return w.text(name)


def qfn(name, dim, pads):
    """A flat no-lead package. Rows: width (x), length (y), height, lead_w, lead_l, lead_t (metal height on the side face; optional), and with an
    exposed pad ep_w, ep_l.
    With a row lead_w_wide the leads on the wider pads have that width. With rows flank_d and flank_h the outer end of each lead is cut back (wettable flank); with corner_x and corner_y the pads that
    reach both edges have that size. Leads and the exposed pad (the one in the middle, if any) stand where the footprint has them. The exposed
    pad has its cut corner at pin 1, or, with rows ep_cut_far and ep_cut_near, at the other three corners."""
    w, x, y, h = Writer(), dim("width") / 2, dim("length") / 2, dim("height")
    narrow = min(min(p[0][2:4]) for n, p in pads.items() if n != thermal_pad(pads))
    ll, lt = dim("lead_l"), dim("lead_t") if dim.has("lead_t") else 0.20   # 0.20: drawn when there is no row
    fd, fh = (dim("flank_d"), dim("flank_h")) if dim.has("flank_d") else (0, 0)
    one = pads["1"][0]
    px, py = sign(one[0]), sign(one[1])
    ep = thermal_pad(pads)
    for n, places in pads.items():
        if n == ep:
            continue
        cx, cy, pw, ph = places[0]
        lw = dim("lead_w_wide") if dim.has("lead_w_wide") and min(pw, ph) > 1.5 * narrow else dim("lead_w")
        corner = dim.has("corner_x") and abs(cx) > x - dim("corner_x") - lw and abs(cy) > y - dim("corner_y") - lw
        sx, sy = sign(cx), sign(cy)

        def lead(cut):
            """The lead's outline with its outer end `cut` back from the package edge."""
            if corner:
                return rect(*sorted((sx * (x - cut), sx * (x - dim("corner_x")))), *sorted((sy * (y - cut), sy * (y - dim("corner_y")))))
            on_x = x - abs(cx) < y - abs(cy) if pw == ph else pw > ph
            reach, along, s = (x, cy, sx) if on_x else (y, cx, sy)
            r = lw / 2 - 0.02                              # round inner end (drawn, not dimensioned)
            tip = [(reach - ll + r - r * math.sin(a), r * math.cos(a) * lw / 2 / r) for a in (math.pi * i / 8 for i in range(9))]
            ring = [(reach - cut, -lw / 2), (reach - cut, lw / 2)] + tip
            return [(s * u, along + v) if on_x else (along + v, s * u) for u, v in ring]

        if fd:
            slab(w, f"lead {n} foot", lead(fd), 0, fh, TIN)
        slab(w, f"lead {n}", lead(0), fh, lt, TIN)
    if ep:
        ex, ey = dim("ep_w") / 2, dim("ep_l") / 2
        cx, cy = pads[ep][0][:2]
        if dim.has("ep_cut_far"):
            cuts = {(px, py): 0, (px, -py): dim("ep_cut_near"), (-px, py): dim("ep_cut_far"), (-px, -py): dim("ep_cut_far")}
        else:
            cuts = {(px, py): 0.3}                             # pin 1 corner of the pad: drawn, not dimensioned
        ring = []
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            c = cuts.get((a, b), 0)
            ends = [(cx + a * (ex - c), cy + b * ey), (cx + a * ex, cy + b * (ey - c))]
            ring += (ends if a * b < 0 else ends[::-1]) if c else ends[:1]
        slab(w, "exposed pad", ring, 0, lt, TIN)
    if fd:                                                 # the saw cut runs round the body too
        box(w, "body foot", -x + fd + SKIN, x - fd - SKIN, -y + fd + SKIN, y - fd - SKIN, FLOOR, fh + FLOOR, BLACK)
    top = rect(-x + SKIN, x - SKIN, -y + SKIN, y - SKIN)
    r = 0.05 * min(2 * x, 2 * y)
    body(w, top, top, fh + FLOOR, h, (px * (x - 3 * r), py * (y - 3 * r)), r)
    return w.text(name)


def gullwing(name, dim, pads):
    """A moulded package with bent leads on two or four sides: SOIC, SSOP, VSSOP, MSOP, TSSOP, SOT-23, QFP. Rows: lead_span (over the
    leads), body_w (across the lead rows), body_l (along them), height, lead_w, foot_l; with a thermal pad ep_w and ep_l (the same two
    directions); if there: lead_t, stand_off, and for four unequal sides span_l (over the leads along y). Leads stand at their pads."""
    w, h, ep, sides = Writer(), dim("height"), thermal_pad(pads), lead_sides(pads)
    t = dim("lead_t") if dim.has("lead_t") else 0.15       # lead metal and gap under the body when the sheet has no row
    low = max(dim("stand_off"), FLOOR) if dim.has("stand_off") else 0.10
    on_x = {axis for axis, *_ in sides.values()} != {1}    # the rows run along y: leads point along x
    across, along, span = dim("body_w") / 2, dim("body_l") / 2, dim("lead_span") / 2
    bx, by = (across, along) if on_x else (along, across)
    zm, half, foot = (low + h) / 2, dim("lead_w") / 2, dim("foot_l")
    for n, (axis, s, at) in sides.items():
        reach = dim("span_l") / 2 if axis == 1 and on_x and dim.has("span_l") else span
        edge = bx if axis == 0 else by
        heel = max(reach - foot, edge + 0.02)
        if heel + t >= reach:
            raise ValueError("the datasheet sizes do not fit this shape: no room for the leads beside the body")
        x, r = heel + t / 2, min(heel + t / 2 - edge, (zm - t / 2) / 2, 0.6 * (reach - heel - t / 2), 3 * t)  # the bends fill the drop
        path = bent([(edge - 0.15, zm), (x, zm), (x, t / 2), (reach, t / 2)], t, r, BEND_STEPS if len(sides) <= 48 else 2)
        ends = [[(s * u, v, z) if axis == 0 else (v, s * u, z) for u, z in path] for v in (at - half, at + half)]
        w.solid(f"lead {n}", *ends, TIN)
    if ep:
        cx, cy = pads[ep][0][:2]
        ex, ey = (dim("ep_w") / 2, dim("ep_l") / 2) if on_x else (dim("ep_l") / 2, dim("ep_w") / 2)
        box(w, "exposed pad", cx - ex, cx + ex, cy - ey, cy + ey, 0, low + 0.05, TIN)
    lean = min(0.07 * h, 0.1 * min(bx, by))                # mould draft, about 8 degrees
    full, small = rect(-bx, bx, -by, by), rect(-bx + lean, bx - lean, -by + lean, by - lean)
    slab(w, "body, lower half", small, low, zm, BLACK, top=full)
    r = 0.12 * min(bx, by)
    one = pads["1"][0]
    body(w, full, small, zm, h, (sign(one[0]) * (bx - lean - 2 * r), sign(one[1]) * (by - lean - 2 * r)), r)
    return w.text(name)


def tdson8(name, dim, pads):
    """Infineon PG-TDSON-8 (SuperSO8): leads 1 to 4 on one side, the drain tab with leads 5 to 8 on the other. Rows: length (over the
    leads, E1), body_l (E), width (D), height (A), lead_t (A1), lead_w (b), lead_l (L), tab_w (D1), tab_l (E2, from the lead ends),
    tab_notch (M), tie_out (D2)."""
    w, x, y, h, t = Writer(), dim("length") / 2, dim("width") / 2, dim("height"), dim("lead_t")
    b, s = dim("lead_w") / 2, sign(pads["1"][0][0])        # s: the side of leads 1 to 4
    for n in "1234":
        cy = pads[n][0][1]
        box(w, f"lead {n}", *sorted((s * x, s * (x - dim("lead_l")))), cy - b, cy + b, 0, t, TIN)
    far, neck, half = -s * (x - dim("tab_l")), -s * (x - dim("tab_notch")), dim("tab_w") / 2
    tie = far - s * 0.25                                   # tie bar width (measured)
    rows = sorted(next(p[1] for p in pads[n] if p[3] < 1) for n in "5678")
    comb = [(neck, half), (tie, half), (tie, y + dim("tie_out")), (far, y + dim("tie_out")), (far, -y - dim("tie_out")),
            (tie, -y - dim("tie_out")), (tie, -half), (neck, -half)]
    for cy in rows:
        comb += [(neck, cy - b), (-s * x, cy - b), (-s * x, cy + b), (neck, cy + b)]
    slab(w, "drain", comb, 0, t, TIN)
    e, slope = dim("body_l") / 2, 0.15                     # the sides lean in by this much at the top (measured)
    box(w, "body foot", -e, e, -y, y, FLOOR, t, BLACK)
    mark = s * (e - 0.9), sign(pads["1"][0][1]) * (y - 1.0)   # index mark (measured)
    body(w, rect(-e, e, -y, y), rect(-e + slope, e - slope, -y + slope, y - slope), t, h, mark, 0.27)
    return w.text(name)


def tdson8_fused(name, dim, pads):
    """Infineon PG-TDSON-8-59 (outline U04): leads 1 to 3 are one source strap, the leads end flush with the body, tie bars at the tab.
    Rows: length (E), width (D3, over the tie bars), body_w (D), height (A), lead_t (c), lead_w (b), gate_l (L1), source_w (D2),
    source_l (E2), lead_l (L), tab_w (D1), tab_l (E1, the tab without its leads)."""
    w, x, y, h, t = Writer(), dim("length") / 2, dim("body_w") / 2, dim("height"), dim("lead_t")
    b, s = dim("lead_w") / 2, sign(pads["1"][0][0])
    mid = pads["2"][0][1]
    box(w, "source", *sorted((s * x, s * (x - dim("source_l")))), mid - dim("source_w") / 2, mid + dim("source_w") / 2, 0, t, TIN)
    cy = pads["4"][0][1]
    box(w, "gate", *sorted((s * x, s * (x - dim("gate_l")))), cy - b, cy + b, 0, t, TIN)
    neck, half, wide = -s * (x - dim("lead_l")), dim("tab_w") / 2, dim("width") / 2
    far, bar = neck + s * dim("tab_l"), 0.25               # tie bar width (measured)
    comb = [(neck, half), (far - s * 2 * bar, half), (far - s * 2 * bar, wide), (far - s * bar, wide), (far - s * bar, half), (far, half),
            (far, -half), (far - s * bar, -half), (far - s * bar, -wide), (far - s * 2 * bar, -wide), (far - s * 2 * bar, -half), (neck, -half)]
    for cy in sorted(next(p[1] for p in pads[n] if p[3] < 1) for n in "5678"):
        comb += [(neck, cy - b), (-s * x, cy - b), (-s * x, cy + b), (neck, cy + b)]
    slab(w, "drain", comb, 0, t, TIN)
    e, slope = x - 0.02, 0.15                              # the lead ends stay visible; the sides lean in at the top (measured)
    box(w, "body foot", -e, e, -y, y, FLOOR, t, BLACK)
    body(w, rect(-e, e, -y, y), rect(-e + slope, e - slope, -y + slope, y - slope), t, h, (s * (e - 0.9), sign(pads["1"][0][1]) * (y - 1.0)), 0.27)
    return w.text(name)


# ---- connectors ----

def smt_header_keyed(name, dim, pads):
    """Samtec FTSH-1xx-xx-DV-K: two rows of posts bent into tails, with the keying shroud, its slot on the odd side. Rows: length,
    body_w, body_h, body_top, post_sq, post_above, tail_span, shroud_l, shroud_h, slot_w."""
    w, x, half, top, sq = Writer(), dim("length") / 2, dim("body_w") / 2, dim("body_top"), dim("post_sq")
    low, tip, wall = top - dim("body_h"), top + dim("post_above"), 0.82     # shroud wall (measured)
    row, bevel, tail = 1.27 / 2, 0.12, dim("tail_span") / 2                 # posts stand on the 1.27 mm grid of the pads
    box(w, "body", -x, x, -half, half, low, top, BLACK)
    for n, places in pads.items():
        cx, cy = places[0][:2]
        s, a = sign(cy), sq / 2
        box(w, f"tail {n}", cx - a, cx + a, *sorted((s * (row - a), s * tail)), 0, low, GOLD)
        slab(w, f"post {n}", rect(cx - a, cx + a, s * row - a, s * row + a), top, tip - 2 * bevel, GOLD)
        slab(w, f"post tip {n}", rect(cx - a, cx + a, s * row - a, s * row + a), tip - 2 * bevel, tip, GOLD,
             top=rect(cx - a + bevel, cx + a - bevel, s * row - a + bevel, s * row + a - bevel))
    k, high, slot = dim("shroud_l") / 2, top + dim("shroud_h"), dim("slot_w") / 2
    odd = sign(pads["1"][0][1])
    back = sorted((-odd * half, -odd * (half + wall)))
    front = sorted((odd * half, odd * (half + wall)))
    box(w, "shroud back", -k, k, *back, low, high, BLACK)
    outline = [(-k, low), (k, low), (k, high), (slot, high), (slot, top), (-slot, top), (-slot, high), (-k, high)]
    w.solid("shroud front", [(u, front[0], v) for u, v in outline], [(u, front[1], v) for u, v in outline], BLACK)
    return w.text(name)


def rj45_jack(name, dim, pads):
    """A shielded RJ45 jack, tab down, front towards -y. Rows: width, length, height, pin_w, pin_t, pin_below, led_pin_below,
    peg_below, peg_to_front, peg_span, peg_to_row1, tab_w. Signal pins 1 to 8, LED pins 9 to 12 and shield tabs (SH) stand in their
    pads. The opening, the LED windows, the pegs and the EMI fingers have no printed size: they were measured on the maker's drawing."""
    w = Writer()
    cx = (pads["1"][0][0] + pads["8"][0][0]) / 2
    front = pads["1"][0][1] - dim("peg_to_row1") - dim("peg_to_front")
    x, h, back = dim("width") / 2, dim("height"), front + dim("length")

    def put(u, v, z):                                      # u across, v up, z into the jack from its front face
        return cx + u, front + z, v

    plate, deep = 0.25, 11.0                               # shield sheet; depth of the opening behind it
    window = [(-2.6, 0.40), (2.6, 0.40), (2.6, 1.02), (6.95, 1.02), (6.95, 3.40), (6.37, 3.60), (6.37, 11.74), (-6.37, 11.74),
              (-6.37, 3.60), (-6.95, 3.40), (-6.95, 1.02), (-2.6, 1.02)]
    plug = [(-2.13, 1.20), (2.13, 1.20), (2.13, 2.30), (3.20, 2.30), (3.20, 3.97), (6.10, 3.97), (6.10, 11.26), (-6.10, 11.26),
            (-6.10, 3.97), (-3.20, 3.97), (-3.20, 2.30), (-2.13, 2.30)]
    shell = rounded(-x, x, 0, h, 0.30)
    inside = rect(-x + plate, x - plate, plate, h - plate)
    slab(w, "shield front", shell, 0, plate, METAL, holes=[window], put=put)
    slab(w, "shield sides", shell, plate, plate + deep, METAL, holes=[inside], put=put)
    slab(w, "shield rear", shell, plate + deep, dim("length"), METAL, put=put)
    slab(w, "insulator", inside, plate, plate + deep, BLACK, holes=[plug], put=put)
    box(w, "left LED", -6.93, -3.82, 1.09, 3.07, 0.05, plate, GREEN, put=put)
    box(w, "right LED", 3.73, 6.83, 1.09, 3.07, 0.05, plate, YELLOW, put=put)
    for i in range(8):                                     # contacts, 1.02 mm apart, slanting down into the opening
        u = 1.02 * (i - 3.5)
        w.solid(f"contact {i + 1}", *([(cx + v, front + a, b) for a, b in ((3.0, 8.75), (3.3, 8.75), (deep, 11.0), (deep, 11.26))]
                                      for v in (u - 0.20, u + 0.20)), GOLD)
    a, b = dim("pin_w") / 2, dim("pin_t") / 2
    for n in map(str, range(1, 13)):
        px, py = pads[n][0][:2]
        low = dim("pin_below") if int(n) <= 8 else dim("led_pin_below")
        box(w, f"pin {n}", px - a, px + a, py - b, py + b, -low, 0, TIN)
    thick, side = 0.20, dim("tab_w") / 2                   # shield tabs: sheet thickness; as long as the signal pins on the drawing
    for px, py, *_ in pads["SH"]:
        s = sign(px - cx)
        outer = cx + s * x
        ring = [(py - side, 0), (py - side, -dim("pin_below") + side), (py, -dim("pin_below")), (py + side, -dim("pin_below") + side), (py + side, 0)]
        strip(w, "shield tab", ring, *sorted((outer, outer - s * thick)), METAL)
    r, flat, taper = 1.55, 1.33, 1.30                      # location pegs: round, with two flats, narrower at the end
    peg_y = front + dim("peg_to_front")
    for s in (-1, 1):
        def peg(k):
            return [(cx + s * dim("peg_span") / 2 + k * u, peg_y + k * max(-flat, min(flat, v))) for u, v in circle(0, 0, r)]
        low = -dim("peg_below")
        slab(w, "location peg", peg(1), low + taper, 0, BLACK)
        slab(w, "location peg end", peg(0.85), low, low + taper, BLACK, top=peg(1))
    # EMI fingers, two on the top and two on each side: (back from the front face, out from the shield), narrowing towards the tip
    path = [(0.3, 0.0), (1.5, 0.52), (2.9, 0.95), (4.8, 1.32), (6.6, 1.50), (7.55, 2.04)]
    foil = 0.12
    ring = path + [(a, b - foil) for a, b in path[:0:-1]]

    def wide(a):
        return 1.20 - (1.20 - 0.80) * (a - 0.3) / 7.25
    for tag, u0, turned in (("top", -2.72, 0), ("top", 2.72, 0), ("left", 9.31, -1), ("left", 3.85, -1), ("right", 9.31, 1), ("right", 3.85, 1)):
        def at(a, b, v):
            return (cx + turned * (x + b), front + a, u0 + v) if turned else (cx + u0 + v, front + a, h + b)
        w.solid(f"EMI finger {tag}", [at(a, b, -wide(a)) for a, b in ring], [at(a, b, wide(a)) for a, b in ring], METAL)
    return w.text(name)


# VHDCI receptacle, mating side (Honda HDRA). Measured on the maker's drawing, mm:
SHELL_T, SHELL_SLANT, SHELL_R = 0.25, 1.20, 0.60           # shell sheet, how much narrower the 35-68 side is, corners
CAVITY_H, CAVITY_D, SCREW_R = 2.40, 5.10, 0.85             # opening across the rows, its depth, M2 thread hole
LATCH_X, LATCH_W, LATCH_OUT = (-9.0, -3.0, 3.0, 9.0), 1.40, 0.37   # spring fingers on both long sides of the shell


def _dee(half_l, half_w, slant, r):
    """The D outline: the long side up (positions 1 to 34), corners cut in a few steps."""
    pts, out = [(-half_l + slant, -half_w), (half_l - slant, -half_w), (half_l, half_w), (-half_l, half_w)], []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % 4]
        near = []
        for q in (a, b):
            d = math.dist(p, q)
            near.append((p[0] + (q[0] - p[0]) * r / d, p[1] + (q[1] - p[1]) * r / d))
        for t in (0, 0.25, 0.5, 0.75, 1):                  # a quadratic curve from one side to the other
            out.append(tuple((1 - t) ** 2 * near[0][k] + 2 * t * (1 - t) * p[k] + t * t * near[1][k] for k in (0, 1)))
    return out


def _mating_side(w, dim, put, back):
    """Flange, shell, insulator and contacts. Local frame: u along the rows, v towards positions 1 to 34, z out of the flange face
    (z = 0 there); `back`: thickness of the metal flange behind it."""
    fl, fw, out = dim("flange_l") / 2, dim("flange_w") / 2, dim("shell_out")
    screws = [circle(s * dim("screw_span") / 2, 0, SCREW_R) for s in (-1, 1)]
    slab(w, "flange", rect(-fl, fl, -fw, fw), -back, 0, METAL, holes=screws, put=put)
    sl, sw = dim("shell_l") / 2, dim("shell_w") / 2
    outer, inner = _dee(sl, sw, SHELL_SLANT, SHELL_R), _dee(sl - SHELL_T, sw - SHELL_T, SHELL_SLANT, SHELL_R - 0.2)
    slab(w, "shell", outer, 0, out, METAL, holes=[inner], put=put)
    floor, c = out - CAVITY_D, dim("cavity_l") / 2
    slab(w, "insulator", inner, 0, floor, BLACK, put=put)
    slab(w, "insulator rim", inner, floor, out - 0.10, BLACK, holes=[rect(-c, c, -CAVITY_H / 2, CAVITY_H / 2)], put=put)
    pitch = dim("contact_pitch")
    for s in (-1, 1):
        for i in range(34):
            u = (i - 16.5) * pitch
            box(w, "contact", u - 0.15, u + 0.15, *sorted((s * 0.70, s * 0.95)), floor, out - 0.6, GOLD, put=put)
        for u in LATCH_X:
            ring = [(sw, out - 1.1), (sw + LATCH_OUT, out - 3.4), (sw + LATCH_OUT - 0.15, out - 3.4), (sw - 0.05, out - 1.6)]
            w.solid("shell spring", *([put(u + e, s * v, z) for v, z in ring] for e in (-LATCH_W / 2, LATCH_W / 2)), METAL)


def _locks(w, dim, pads):
    """The two board locks: metal strips through the plated holes."""
    t, half = dim("lock_t") / 2, 0.50                      # half width of the strip (measured; the hole is 1.2 mm)
    for px, py, pw, ph in pads["SH"]:
        if pw == ph:                                       # the round pads; the large ones take the hold downs
            box(w, "board lock", px - t, px + t, py - half, py + half, -dim("l_lock"), 1.0, METAL)


def vhdci_vertical(name, dim, pads):
    """Honda HDRA-EC68FDT+, opening up. Rows: flange_l, flange_w, body_w, flange_z (flange face above the board), shell_out, shell_l,
    shell_w, cavity_l, screw_span, contact_pitch, l_contact, l_lock, l_peg, lock_t, peg_w, land_peg_span, peg_row, hold_w."""
    w, face = Writer(), dim("flange_z")
    metal = 2.96                                           # height of the metal flange (measured)
    under = face - metal
    _mating_side(w, dim, lambda u, v, z: (u, v, face + z), metal)
    fl, fw = dim("flange_l") / 2, dim("flange_w") / 2
    box(w, "insulator foot", -14.0, 14.0, -1.66, 1.66, 1.48, 2.20, BLACK)          # measured, with the parts below
    box(w, "insulator base", -14.0, 14.0, -fw, fw, 2.20, under, BLACK)
    span, half, deep = dim("land_peg_span") / 2, dim("body_w") / 2, dim("l_peg")
    row, pw = -dim("peg_row"), dim("peg_w") / 2
    for s in (-1, 1):
        box(w, "end block", *sorted((s * 14.0, s * 16.0)), -fw, fw, 0, under, BLACK)
        box(w, "end plate", *sorted((s * 16.0, s * fl)), -fw, fw, 1.25, under, BLACK)
        box(w, "end foot", *sorted((s * 20.45, s * fl)), -fw, fw, 0.10, 1.25, BLACK)
        rib = [(-half, 0), (half, 0), (half, 3.2), (fw, 4.6), (-fw, 4.6), (-half, 3.2)]
        strip(w, "rib", rib, s * span - 0.43, s * span + 0.43, BLACK)
        slab(w, "location peg", rect(s * span - 0.43, s * span + 0.43, row - pw, row + pw), -1.24, 0, BLACK)
        slab(w, "location peg end", rect(s * span - 0.20, s * span + 0.20, row - 0.15, row + 0.15), -deep, -1.24, BLACK,
             top=rect(s * span - 0.43, s * span + 0.43, row - pw, row + pw))
        hold = dim("hold_w") / 2
        box(w, "hold down", *sorted((s * 17.86, s * 20.17)), -hold, hold, 0, 0.25, METAL)
        box(w, "hold down link", *sorted((s * 16.0, s * 17.86)), -1.0, 1.0, 0, 0.25, METAL)
    _locks(w, dim, pads)
    inner = min(abs(p[0][1]) for n, p in pads.items() if n.isdigit())
    low, e = -dim("l_contact"), 0.15                       # contacts 0.3 mm square (measured)
    for n, places in pads.items():
        if not n.isdigit():
            continue
        px, py = places[0][:2]
        s = sign(py)
        if abs(py) > inner + 0.1:                          # the outer rows bend outwards just above the board
            far = abs(py)
            path = [(far - e, low), (far + e, low), (far + e, 0.75), (inner + e, 0.75), (inner + e, 1.48), (inner - e, 1.48), (inner - e, 0.45), (far - e, 0.45)]
        else:
            path = [(inner - e, low), (inner + e, low), (inner + e, 1.48), (inner - e, 1.48)]
        strip(w, f"contact {n}", [(s * a, b) for a, b in path], px - e, px + e, GOLD)
    return w.text(name)


def vhdci_right_angle(name, dim, pads):
    """Honda HDRA-EC68LFDT, opening towards -y. Rows as for vhdci_vertical, and: height, depth (over the shell), body_d (behind the
    flange face), axis_z (centre line above the board), lock_to_front, peg_to_front, land_peg_span, leg_t, peg_w."""
    w, h, axis = Writer(), dim("height"), dim("axis_z")
    front = pads["SH"][0][1] - dim("lock_to_front")
    back, metal = front + dim("body_d"), 2.95              # depth of the metal flange (measured)
    _mating_side(w, dim, lambda u, v, z: (u, front - z, axis + v), metal)
    fl, rear = dim("flange_l") / 2, front + 4.70           # rear face of the full width part, then the narrower rear (measured)
    under = h - dim("flange_w")
    wide, recess, inner = 16.80, 14.60, front + 4.00       # half width of the rear part and of its recess, start of the recess
    box(w, "bracket", -fl, fl, front + metal, inner, under, h, BLACK)
    for s in (-1, 1):
        box(w, "bracket end", *sorted((s * recess, s * fl)), inner, rear, under, h, BLACK)
        box(w, "side wall", *sorted((s * recess, s * wide)), rear, back, 0, h, BLACK)
        box(w, "bracket foot", *sorted((s * 10.70, s * 15.10)), front, rear, 0, 0.90, BLACK)
        cx, cy = s * dim("land_peg_span") / 2, front + dim("peg_to_front")
        a, b, low = dim("leg_t") / 2, dim("peg_w") / 2, -dim("l_peg")
        box(w, "leg", cx - a, cx + a, cy - b, cy + b, low + 0.6, under, BLACK)
        slab(w, "leg end", rect(cx - 0.6 * a, cx + 0.6 * a, cy - 0.3 * b, cy + 0.3 * b), low, low + 0.6, BLACK,
             top=rect(cx - a, cx + a, cy - b, cy + b))
        box(w, "hold down", *sorted((s * 16.87, s * 20.50)), front + 4.80, front + 8.44, 0, 0.25, METAL)
        box(w, "hold down link", *sorted((s * 16.0, s * 16.87)), pads["SH"][0][1] - 1.0, pads["SH"][0][1] + 1.0, 0, 0.25, METAL)
    box(w, "locator plate", -recess, recess, rear, back, 0.40, 1.90, BLACK)
    _locks(w, dim, pads)
    low, e, half_rows = -dim("l_contact"), 0.15, dim("row_half")
    for n, places in pads.items():
        if not n.isdigit():
            continue
        px, py = places[0][:2]
        z = axis + (half_rows if int(n) <= 34 else -half_rows)
        path = [(inner, z - e), (py - e, z - e), (py - e, low), (py + e, low), (py + e, z + e), (inner, z + e)]
        strip(w, f"contact {n}", path, px - e, px + e, GOLD)
    return w.text(name)


def powerpole_right_angle(name, dim, pads):
    """Two single-pole power housings side by side, lying on the board, each with a right-angle contact into its slot (pads 1 and 2, red
    and black). Rows: housing_w (one pole), housing_h, housing_l, leg_to_front, leg_below, contact_w, contact_t, contact_drop."""
    w, wide, h, long, front = Writer(), dim("housing_w") / 2, dim("housing_h"), dim("housing_l"), dim("leg_to_front")
    cw, t, below = dim("contact_w") / 2, dim("contact_t"), dim("leg_below")
    top = dim("contact_drop") - below                      # upper face of the contact above the board
    s = sign(sum(p[1] for p in pads["MP"]))                # the mounting holes lie toward the mating side
    # DRAWING CHOICES, measured on the side view: length of the two mating halves, how far they stand in, the gap between them, moulding wall
    mate, inset, gap, wall = 7.8, 0.6, 0.6, 1.2
    for n, tag, rgb in (("1", "red", RED), ("2", "black", BLACK)):
        x, y = pads[n][0][:2]
        far, back = y + s * front, y + s * (front - long)
        ys = lambda a, b: sorted((a, b))                   # noqa: E731
        neck, deep = far - s * mate, back + s * 3          # the wire opening is drawn 3 mm deep
        box(w, f"housing {tag}", x - wide, x + wide, *ys(deep, neck), 0, h, rgb)
        slab_z = (("floor", 0, wall, -wide, wide), ("roof", h - wall, h, -wide, wide), ("left wall", wall, h - wall, -wide, -wide + wall),
                  ("right wall", wall, h - wall, wide - wall, wide))
        for part, z0, z1, x0, x1 in slab_z:
            box(w, f"housing {tag}, {part}", x + x0, x + x1, *ys(back, deep), z0, z1, rgb)
        for part, z0, z1 in (("tongue", inset, (h - gap) / 2), ("hood", (h + gap) / 2, h - inset)):
            box(w, f"housing {tag}, {part}", x - wide + inset, x + wide - inset, *ys(neck, far), z0, z1, rgb)
        path = [(y - s * t / 2, -below), (y + s * t / 2, -below), (y + s * t / 2, top - t), (deep, top - t), (deep, top), (y - s * t / 2, top)]
        w.solid(f"contact {n}", *[[(v, u, z) for u, z in path] for v in (x - cw, x + cw)], TIN)
    return w.text(name)


def dsub_right_angle(name, dim, pads):
    """A two-row D-sub lying on the board, opening towards -y, plug or socket, with board locks in the SH holes. Seen from the front pin 1
    is on the left of a plug and on the right of a socket, so the footprint tells which. Rows: flange_width, height, depth, shell_width
    (inside of a plug's shell, outside of a socket's), shell_depth, row_to_flange, pin_below, pcb_row_pitch, screw_spacing,
    screw_hole, pin_w."""
    # DRAWING CHOICES, mm, measured on the drawing: inside height of a plug's shell, shell sheet, corner radius, slope of the ends, flange
    # sheet, depth of the full-width block, its top below the flange's, top of the rear body and of the feet, body past the end contacts,
    # contact diameter
    tall, sheet, corner, slope, metal, bar, lower, rear_z, foot_z, past, pin_d = 8.5, 0.4, 2.0, math.tan(math.radians(10)), 0.33, 3.3, 0.3, 11.2, 2.6, 1.33, 1.0
    # Not from the drawing: the play between a plug's shell and a socket's (0.6 is the difference of their printed widths), how far a
    # plug's pins end inside its shell, depth of a socket's holes, bore of the threaded insert, the two prongs of a board lock
    play, short, bore_d, insert, prong, gap, lock_l = 0.6, 0.8, 4.0, 1.15, 0.5, 0.6, 2.8
    w, high, half, screw = Writer(), dim("height"), dim("flange_width") / 2, dim("screw_hole") / 2
    contacts = {n: p[0][:2] for n, p in pads.items() if n.isdigit()}
    cx = sum(p[0] for p in pads["SH"]) / len(pads["SH"])
    near, far = min(y for _, y in contacts.values()), max(y for _, y in contacts.values())
    front, plug, out = near - dim("row_to_flange"), contacts["1"][0] < cx, dim("shell_depth")
    rear = front + dim("depth") - out                      # rear face of the body
    put = lambda u, v, z: (cx + u, front - z, high / 2 + v)  # noqa: E731  u, v on the flange face, z out of it
    holes = [circle(s * dim("screw_spacing") / 2, 0, screw) for s in (-1, 1)]

    def dee(width, height, r):
        """The D outline with this widest measure, long side up."""
        grow = width / 2 - max(x for x, _ in _dee(width / 2, height / 2, height * slope, r))
        return _dee(width / 2 + grow, height / 2, height * slope, r)

    slab(w, "flange", rounded(-half, half, -high / 2, high / 2, 1.0), -metal, 0, METAL, holes=holes, put=put)
    slab(w, "insulator block", rect(-half, half, -high / 2 + FLOOR, high / 2 - lower), -bar, -metal, BLACK, holes=holes, put=put)
    for hole, s in zip(holes, (-1, 1)):
        slab(w, "threaded insert", hole, -bar, -metal, METAL, holes=[circle(s * dim("screw_spacing") / 2, 0, insert)], put=put)
    inside, tall = dim("shell_width") - (0 if plug else 2 * sheet), tall if plug else tall - play - 2 * sheet
    inner = dee(inside, tall, corner)
    slab(w, "shell", dee(inside + 2 * sheet, tall + 2 * sheet, corner + sheet), 0, out, METAL, holes=[inner], put=put)
    at = {n: (x - cx, dim("pcb_row_pitch") / 2 * (1 if y == far else -1)) for n, (x, y) in contacts.items()}
    if plug:
        for n, (u, v) in at.items():
            slab(w, f"contact {n}", circle(u, v, pin_d / 2, 12), 0, out - short, GOLD, put=put)
    else:
        slab(w, "insulator", inner, 0, out - bore_d, BLACK, put=put)
        slab(w, "insulator face", inner, out - bore_d, out - 0.1, BLACK, holes=[circle(u, v, pin_d / 2, 12) for u, v in at.values()], put=put)
    wide = max(abs(u) for u, _ in at.values()) + past
    box(w, "insulator body", cx - wide, cx + wide, front + bar, rear, FLOOR, rear_z, BLACK)
    for sx, sy, _, _ in pads["SH"]:
        s = sign(sx - cx)
        slab(w, "insulator foot", rect(*sorted((cx + s * wide, cx + s * half)), front + bar, rear), FLOOR, foot_z, BLACK,
             holes=[circle(sx, sy, screw)])
        for e in (-1, 1):
            box(w, "board lock", *sorted((sx + e * gap / 2, sx + e * (gap / 2 + prong))), sy - 0.5, sy + 0.5, -lock_l, foot_z, TIN)
    t = dim("pin_w") / 2
    for n, (x, y) in contacts.items():
        box(w, f"contact {n} tail", x - t, x + t, y - t, y + t, -dim("pin_below"), FLOOR, TIN)
    return w.text(name)


def usb_c_receptacle(name, dim, pads):
    """A USB Type-C receptacle on the board, opening towards -y, the origin in the middle of its shell. Rows: shell_width, shell_depth,
    height, axis_z (middle of the opening above the board), opening_w, opening_h, stake_below, stake_front_w, stake_rear_w, peg_d, peg_below,
    tail_out (behind the shell), tail_w, tail_w_wide."""
    # DRAWING CHOICES, mm: depth of the opening, the tongue in it (measured on the front view), its contacts, thickness of the solder tails
    deep, tongue_w, tongue_t, recess, tail_t = 4.8, 6.7, 0.7, 0.4, 0.15
    w, half, back, axis = Writer(), dim("shell_width") / 2, dim("shell_depth") / 2, dim("axis_z")
    put = lambda u, v, z: (u, z - back, axis + v)          # noqa: E731  z into the opening from the front face

    def stadium(wide, high):
        return rounded(-wide / 2, wide / 2, -high / 2, high / 2, 0.98 * high / 2)

    ow, oh, wall = dim("opening_w"), dim("opening_h"), dim("height") - axis - dim("opening_h") / 2
    inner = stadium(ow, oh)
    slab(w, "shell", stadium(2 * half, oh + 2 * wall), 0, 2 * back, METAL, holes=[inner], put=put)
    slab(w, "insulator", inner, deep, 2 * back - 0.05, BLACK, put=put)
    box(w, "tongue", -tongue_w / 2, tongue_w / 2, -tongue_t / 2, tongue_t / 2, recess, deep, BLACK, put=put)
    for i in range(12):
        for s in (-1, 1):
            u = (i - 5.5) * 0.5
            box(w, "contact", u - 0.125, u + 0.125, *sorted((s * tongue_t / 2, s * (tongue_t / 2 + 0.03))), recess + 0.5, deep, GOLD, put=put)
    done = set()
    for n, places in pads.items():
        x, y, pw, _ = places[0]
        if n == "SH" or x in done:
            continue
        done.add(x)
        t = (dim("tail_w_wide") if pw > 0.45 else dim("tail_w")) / 2
        box(w, f"tail {n}", x - t, x + t, back - 1.0, back + dim("tail_out"), 0, tail_t, GOLD)
    mid = sum(p[1] for p in pads["SH"]) / len(pads["SH"])
    for x, y, pw, _ in pads["SH"]:
        t, s = (dim("stake_front_w") if y < mid else dim("stake_rear_w")) / 2, sign(x)
        box(w, "shell stake", *sorted((s * half, s * (half - wall))), y - t, y + t, -dim("stake_below"), axis, METAL)
    for s in (-1, 1):
        slab(w, "peg", circle(s * dim("land_peg_span") / 2, -(back - dim("edge_offset")) + dim("land_peg_row"), dim("peg_d") / 2, 16), -dim("peg_below"),
             axis - oh / 2 - wall, BLACK)
    return w.text(name)


def banana_socket(name, dim, pads):
    """A shrouded 4 mm socket lying on the board, its pin at the origin, opening towards -x. Rows: body_width, height (of the body),
    stand_off (under it), body_length, nose_length, nose_dia, nose_bore, contact_bore, contact_recess, axis_up (above the body's underside),
    pin_below, pin_dia, post_w, pcb_pin_to_panel, pcb_pin_to_post, pcb_post_pitch."""
    # DRAWING CHOICES, mm: wall of the inner sleeve, bore of the contact (a 4 mm plug), width of a post's shoulder (measured); both bores end at the body
    sleeve, plug, shoulder = 0.9, 4.0, 1.5
    w, under, half, panel, long = Writer(), dim("stand_off"), dim("body_width") / 2, -dim("pcb_pin_to_panel"), dim("nose_length")
    axis = under + dim("axis_up")
    put = lambda u, v, z: (panel - z, u, axis + v)         # noqa: E731  z out of the body towards the opening
    box(w, "body", panel, panel + dim("body_length"), -half, half, under, under + dim("height"), BLACK)
    ring = lambda d: circle(0, 0, d / 2, 32)               # noqa: E731
    bore, reach = dim("contact_bore"), long - dim("contact_recess")
    slab(w, "shroud", ring(dim("nose_dia")), 0, long, BLACK, holes=[ring(dim("nose_bore"))], put=put)
    slab(w, "sleeve", ring(bore + 2 * sleeve), 0, long, BLACK, holes=[ring(bore)], put=put)
    slab(w, "contact", ring(bore), 0, reach, GOLD, holes=[ring(plug)], put=put)
    slab(w, "pin 1", circle(*pads["1"][0][:2], dim("pin_dia") / 2), -dim("pin_below"), under, GOLD)
    t, back, pitch = dim("post_w") / 2, dim("pcb_pin_to_post"), dim("pcb_post_pitch")
    for x in (back - pitch, back):
        for s in (-1, 1):
            y = s * pitch / 2
            box(w, "post shoulder", x - shoulder / 2, x + shoulder / 2, y - t, y + t, 0, under, GOLD)
            box(w, "post", x - t, x + t, y - t, y + t, -dim("pin_below"), 0, GOLD)
    return w.text(name)


def tactile_switch(name, dim, pads):
    """A top actuated push button with four J leads at the ends of the x axis. Rows: body_l (x), body_w (y), body_h (corner posts), cover_h (metal
    cover), height (over the button), button_l, button_w, dim_l (over the leads), lead_up (height of a lead's end), lead_gap and lead_outer (the two leads
    of one end, inner and outer edges)."""
    # DRAWING CHOICES, mm: lead thickness, length of a lead under the body, thickness of the cover, side of a corner post (measured)
    t, under, plate, post, white = 0.12, 0.5, 0.2, 0.9, (0.9, 0.9, 0.88)
    w, x, y = Writer(), dim("body_l") / 2, dim("body_w") / 2
    cover, out = dim("cover_h"), dim("dim_l") / 2
    box(w, "body", -x, x, -y, y, t, cover - plate, BLACK)
    octagon = [(-x + post, -y), (x - post, -y), (x, -y + post), (x, y - post), (x - post, y), (-x + post, y), (-x, y - post), (-x, -y + post)]
    slab(w, "cover", [(a * 0.995, b * 0.995) for a, b in octagon], cover - plate, cover, METAL)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corner = [(sx * x, sy * y), (sx * (x - post), sy * y), (sx * x, sy * (y - post))]
        slab(w, "corner post", corner if sx * sy > 0 else corner[::-1], cover - plate, dim("body_h"), BLACK)
        y0, y1 = sorted((sy * dim("lead_gap") / 2, sy * dim("lead_outer") / 2))
        ring = [(x - under, 0), (x, 0), (out, dim("lead_up")), (out - t, dim("lead_up")), (x - t / 2, t), (x - under, t)]
        put = lambda u, v, z, s=sx: (s * u, z, v)          # noqa: E731
        slab(w, "lead", ring, y0, y1, TIN, put=put)
    bl, bw = dim("button_l") / 2, dim("button_w") / 2
    slab(w, "button", rounded(-bl, bl, -bw, bw, 0.98 * bw), cover, dim("height"), white)
    return w.text(name)


SHAPES = {f.__name__: f for f in (stacked_frame, chip_capacitor, chip_resistor, kelvin_strip, j_bend, molded_inductor, ceramic_can, qfn, gullwing,
                                  tdson8, tdson8_fused, smt_header_keyed, rj45_jack, vhdci_vertical, vhdci_right_angle, chip_led,
                                  powerpole_right_angle, dsub_right_angle, usb_c_receptacle, banana_socket, tactile_switch)}

# The rows a shape cannot do without: what eda.intake looks for and asks about. The thermal pad's rows join when the footprint has one.
NEEDS = {
    "chip_capacitor": ("length", "width", "thickness_t", "dim_e"),
    "chip_resistor": ("dim_l", "dim_w", "dim_t", "dim_a", "dim_b"),
    "kelvin_strip": ("dim_l", "dim_w", "dim_h", "dim_t", "dim_a", "dim_b"),
    "j_bend": ("dim_g", "dim_b", "dim_c", "dim_d", "dim_a", "dim_e"),
    "molded_inductor": ("width", "length", "height", "term_w", "term_l", "term_gap"),
    "ceramic_can": ("dim_l", "dim_w", "height", "term_l", "term_w", "term_gap_l", "term_gap_w"),
    "chip_led": ("dim_l", "dim_w", "height", "base_h", "lens_l", "term_gap", "term_w", "notch_r"),
    "powerpole_right_angle": ("housing_w", "housing_h", "housing_l", "leg_to_front", "leg_below", "contact_w", "contact_t", "contact_drop"),
    "dsub_right_angle": ("flange_width", "height", "depth", "shell_width", "shell_depth", "row_to_flange", "pin_below", "pcb_row_pitch",
                         "screw_spacing", "screw_hole", "pin_w"),
    "tactile_switch": ("body_l", "body_w", "body_h", "cover_h", "height", "button_l", "button_w", "dim_l", "lead_up", "lead_gap", "lead_outer"),
    "usb_c_receptacle": ("shell_width", "shell_depth", "height", "axis_z", "opening_w", "opening_h", "stake_below", "stake_front_w", "stake_rear_w",
                         "peg_d", "peg_below", "tail_out", "tail_w", "tail_w_wide", "edge_offset", "land_peg_span", "land_peg_row"),
    "banana_socket": ("body_width", "height", "stand_off", "body_length", "nose_length", "nose_dia", "nose_bore", "contact_bore", "contact_recess", "axis_up",
                      "pin_below", "pin_dia", "post_w", "pcb_pin_to_panel", "pcb_pin_to_post", "pcb_post_pitch"),
    "qfn": ("width", "length", "height", "lead_w", "lead_l"),
    "gullwing": ("lead_span", "body_w", "body_l", "height", "lead_w", "foot_l"),
    "tdson8": ("length", "body_l", "width", "height", "lead_t", "lead_w", "lead_l", "tab_w", "tab_l", "tab_notch", "tie_out"),
    "tdson8_fused": ("length", "width", "body_w", "height", "lead_t", "lead_w", "gate_l", "source_w", "source_l", "lead_l", "tab_w", "tab_l"),
}
# Which rows are the outside sizes eda.step compares, where the keys do not say so
SIZES = {"j_bend": {"length": "dim_g", "width": "dim_c", "height": "dim_d"}, "kelvin_strip": {"length": "dim_l", "width": "dim_w", "height": "dim_h"},
         "qfn": {"length": "length", "width": "width", "height": "height"}}
# (shape, category, package): the first line that matches both chooses the shape of a new part
KINDS = (
    ("chip_resistor", r"resistor_(?:thick|thin)_film", r""),
    ("kelvin_strip", r"current_sense_resistor", r"Kelvin"),
    ("chip_capacitor", r"capacitor_mlcc", r"^\d{4}M?\b"),
    ("j_bend", r"diode", r"DO-?214|\bSM[ABC]\b"),
    ("molded_inductor", r"inductor", r""),
    ("ceramic_can", r"oscillator|crystal", r""),
    ("chip_led", r"diode_led", r"^(?:0402|0603|0805|1206)\b"),
    ("powerpole_right_angle", r"connector_power", r"^PP15/45.*right angle"),
    ("tactile_switch", r"tactile_switch", r"J type|J.?lead"),
    ("usb_c_receptacle", r"connector_usb_c", r""),
    ("banana_socket", r"connector_banana", r"right angle"),
    ("dsub_right_angle", r"connector_dsub", r"right angle"),
    ("tdson8_fused", r"mosfet", r"TDSON-?8-(?:59|U04)\b"),
    ("tdson8", r"mosfet", r"TDSON-?8\b"),
    ("qfn", r"", r"(?:QFN|DFN|(?<!TD)SON)(?![A-Z])"),
    ("gullwing", r"", r"SOIC|SSOP|MSOP|TSSOP|HTSSOP|\bSOP|\bSO\b|\bSO-\d|SO ?PowerPAD|SOT-?23|SC-?70|QFP"),
)


def pick(category, package):
    """The shape that fits a part's category and package words, or None."""
    return next((s for s, c, p in KINDS if re.search(c, category or "") and re.search(p, package or "", re.I)), None)


def needs(shape, pads):
    """The row keys `shape` cannot do without for this footprint."""
    more = ("ep_w", "ep_l") if shape in ("qfn", "gullwing") and thermal_pad(pads) else ()
    return NEEDS.get(shape, ()) + more
