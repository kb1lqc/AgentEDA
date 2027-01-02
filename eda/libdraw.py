"""Draw a part's own symbol and footprint from its datasheet rows, in place of a vendor's file.

    python -m eda.libdraw symbol <Value> [--dry-run]
        Draws <Value>.kicad_sym from the [[pin]] table. A part that has a symbol keeps the place and length of each pin, so a sheet that
        uses it stays connected; a new part gets its pins placed by kind (place).
    python -m eda.libdraw footprint <Value> [--dry-run]
        Draws <Value>.kicad_mod from the [land] rows (chip parts, two and four rows of leads, exposed pad, Kelvin resistors), from the
        solder pad limits of an SMB diode, from the pad rows of a pin header or a TDSON-8, or a connector's (eda.connector_pads). The present file gives nothing but the pin 1 corner it
        is compared at; a size without a row is refused, never copied.
    python -m eda.libdraw model <Value> [--dry-run]
        Replaces the part's 3D model from a maker or a library with one drawn from its size rows (eda.step_shapes), reading the rows it
        lacks from the package outline as eda.intake fill does. Names the missing rows, and changes nothing, when they do not suffice.
    python -m eda.libdraw compare <Value> <old .kicad_sym or .kicad_mod>
        What differs between the part's file and another one: pins (number, name, type, place) or pads (number, place, size).

The first two print the same comparison with the file they replace. When the two differ the datasheet page decides, never the
vendor's file. A new footprint has no review mark: the engineer reviews it as any other (docs/CLI.md section 17).
What a datasheet does not print (text sizes, silkscreen, courtyard) is a DRAWING CHOICE, a constant below.
"""

import math
import re
import sys
import tomllib
from pathlib import Path

from . import connector_pads, kicad
from .part import find, read_toml

GENERATOR = "agenteda"
NEW = "there was no file"
# DRAWING CHOICES, mm
GRID = 0.01           # pads are rounded to this
COURTYARD = 0.25      # around pads and body, then outwards to 0.05 mm
SILK, FAB, CRTYD = 0.12, 0.10, 0.05
CONNECTOR_ROOM = 0.50   # the same for a connector
SILK_CLEAR = 0.20     # silkscreen line to copper, line centre
TI_RADIUS = 0.05      # Texas Instruments land drawings print (R0.05) TYP on their lead pads: used without a land_pad_radius row
SMB_TOE, SMB_HEEL = 0.35, 0.10  # solder beyond the longest lead and inside the shortest foot, SMB diodes
TAB_LEAD = 0.8        # length of a TDSON drain lead's own pad, inside the tab
PASTE_WINDOWS, PASTE_SHARE = 2, 0.60  # an exposed pad: 2 x 2 paste windows over this share of its area


def n(v):
    """A coordinate as text."""
    return f"{round(v, 4) + 0.0:g}"


def q(text):
    return kicad.Q(str(text)).raw


# ---------------------------------------------------------------- symbols

def old_pins(path):
    """[(number, x, y, angle, length, hidden)] of a symbol file."""
    out = []
    for p in kicad.find_all(kicad.read(path), "pin"):
        get = {c[0]: c for c in p if isinstance(c, list) and c}
        at = [float(v) for v in get["at"][1:]] + [0.0]
        out.append((str(get["number"][1]), at[0], at[1], int(at[2]) % 360, float(get["length"][1]), "hide" in get or "hide" in p))
    return out


def old_units(path):
    """{pin number: unit} of a symbol file; a small symbol has one unit, 1."""
    return {str(next(c for c in p if isinstance(c, list) and c[0] == "number")[1]): max(1, int(u[1].rsplit("_", 2)[1]))
            for u in kicad.find_all(kicad.read(path), "symbol")[1:] for p in kicad.find_all(u, "pin")}


def _line(points, width=0.254, fill="none"):
    return (f'(polyline (pts {" ".join(f"(xy {n(x)} {n(y)})" for x, y in points)}) (stroke (width {n(width)}) (type default)) '
            f"(fill (type {fill})))")


def _inner(x, y, angle, length):
    """The end of a pin at the symbol body."""
    return x + length * round(math.cos(math.radians(angle))), y + length * round(math.sin(math.radians(angle)))


def _ends(pins):
    """The two body ends of a two-terminal symbol on the x axis, left first."""
    return sorted(_inner(*p[1:5])[0] for p in pins)


def body_capacitor(pins, info):
    a, b = _ends(pins)
    mid = (a + b) / 2
    plate = [[(x, -1.778), (x, 1.778)] for x in (mid - 0.381, mid + 0.381)]
    return [_line([(a, 0), (mid - 0.381, 0)], 0.1524), *[_line(p, 0.3048) for p in plate], _line([(mid + 0.381, 0), (b, 0)], 0.1524)], 1.778


def body_resistor(pins, info):
    a, b = _ends(pins)
    step = (b - a) / 12
    zig = [(a, 0)] + [(a + step * (2 * i + 1), 1.016 * (1 if i % 2 == 0 else -1)) for i in range(6)] + [(b, 0)]
    return [_line(zig)], 1.016


def body_kelvin(pins, info):
    """Current pins on the element, sense pins on a tap at each end. The current pins are those named I."""
    names = info["names"]
    force = {("L" if p[1] < 0 else "R"): p for p in pins if names[p[0]].startswith("I")}
    sense = {("L" if p[1] < 0 else "R"): p for p in pins if names[p[0]].startswith("E")}
    (a, ya), (b, _) = _inner(*force["L"][1:5]), _inner(*force["R"][1:5])
    a, b = a + 1.27, b - 1.27
    step = (b - a) / 12
    zig = [(a, ya)] + [(a + step * (2 * i + 1), ya + 1.016 * (1 if i % 2 == 0 else -1)) for i in range(6)] + [(b, ya)]
    out = [_line(zig), _line([(a - 1.27, ya), (a, ya)]), _line([(b, ya), (b + 1.27, ya)])]
    for side, x in (("L", a), ("R", b)):
        ex, ey = _inner(*sense[side][1:5])
        out += [_line([(ex, ey), (x, ey), (x, ya)], 0.1524),
                f"(circle (center {n(x)} {n(ya)}) (radius 0.254) (stroke (width 0) (type default)) (fill (type outline)))"]
    return out, 2.54


def body_tvs(pins, info):
    """One-way TVS: the triangle points at the cathode bar, whose ends bend as a Zener's do."""
    ends = {info["names"][p[0]]: _inner(*p[1:5])[0] for p in pins}
    k, a = ends["K"], ends["A"]
    s, mid = (1 if k > a else -1), (k + a) / 2
    tip, back = mid + 1.27 * s, mid - 1.27 * s
    return [_line([(a, 0), (back, 0)], 0.1524), _line([(back, 1.27), (back, -1.27), (tip, 0), (back, 1.27)], fill="outline"),
            _line([(tip - 0.635 * s, 1.27), (tip, 1.27), (tip, -1.27), (tip + 0.635 * s, -1.27)]), _line([(tip, 0), (k, 0)], 0.1524)], 1.27


def _dot(x, y, r, fill="none", width=0.254):
    return f"(circle (center {n(x)} {n(y)}) (radius {n(r)}) (stroke (width {n(width)}) (type default)) (fill (type {fill})))"


def body_led(pins, info):
    """A diode, the triangle pointing at the cathode bar, with two arrows leaving it."""
    ends = {info["names"][p[0]]: _inner(*p[1:5])[0] for p in pins}
    k, a = ends["K"], ends["A"]
    s, mid = (1 if k > a else -1), (k + a) / 2
    tip, back = mid + 1.27 * s, mid - 1.27 * s
    out = [_line([(back, 1.27), (back, -1.27), (tip, 0), (back, 1.27)]), _line([(tip, 1.27), (tip, -1.27)])]
    out += [_line([(e, 0), (b, 0)], 0.1524) for e, b in ((a, back), (tip, k)) if abs(e - b) > 0.01]
    for x in (mid - 0.635, mid + 0.635):                   # the light: up and to the right
        end = (x + 1.27, 2.794)
        out.append(_line([(x, 1.524), end, (end[0] - 0.762, end[1]), end, (end[0], end[1] - 0.762)], 0.1524))
    return out, 2.794


def body_crystal(pins, info):
    """The quartz between two plates; case pins below or above join a broken outline of the case."""
    side = sorted(_inner(*p[1:5])[0] for p in pins if p[3] in (0, 180))
    case = [_inner(*p[1:5]) for p in pins if p[3] in (90, 270)]
    if len(side) != 2:
        raise ValueError("a crystal needs its two crystal pins left and right, and its case pins above or below")
    a, b = side
    mid, out = (a + b) / 2, []
    for end, s in ((a, -1), (b, 1)):
        out += [_line([(end, 0), (mid + s * 1.27, 0)], 0.1524), _line([(mid + s * 1.27, 1.27), (mid + s * 1.27, -1.27)], 0.508)]
    out.append(f"(rectangle (start {n(mid - 0.635)} 1.905) (end {n(mid + 0.635)} -1.905) (stroke (width 0.254) (type default)) (fill (type none)))")
    if case:
        x, y = min(abs(a - mid), abs(b - mid)), 2.54
        out += [_line([(mid - x, s * 1.524), (mid - x, s * y), (mid + x, s * y), (mid + x, s * 1.524)], 0.1524) for s in (-1, 1)]
        out += [_line([(px, py), (px, math.copysign(y, py))], 0.1524) for px, py in case if abs(py) > y]
    return out, 2.54


def body_inductor(pins, info):
    """Four turns between the two pins, along whichever axis they lie on, with a dot at pin 1 (the maker's start of the winding)."""
    ends = {p[0]: _inner(*p[1:5]) for p in pins}
    upright = abs(ends["1"][0] - ends["2"][0]) < 0.01
    a, b = sorted(e[1 if upright else 0] for e in ends.values())
    at = lambda u, v: (v, u) if upright else (u, v)        # noqa: E731
    r, out = (b - a) / 8, []
    for i in range(4):
        c = a + (2 * i + 1) * r
        start, mid, end = at(c - r, 0), at(c, r), at(c + r, 0)
        out.append(f"(arc (start {n(start[0])} {n(start[1])}) (mid {n(mid[0])} {n(mid[1])}) (end {n(end[0])} {n(end[1])}) "
                   "(stroke (width 0.254) (type default)) (fill (type none)))")
    one = ends["1"][1 if upright else 0]
    out.append(_dot(*at(one + math.copysign(0.381, (a + b) / 2 - one), 1.27), 0.254, "outline", 0))
    info["upright"] = upright
    return out, 1.524


def body_button(pins, info):
    """A push button that closes: two contacts and the bar above them; the two terminals of a side are joined, as the maker's schematic shows."""
    a, b = max(p[1] + p[4] for p in pins if p[3] == 0), min(p[1] - p[4] for p in pins if p[3] == 180)
    r, low = 0.508, min(p[2] for p in pins)
    return [*(_line([(x, 0), (x, low)]) for x in (a, b)), _dot(a + r, 0, r), _dot(b - r, 0, r), _line([(a, 1.27), (b, 1.27)]), _line([((a + b) / 2, 1.27), ((a + b) / 2, 3.048)])], 3.048


def body_dsub(pins, info):
    """The D of the shell, wide side left, with a filled contact for a plug and an open one for a socket, in two columns."""
    row = sorted((p for p in pins if p[3] == 0), key=lambda p: -p[2])
    x, top, bottom = _inner(*row[0][1:5])[0], row[0][2] + 1.27, row[-1][2] - 1.27
    wide = 7.62
    slope = 3.81                                           # the shell's slanted end
    out, r = [_line([(x, top + 1.905), (x + wide, top + 1.905 - slope), (x + wide, bottom - 1.905 + slope), (x, bottom - 1.905), (x, top + 1.905)], fill="background")], 0.762
    for i, p in enumerate(row):
        c = x + (2.286 if i % 2 == 0 else 5.334)
        out += [_line([(x, p[2]), (c - r, p[2])], 0.1524), _dot(c, p[2], r, "none" if info["socket"] else "outline")]
    for p in pins:
        if p[3] == 90:
            px, py = _inner(*p[1:5])
            out.append(_line([(px, py), (px, bottom - 1.905 + slope * (px - x) / wide)], 0.1524))
    info["box"] = (x, x + wide, bottom - 1.905, top + 1.905)
    return out, top + 1.905


def body_mosfet(pins, info):
    """Enhancement MOSFET with its body diode: gate on the left, drain and source on one vertical line."""
    pos = {info["names"][p[0]]: _inner(*p[1:5]) for p in pins}
    (gx, gy), (x, dy), (_, sy) = pos["G"], pos["D"], pos["S"]
    up = 1 if dy > sy else -1                              # drain at the top or at the bottom
    gate, chan, tap, dio = x - 3.175, x - 2.54, 1.778, x + 2.032
    out = [_line([(gx, gy), (gate, gy)]), _line([(gate, 2.032), (gate, -2.032)])]
    out += [_line([(chan, y - 0.635), (chan, y + 0.635)]) for y in (tap, 0, -tap)]
    out += [_line([(chan, tap * up), (x, tap * up), (x, dy)]), _line([(chan, -tap * up), (x, -tap * up), (x, sy)]),
            _line([(x, -tap * up), (x, 0), (chan, 0)])]
    p_type = info["p_channel"]
    tip, back = (x - 0.254, x - 1.524) if p_type else (chan + 0.254, chan + 1.524)
    out.append(_line([(tip, 0), (back, 0.508), (back, -0.508), (tip, 0)], 0, "outline"))
    to = up if not p_type else -up                         # the diode's cathode: the drain of an N, the source of a P channel part
    out += [_line([(x, 2.286), (dio, 2.286), (dio, -2.286), (x, -2.286)], 0.1524),
            _line([(dio - 0.889, -0.635 * to), (dio + 0.889, -0.635 * to), (dio, 0.635 * to), (dio - 0.889, -0.635 * to)], fill="outline"),
            _line([(dio - 0.889, 0.635 * to), (dio + 0.889, 0.635 * to)])]
    return out, 2.54


def body_box(pins, info):
    """A rectangle through the inner ends of the pins; a side without pins stands 2.54 mm clear."""
    ends = [(p[3], *_inner(*p[1:5])) for p in pins]
    side = lambda angle, i: [e[i] for e in ends if e[0] == angle]  # noqa: E731
    left, right, bottom, top = side(0, 1), side(180, 1), side(90, 2), side(270, 2)
    xs, ys = [e[1] for e in ends], [e[2] for e in ends]
    x0, x1 = (min(left) if left else min(xs) - 2.54), (max(right) if right else max(xs) + 2.54)
    y0, y1 = (min(bottom) if bottom else min(ys) - 2.54), (max(top) if top else max(ys) + 2.54)
    sides = left and right and [e[2] for e in ends if e[0] in (0, 180)] or []
    for edge, angle, s in ((y0, 90, -1), (y1, 270, 1)):    # a side pin on the edge's line: the edge moves out, the pins below it get shorter
        if any(abs(y - edge) < 0.6 for y in sides) and all(p[4] >= 2.54 for p in pins if p[3] == angle):
            info["shorter"] = {**info.get("shorter", {}), angle: 1.27}
            y0, y1 = (edge - 1.27, y1) if s < 0 else (y0, edge + 1.27)
    info["box"] = (x0, x1, y0, y1)
    out = [f"(rectangle (start {n(x0)} {n(y1)}) (end {n(x1)} {n(y0)}) (stroke (width 0.254) (type default)) (fill (type background)))"]
    longest = lambda angle: max((len(info["names"][p[0]]) for p in pins if p[3] == angle), default=0)  # noqa: E731
    if info["connector"] and (longest(0) + longest(180)) * 1.1 + 2 > x1 - x0:
        info["bare"] = True                                # no room for the names: a contact at each pin
        out += [_line([(x, y), (x + 1.27 * round(math.cos(math.radians(a))), y)], 0.508) for a, x, y in ends if a in (0, 180)]
    return out, y1


def body_magjack(pins, info):
    """The box of an RJ45 jack with its magnetics: each pair's transformer with center taps, the resistors from the cable side's taps to one
    line, and the capacitor from there to the chassis pin. Chokes, spare pairs and LEDs are left out. A box alone when the pins are named or placed otherwise."""
    out, y1 = body_box(pins, info)
    at = {info["names"][p[0]]: _inner(*p[1:5]) for p in pins if p[3] == 0 and not p[5]}
    pairs = [[at.get(name) for name in names] for names in (("TD+", "TCT", "TD-"), ("RD+", "RCT", "RD-"))]
    chassis = next((p for p in pins if info["names"][p[0]] == "CHS_GND" and p[3] == 90), None)
    x0, x1, y0, _ = info["box"]
    if not all(all(p) and abs(p[0][1] + p[2][1] - 2 * p[1][1]) < 0.01 and p[0][1] > p[2][1] for p in pairs) or not chassis or x1 - x0 < 33:
        return out, y1
    first, other, rail, end = x0 + 7.62, x0 + 11.43, x0 + 16.764, x0 + 18.796
    base, thin = y0 + 0.95, 0.1524                         # the line of the flat pin names at the bottom
    for pair, side in zip(pairs, ("TX", "RX")):
        (_, top), (_, tap), (_, low) = pair
        r = (top - low) / 8
        for x, s in ((first, 1), (other, -1)):
            for i in range(4):
                c = top - (2 * i + 1) * r
                out.append(f"(arc (start {n(x)} {n(c + r)}) (mid {n(x + s * r)} {n(c)}) (end {n(x)} {n(c - r)}) (stroke (width {thin}) (type default)) (fill (type none)))")
        out += [_line([(first - 1.651, y), (first, y)], thin) for y in (top, tap, low)]
        out += [_line([((first + other) / 2 + s * 0.254, top), ((first + other) / 2 + s * 0.254, low)], thin) for s in (-1, 1)]
        for y, sign in ((top, "+"), (low, "-")):
            out += [_line([(other, y), (end, y)], thin), f'(text "{side}{sign}" (at {n(end + 0.381)} {n(y)} 0) (effects (font (size 1 1)) (justify left)))']
        a, b = other + 1.016, other + 3.556
        zig = [(a + (b - a) * (2 * i + 1) / 12, tap + 0.508 * (1 if i % 2 == 0 else -1)) for i in range(6)]
        out += [_line([(other, tap), (a, tap), *zig, (b, tap), (rail, tap)], thin)]
    tie, c = pairs[1][1][1], end + 1.27
    name = chassis[1] - 0.8 * 1.1 / 1.27 * len("CHS_GND") / 2 - 0.254
    out += [_line([(rail, pairs[0][1][1]), (rail, base), (c - 0.254, base)], thin), _dot(rail, tie, 0.203, "outline", 0),
            *[_line([(x, base - 0.635), (x, base + 0.635)]) for x in (c - 0.254, c + 0.254)], _line([(c + 0.254, base), (name, base)], thin)]
    return out, y1


def place(data):
    """[(number, x, y, angle, length, hidden)] of the pins of a part that has no symbol yet. Two-terminal parts lie on the x axis, pin 1 left;
    a MOSFET has its gate left, drain up, source down (P channel: source up); in a box supplies and inputs stand left, grounds below them,
    outputs and the rest right, each side in the order of the numbers. Every pin end is on the 2.54 mm grid."""
    table = [(str(p["number"]), str(p["name"]), p["type"]) for p in data["pin"]]
    category, names = data["part"].get("category", ""), {p[1] for p in table}
    if names == {"I1", "I2", "E1", "E2"}:
        at = {"I2": (-12.7, 0, 0), "E2": (-12.7, -2.54, 0), "E1": (12.7, -2.54, 180), "I1": (12.7, 0, 180)}
        return [(num, *at[name], 7.62, False) for num, name, _ in table]
    if len(table) == 2:
        return [(num, *((-5.08, 0, 0) if i == 0 else (5.08, 0, 180)), 2.54, False) for i, (num, *_) in enumerate(table)]
    if "tactile_switch" in category and len(table) == 4:   # terminals 1 and 2 are one side of the contact, 3 and 4 the other
        return [(num, *at, 2.54, False) for (num, *_), at in zip(sorted(table), ((-5.08, 0, 0), (-5.08, -2.54, 0), (5.08, 0, 180), (5.08, -2.54, 180)))]
    if "mosfet" in category and names == {"G", "D", "S"}:
        up = "S" if re.search(r"(?i)\bP-?channel", data["part"].get("description", "")) else "D"
        seen, out = set(), []
        for num, name, _ in table:
            x, y, a = (-5.08, 0, 0) if name == "G" else (5.08, 7.62, 270) if name == up else (5.08, -7.62, 90)
            out.append((num, x, y, a, 5.08, name in seen))
            seen.add(name)
        return out
    if "crystal" in category:                              # the crystal between left and right, the case below
        ends = [p[0] for p in table if not re.match(r"(?i)G|NC|case", p[1])]
        if len(ends) == 2:
            case = [p[0] for p in table if p[0] not in ends]
            return [(num, *((-5.08, 0, 0) if num == ends[0] else (5.08, 0, 180) if num == ends[1] else (0, -5.08, 90)), 2.54, num in case[1:]) for num, *_ in table]
    ground = lambda name: bool(re.search(r"(?i)gnd|vss|^-?v(?:s-|ee)|^-V|^EP$|^DAP$|pad$", name))  # noqa: E731
    order = sorted(table, key=lambda p: (len(p[0]), p[0]))
    if "connector" in category or all(t in ("passive", "free") for *_, t in table):
        left, right = [order[::2]], [order[1::2]]
    else:
        pick = lambda f: [p for p in order if f(p)]  # noqa: E731
        gnd = pick(lambda p: ground(p[1]) and p[2] in ("power_in", "passive"))
        supply, inputs = pick(lambda p: p[2] == "power_in" and p not in gnd), pick(lambda p: p[2] == "input")
        outs, rest = pick(lambda p: p[2] in ("output", "power_out", "open_collector", "open_emitter", "tri_state")), None
        rest = pick(lambda p: p not in gnd + supply + inputs + outs)
        left, right = [supply, inputs, gnd], [outs, [p for p in rest if p[2] != "no_connect"], [p for p in rest if p[2] == "no_connect"]]
        if len(order) > 48:                                # many bidirectional pins: share them between the sides
            many = right.pop(1)
            left.insert(2, many[:max(0, (len(order) // 2) - sum(map(len, left)))])
            right.insert(1, [p for p in many if p not in left[2]])
    rows = lambda groups: [p for g in groups if g for p in (*g, None)][:-1]  # a blank line between groups  # noqa: E731
    left, right = rows(left), rows(right)
    longest = [max((len(p[1]) for p in side if p), default=0) for side in (left, right)]
    half = max(7.62, math.ceil((sum(longest) * 1.27 + 5.08) / 2 / 2.54) * 2.54) + 2.54
    top = (max(len(left), len(right)) - 1) // 2 * 2.54
    out = {p[0]: (p[0], sign * half, round(top - 2.54 * i, 2), angle, 2.54, False)
           for side, sign, angle in ((left, -1, 0), (right, 1, 180)) for i, p in enumerate(side) if p}
    return [out[num] for num, *_ in table]


BODIES = ((r"capacitor", body_capacitor), (r"current_sense_resistor", body_kelvin), (r"resistor", body_resistor), (r"^tvs_diode$", body_tvs),
          (r"mosfet", body_mosfet), (r"diode_led", body_led), (r"crystal", body_crystal), (r"inductor", body_inductor), (r"tactile_switch", body_button),
          (r"connector_dsub", body_dsub), (r"connector_rj45_magnetics", body_magjack), (r"", body_box))
LETTERS = {body_capacitor: "C", body_resistor: "R", body_kelvin: "R", body_tvs: "D", body_mosfet: "Q", body_led: "D", body_crystal: "Y",
           body_inductor: "L", body_button: "SW", body_dsub: "J", body_box: "U", body_magjack: "J"}
BOX_LETTERS = (("connector", "J"), ("oscillator", "Y"))    # the reference letter of a part drawn as a box, by its category


def flat_names(places, names, box):
    """Texts for the pin names of a box whose upright names (bottom and top pins) would run into others: those lie flat at the edge instead.
    None when nothing collides, or when they would not be clear lying flat either."""
    _, _, y0, y1 = box
    char, up, side, texts = 1.1 / 1.27, [], [], []         # width of a character per text height
    size = lambda name: char * len(re.sub(r"~\{(.*)\}", r"\1", name))  # noqa: E731
    seen = [(names[p[0]], p[3], *_inner(*p[1:5])) for p in places if not p[5] and names[p[0]] not in ("", "~")]
    for name, a, x, y in seen:
        long, s = 1.27 * size(name) + 1.4, 1 if a in (0, 90) else -1
        if a in (0, 180):
            side.append((*sorted((x, x + s * long)), y - 0.635, y + 0.635))
            texts.append((name, x + s * 1.016, y, 1.27, "left" if a == 0 else "right"))
        else:
            up.append((x - 0.635, x + 0.635, *sorted((y, y + s * long))))
    hit = lambda these, those: any(p is not q and p[0] < q[1] and q[0] < p[1] and p[2] < q[3] and q[2] < p[3] for p in these for q in those)  # noqa: E731
    if not hit(up, side + up):
        return None
    for high in (1.0, 0.8):
        flat = [(name, x, (y0 if a == 90 else y1) + (0.95 if a == 90 else -0.95), high, "") for name, a, x, y in seen if a in (90, 270)]
        room = [(x - high * size(t) / 2, x + high * size(t) / 2, y - high / 2, y + high / 2) for t, x, y, *_ in flat]
        if not hit(room, side + room):
            return [f"(text {q(t)} (at {n(x)} {n(y)} 0) (effects (font (size {n(z)} {n(z)})){f' (justify {how})' if how else ''}))" for t, x, y, z, how in texts + flat]
    return None


def symbol_text(folder, data, places, units=None):
    """The .kicad_sym text; `places` is old_pins() of the symbol that gives the pin places, `units` its old_units()."""
    info, value, table = data["part"], folder.name, {str(p["number"]): p for p in data["pin"]}
    if {p[0] for p in places} != set(table):
        raise ValueError(f"pin numbers differ from [[pin]]: {sorted({p[0] for p in places} ^ set(table))}")
    draw = next(f for pat, f in BODIES if re.search(pat, info.get("category", "")))
    ctx = {"names": {k: str(p["name"]) for k, p in table.items()},
           "connector": "connector" in info.get("category", ""), "socket": bool(re.search(r"(?i)socket|receptacle|female", info.get("description", ""))),
           "p_channel": bool(re.search(r"\bP-?channel", info.get("description", ""), re.I))}
    part_of = lambda p: (units or {}).get(p[0], 1)         # noqa: E731
    if len({part_of(p) for p in places}) > 1:              # a symbol in units: a box each, the fields at the first
        done, out = [], []
        for u in sorted({part_of(p) for p in places}):
            some = [p for p in places if part_of(p) == u]
            nums = {p[0] for p in some}
            one = kicad.parse(symbol_text(folder, {**data, "pin": [p for p in data["pin"] if str(p["number"]) in nums]}, some))
            symbol = next(c for c in one if isinstance(c, list) and c[0] == "symbol")
            unit = next(c for c in symbol if isinstance(c, list) and c[0] == "symbol")
            unit[1] = kicad.Q(f"{value}_{u}_1")
            done.append((one, symbol))
            out.append(unit)
        whole, first = done[0]
        at = next(i for i, c in enumerate(first) if isinstance(c, list) and c[0] == "symbol")
        first[at:at + 1] = out
        return kicad.dump(whole) + "\n"
    body, top = draw(places, ctx)
    places = [(*p[:4], p[4] - ctx.get("shorter", {}).get(p[3], 0), p[5]) for p in places]
    box = draw in (body_box, body_dsub, body_magjack)
    bare = not box or "bare" in ctx or draw is body_dsub   # pin names hidden
    flat = None if bare else flat_names(places, ctx["names"], ctx["box"])
    if flat:
        body, bare = body + flat, True
    x0, x1, y0, y1 = ctx.get("box", (0, 0, -top, top))
    refx, refy, valy = (x0, y1 + 1.27, y0 - 1.27) if box else ((sum(p[1] for p in places) / len(places)), top + 1.778, -top - 1.778)
    if draw is body_mosfet:
        refx, refy, valy = 8.89, 1.27, -1.27
    if draw is body_kelvin:
        valy = -5.08
    if draw is body_crystal and any(p[3] == 90 for p in places):
        valy = min(p[2] for p in places) - 1.27
    if ctx.get("upright"):
        refx, refy, valy = 2.54, 1.27, -1.27
    beside = box and any(p[3] == 90 and x0 - 1.27 < p[1] < x0 + 1.1 * len(value) + 1.27 for p in places)
    if beside:                                             # the value stands under the pins that leave the bottom
        valy = min(p[2] for p in places) - 1.27
    if any(p[3] == 270 for p in places) and box:
        refx = x0
    left = " (justify left)" if box or draw is body_mosfet or ctx.get("upright") else ""
    keys = " ".join(dict.fromkeys(re.findall(r"[\w.+-]+", f"{info.get('category', '').replace('_', ' ')} {value} {info.get('package', '')}")))
    font = "(font (size 1.27 1.27))"

    def prop(name, text, x=0, y=0, hide=True):
        return (f"(property {q(name)} {q(text)} (at {n(x)} {n(y)} 0) (show_name no) (do_not_autoplace no) {'(hide yes) ' if hide else ''}"
                f"(effects {font}{'' if hide else left}))")
    props = [prop("Reference", next((v for k, v in BOX_LETTERS if draw is body_box and k in info.get("category", "")), LETTERS[draw]), refx, refy, False), prop("Value", value, refx, valy, False), prop("Footprint", info["kicad_footprint"][:-10]),
             prop("Datasheet", info.get("datasheet_url") or info.get("datasheet_file", "")), prop("Description", info.get("description", "")),
             prop("ki_keywords", keys), prop("ki_fp_filters", value)]
    pins = [f"(pin {table[num]['type']} line (at {n(x)} {n(y)} {a}) (length {n(length)}) {'(hide yes) ' if hidden else ''}"
            f"(name {q(table[num]['name'])} (effects {font})) (number {q(num)} (effects {font})))" for num, x, y, a, length, hidden in places]
    small = draw in (body_capacitor, body_resistor, body_tvs, body_led, body_inductor)
    head = ("(pin_numbers (hide yes)) " if small else "") + ("(pin_names (offset 1.016))" if not bare else "(pin_names (offset 0.254) (hide yes))")
    text = (f"(kicad_symbol_lib (version 20251024) (generator {q(GENERATOR)}) (generator_version \"10.0\") (symbol {q(value)} {head} (exclude_from_sim no) "
            f"(in_bom yes) (on_board yes) (in_pos_files yes) (duplicate_pin_numbers_are_jumpers no) {' '.join(props)} "
            f"(symbol {q(value + '_1_1')} {' '.join(body)} {' '.join(pins)}) (embedded_fonts no)))")
    return kicad.dump(kicad.parse(text)) + "\n"


# ---------------------------------------------------------------- footprints

class Land:
    """The [land] rows of a part: land(quantity) is the size to draw, in mm."""

    def __init__(self, data):
        self.map, self.rows = kicad.land_map(data), data.get("param") or {}

    def has(self, *names):
        return all(k in self.map for k in names)

    def __call__(self, quantity):
        """The typ; of a printed range its middle; of several rows the middle of what they have in common."""
        rows = [self.rows[k] for k in self.map.get(quantity, ())]
        if not rows:
            raise ValueError(f"[land] has no {quantity}")
        if all("min" in t and "max" in t and "typ" not in t for t in rows):
            lo, hi = max(float(t["min"]) for t in rows), min(float(t["max"]) for t in rows)
            if lo > hi:
                raise ValueError(f"the {quantity} rows have no size in common")
            return round((lo + hi) / 2, 4)
        if "typ" not in rows[0]:
            raise ValueError(f"{quantity}: only one limit is printed")
        return float(rows[0]["typ"])


def _pad(num, x, y, w, h, ratio=0.0, layers='"F.Cu" "F.Mask" "F.Paste"', mask=None):
    shape = f"roundrect (at {n(x)} {n(y)}) (size {n(w)} {n(h)}) (roundrect_rratio {ratio:.6g})" if ratio else f"rect (at {n(x)} {n(y)}) (size {n(w)} {n(h)})"
    return f"(pad {q(num)} smd {shape} (layers {layers}){'' if mask is None else f' (solder_mask_margin {n(mask)})'})"


def finish_value(data, quantity):
    """The size to draw of a finish row (eda.kicad.FINISH, land_<quantity>): its typ, else the one limit printed (0.07 MAX); None without a row."""
    row = kicad.finish_rows(data).get(quantity)
    if row is None:
        return None
    for k in ("typ", "max", "min"):
        if k in row:
            return float(row[k])
    raise ValueError(f"land_{quantity} has no value")


def paste_windows(data, x, y):
    """[(x, y, w, h, corner radius)] of the paste apertures over an exposed pad centred at (x, y), from the land_paste_ep_* rows; None without them."""
    count = finish_value(data, "paste_ep_n")
    if count is None:
        return None
    w, h, r = finish_value(data, "paste_ep_w"), finish_value(data, "paste_ep_l"), finish_value(data, "paste_ep_radius") or 0.0
    if w is None or h is None:
        raise ValueError("land_paste_ep_n needs land_paste_ep_w and land_paste_ep_l")
    if count == 1:
        return [(x, y, w, h, r)]
    if count == 4:
        ox, oy = finish_value(data, "paste_ep_x"), finish_value(data, "paste_ep_y")
        if ox is None or oy is None:
            raise ValueError("four paste apertures need land_paste_ep_x and land_paste_ep_y")
        return [(x + sx * ox, y + sy * oy, w, h, r) for sy in (-1, 1) for sx in (-1, 1)]
    raise ValueError(f"{count:g} paste apertures over the exposed pad: eda.libdraw draws 1 or 4")


def _snap(v):
    return round(round(v / (GRID / 2)) * (GRID / 2), 4)


def pads_chip(land, numbers):
    """Two pads on the x axis, pin 1 on the left. The pad length across the part is pad_l."""
    gap = land("pad_gap")
    w = land("pad_w") if land.has("pad_w") else (land("outer_len") - gap) / 2
    w, h, at = _snap(w), _snap(land("pad_l")), _snap(gap / 2 + _snap(w) / 2)
    return [("1", -at, 0, w, h), ("2", at, 0, w, h)]


def _span(land):
    """(centre to centre of opposite rows, pad length)."""
    if land.has("row_gap", "row_outer") and not land.has("row_span"):
        gap, outer = land("row_gap"), land("row_outer")
        return (gap + outer) / 2, (outer - gap) / 2
    length = land("pad_l")
    return (land("row_span") if land.has("row_span") else land("row_gap") + length), length


def pads_rows(land, numbers, sides):
    """Leads on two or four sides, counted counter-clockwise from the top left; a position without a pin stays empty.
    The exposed pad has the number after the last position. With pad_w_wide the middle pad of each row has that width (TI's USON-10)."""
    count = int(land("positions") if land.has("positions") else land("pad_count") if land.has("pad_count") else len(numbers))
    pitch, w, (span, length) = land("pitch"), land("pad_w"), _span(land)
    if land.has("ep_w") and count == len(numbers) and count % sides:
        count -= 1                                         # the printed pad count includes the exposed pad
    per, out = count // sides, []
    for i in range(count):
        num, side, at = str(i + 1), i // per, (i % per - (per - 1) / 2) * pitch
        if num not in numbers:
            continue
        s = _snap(span / 2)
        w = land("pad_w_wide") if land.has("pad_w_wide") and i % per == (per - 1) / 2 else land("pad_w")
        x, y, pw, ph = {(0, 2): (-s, at, length, w), (1, 2): (s, -at, length, w), (0, 4): (-s, at, length, w), (1, 4): (at, s, w, length),
                        (2, 4): (s, -at, length, w), (3, 4): (-at, -s, w, length)}[side, sides]
        out.append((num, x, y, pw, ph))
    rest = sorted(numbers - {p[0] for p in out})
    if rest:
        if len(rest) != 1 or not land.has("ep_w", "ep_l"):
            raise ValueError(f"no land rows for pads {', '.join(rest)}")
        out.append((rest[0], 0, 0, land("ep_w"), land("ep_l")))
    return out


def pads_corners(land, numbers):
    """Four pads at the corners of a crystal or oscillator, counted counter-clockwise from the bottom left; row_gap along x, pad_gap along y,
    or from centre to centre row_span and pitch."""
    x = land("row_span") / 2 if land.has("row_span") else _snap((land("row_gap") + land("pad_l")) / 2)
    y = land("pitch") / 2 if land.has("pitch") else _snap((land("pad_gap") + land("pad_w")) / 2)
    return [(num, sx * x, sy * y, land("pad_l"), land("pad_w")) for num, sx, sy in zip(sorted(numbers), (-1, 1, 1, -1), (1, 1, -1, -1))]


def pads_switch(land):
    """A push button with four terminals: 1 and 2 along the top, 3 and 4 along the bottom, from the left."""
    span, length = _span(land)
    gap, outer = land("pad_gap"), land("outer_len")
    return [(num, sx * span / 2, sy * (gap + outer) / 4, length, round((outer - gap) / 2, 4)) for num, sx, sy in (("1", -1, -1), ("2", 1, -1), ("3", -1, 1), ("4", 1, 1))]


def pads_header(land, numbers):
    """A two-row surface-mount pin header: odd numbers along the bottom, even along the top, from the left."""
    pitch, w, length, (span, _) = land("pitch"), land("pad_w"), land("pad_l"), (land("row_outer") - land("pad_l"), 0)
    cols = len(numbers) // 2
    return [(str(i + 1), _snap((i // 2 - (cols - 1) / 2) * pitch), _snap(span / 2) * (1 if i % 2 == 0 else -1), w, length) for i in range(2 * cols)]


def pads_tab(land, names):
    """TDSON-8 with a drain tab: leads 1 to 4 on the left, the tab, and the drain leads 5 to 8 inside its far edge, flush with its sides."""
    if len(names) != 8 or not land.has("pad_w", "pad_l", "pitch", "row1_pos", "ep_far", "ep_w", "ep_l"):
        raise ValueError("a power package of another kind: it needs its own function in eda/libdraw.py")
    pitch, far, across = land("pitch"), land("ep_far"), land("ep_l")
    out = [(str(i + 1), -land("row1_pos"), (i - 1.5) * pitch, land("pad_l"), land("pad_w")) for i in range(4)]
    out.append(("5", round(far - land("ep_w") / 2, 4), 0, land("ep_w"), across))
    return out + [(str(5 + i), round(far - TAB_LEAD / 2, 4), (1.5 - i) * pitch, TAB_LEAD, round(across - 3 * pitch, 4)) for i in range(4)]


def _fused_across(land):
    """Across positions (x, source side negative) of a fused-lead TDSON-8: (source outer edge, source inner edge, drain near edge, finger
    base, finger end). DESIGN CHOICE: the origin is the centre of the copper across, where the drawing's crosshair stands (measured on
    DS p.13 to 0.02 mm; the stencil rows, dimensioned from that crosshair, then sit evenly inside the copper)."""
    total = land("src_len") + land("tab_gap") + land("tab_across")
    out = -total / 2
    return out, out + land("src_len"), out + land("src_len") + land("tab_gap"), total / 2 - land("finger_len"), total / 2


def pads_fused(land, names):
    """Infineon TDSON-8 with fused leads (Figure 2 'Boardpads & Apertures'): the source bar with a tooth per lead 1 to 3 on the left, the gate
    (4) beside it, the drain copper (5) with a finger per drain lead (5 to 8) on the right, pin 1 at the top. Along the rows (y) the drain is
    centred; its fingers start flush with its edges; the source pad stands src_over past the drain's pin-1 edge, its teeth end flush with
    its gate end (as drawn), and the gate follows gate_gap after it."""
    if set(names) != set("12345678"):
        raise ValueError("a fused-lead TDSON-8 has pins 1 to 8")
    a, fw, fg, tw, tg = land("tab_along"), land("finger_w"), land("finger_gap"), land("tooth_w"), land("tooth_gap")
    if abs(4 * fw + 3 * fg - a) > 0.01 or abs(land("src_along") + land("gate_gap") + land("gate_w") - land("src_over") + land("gate_in") - a) > 0.01:
        raise ValueError("the fused TDSON-8 land rows do not add up along the rows")
    out, inner, near, base, end = _fused_across(land)
    r = lambda v: round(v, 4)                              # noqa: E731
    top = -a / 2 - land("src_over")
    bottom = top + land("src_along")
    teeth_len, bar = land("tooth_len"), r(land("src_len") - land("tooth_len"))
    pads = [("1", r(inner - bar / 2), r((top + bottom) / 2), bar, land("src_along"))]
    pads += [(str(3 - i), r(out + teeth_len / 2), r(bottom - tw / 2 - i * (tw + tg)), r(teeth_len), tw) for i in range(3)]
    gate = bottom + land("gate_gap") + land("gate_w") / 2
    pads.append(("4", r(out + land("gate_len") / 2), r(gate), land("gate_len"), land("gate_w")))
    pads.append(("5", r((near + base) / 2), 0.0, r(base - near), a))
    pads += [(str(8 - i), r((base + end) / 2), r(-a / 2 + fw / 2 + i * (fw + fg)), land("finger_len"), fw) for i in range(4)]
    return pads


def copper_fused(land):
    """[(number, x, y, w, h)] of the copper under the solder mask of a fused-lead TDSON-8: the drain (5) and the source (1) each one
    rectangle the size of its mask openings' outline, as the maker's grey copper fills it."""
    a = land("tab_along")
    out, inner, near, base, end = _fused_across(land)
    top = -a / 2 - land("src_over")
    r = lambda v: round(v, 4)                              # noqa: E731
    return [("5", r((near + end) / 2), 0.0, r(end - near), a),
            ("1", r((out + inner) / 2), r(top + land("src_along") / 2), land("src_len"), land("src_along"))]


def paste_fused(land, pads):
    """[(x, y, w, h)] (w along x, across the rows) of the stencil apertures of a fused-lead TDSON-8, placed from the crosshair (the origin) as the drawing prints them."""
    at = {}
    for num, x, y, w, h in pads:
        at.setdefault(num, []).append((x, y, w, h))
    r = lambda v: round(v, 4)                              # noqa: E731
    fingers = [p for p in at["5"] if p[2] < 1.5] + [p for k in "678" for p in at[k]]
    out = []
    ew, el, gw, gl, e0 = land("ep_ap_along"), land("ep_ap_across"), land("ep_ap_gap_along"), land("ep_ap_gap_across"), -land("ep_ap_pos")
    # DESIGN CHOICE (the engineer's, 2027-01-02): the drawing does not add up across the drain (-0.95 + 1.50 + 0.20 + 1.50 + 0.28 = 2.53,
    # printed 2.52); the finger apertures keep the printed gap to the drain apertures, and fap_pos is 0.01 off
    lo, fl = e0 + 2 * el + gl + land("fap_ep_gap"), land("fap_l")
    out += [(r(lo + fl / 2), y, fl, land("fap_w")) for _, y, _, _ in fingers]
    out += [(r(e0 + el / 2 + j * (el + gl)), r(sy * (gw + ew) / 2), el, ew) for j in (0, 1) for sy in (-1, 1)]
    up_hi = e0 - land("src_ap_gap")
    up, lw = r(up_hi - land("bar_ap_l") / 2), up_hi - land("bar_ap_l") - land("tooth_ap_sep")
    low = r(lw - land("tooth_ap_l") / 2)
    bar = max(at["1"], key=lambda p: p[2] * p[3])
    bw, bg = land("bar_ap_w"), land("bar_ap_gap")
    out += [(up, r(bar[1] + k * (bw + bg)), land("bar_ap_l"), bw) for k in (-1, 0, 1)]
    teeth = [p for k in "123" for p in at[k] if p is not bar]
    out += [(low, y, land("tooth_ap_l"), land("tooth_ap_w")) for _, y, _, _ in teeth]
    gx, gy = at["4"][0][:2]
    out += [(up, gy, land("bar_ap_l"), land("gate_ap_w")), (low, gy, land("tooth_ap_l"), land("gate_ap_w"))]
    return out


def pads_kelvin(land, names):
    """A four-terminal resistor: current pads (I) and sense pads (E), flush at the outer ends, turned half round from end to end."""
    fl, sl, sw, end = land("force_len"), land("sense_len"), land("sense_wid"), land("end_span")
    fw = round(end - sw - land("fs_gap"), 4)
    outer, fy, sy = land("force_gap") / 2 + fl, end / 2 - fw / 2, end / 2 - sw / 2
    at = {"I2": (-(outer - fl / 2), -fy, fl, fw), "E2": (-(outer - sl / 2), sy, sl, sw), "E1": (outer - sl / 2, -sy, sl, sw), "I1": (outer - fl / 2, fy, fl, fw)}
    if set(names.values()) != set(at):
        raise ValueError("a Kelvin part needs the pins I1, I2, E1 and E2")
    return [(num, *at[name]) for num, name in names.items()]


def pads_smb(dim):
    """An SMB diode from one-sided limits (pad width I and length J at least, gap K at most) and the leads that stand on them."""
    foot, span = dim("dim_e", "max"), (dim("dim_g", "min"), dim("dim_g", "max"))
    gap = math.floor(min(dim("land_k", "max"), span[0] - 2 * foot - 2 * SMB_HEEL) * 20) / 20
    length = math.ceil(max(dim("land_j", "min"), (span[1] - gap) / 2 + SMB_TOE) * 20) / 20
    width = math.ceil(dim("land_i", "min") * 20) / 20
    at = (gap + length) / 2
    return [("1", -at, 0, length, width), ("2", at, 0, length, width)]


def layout(folder, data):
    """[(number, x, y, w, h)] of the pads, y down."""
    from .step import Dims
    category, land = data["part"].get("category", ""), Land(data)
    names = {str(p["number"]): str(p["name"]) for p in data["pin"]}
    if land.has("force_len"):
        return pads_kelvin(land, names)
    if re.search("diode", category) and {"land_i", "land_j", "land_k"} <= set(data["param"]):
        return pads_smb(Dims(data))
    if set(names) == set("1234") and land.has("pad_gap", "row_gap", "row_outer", "outer_len"):
        return pads_switch(land)
    if len(names) == 2 and land.has("pad_gap"):
        return pads_chip(land, set(names))
    if len(names) == 2 and land.has("pitch", "pad_w", "pad_l"):
        return [(n, s * _snap(land("pitch") / 2), 0, land("pad_w"), land("pad_l")) for n, s in zip(sorted(names), (-1, 1))]
    if len(names) == 4 and land.has("pad_w", "pad_l") and (land.has("pad_gap", "row_gap") or land.has("pitch", "row_span") and not land.has("pad_count")):
        return pads_corners(land, set(names))
    if land.has("tooth_len", "src_len"):
        return pads_fused(land, names)
    if land.has("row1_pos"):
        return pads_tab(land, names)
    if re.search("connector_header", category) and land.has("pitch", "row_outer", "pad_w", "pad_l"):
        return pads_header(land, set(names))
    package = data["part"].get("package", "")
    return pads_rows(land, set(names), 4 if re.search(r"QFP|QFN", package) else 2)


def body_size(data):
    """(x, y) of the body from the rows its 3D model is drawn from, or None. Leads along x."""
    from .step import Dims
    dim = Dims(data)
    if "switch" in data["part"].get("category", ""):       # a push button's leads are at the ends of its length
        return (dim("body_l"), dim("body_w")) if {"body_l", "body_w"} <= set(data["param"]) else None
    for kx, ky in (("body_w", "body_l"), ("dim_l", "dim_w"), ("dim_a_body", "dim_c"), ("length", "width")):
        try:
            return dim(kx), dim(ky)
        except ValueError:
            pass
    return None


def _outline(kind, x0, y0, x1, y1, width, layer):
    return f"({kind} (start {n(x0)} {n(y0)}) (end {n(x1)} {n(y1)}) (stroke (width {n(width)}) (type solid)){' (fill no)' if kind == 'fp_rect' else ''} (layer {q(layer)}))"


def footprint_text(folder, data):
    """The .kicad_mod text and its pads."""
    kind = connector_pads.pick(data["part"].get("category", ""))
    if kind:
        return connector_text(folder, data, kind)
    info, value, pads = data["part"], folder.name, layout(folder, data)
    if {p[0] for p in pads} != {str(p["number"]) for p in data["pin"]}:
        raise ValueError("the drawn pads are not the pins of the part")
    body = body_size(data) or (0, 0)
    eps = {i for i, p in enumerate(pads) if len(pads) > 4 and p[3] * p[4] > kicad.EP_AREA_RATIO * sorted(q[3] * q[4] for q in pads)[len(pads) // 2]}
    leads = [p for i, p in enumerate(pads) if i not in eps]
    mask = [Land({**data, "land": {"ep_w": f"land_ep_mask_{k}"}}) for k in "wl"] if "land_ep_mask_w" in data["param"] else None
    ti = "ti.com" in info.get("datasheet_url", "")
    lead_r, ep_r, clear = finish_value(data, "pad_radius"), finish_value(data, "ep_radius"), finish_value(data, "mask_clear")
    if lead_r is None and ti:
        lead_r = TI_RADIUS
    out = []
    if Land(data).has("tooth_len", "fap_w"):                 # solder mask defined: copper without mask, the openings on it; the printed stencil
        out = [_pad(num, x, y, w, h, layers='"F.Cu"') for num, x, y, w, h in copper_fused(Land(data))]
        out += [_pad(num, x, y, w, h, layers='"F.Cu" "F.Mask"', mask=0.0 if clear is None else clear) for num, x, y, w, h in pads]
        out += [_pad("", x, y, w, h, layers='"F.Paste"') for x, y, w, h in paste_fused(Land(data), pads)]
        eps = set()
    for i, (num, x, y, w, h) in enumerate(pads if not out else []):
        ep = i in eps
        r = ep_r if ep else lead_r
        out.append(_pad(num, x, y, w, h, r / min(w, h) if r else 0,
                        '"F.Cu"' if ep and mask else '"F.Cu" "F.Mask"' if ep else '"F.Cu" "F.Mask" "F.Paste"', clear))
        if ep:
            if mask:                                       # copper larger than the opening in the solder mask
                mw, mh = mask[0]("ep_w"), mask[1]("ep_w")
                out.append(_pad("", x, y, mw, mh, layers='"F.Mask"', mask=None if clear is None else 0))
            windows = paste_windows(data, x, y)
            if windows is None:                            # DESIGN CHOICE: no stencil printed: PASTE_WINDOWS x PASTE_WINDOWS over PASTE_SHARE
                if mask:
                    w, h = mw, mh                          # of the opening in the solder mask
                if any(q is not pads[i] and abs(q[1] - x) < w / 2 and abs(q[2] - y) < h / 2 for q in pads):
                    w, x = w - 2 * TAB_LEAD, x - TAB_LEAD      # a tab: its leads have their own paste
                k = math.sqrt(PASTE_SHARE) / PASTE_WINDOWS
                windows = [(x + sx * w / 4, y + sy * h / 4, _snap(w * k), _snap(h * k), 0) for sx in (-1, 1) for sy in (-1, 1)]
            out += [_pad("", wx, wy, ww, wh, r / min(ww, wh) if r else 0, layers='"F.Paste"') for wx, wy, ww, wh, r in windows]
    bx, by = body[0] / 2, body[1] / 2
    px, py = max(abs(x) + w / 2 for _, x, y, w, h in leads), max(abs(y) + h / 2 for _, x, y, w, h in leads)
    cathode = next((str(p["number"]) for p in data["pin"] if len(pads) == 2 and p["name"] in ("K", "C") and "diode" in info.get("category", "")), None)
    mark = SILK_CLEAR + SILK / 2 if cathode else 0
    room = CONNECTOR_ROOM if "connector" in info.get("category", "") else COURTYARD
    wide = [max([edge] + [abs(p[i]) + p[i + 2] / 2 for p in pads]) for i, edge in ((1, px), (2, py))]  # an exposed pad can reach past the leads
    cx, cy = (math.ceil(round((max(a + max(room, mark), b + room)) / 0.05, 6)) * 0.05 for a, b in zip(wide, (bx, by)))
    art = [_outline("fp_rect", -cx, -cy, cx, cy, CRTYD, "F.CrtYd")]
    if bx and by:
        polar = len(pads) > 2 or "diode" in info.get("category", "")
        cut = min(1.0, bx, by) * 0.5 if polar else 0
        pts = [(-bx + cut, -by), (bx, -by), (bx, by), (-bx, by), (-bx, -by + cut)] if cut else [(-bx, -by), (bx, -by), (bx, by), (-bx, by)]
        art.append(f'(fp_poly (pts {" ".join(f"(xy {n(x)} {n(y)})" for x, y in pts)}) (stroke (width {FAB}) (type solid)) (fill no) (layer "F.Fab"))')
    art += silkscreen(pads, bx, by, cathode)
    text = min(1.0, max(0.4, 0.4 * min(max(bx, px) * 2, max(by, py) * 2)))
    rows = ", ".join(f"{k} {'/'.join(v)}" for k, v in kicad.land_map(data).items()) or "land_i, land_j, land_k, dim_e, dim_g"
    descr = f"{info.get('manufacturer', '')} {value}, {info.get('package', '')}. Drawn by eda.libdraw from the part's datasheet rows: {rows}."
    fonts = lambda s: f"(effects (font (size {n(s)} {n(s)}) (thickness {n(0.15 * s)})))"  # noqa: E731
    head = _head(value, info, descr, -cy - 0.8, cy + 0.8, "smd")
    ref = f'(fp_text user "${{REFERENCE}}" (at 0 0 0) (layer "F.Fab") {fonts(text)})'
    model = "" if info.get("step", "none") in ("none", "embedded") else f'(model "{value}.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    return kicad.dump(kicad.parse(f"{head} {' '.join(art)} {ref} {' '.join(out)} (embedded_fonts no) {model})")) + "\n", pads


def _head(value, info, descr, top, bottom, attr, x=0.0):
    fonts = lambda s: f"(effects (font (size {n(s)} {n(s)}) (thickness {n(0.15 * s)})))"  # noqa: E731
    return (f'(footprint {q(value)} (version 20260206) (generator {q(GENERATOR)}) (generator_version "10.0") (layer "F.Cu") (descr {q(descr)}) (tags {q(info.get("package", ""))}) '
            f'(property "Reference" "REF**" (at {n(x)} {n(top)} 0) (layer "F.SilkS") {fonts(1)}) (property "Value" {q(value)} (at {n(x)} {n(bottom)} 0) (layer "F.Fab") {fonts(1)}) '
            f'(attr {attr}) (duplicate_pad_numbers_are_jumpers no)')


def connector_text(folder, data, kind):
    """The .kicad_mod text of a connector laid out by eda.connector_pads, and its numbered pads."""
    from .step import Dims
    info, value = data["part"], folder.name
    pads, (x0, y0, x1, y1), *more = kind(Dims(data), [str(p["number"]) for p in data["pin"]])
    if {p[0] for p in pads} - {""} != {str(p["number"]) for p in data["pin"]}:
        raise ValueError("the drawn pads are not the pins of the part")
    out, first = [], str(data["pin"][0]["number"])
    for num, how, x, y, w, h, dw, dh in pads:
        shape = "circle" if w == h and how != "smd" else "oval"
        if how == "smd":
            out.append(_pad(num, x, y, w, h))
            continue
        drill = f"(drill {n(dw)})" if dw == dh else f"(drill oval {n(dw)} {n(dh)})"
        ring = "np_thru_hole" if how == "hole" else "thru_hole"
        out.append(f'(pad {q(num)} {ring} {shape} (at {n(x)} {n(y)}) (size {n(w)} {n(h)}) {drill} (layers "*.Cu" "*.Mask"){" (remove_unused_layers no)" if how == "thru" else ""})')
    box = [min([x0] + [p[2] - p[4] / 2 for p in pads]), min([y0] + [p[3] - p[5] / 2 for p in pads]),
           max([x1] + [p[2] + p[4] / 2 for p in pads]), max([y1] + [p[3] + p[5] / 2 for p in pads])]
    room = [f((v + s * CONNECTOR_ROOM) / 0.05 - s * 1e-6) * 0.05 for v, s, f in zip(box, (-1, -1, 1, 1), (math.floor, math.floor, math.ceil, math.ceil))]
    art = [_outline("fp_rect", *room, CRTYD, "F.CrtYd"), _outline("fp_rect", x0, y0, x1, y1, FAB, "F.Fab")]
    a0, b0, a1, b1, step = x0 - 0.11, y0 - 0.11, x1 + 0.11, y1 + 0.11, 0.05
    clear = lambda x, y: all(max(abs(x - p[2]) - p[4] / 2, abs(y - p[3]) - p[5] / 2) > SILK_CLEAR for p in pads)  # noqa: E731
    for across, edge, lo, hi in ((True, b0, a0, a1), (True, b1, a0, a1), (False, a0, b0, b1), (False, a1, b0, b1)):
        run, count = None, int(round((hi - lo) / step))
        for i in range(count + 1):
            a = lo + i * step
            ok = i < count and all(clear(*((v, edge) if across else (edge, v))) for v in (a, a + step))
            if ok and run is None:
                run = a
            if not ok and run is not None:
                end = min(a, hi) if i < count else hi
                if end - run >= 0.3:
                    art.append(_outline("fp_line", *((run, edge, end, edge) if across else (edge, run, edge, end)), SILK, "F.SilkS"))
                run = None
    names = {str(p["number"]): str(p["name"]) for p in data["pin"]}
    for num, x, y in more[0] if more else ():              # the names of the pins, where a mix-up would do harm
        art.append(f'(fp_text user {q(names[num])} (at {n(x)} {n(y)} 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))')
        box[1] = min(box[1], y - 0.5)
    if len(data["pin"]) > 1 and not more:                  # a dot at pin 1, on the side away from the body's middle
        _, _, x, y, w, h, _, _ = next(p for p in pads if p[0] == first)
        at = (x - w / 2 - 0.45, y)
        art.append(f'(fp_circle (center {n(at[0])} {n(at[1])}) (end {n(at[0] + 0.15)} {n(at[1])}) (stroke (width {SILK}) (type solid)) (fill yes) (layer "F.SilkS"))')
    mid = (x0 + x1) / 2
    descr = f"{info.get('manufacturer', '')} {value}, {info.get('package', '')}. Drawn by eda.libdraw from the part's datasheet rows."
    head = _head(value, info, descr, min(room[1], box[1]) - 0.8, room[3] + 0.8, "through_hole" if sum(p[1] == "smd" for p in pads) < 3 else "smd", mid)
    ref = f'(fp_text user "${{REFERENCE}}" (at {n(mid)} {n((y0 + y1) / 2)} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))'
    model = "" if info.get("step", "none") in ("none", "embedded") else f'(model "{value}.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    return kicad.dump(kicad.parse(f"{head} {' '.join(art)} {ref} {' '.join(out)} (embedded_fonts no) {model})")) + "\n", [(p[0], *p[2:6]) for p in pads if p[0]]


def silkscreen(pads, bx, by, cathode=None):
    """Lines along the body's free edges and a dot at pin 1 (a bar for a diode's cathode); none on a chip part too small for one."""
    free = lambda x0, y0, x1, y1: all(x1 < x - w / 2 - SILK_CLEAR or x0 > x + w / 2 + SILK_CLEAR or y1 < y - h / 2 - SILK_CLEAR  # noqa: E731
                                      or y0 > y + h / 2 + SILK_CLEAR for _, x, y, w, h in pads)
    out, ex, ey = [], bx + 0.11, by + 0.11
    if cathode:                                            # a bracket round the cathode pad
        _, x, y, w, h = next(p for p in pads if p[0] == cathode)
        s, top = math.copysign(1, x), max(ey, h / 2 + SILK_CLEAR)
        end, start = x + s * (w / 2 + SILK_CLEAR), -s * (abs(x) - w / 2 - SILK_CLEAR)
        return [_outline("fp_line", *c, SILK, "F.SilkS") for c in ((start, -top, end, -top), (end, -top, end, top), (end, top, start, top))]
    if len(pads) == 2:
        if not (bx and by):
            return out
        inner = min(abs(x) - w / 2 for _, x, y, w, h in pads) - SILK_CLEAR
        if inner >= 0.1:
            out += [_outline("fp_line", -inner, s * ey, inner, s * ey, SILK, "F.SilkS") for s in (-1, 1)]
        return out
    step = 0.05
    for horizontal, edge, half in ((True, -ey, ex), (True, ey, ex), (False, -ex, ey), (False, ex, ey)) if bx and by else ():
        run, count = None, int(round(2 * half / step))
        for i in range(count + 1):
            a = -half + i * step
            ok = i < count and (free(a, edge, a + step, edge) if horizontal else free(edge, a, edge, a + step))
            if ok and run is None:
                run = a
            if not ok and run is not None:
                if a - run >= 0.3:
                    out.append(_outline("fp_line", *((run, edge, a, edge) if horizontal else (edge, run, edge, a)), SILK, "F.SilkS"))
                run = None
    _, x, y, w, h = next(p for p in pads if p[0] == "1")
    r = 0.15
    dot = (x, y - h / 2 - SILK_CLEAR - r) if w >= h else (x - w / 2 - SILK_CLEAR - r, y)
    out.append(f'(fp_circle (center {n(dot[0])} {n(dot[1])}) (end {n(dot[0] + r)} {n(dot[1])}) (stroke (width {SILK}) (type solid)) (fill yes) (layer "F.SilkS"))')
    return out


# ---------------------------------------------------------------- comparison and command line

def compare(new, old, tol=kicad.DEFAULT_TOL_MM):
    """Lines that say how two symbol files or two footprint files differ in what connects; [] when they agree."""
    out = []
    if str(new).endswith(".kicad_sym"):
        what = [{num: (name, kind) for num, name, kind in kicad.symbol_pins(f)} for f in (new, old)]
        where = [{p[0]: (*p[1:4], *([f"unit {units[p[0]]}"] if units[p[0]] > 1 else [])) for p in old_pins(f)} for f in (new, old) for units in (old_units(f),)]
        for num in sorted(set(what[0]) | set(what[1]), key=lambda t: (len(t), t)):
            a, b = [(*w.get(num, ("none",)), *p.get(num, ())) for w, p in zip(what, where)]
            if a != b:
                out.append(f"pin {num}: {' '.join(map(str, a))} | was {' '.join(map(str, b))}")
        return out
    sets = []
    for f in (new, old):
        by = {}
        for num, *box in kicad.pads(f):
            by.setdefault(num, []).append(box)
        sets.append({k: sorted(v) for k, v in by.items()})
    show = lambda ps: "; ".join(f"{n(w)} x {n(h)} at {n(x)}, {n(y)}" for x, y, w, h in ps) or "none"  # noqa: E731
    for num in sorted(set(sets[0]) | set(sets[1]), key=lambda t: (len(t), t)):
        a, b = sets[0].get(num, []), sets[1].get(num, [])
        if len(a) != len(b) or any(abs(u - v) > tol + 1e-6 for p, r in zip(a, b) for u, v in zip(p, r)):
            out.append(f"pad {num}: {show(a)} | was {show(b)}")
    done = [kicad.finish(f) for f in (new, old)]              # corner radii, solder mask margin, paste over the exposed pad
    for k in kicad.FINISH:
        a, b = done[0].get(k), done[1].get(k)
        if a != b and not (isinstance(a, float) and isinstance(b, float) and abs(a - b) <= tol + 1e-6):
            out.append(f"{k}: {a if a is not None else 'none'} | was {b if b is not None else 'none'}")
    return out


def drew(file):
    """True for a symbol or footprint this script wrote."""
    return f'(generator "{GENERATOR}")' in Path(file).read_text(encoding="utf-8")[:300]


def draw(kind, value, dry=False, folder=None, data=None, keep=False):
    """Draw one file; return its lines of comparison with the file that was there ([NEW]: none). keep: leave a file alone that has the
    same pins or pads."""
    import tempfile
    folder = folder or find(value)[0]
    data = data or read_toml(folder / "component.toml")
    file = folder / data["part"]["kicad_symbol" if kind == "symbol" else "kicad_footprint"]
    if kind == "symbol":
        places, units = (old_pins(file), old_units(file)) if file.is_file() else (place(data), None)
        if {p[0] for p in places} != {str(p["number"]) for p in data["pin"]}:
            places, units = place(data), None              # the pins changed: a new arrangement
    text = symbol_text(folder, data, places, units) if kind == "symbol" else footprint_text(folder, data)[0]
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / file.name
        new.write_text(text, encoding="utf-8")
        lines = compare(new, file) if file.is_file() else [NEW]
    if not dry and (lines or not keep):
        file.write_text(text, encoding="utf-8", newline="\n")
    return lines


def model(value, dry=False):
    """What was drawn, or ValueError with what is missing: the maker's model gives way to one drawn from the part's rows."""
    from . import step
    from .intake import model3d, toml_table, with_model
    from .part import ROOT
    folder = find(value)[0]
    toml = folder / "component.toml"
    text = toml.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    extra, table, file, ask = model3d(folder, {**data, "part": {**data["part"], "step": "none"}}, str(ROOT / data["part"]["datasheet_file"]))
    if not file:
        raise ValueError(ask[0]["why"])
    if extra:
        text = text.rstrip("\n") + "\n" + "".join("\n" + toml_table(f"param.{k}", p) for k, p in extra.items())
    text = with_model(text, table, file)
    now = tomllib.loads(text)
    made = step.draw_text(folder, now)
    if not dry:
        toml.write_text(text, encoding="utf-8")
        (folder / file).write_text(made, encoding="utf-8", newline="\n")
    return f"{now['model']['draw']}, {len(extra)} new rows"


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if len(args) == 3 and args[0] == "compare":
        folder = find(args[1])[0]
        info = read_toml(folder / "component.toml")["part"]
        lines = compare(folder / info["kicad_symbol" if args[2].endswith(".kicad_sym") else "kicad_footprint"], args[2])
        print("\n".join(lines) or "same pins and pads")
        return 1 if lines else 0
    if len(args) == 2 and args[0] == "model":
        try:
            print(f"{args[1]} | model | {'would be drawn' if dry else 'drawn'} | {model(args[1], dry)}")
            return 0
        except (ValueError, KeyError, OSError) as e:
            print(f"FAIL: {args[1]}: {e}; nothing written")
            return 1
    if len(args) != 2 or args[0] not in ("symbol", "footprint"):
        print(__doc__)
        return 0 if args[:1] in (["-h"], ["--help"]) else 2
    try:
        lines = draw(*args, dry)
    except (ValueError, KeyError, OSError) as e:
        print(f"FAIL: {args[1]}: {e}; nothing written")
        return 1
    print(f"{args[1]} | {args[0]} | {'would be drawn' if dry else 'drawn'} | " + (f"{len(lines)} differences" if lines else "same as before in every pin and pad"))
    print("\n".join(f"    {ln}" for ln in lines), end="\n" if lines else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
