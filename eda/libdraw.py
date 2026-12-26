"""Draw a part's own symbol and footprint from its datasheet rows, in place of a vendor's file.

    python -m eda.libdraw symbol <Value> [--dry-run]
        Draws <Value>.kicad_sym from the [[pin]] table. A part that has a symbol keeps the place and length of each pin, so a sheet that
        uses it stays connected; a new part gets its pins placed by kind (place).
    python -m eda.libdraw footprint <Value> [--dry-run]
        Draws <Value>.kicad_mod from the [land] rows (chip parts, two and four rows of leads, exposed pad, Kelvin resistors), from the
        solder pad limits of an SMB diode, or from the pad rows of a pin header or a TDSON-8. The present file gives nothing but the pin 1 corner it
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

from . import kicad
from .part import find, read_toml

GENERATOR = "agenteda"
NEW = "there was no file"
# DRAWING CHOICES, mm
GRID = 0.01           # pads are rounded to this
COURTYARD = 0.25      # around pads and body, then outwards to 0.05 mm
SILK, FAB, CRTYD = 0.12, 0.10, 0.05
SILK_CLEAR = 0.20     # silkscreen line to copper, line centre
TI_RADIUS = 0.05      # Texas Instruments land drawings print (R0.05) TYP on their lead pads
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
    info["box"] = (x0, x1, y0, y1)
    return [f"(rectangle (start {n(x0)} {n(y1)}) (end {n(x1)} {n(y0)}) (stroke (width 0.254) (type default)) (fill (type background)))"], y1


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
    if "mosfet" in category and names == {"G", "D", "S"}:
        up = "S" if re.search(r"(?i)\bP-?channel", data["part"].get("description", "")) else "D"
        seen, out = set(), []
        for num, name, _ in table:
            x, y, a = (-5.08, 0, 0) if name == "G" else (5.08, 7.62, 270) if name == up else (5.08, -7.62, 90)
            out.append((num, x, y, a, 5.08, name in seen))
            seen.add(name)
        return out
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
          (r"mosfet", body_mosfet), (r"", body_box))
LETTERS = {body_capacitor: "C", body_resistor: "R", body_kelvin: "R", body_tvs: "D", body_mosfet: "Q", body_box: "U"}


def symbol_text(folder, data, places):
    """The .kicad_sym text; `places` is old_pins() of the symbol that gives the pin places."""
    info, value, table = data["part"], folder.name, {str(p["number"]): p for p in data["pin"]}
    if {p[0] for p in places} != set(table):
        raise ValueError(f"pin numbers differ from [[pin]]: {sorted({p[0] for p in places} ^ set(table))}")
    draw = next(f for pat, f in BODIES if re.search(pat, info.get("category", "")))
    ctx = {"names": {k: str(p["name"]) for k, p in table.items()},
           "p_channel": bool(re.search(r"\bP-?channel", info.get("description", ""), re.I))}
    body, top = draw(places, ctx)
    box = draw is body_box
    x0, x1, y0, y1 = ctx.get("box", (0, 0, -top, top))
    refx, refy, valy = (x0, y1 + 1.27, y0 - 1.27) if box else ((sum(p[1] for p in places) / len(places)), top + 1.778, -top - 1.778)
    if draw is body_mosfet:
        refx, refy, valy = 8.89, 1.27, -1.27
    if draw is body_kelvin:
        valy = -5.08
    if any(p[3] == 270 for p in places) and box:
        refx = x0
    left = " (justify left)" if box or draw is body_mosfet else ""
    keys = " ".join(dict.fromkeys(re.findall(r"[\w.+-]+", f"{info.get('category', '').replace('_', ' ')} {value} {info.get('package', '')}")))
    font = "(font (size 1.27 1.27))"

    def prop(name, text, x=0, y=0, hide=True):
        return (f"(property {q(name)} {q(text)} (at {n(x)} {n(y)} 0) (show_name no) (do_not_autoplace no) {'(hide yes) ' if hide else ''}"
                f"(effects {font}{'' if hide else left}))")
    props = [prop("Reference", LETTERS[draw], refx, refy, False), prop("Value", value, refx, valy, False), prop("Footprint", info["kicad_footprint"][:-10]),
             prop("Datasheet", info.get("datasheet_url") or info.get("datasheet_file", "")), prop("Description", info.get("description", "")),
             prop("ki_keywords", keys), prop("ki_fp_filters", value)]
    pins = [f"(pin {table[num]['type']} line (at {n(x)} {n(y)} {a}) (length {n(length)}) {'(hide yes) ' if hidden else ''}"
            f"(name {q(table[num]['name'])} (effects {font})) (number {q(num)} (effects {font})))" for num, x, y, a, length, hidden in places]
    small = draw in (body_capacitor, body_resistor, body_tvs)
    head = ("(pin_numbers (hide yes)) " if small else "") + ("(pin_names (offset 1.016))" if box else "(pin_names (offset 0.254) (hide yes))")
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


def _pad(num, x, y, w, h, ratio=0.0, layers='"F.Cu" "F.Mask" "F.Paste"'):
    shape = f"roundrect (at {n(x)} {n(y)}) (size {n(w)} {n(h)}) (roundrect_rratio {ratio:.6g})" if ratio else f"rect (at {n(x)} {n(y)}) (size {n(w)} {n(h)})"
    return f"(pad {q(num)} smd {shape} (layers {layers}))"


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
    The exposed pad has the number after the last position."""
    count = int(land("positions") if land.has("positions") else land("pad_count"))
    pitch, w, (span, length) = land("pitch"), land("pad_w"), _span(land)
    if land.has("ep_w") and count == len(numbers) and count % sides:
        count -= 1                                         # the printed pad count includes the exposed pad
    per, out = count // sides, []
    for i in range(count):
        num, side, at = str(i + 1), i // per, (i % per - (per - 1) / 2) * pitch
        if num not in numbers:
            continue
        s = _snap(span / 2)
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
    """Four pads at the corners of a crystal or oscillator, counted counter-clockwise from the bottom left; row_gap along x, pad_gap along y."""
    x, y = _snap((land("row_gap") + land("pad_l")) / 2), _snap((land("pad_gap") + land("pad_w")) / 2)
    return [(num, sx * x, sy * y, land("pad_l"), land("pad_w")) for num, sx, sy in zip(sorted(numbers), (-1, 1, 1, -1), (1, 1, -1, -1))]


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
    if len(names) == 2 and land.has("pad_gap"):
        return pads_chip(land, set(names))
    if len(names) == 2 and land.has("pitch", "pad_w", "pad_l"):
        return [(n, s * _snap(land("pitch") / 2), 0, land("pad_w"), land("pad_l")) for n, s in zip(sorted(names), (-1, 1))]
    if len(names) == 4 and land.has("pad_gap", "row_gap", "pad_w", "pad_l"):
        return pads_corners(land, set(names))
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
    info, value, pads = data["part"], folder.name, layout(folder, data)
    if {p[0] for p in pads} != {str(p["number"]) for p in data["pin"]}:
        raise ValueError("the drawn pads are not the pins of the part")
    body = body_size(data) or (0, 0)
    eps = {i for i, p in enumerate(pads) if len(pads) > 4 and p[3] * p[4] > kicad.EP_AREA_RATIO * sorted(q[3] * q[4] for q in pads)[len(pads) // 2]}
    leads = [p for i, p in enumerate(pads) if i not in eps]
    mask = [Land({**data, "land": {"ep_w": f"land_ep_mask_{k}"}}) for k in "wl"] if "land_ep_mask_w" in data["param"] else None
    ti = "ti.com" in info.get("datasheet_url", "")
    out = []
    for i, (num, x, y, w, h) in enumerate(pads):
        ep = i in eps
        out.append(_pad(num, x, y, w, h, 0 if ep else (TI_RADIUS / min(w, h) if ti else 0),
                        '"F.Cu"' if ep and mask else '"F.Cu" "F.Mask"' if ep else '"F.Cu" "F.Mask" "F.Paste"'))
        if ep:
            if mask:                                       # copper larger than the opening in the solder mask
                w, h = mask[0]("ep_w"), mask[1]("ep_w")
                out.append(_pad("", x, y, w, h, layers='"F.Mask"'))
            if any(q is not pads[i] and abs(q[1] - x) < w / 2 and abs(q[2] - y) < h / 2 for q in pads):
                w, x = w - 2 * TAB_LEAD, x - TAB_LEAD      # a tab: its leads have their own paste
            k = math.sqrt(PASTE_SHARE) / PASTE_WINDOWS
            out += [_pad("", x + sx * w / 4, y + sy * h / 4, _snap(w * k), _snap(h * k), layers='"F.Paste"') for sx in (-1, 1) for sy in (-1, 1)]
    bx, by = body[0] / 2, body[1] / 2
    px, py = max(abs(x) + w / 2 for _, x, y, w, h in leads), max(abs(y) + h / 2 for _, x, y, w, h in leads)
    cathode = next((str(p["number"]) for p in data["pin"] if len(pads) == 2 and p["name"] in ("K", "C") and "diode" in info.get("category", "")), None)
    mark = SILK_CLEAR + SILK / 2 if cathode else 0
    cx, cy = (math.ceil(round((max(a + max(COURTYARD, mark), b + COURTYARD)) / 0.05, 6)) * 0.05 for a, b in ((px, bx), (py, by)))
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
    head = (f'(footprint {q(value)} (version 20260206) (generator {q(GENERATOR)}) (generator_version "10.0") (layer "F.Cu") (descr {q(descr)}) (tags {q(info.get("package", ""))}) '
            f'(property "Reference" "REF**" (at 0 {n(-cy - 0.8)} 0) (layer "F.SilkS") {fonts(1)}) (property "Value" {q(value)} (at 0 {n(cy + 0.8)} 0) (layer "F.Fab") {fonts(1)}) '
            f'(attr smd) (duplicate_pad_numbers_are_jumpers no)')
    ref = f'(fp_text user "${{REFERENCE}}" (at 0 0 0) (layer "F.Fab") {fonts(text)})'
    model = "" if info.get("step", "none") in ("none", "embedded") else f'(model "{value}.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    return kicad.dump(kicad.parse(f"{head} {' '.join(art)} {ref} {' '.join(out)} (embedded_fonts no) {model})")) + "\n", pads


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
        where = [{p[0]: p[1:4] for p in old_pins(f)} for f in (new, old)]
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
        places = old_pins(file) if file.is_file() else place(data)
        if {p[0] for p in places} != {str(p["number"]) for p in data["pin"]}:
            places = place(data)                           # the pins changed: a new arrangement
    text = symbol_text(folder, data, places) if kind == "symbol" else footprint_text(folder, data)[0]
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
