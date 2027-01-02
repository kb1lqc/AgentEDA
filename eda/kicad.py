"""KiCad files: S-expression reader and writer, symbol pins, footprint pads, and the library build.

    python -m eda.kicad build
        Writes out/kicad/: eight symbol libraries AgentEDA_<Group>.kicad_sym (ICs, MOSFETs, Resistors, Capacitors,
        Inductors, Connectors, Diodes, Misc; the group comes from the part's category; every non-series part, one
        derived symbol per variant of a family and one standalone symbol per orderable in parts/series_used.toml),
        AgentEDA.pretty/, AgentEDA.3dshapes/, and sym-lib-table / fp-lib-table snippets pointing at ${AGENTEDA_KICAD}
        (set it to the out/kicad directory).
        Fails, writing nothing, when a part's symbol pin numbers, footprint pad numbers and [[pin]] table disagree.
        Output is byte-identical between runs.
    python -m eda.kicad install [--out <built dir>] [--config <KiCad 10 config dir>]
    python -m eda.kicad uninstall [--config <KiCad 10 config dir>]
        Adds (removes) the AgentEDA_<Group> entries in the user's KiCad sym-lib-table, the AgentEDA entry in fp-lib-table and sets the path variable
        AGENTEDA_KICAD to the built directory in kicad_common.json, after a timestamped backup of each file. Close KiCad
        first and restart it after. The config directory defaults to ~/Library/Preferences/kicad/10.0 (macOS) or
        ~/.config/kicad/10.0.
"""

import copy
import re
import shutil
import math
import statistics
import sys
from pathlib import Path

TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


class Q(str):
    """A quoted atom: the text without quotes, plus `raw`, the token as written (escapes kept), for the writer."""

    def __new__(cls, text, raw=None):
        q = super().__new__(cls, text)
        q.raw = raw if raw is not None else '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
        return q


def parse(text):
    """Parse S-expression text into nested lists of strings; quoted atoms are Q (quotes removed, raw kept)."""
    stack = [[]]
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif tok.startswith('"'):
            stack[-1].append(Q(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"), tok))
        else:
            stack[-1].append(tok)
    return stack[0][0]


def dump(node, depth=0):
    """S-expression text of a parsed node, tab-indented, children in their original order: leading atoms share the
    head's line, every list (and any atom after one) goes on its own line."""
    pad, head, rest = "\t" * depth, [], []
    for item in node:
        if isinstance(item, list):
            rest.append(dump(item, depth + 1))
        elif rest:
            rest.append("\t" * (depth + 1) + (item.raw if isinstance(item, Q) else item))
        else:
            head.append(item.raw if isinstance(item, Q) else item)
    if not rest:
        return f"{pad}({' '.join(head)})"
    return f"{pad}({' '.join(head)}\n" + "\n".join(rest) + f"\n{pad})"


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


def find_all(node, head):
    """Every nested list whose first item is `head`, in file order."""
    found = []
    if isinstance(node, list):
        if node and node[0] == head:
            found.append(node)
        for child in node:
            found.extend(find_all(child, head))
    return found


def field(node, key):
    """Text of the first (key "value" ...) child of node, or ''."""
    return next((c[1] for c in node if isinstance(c, list) and len(c) > 1 and c[0] == key), "")


def symbol_pins(path):
    """[(number, name, electrical type)] of every pin in a .kicad_sym file."""
    return [(field(p, "number"), field(p, "name"), p[1]) for p in find_all(read(path), "pin")
            if len(p) > 2 and isinstance(p[1], str)]


def footprint_pads(path):
    """Set of pad numbers in a .kicad_mod file (unnumbered pads ignored)."""
    return {p[1] for p in find_all(read(path), "pad") if len(p) > 1 and p[1] != ""}


def symbol_version(path):
    """N of `(kicad_symbol_lib (version N) ...)`, or None."""
    root = read(path)
    v = field(root, "version") if root and root[0] == "kicad_symbol_lib" else ""
    return int(v) if v.isdigit() else None


# ---------------------------------------------------------------- land-pattern check
# A part's footprint pads against its datasheet land rows (ported unchanged from AgentEDA-Parts lib/land.py).
# The datasheet numbers are ordinary [param.<key>] rows (kind "mechanical", unit "mm"), cited like any row.
# A [land] table
# maps each measured quantity to the row that gives it (the drawing's letter labels need a meaning; the map records it):
#
#   [land]
#   pad_w = "land_b"    # quantity = "<param key>"
#   pad_l = "land_c"
#   pad_gap = "land_a"
#
# Quantities (mm, measured from the footprint; "row" = a line of signal pads at one pitch):
#   pad_count   numbered copper pads, the exposed pad included (a unitless row)
#   positions   signal pad positions in the rows, a position left without a pad included (a unitless row; a datasheet's
#               "20X" on a package with pin 16 removed is 20 positions, 19 pads)
#   pitch       centre-to-centre of adjacent pads in a row (a 2-pad part: its two pads)
#   pad_gap     edge-to-edge of adjacent pads in a row (pitch - pad_w)
#   pad_w       signal pad size along the row (the short side)
#   pad_w_wide  the same of the wider pads, when some pads of the rows are wider than the rest and as long
#   outer_len   one row, rows of two pads each, or four equal rows: outer edge of the first pad of a row to outer edge of its last (max - min + pad_w)
#   pad_l       signal pad size across the row (the long side)
#   row_span    centre-to-centre of opposite rows
#   row_gap     inner edge-to-edge of opposite rows (row_span - pad_l)
#   row_outer   outer edge-to-edge of opposite rows (row_span + pad_l)
#   ep_w, ep_l  exposed pad size along x and y of the footprint
# Two rows and an exposed pad, distances from the footprint origin (a power package's drawing dimensions everything
# from one crosshair, and the footprint's origin is that crosshair):
#   row1_pos    origin to the centre line of the row holding pad 1
#   ep_far      origin to the exposed pad's edge on the side away from the pad-1 row
# When every pad of the other row lies inside the exposed pad (drain pads on a solid drain tab, which the drawing does
# not dimension as a row), row1_pos and ep_far together stand in for row_span / row_gap / row_outer, and that row's pad
# size is tab copper, not a signal pad size (pad_w and pad_l come from the pad-1 row).
# Kelvin (4-terminal current-sense) footprints only; "along" is the axis the two force pads differ most on:
#   force_len   force pad size along
#   force_gap   inner edge to inner edge of the two force pads along
#   sense_len   sense pad size along
#   sense_wid   sense pad size across
#   fs_gap      across gap, edge to edge, between the force and sense pad of one end
#   end_span    across extent of one end's force + sense pads, outer edge to outer edge
# A row with min and max passes when the measured value is inside [min, max]; a typ-only row when it is within the
# tolerance ([land] tol, default DEFAULT_TOL_MM). VERIFIED needs pad_w, pad_l, pitch or pad_gap, and (with two or more
# rows) one of row_span, row_gap or row_outer (row_gap and row_outer together stand in for pad_l, as a drawing that
# prints only the inner and outer spans fixes the pad length), plus ep_w and ep_l when the footprint has an exposed pad. A Kelvin footprint needs pad_count and all six Kelvin quantities
# instead (none of pitch, pad_w, pad_l, row_*). On a two-pad
# footprint, or one with two pads in every row, pad_gap and outer_len together stand in for pad_w (chip parts print a, b and c, not the pad width).
#
# Footprint measurement (deterministic): pads from the .kicad_mod (rotation 90/270 swaps the size); the exposed pad is a
# single pad whose area is at least EP_AREA_RATIO times the median pad area; signal pads are the rest. A custom-shape pad
# counts as its bounding box (anchor and primitives). A signal pad's long side points across its row; two square pads
# form one row along the line through their centres. Supported: footprints whose signal pads share one size (or one length and two widths), one pitch
# (a gap of a whole number of pitches is a position left without a pad: reported as a note, never a DIFF) and one row
# span, plus the Kelvin case (4 pads: two large force pads and two small sense pads, point symmetric, each sense pad
# flush with the force pad outer edge of its end); anything else is reported as not supported by v1 and leaves the state UNCHECKED.
# A four-sided package may also have four corner pads of their own size (TI's WQFN-FCRLF: corner_w, corner_l, and their centres
# corner_x, corner_y: TI's corner pad is an L whose two legs lie on the lines of the end row and of the side column; TI
# dimensions those lines, measured on the pad's outline, and counts the legs with the signal pads in its pad width, "24X
# (0.25)": corner_leg, checked against the pad_w rows unless mapped itself), side rows at different distances from the origin (col_x, row_y in place of row_span), and
# pads placed at uneven steps: along_x and along_y are the distances from the origin of the pad centres along the rows (a set,
# as TI prints them, "2X 0.55"), and stand in for pitch. ep_x and ep_y are the exposed pad's centre from the origin.

QUANTITIES = ("pad_count", "positions", "row1_pos", "ep_far", "pitch", "pad_gap", "pad_w", "pad_w_wide", "pad_l", "outer_len", "row_span", "row_gap", "row_outer",
              "ep_w", "ep_l", "force_len", "force_gap", "sense_len", "sense_wid", "fs_gap", "end_span",
              "corner_w", "corner_l", "corner_x", "corner_y", "corner_leg", "col_x", "row_y", "along_x", "along_y", "ep_x", "ep_y")
# Infineon's TDSON-8 with fused leads (PG-TDSON-8-59, Figure 2 "Boardpads & Apertures"): pads 1 to 3 are one source pad (a bar with a tooth
# per lead), pad 4 the gate, pad 5 the drain with a finger per drain lead (5 to 8). The drain and the source are solder mask defined: the
# drawing's outlines, and its numbers, are the mask openings, on copper (grey) that fills each outline whole; the quantities below measure
# the openings, and the copper must be one pad, without mask, the size of its openings' outline. "along" runs with the leads' row, "across" from
# the source to the drain. The drawing dimensions the copper edge to edge and the stencil from its crosshair, the footprint's origin.
#   tab_along, tab_across      drain copper along; across, fingers included        finger_w, finger_gap, finger_len   drain fingers
#   tab_gap                    drain copper to the source and gate pads, across   src_len, gate_len                  pad lengths across
#   src_along, tooth_len       source pad along; its teeth across (notch depth)   tooth_w, tooth_gap                 source teeth along
#   src_over                   source pad beyond the drain copper on the pin-1 end  gate_w, gate_gap, gate_in       gate along; gap to the source; inside the drain edge
# Stencil apertures (unnumbered F.Paste pads), each set measured alike on every aperture of it:
#   fap_w, fap_gap, fap_l      drain finger apertures along, gap, across          fap_pos                            origin to their inner edge
#   fap_ep_gap                 finger apertures to the drain apertures            ep_ap_along, ep_ap_across          drain apertures (2 x 2)
#   ep_ap_gap_along, ep_ap_gap_across  between the drain apertures                ep_ap_pos                          origin to their edge toward the source
#   src_ap_gap                 drain apertures to the upper source and gate ones  bar_ap_w, bar_ap_gap, bar_ap_l     source bar apertures (upper row)
#   tooth_ap_sep               upper row to lower row, across                     tooth_ap_l, tooth_ap_w             lower row (teeth and gate)
#   tooth_ap_gap               between apertures of the lower row, along          gate_ap_w                          gate apertures along
FUSED_COPPER = ("tab_along", "tab_across", "finger_w", "finger_gap", "finger_len", "tab_gap", "src_len", "gate_len", "src_along", "tooth_len",
                "tooth_w", "tooth_gap", "src_over", "gate_w", "gate_gap", "gate_in")
FUSED_PASTE = ("fap_w", "fap_gap", "fap_l", "fap_pos", "fap_ep_gap", "ep_ap_along", "ep_ap_across", "ep_ap_gap_along", "ep_ap_gap_across",
               "ep_ap_pos", "src_ap_gap", "bar_ap_w", "bar_ap_gap", "bar_ap_l", "tooth_ap_sep", "tooth_ap_l", "tooth_ap_w", "tooth_ap_gap", "gate_ap_w")
QUANTITIES += FUSED_COPPER + FUSED_PASTE
SETS = ("along_x", "along_y")  # measured as a set of distances; its [land] rows together must give the same set
KELVIN_QUANTITIES = ("pad_count", "force_len", "force_gap", "sense_len", "sense_wid", "fs_gap", "end_span")
# DESIGN CHOICE: 0.01 mm, the resolution a datasheet land drawing prints and vendor files round to.
DEFAULT_TOL_MM = 0.01
# DESIGN CHOICE: a pad 4x the median area is an exposed/thermal pad, not a signal pad (QFN/SON/PowerPAK EPs are >10x).
EP_AREA_RATIO = 4.0
_EPS = 1e-6

VERIFIED, DIFF, UNCHECKED = "VERIFIED", "DIFF", "UNCHECKED"
UNITLESS = ("pad_count", "positions")


def _custom_points(pad, w, h):
    """Pad-local points bounding a custom pad: its anchor rectangle and every primitive's outline."""
    pts = [(-w / 2, -h / 2), (w / 2, h / 2)]
    prims = next((c for c in pad if isinstance(c, list) and c and c[0] == "primitives"), None) or []
    for g in prims:
        if not isinstance(g, list) or not g:
            continue
        width = next((float(c[1]) for c in g if isinstance(c, list) and c and c[0] == "width"), 0.0) / 2
        xy = [(float(c[1]), float(c[2])) for c in find_all(g, "xy") + find_all(g, "start") + find_all(g, "end")
              + find_all(g, "mid") + find_all(g, "center")]
        if g[0] == "gr_circle":
            c = next((c for c in g if isinstance(c, list) and c and c[0] == "center"), None)
            e = next((c for c in g if isinstance(c, list) and c and c[0] == "end"), None)
            if c and e:
                r = ((float(e[1]) - float(c[1])) ** 2 + (float(e[2]) - float(c[2])) ** 2) ** 0.5
                xy = [(float(c[1]) - r, float(c[2]) - r), (float(c[1]) + r, float(c[2]) + r)]
        for px, py in xy:
            pts += [(px - width, py - width), (px + width, py + width)]
    return pts


def pads(path):
    """[(number, x, y, w, h)] for every numbered pad (w along x and h along y after rotation), in file order. A custom
    pad is its bounding box: (x, y) is the box centre."""
    out = []
    for pad in find_all(read(path), "pad"):
        if len(pad) < 2 or pad[1] == "":
            continue
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
        if not at or not size or len(at) < 3 or len(size) < 3:
            continue
        x, y = float(at[1]), float(at[2])
        angle = float(at[3]) if len(at) > 3 else 0.0
        rot = angle % 180
        w, h = float(size[1]), float(size[2])
        if len(pad) > 3 and pad[3] == "custom":
            # KiCad rotates pad-local points by the pad angle (degrees, counter-clockwise on screen, y down)
            q = round(angle / 90) % 4
            turn = {0: lambda a, b: (a, b), 1: lambda a, b: (b, -a), 2: lambda a, b: (-a, -b), 3: lambda a, b: (-b, a)}[q]
            pts = [turn(a, b) for a, b in _custom_points(pad, w, h)]
            xs, ys = [a for a, _ in pts], [b for _, b in pts]
            out.append((pad[1], round(x + (min(xs) + max(xs)) / 2, 6), round(y + (min(ys) + max(ys)) / 2, 6),
                        round(max(xs) - min(xs), 6), round(max(ys) - min(ys), 6)))
            continue
        if abs(rot - 90) < 1:
            w, h = h, w
        out.append((pad[1], x, y, w, h))
    return out


def pad_outlines(path):
    """[polygon or None] for the pads of pads(path), in the same order: a custom pad drawn as one filled polygon (gr_poly) gives
    its corners in board mm (anchor and rotation applied, y down); any other pad None (it is its rectangle)."""
    out = []
    for pad in find_all(read(path), "pad"):
        if len(pad) < 2 or pad[1] == "":
            continue
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
        if not at or not size or len(at) < 3 or len(size) < 3:
            continue
        prims = next((c for c in pad if isinstance(c, list) and c and c[0] == "primitives"), None) or []
        polys = [g for g in prims if isinstance(g, list) and g and g[0] == "gr_poly"]
        if len(pad) < 4 or pad[3] != "custom" or len(polys) != 1 or len(prims) != 2:
            out.append(None)
            continue
        x, y = float(at[1]), float(at[2])
        q = round((float(at[3]) if len(at) > 3 else 0.0) / 90) % 4
        turn = {0: lambda a, b: (a, b), 1: lambda a, b: (b, -a), 2: lambda a, b: (-a, -b), 3: lambda a, b: (-b, a)}[q]
        out.append([(round(x + u, 6), round(y + v, 6)) for u, v in (turn(float(c[1]), float(c[2])) for c in find_all(polys[0], "xy"))])
    return out


def pad_radii(path):
    """[corner radius in mm] for the pads of pads(path), in the same order: roundrect = roundrect_rratio x the shorter
    side (KiCad's default ratio 0.25 when the file gives none), circle and oval = half the shorter side, else 0."""
    out = []
    for pad in find_all(read(path), "pad"):
        if len(pad) < 2 or pad[1] == "":
            continue
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
        if not at or not size or len(at) < 3 or len(size) < 3:
            continue
        shape = pad[3] if len(pad) > 3 else ""
        short = min(float(size[1]), float(size[2]))
        if shape == "roundrect":
            ratio = next((float(c[1]) for c in pad if isinstance(c, list) and c and c[0] == "roundrect_rratio"), 0.25)
            out.append(round(ratio * short, 6))
        elif shape in ("circle", "oval"):
            out.append(short / 2)
        else:
            out.append(0.0)
    return out


# The finish of a land pattern (eda.extract.landfinish): rows read by their keys, land_<quantity>, no [land] map entry.
# pad_radius, ep_radius: corner radius of the lead pads and of the exposed pad; mask_clear: the solder mask opening beyond the copper
# of every numbered pad (its solder_mask_margin; a footprint without one leaves it to the board); paste_ep_*: the paste apertures
# over the exposed pad (count, size, centre from the pad's centre, corner radius).
FINISH = ("pad_radius", "ep_radius", "mask_clear", "paste_ep_n", "paste_ep_w", "paste_ep_l", "paste_ep_x", "paste_ep_y", "paste_ep_radius")
FINISH_UNITLESS = ("paste_ep_n",)


def _pad_sexpr(pad):
    """(number, x, y, w, h, shape, corner radius, layers, solder_mask_margin or None) of one pad s-expression (rotation 90/270 swaps the size)."""
    at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
    size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
    if not at or not size or len(at) < 3 or len(size) < 3:
        return None
    w, h = float(size[1]), float(size[2])
    if len(at) > 3 and abs(float(at[3]) % 180 - 90) < 1:
        w, h = h, w
    shape = pad[3] if len(pad) > 3 else ""
    short = min(w, h)
    ratio = next((float(c[1]) for c in pad if isinstance(c, list) and c and c[0] == "roundrect_rratio"), 0.25)
    r = round(ratio * short, 6) if shape == "roundrect" else short / 2 if shape in ("circle", "oval") else 0.0
    layers = next((tuple(c[1:]) for c in pad if isinstance(c, list) and c and c[0] == "layers"), ())
    margin = next((float(c[1]) for c in pad if isinstance(c, list) and c and c[0] == "solder_mask_margin"), None)
    return (pad[1], float(at[1]), float(at[2]), w, h, shape, r, layers, margin)


def finish(path):
    """{quantity of FINISH: value} measured on a footprint: a value where every pad of its kind agrees, a sorted tuple where they do not,
    absent where there is nothing to measure (no exposed pad, no mask margin on any pad)."""
    try:
        every = [p for p in (_pad_sexpr(pad) for pad in find_all(read(path), "pad")) if p]
    except (IndexError, ValueError):                       # no footprint in the file
        return {}
    numbered = [p for p in every if p[0] != ""]
    if not numbered:
        return {}
    med = statistics.median(p[3] * p[4] for p in numbered)
    big = [p for p in numbered if p[3] * p[4] >= EP_AREA_RATIO * med and len(numbered) > 4]
    ep = big[0] if len(big) == 1 else None
    leads = [p for p in numbered if p is not ep]

    def one(values):
        vs = sorted({round(v, 4) for v in values})
        return vs[0] if len(vs) == 1 else tuple(vs)

    out = {"pad_radius": one(p[6] for p in leads)}
    margins = [p[8] for p in numbered]
    if any(m is not None for m in margins):
        out["mask_clear"] = "not on every pad" if None in margins else one(margins)
    if ep:
        out["ep_radius"] = round(ep[6], 4)
        inside = [p for p in every if p[0] == "" and "F.Paste" in p[7] and "F.Cu" not in p[7]
                  and abs(p[1] - ep[1]) < ep[3] / 2 and abs(p[2] - ep[2]) < ep[4] / 2]
        if "F.Paste" in ep[7]:
            inside.append(ep)
        if inside:
            out.update({"paste_ep_n": len(inside), "paste_ep_w": one(p[3] for p in inside), "paste_ep_l": one(p[4] for p in inside),
                        "paste_ep_x": one(abs(p[1] - ep[1]) for p in inside), "paste_ep_y": one(abs(p[2] - ep[2]) for p in inside),
                        "paste_ep_radius": one(p[6] for p in inside)})
    return out


def paste_pads(path):
    """[(x, y, w, h, corner radius)] of the pads that are paste apertures of their own (unnumbered, F.Paste without copper)."""
    every = [p for p in (_pad_sexpr(pad) for pad in find_all(read(path), "pad")) if p]
    return [(p[1], p[2], p[3], p[4], p[6]) for p in every if p[0] == "" and "F.Paste" in p[7] and "F.Cu" not in p[7]]


def finish_rows(data):
    """{quantity: row} of the finish rows a part has (land_<quantity>)."""
    params = data.get("param") or {}
    return {q: params[f"land_{q}"] for q in FINISH if isinstance(params.get(f"land_{q}"), dict)}


def _finish_passes(row, got, tol):
    """(ok, wanted text) for a finish row, which may print one limit only (0.07 MAX)."""
    if not isinstance(got, (int, float)):
        return False, _finish_want(row, tol)
    if "typ" in row or ("min" in row and "max" in row):
        return _passes(row, got, tol)
    if "max" in row:
        return got <= float(row["max"]) + _EPS, f"{float(row['max']):g} max"
    return got >= float(row["min"]) - _EPS, f"{float(row['min']):g} min"


def _finish_want(row, tol):
    if "typ" in row:
        return f"{float(row['typ']):g} +/- {tol:g}"
    if "min" in row and "max" in row:
        return f"{float(row['min']):g} to {float(row['max']):g}"
    return f"{float(row['max']):g} max" if "max" in row else f"{float(row['min']):g} min"


def finish_table(path, data, tol=DEFAULT_TOL_MM):
    """[(quantity, row key, datasheet text, footprint value or None, OK | DIFF)] for every finish row of the part."""
    got = finish(path) if Path(path).is_file() else {}
    out = []
    for q, row in finish_rows(data).items():
        ok, want = _finish_passes(row, got.get(q), 0 if q in FINISH_UNITLESS else tol)
        out.append((q, f"land_{q}", want, got.get(q), "OK" if ok else "DIFF"))
    return out


def _circle_radius(a, b, c):
    """Radius of the circle through three points, None when they are on a line."""
    ab, bc, ca = math.dist(a, b), math.dist(b, c), math.dist(c, a)
    cross = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    return ab * bc * ca / (2 * cross) if cross > 1e-12 else None


def _on_circle(a, b, c, radius, toward):
    """The point of the circle through a, b, c (of that radius) in the direction of the point toward from its centre."""
    d = 2 * ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    u, v = ((q[0] - a[0]) ** 2 + (q[1] - a[1]) ** 2 for q in (b, c))
    o = (a[0] + ((c[1] - a[1]) * u - (b[1] - a[1]) * v) / d, a[1] + ((b[0] - a[0]) * v - (c[0] - a[0]) * u) / d)
    s = radius / math.dist(o, toward)
    return o[0] + (toward[0] - o[0]) * s, o[1] + (toward[1] - o[1]) * s


def _outline_arcs(poly):
    """[(radius, (x, y) of the arc's midpoint)] of every arc drawn in a polygon: a run of at least 3 edges of one length that turn the same way by one small
    angle (1 to 30 degrees), fitted with the circle through its first, middle and last point."""
    n = len(poly)
    edge = lambda i: (poly[(i + 1) % n][0] - poly[i % n][0], poly[(i + 1) % n][1] - poly[i % n][1])  # noqa: E731
    first = max(range(n), key=lambda i: math.hypot(*edge(i)))           # the longest edge: no arc wraps past it
    runs, run, last = [], [first], 0.0
    for i in range(first + 1, first + n):
        a, b = edge(i - 1), edge(i)
        la, lb = math.hypot(*a), math.hypot(*b)
        turn = math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]))
        joins = abs(la - lb) <= 0.15 * max(la, lb) and 1 < abs(turn) < 30 \
            and (len(run) == 1 or (turn * last > 0 and abs(turn - last) <= 0.3 * abs(last)))
        if joins:
            run.append(i)
        else:
            runs.append(run)
            run = [i]
        last = turn
    out = []
    for r in runs + [run]:
        if len(r) >= 3:
            pts = [poly[i % n] for i in r + [r[-1] + 1]]
            radius = _circle_radius(pts[0], pts[len(pts) // 2], pts[-1])
            if radius:
                m = len(pts) // 2                                  # the middle vertex, or the middle of the middle edge
                mid = pts[m] if len(pts) % 2 else ((pts[m - 1][0] + pts[m][0]) / 2, (pts[m - 1][1] + pts[m][1]) / 2)
                out.append((radius, _on_circle(pts[0], pts[m], pts[-1], radius, mid)))
    return out


def pad_arcs(path):
    """[[(radius to 0.001 mm, (x, y) of the arc's midpoint in board mm)]] for the pads of pads(path), in the same order, one
    entry per arc: the arcs of a custom pad's outline, else the four corners of a pad with a corner radius (pad_radii). A sharp
    corner gives nothing."""
    out = []
    for (_, x, y, w, h), o, own, ring in zip(pads(path), pad_outlines(path), pad_radii(path), _rings(path)):
        if ring:                                           # a round pad, or the ring round a drill: no corner to dimension
            out.append([])
            continue
        if o:
            arcs = _outline_arcs(o)
        else:
            d = own * math.sqrt(0.5)
            arcs = [(own, (x + sx * (w / 2 - own + d), y + sy * (h / 2 - own + d))) for sx in (-1, 1) for sy in (-1, 1)]
        out.append([(round(r, 3), p) for r, p in arcs if round(r, 3) > 0])
    return out


def _rings(path):
    """[True for a circular pad or a plated hole's pad] for the pads of pads(path), in the same order: their roundness is the
    copper round a hole (or a round land), not a corner radius a land drawing prints."""
    out = []
    for pad in find_all(read(path), "pad"):
        if len(pad) < 2 or pad[1] == "":
            continue
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
        if not at or not size or len(at) < 3 or len(size) < 3:
            continue
        drill = any(isinstance(c, list) and c and c[0] == "drill" for c in pad)
        out.append((len(pad) > 3 and pad[3] == "circle") or (drill and len(pad) > 3 and pad[3] == "oval"))
    return out


def arc_radii(path):
    """[sorted distinct corner and arc radii in mm, to 0.001] for the pads of pads(path), in the same order: the arcs of a
    custom pad's outline, else the pad's own corner radius (pad_radii). A sharp corner gives nothing."""
    return [sorted({r for r, _ in arcs}) for arcs in pad_arcs(path)]


def _corners(sig, tol=DEFAULT_TOL_MM):
    """(corner pads, the rest) when four signal pads of one size, unlike every other, sit at the four corners mirrored about
    the origin (TI's WQFN-FCRLF); None otherwise."""
    sizes = {}
    for p in sig:
        sizes.setdefault((round(p[3], 4), round(p[4], 4)), []).append(p)
    four = [v for v in sizes.values() if len(v) == 4]
    if len(sizes) < 2 or len(four) != 1 or len(sig) < 8:
        return None
    c = four[0]
    ax, ay = {round(abs(p[1]), 4) for p in c}, {round(abs(p[2]), 4) for p in c}
    if max(ax) - min(ax) > tol or max(ay) - min(ay) > tol or {(p[1] > 0, p[2] > 0) for p in c} != {(a, b) for a in (0, 1) for b in (0, 1)}:
        return None
    if any(abs(q[1]) > max(ax) + tol or abs(q[2]) > max(ay) + tol for q in sig if q not in c and abs(q[1]) > min(ax) and abs(q[2]) > min(ay)):
        return None
    return c, [p for p in sig if p not in c]


def _legs(poly, box):
    """((x centre, width) of the leg that runs along y, (y centre, height) of the leg that runs along x) of an L-shaped corner
    pad, cut a quarter of the way in from each leg's outer end; None when a cut does not cross the copper once."""
    _, x, y, w, h = box
    sx, sy = (1 if x > 0 else -1), (1 if y > 0 else -1)
    edges = list(zip(poly, poly[1:] + poly[:1]))

    def cut(i, at):  # the copper's span across the line coordinate[i] = at
        j = 1 - i
        hits = [a[j] + (b[j] - a[j]) * (at - a[i]) / (b[i] - a[i]) for a, b in edges if (a[i] - at) * (b[i] - at) < 0]
        return ((min(hits) + max(hits)) / 2, max(hits) - min(hits)) if len(hits) == 2 else None
    along_y, along_x = cut(1, y + sy * h / 2 - sy * h / 4), cut(0, x + sx * w / 2 - sx * w / 4)
    return (along_y, along_x) if along_y and along_x else None


def _corner_lines(c, outline, w):
    """[(x of the leg along y, y of the leg along x, leg widths or None)] of the corner pads: measured on the outline of an
    L-shaped pad, else the pad's own centre (a rectangle)."""
    out = []
    for p in c:
        legs = _legs(outline[id(p)], p) if outline.get(id(p)) else None
        out.append((legs[0][0], legs[1][0], (legs[0][1], legs[1][1])) if legs else (p[1], p[2], None))
    return out


def _rows(sig):
    """[(direction, coordinate, pads)]: a pad longer in y than in x sits in a horizontal row (grouped by y), one longer in
    x in a vertical row (grouped by x). Square pads cannot be placed (v1)."""
    rows = {}
    if len(sig) == 2 and all(abs(p[3] - p[4]) < _EPS for p in sig):
        # DESIGN CHOICE: two square pads (a chip resistor's 0805 land) form one row along the line through their centres
        (_, x0, y0, _, _), (_, x1, y1, _, _) = sig
        if abs(y0 - y1) < _EPS:
            return [("h", round(y0, 4), list(sig))]
        if abs(x0 - x1) < _EPS:
            return [("v", round(x0, 4), list(sig))]
        return None
    for p in sig:
        _, x, y, w, h = p
        if abs(w - h) < _EPS:
            return None
        key = ("h", round(y, 4)) if h > w else ("v", round(x, 4))
        rows.setdefault(key, []).append(p)
    return [(d, k, v) for (d, k), v in sorted(rows.items())]


def _kelvin(ps, tol=DEFAULT_TOL_MM):
    """(dims, problems) when ps is a 4-terminal Kelvin footprint, else None (the v1 rules then apply). Recognised: 4 pads of
    exactly two sizes, two each (larger = force, smaller = sense); each end of the long axis holds one force and one sense
    pad; the two ends match after a 180-degree turn about the centre. Sense pads must be flush with the force pad's outer
    edge: DESIGN CHOICE, flush sense pads only (the Vishay WSK drawing shares one extension line)."""
    if len(ps) != 4:
        return None
    sizes = {}
    for p in ps:
        sizes.setdefault((round(p[3], 4), round(p[4], 4)), []).append(p)
    if len(sizes) != 2 or any(len(v) != 2 for v in sizes.values()):
        return None
    small, large = sorted(sizes.values(), key=lambda v: v[0][3] * v[0][4])
    fx, fy = abs(large[0][1] - large[1][1]), abs(large[0][2] - large[1][2])
    ax = 1 if fx >= fy else 2  # index of the long-axis coordinate; sizes: 3 along x, 4 along y
    sz = 3 if ax == 1 else 4
    cx = (large[0][1] + large[1][1]) / 2  # centre from the force pads, which fix the footprint
    cy = (large[0][2] + large[1][2]) / 2
    # point symmetry: force pads mirror in both coordinates; sense pads mirror across (their along position is judged by
    # the flush test below, so an inset sense pad gets that problem rather than "not supported")
    off = lambda g, i, c: g[0][i] + g[1][i] - 2 * c
    other_i = 2 if ax == 1 else 1
    if max(abs(off(large, 1, cx)), abs(off(large, 2, cy)), abs(off(small, other_i, cx if other_i == 1 else cy))) \
            > 2 * tol:
        return None
    centre = cx if ax == 1 else cy
    ends = []
    for group in (large, small):
        if (group[0][ax] - centre) * (group[1][ax] - centre) >= 0:
            return None
    for sign in (-1, 1):
        f = next(p for p in large if (p[ax] - centre) * sign > 0)
        s = next(p for p in small if (p[ax] - centre) * sign > 0)
        ends.append((f, s))
    (f0, s0), (f1, s1) = ends
    # point symmetry also needs the across coordinates to mirror, and the sizes (already equal by size groups)
    other = 2 if ax == 1 else 1
    sz_o = 4 if ax == 1 else 3
    if abs(f0[sz] - f1[sz]) > _EPS or abs(s0[sz] - s1[sz]) > _EPS:
        return None
    for f, s_ in ends:
        sign = 1 if f[ax] > centre else -1
        if abs(sign * (f[ax] + sign * f[sz] / 2) - sign * (s_[ax] + sign * s_[sz] / 2)) > tol + _EPS:
            return {"pad_count": 4}, ["kelvin: sense pad not flush with force pad outer edge"]
    f, s_ = ends[0]
    gap = abs(f[other] - s_[other]) - (f[sz_o] + s_[sz_o]) / 2
    lo = min(f[other] - f[sz_o] / 2, s_[other] - s_[sz_o] / 2)
    hi = max(f[other] + f[sz_o] / 2, s_[other] + s_[sz_o] / 2)
    dims = {"pad_count": 4, "force_len": f[sz], "force_gap": round(abs(f0[ax] - f1[ax]) - f[sz], 4),
            "sense_len": s_[sz], "sense_wid": s_[sz_o], "fs_gap": round(gap, 4), "end_span": round(hi - lo, 4)}
    return dims, []


def _fused_frame(ps):
    """(to_frame, groups) of a fused-lead TDSON-8, else None. to_frame maps a pad (x, y, w, h) to (u, v, along size, across size), u along
    the leads' row from pin 1 toward the gate, v across from the source toward the drain; groups: tab, fingers, bar, teeth, gate (the
    solder mask openings) and under: the copper under the mask that the openings of pads 5 to 8, and of pads 1 to 3, stand on."""
    nums = [p[0] for p in ps]
    if set(nums) != set("12345678") or nums.count("1") < 2 or nums.count("5") < 2:
        return None
    # copper under the mask: a pad that holds another of its number whole (the opening on it is that other pad, and its neighbours)
    held = lambda a, b: a is not b and a[0] == b[0] and all(abs(a[i] - b[i]) + b[i + 2] / 2 <= a[i + 2] / 2 + _EPS for i in (1, 2))  # noqa: E731
    under = [a for a in ps if any(held(a, b) for b in ps)]
    ps = [p for p in ps if p not in under]
    tab = max((p for p in ps if p[0] == "5"), key=lambda p: p[3] * p[4])
    gate = next(p for p in ps if p[0] == "4")
    source = [p for p in ps if p[0] in "123"]
    bar = max(source, key=lambda p: p[3] * p[4])
    one = next(p for p in ps if p[0] == "1" and p is not bar)
    across_x = abs(tab[1] - gate[1]) >= abs(tab[2] - gate[2])
    sv = 1 if (tab[1] - gate[1] if across_x else tab[2] - gate[2]) > 0 else -1
    su = 1 if (gate[2] - one[2] if across_x else gate[1] - one[1]) > 0 else -1

    def to_frame(p):
        x, y, w, h = p[-4:]
        return (su * y, sv * x, h, w) if across_x else (su * x, sv * y, w, h)
    groups = {"tab": tab, "fingers": [p for p in ps if p[0] in "5678" and p is not tab], "bar": bar,
              "teeth": [p for p in source if p is not bar], "gate": gate, "under": under}
    return to_frame, groups


def _fused_apertures(frame, groups, paste, tol=DEFAULT_TOL_MM):
    """{group: [(x, y, w, h)]} of the paste apertures over each copper group of a fused-lead TDSON-8, and gate_up and lower: the gate's
    aperture in the upper row (beside the source bar's) and the lower row (the teeth's and the gate's other one)."""
    def inside(a, p):
        return abs(a[0] - p[1]) < p[3] / 2 and abs(a[1] - p[2]) < p[4] / 2
    aps = [tuple(a[:4]) for a in paste]
    ap = {k: [a for a in aps if any(inside(a, p) for p in (v if isinstance(v, list) else [v]))] for k, v in groups.items()}
    upper = max((frame(("",) + a)[1] for a in ap["bar"]), default=None)      # the source bar's apertures stand in the upper row
    ap["gate_up"] = [a for a in ap["gate"] if upper is not None and abs(frame(("",) + a)[1] - upper) < tol]
    ap["lower"] = ap["teeth"] + [a for a in ap["gate"] if a not in ap["gate_up"]]
    return ap


def _fused(ps, paste, tol=DEFAULT_TOL_MM):
    """(dims, problems) of a fused-lead TDSON-8 (FUSED_COPPER, and FUSED_PASTE when the footprint has paste apertures), else None."""
    got = _fused_frame(ps)
    if not got:
        return None
    frame, g = got
    under = g.pop("under")
    lo = lambda p, i: frame(p)[i] - frame(p)[i + 2] / 2     # noqa: E731  low edge: i 0 along, 1 across
    hi = lambda p, i: frame(p)[i] + frame(p)[i + 2] / 2     # noqa: E731
    problems = []
    # DESIGN CHOICE: the maker's copper (grey) is the outline of the mask opening drawn on it, its fingers or teeth included
    for name, group in (("drain, pads 5 to 8", [g["tab"]] + g["fingers"]), ("source, pads 1 to 3", [g["bar"]] + g["teeth"])):
        box = [min(lo(p, 0) for p in group), max(hi(p, 0) for p in group), min(lo(p, 1) for p in group), max(hi(p, 1) for p in group)]
        cu = [c for c in under if c[0] == group[0][0]]
        if len(cu) != 1 or any(abs(a - b) > tol for a, b in zip(box, (lo(cu[0], 0), hi(cu[0], 0), lo(cu[0], 1), hi(cu[0], 1)))):
            problems.append(f"{name}: the copper under the mask is not one pad the size of its openings' outline")

    def one(values, what):
        vs = sorted({round(v, 4) for v in values})
        if len(vs) > 1 and vs[-1] - vs[0] > tol:
            problems.append(f"{what} not alike: {', '.join(f'{v:g}' for v in vs)}")
        return vs[0]

    def gaps(group):
        line = sorted(group, key=lambda p: frame(p)[0])
        return [lo(b, 0) - hi(a, 0) for a, b in zip(line, line[1:])]
    tab, fingers, bar, teeth, gate = g["tab"], g["fingers"], g["bar"], g["teeth"], g["gate"]
    source = [bar] + teeth
    drain = [tab] + fingers
    d = {"pad_count": len(ps)}
    d["tab_along"] = round(max(hi(p, 0) for p in drain) - min(lo(p, 0) for p in drain), 4)
    d["tab_across"] = round(max(hi(p, 1) for p in drain) - lo(tab, 1), 4)
    d["finger_w"] = one((frame(p)[2] for p in fingers), "drain fingers")
    d["finger_gap"] = one(gaps(fingers), "gaps between the drain fingers")
    d["finger_len"] = one((hi(p, 1) - hi(tab, 1) for p in fingers), "drain finger lengths")
    d["tab_gap"] = round(lo(tab, 1) - max(hi(bar, 1), hi(gate, 1)), 4)
    d["src_len"] = round(max(hi(p, 1) for p in source) - min(lo(p, 1) for p in source), 4)
    d["gate_len"] = round(frame(gate)[3], 4)
    d["src_along"] = round(max(hi(p, 0) for p in source) - min(lo(p, 0) for p in source), 4)
    d["tooth_len"] = one((frame(p)[3] for p in teeth), "source tooth lengths")
    d["tooth_w"] = one((frame(p)[2] for p in teeth), "source teeth")
    d["tooth_gap"] = one(gaps(teeth), "gaps between the source teeth")
    d["src_over"] = round(min(lo(p, 0) for p in drain) - min(lo(p, 0) for p in source), 4)
    d["gate_w"] = round(frame(gate)[2], 4)
    d["gate_gap"] = round(lo(gate, 0) - max(hi(p, 0) for p in source), 4)
    d["gate_in"] = round(max(hi(p, 0) for p in drain) - hi(gate, 0), 4)
    if paste:
        ap = _fused_apertures(frame, g, paste, tol)
        if not all(ap[k] for k in g):
            problems.append("paste apertures missing over: " + ", ".join(k for k in g if not ap[k]))
            return d, problems
        gate_up, lower = ap["gate_up"], ap["lower"]
        d["fap_w"] = one((frame(a)[2] for a in ap["fingers"]), "finger apertures")
        d["fap_gap"] = one(gaps(ap["fingers"]), "gaps between the finger apertures")
        d["fap_l"] = one((frame(a)[3] for a in ap["fingers"]), "finger aperture lengths")
        d["fap_pos"] = one((lo(a, 1) for a in ap["fingers"]), "finger aperture inner edges")
        d["fap_ep_gap"] = round(d["fap_pos"] - max(hi(a, 1) for a in ap["tab"]), 4)
        d["ep_ap_along"] = one((frame(a)[2] for a in ap["tab"]), "drain apertures")
        d["ep_ap_across"] = one((frame(a)[3] for a in ap["tab"]), "drain apertures")
        cols = sorted({round(lo(a, 0), 4) for a in ap["tab"]})
        rows = sorted({round(lo(a, 1), 4) for a in ap["tab"]})
        d["ep_ap_gap_along"] = round(cols[-1] - cols[0] - d["ep_ap_along"], 4) if len(cols) > 1 else 0
        d["ep_ap_gap_across"] = round(rows[-1] - rows[0] - d["ep_ap_across"], 4) if len(rows) > 1 else 0
        d["ep_ap_pos"] = round(-min(lo(a, 1) for a in ap["tab"]), 4)
        d["src_ap_gap"] = round(min(lo(a, 1) for a in ap["tab"]) - max(hi(a, 1) for a in ap["bar"] + gate_up), 4)
        d["bar_ap_w"] = one((frame(a)[2] for a in ap["bar"]), "source bar apertures")
        d["bar_ap_gap"] = one(gaps(ap["bar"]), "gaps between the source bar apertures")
        d["bar_ap_l"] = one((frame(a)[3] for a in ap["bar"] + gate_up), "upper aperture lengths")
        d["tooth_ap_sep"] = round(min(lo(a, 1) for a in ap["bar"] + gate_up) - max(hi(a, 1) for a in lower), 4)
        d["tooth_ap_l"] = one((frame(a)[3] for a in lower), "lower aperture lengths")
        d["tooth_ap_w"] = one((frame(a)[2] for a in ap["teeth"]), "tooth apertures")
        d["tooth_ap_gap"] = one(gaps(lower), "gaps between the lower apertures")
        d["gate_ap_w"] = one((frame(a)[2] for a in ap["gate"]), "gate apertures")
    return d, problems


def measure(path, tol=DEFAULT_TOL_MM):
    """(dims, problems): dims has the QUANTITIES measured from the footprint; problems lists why v1 cannot measure."""
    ps = pads(path)
    if not ps:
        return {}, ["no numbered pads"]
    fused = _fused(ps, paste_pads(path), tol)
    if fused:
        return fused
    outline = {id(p): o for p, o in zip(ps, pad_outlines(path)) if o}
    kelvin = _kelvin(ps, tol)
    if kelvin:
        return kelvin
    areas = [w * h for _, _, _, w, h in ps]
    med = statistics.median(areas)
    big = [p for p, a in zip(ps, areas) if a >= EP_AREA_RATIO * med]
    if len(big) > 1:
        return {"pad_count": len(ps)}, [f"{len(big)} large pads; v1 knows one exposed pad at most"]
    ep = big[0] if big else None
    sig = [p for p in ps if p is not ep]
    dims = {"pad_count": len(ps)}
    if ep:
        dims["ep_w"], dims["ep_l"] = ep[3], ep[4]
        dims["ep_x"], dims["ep_y"] = round(abs(ep[1]), 4), round(abs(ep[2]), 4)
    corners = _corners(sig, tol)
    if corners:
        c, sig = corners
        dims["corner_w"], dims["corner_l"] = c[0][3], c[0][4]
        lines = _corner_lines(c, outline, None)
        xs, ys = {round(abs(a), 4) for a, _, _ in lines}, {round(abs(b), 4) for _, b, _ in lines}
        legs = {round(v, 4) for *_, lg in lines if lg for v in lg}
        if len(xs) > 1 or len(ys) > 1 or len(legs) > 1 or any(lg is None for *_, lg in lines) and legs:
            return dims, [f"corner pads not alike: leg lines x {sorted(xs)}, y {sorted(ys)}, leg widths {sorted(legs)}"]
        dims["corner_x"], dims["corner_y"] = xs.pop(), ys.pop()
        if legs:
            dims["corner_leg"] = legs.pop()
    rows = _rows(sig)
    if rows is None:
        return dims, ["square signal pads; v1 cannot tell the row direction"]
    tab_pads = []  # a row lying wholly inside the exposed pad is drain-tab copper: its pad size is not a signal size
    if ep and len(rows) == 2 and rows[0][0] == rows[1][0] and any(m[0] == "1" for _, _, ms in rows for m in ms):
        d = rows[0][0]
        i = 2 if d == "h" else 1  # the across-row coordinate: y for horizontal rows, x for vertical ones
        size = ep[4] if d == "h" else ep[3]
        one = next(r for r in rows if any(m[0] == "1" for m in r[2]))
        far = next(r for r in rows if r is not one)
        away = 1 if one[1] < ep[i] else -1  # direction from the pad-1 row towards the exposed pad
        dims["row1_pos"] = round(abs(one[1]), 4)
        dims["ep_far"] = round(away * (ep[i] + away * size / 2), 4)
        lo = (ep[1] - ep[3] / 2, ep[2] - ep[4] / 2)
        hi = (ep[1] + ep[3] / 2, ep[2] + ep[4] / 2)
        dims["far_row_in_ep"] = all(lo[0] - _EPS <= m[1] - m[3] / 2 and m[1] + m[3] / 2 <= hi[0] + _EPS
                                    and lo[1] - _EPS <= m[2] - m[4] / 2 and m[2] + m[4] / 2 <= hi[1] + _EPS
                                    for m in far[2])
        if dims["far_row_in_ep"]:
            tab_pads = far[2]
    sizes = {(round(min(q[3], q[4]), 4), round(max(q[3], q[4]), 4)) for q in sig if not any(q is t for t in tab_pads)}
    if len(sizes) == 2 and len({long for _, long in sizes}) == 1:
        dims["pad_w_wide"] = max(sizes)[0]
        sizes = {min(sizes)}
    if len(sizes) != 1:
        return dims, [f"{len(sizes)} signal pad sizes; v1 needs one"]
    dims["pad_w"], dims["pad_l"] = next(iter(sizes))
    steps = []  # (interval, pad before, pad after) along each row
    for d, _, members in rows:
        ms = sorted(members, key=lambda m: m[1] if d == "h" else m[2])
        coords = [m[1] if d == "h" else m[2] for m in ms]
        steps += [(round(b - a, 4), ms[i][0], ms[i + 1][0]) for i, (a, b) in enumerate(zip(coords, coords[1:]))]
    positions = len(sig) + (4 if corners else 0)
    if steps:
        pitch = min(s for s, _, _ in steps)
        # DESIGN CHOICE: a gap of a whole number of pitches (within tol) is a position left without a pad (TI's DGX0019A:
        # pin 16 removed for creepage); any other step is a non-uniform pitch, supported only beside corner pads (along_x, along_y).
        odd = sorted({s for s, _, _ in steps if abs(s / pitch - round(s / pitch)) * pitch > tol + _EPS})
        for d, q in (("h", "along_x"), ("v", "along_y")) if corners else ():
            got = {round(abs(m[1] if d == "h" else m[2]), 4) for dd, _, ms in rows if dd == d for m in ms}
            if got:
                dims[q] = tuple(sorted(got))
        if odd:
            if not corners:
                return dims, [f"signal pad pitch not uniform: {sorted({pitch, *odd})}"]
            dims["uneven"] = sorted({pitch, *odd})  # land_check asks for along_x and along_y in its place
            steps = []
        for s, a, b in steps:
            n = round(s / pitch)
            if n > 1:
                positions += n - 1
                lo, hi = sorted((a, b), key=lambda t: (len(t), t))
                dims.setdefault("empty", []).append(f"{n - 1} between pads {lo} and {hi}")
        if "uneven" not in dims:
            dims["pitch"] = pitch
            dims["pad_gap"] = round(dims["pitch"] - dims["pad_w"], 4)
    dims["positions"] = positions
    spans = {}
    for d, k, _ in rows:
        spans.setdefault(d, []).append(k)
    span = {round(max(v) - min(v), 4) for v in spans.values() if len(v) > 1}
    if len(span) > 1 and corners and all(len(v) == 2 and abs(v[0] + v[1]) < tol for v in spans.values()):
        dims["col_x"], dims["row_y"] = round(abs(spans["v"][0]), 4), round(abs(spans["h"][0]), 4)
        return dims, []
    if len(span) > 1:
        return dims, [f"row spans differ by side: {sorted(span)}"]
    if span:
        dims["row_span"] = span.pop()
        dims["row_gap"] = round(dims["row_span"] - dims["pad_l"], 4)
        dims["row_outer"] = round(dims["row_span"] + dims["pad_l"], 4)
    if len(rows) == 1 or len(rows) == 2 and "row_span" in dims and all(len(ms) == 2 for _, _, ms in rows):
        d, _, members = rows[0]
        coords = [m[1] if d == "h" else m[2] for m in members]
        dims["outer_len"] = round(max(coords) - min(coords) + dims["pad_w"], 4)
    elif len(rows) == 4 and "pad_w_wide" not in dims:      # a four-sided package: its land drawing prints one length for every row
        ends = [[m[1] if d == "h" else m[2] for m in ms] for d, _, ms in rows]
        lengths = {round(max(c) - min(c) + dims["pad_w"], 4) for c in ends}
        if len(lengths) == 1:
            dims["outer_len"] = lengths.pop()
    return dims, []


def land_map(data):
    """{quantity: [param key, ...]} from component.toml's [land] table (tol is not a quantity). A quantity names one row
    or a list of rows; with a list the footprint must pass every row (a datasheet that prints one land row per chip
    tolerance, and a footprint drawn to fit them all)."""
    return {q: ([k] if isinstance(k, str) else list(k)) for q, k in (data.get("land") or {}).items() if q in QUANTITIES}


def _passes(t, got, tol):
    """(ok, wanted text) for one param row against a measured value."""
    if "min" in t and "max" in t:
        lo, hi = float(t["min"]), float(t["max"])
        return lo - _EPS <= got <= hi + _EPS, f"{lo:g} to {hi:g}"
    if "typ" not in t and ("min" in t) != ("max" in t):     # a one-sided limit (Littelfuse's SMB pads: I >= 2.26, K <= 2.74)
        if "min" in t:
            return got >= float(t["min"]) - _EPS, f"at least {float(t['min']):g}"
        return got <= float(t["max"]) + _EPS, f"at most {float(t['max']):g}"
    want = float(t["typ"])
    return abs(want - got) <= tol + _EPS, f"{want:g} +/- {tol:g}"


def _set_passes(rows, got, tol):
    """(ok, wanted text) for a set quantity: every measured distance matches one row's typ and every row matches one distance."""
    want = sorted(float(t["typ"]) for t in rows if "typ" in t)
    ok = len(want) == len(rows) and all(any(abs(w - g) <= tol + _EPS for g in got) for w in want) \
        and all(any(abs(w - g) <= tol + _EPS for w in want) for g in got)
    return ok, ", ".join(f"{w:g}" for w in want)


def land_table(folder, data):
    """[(quantity, row keys, datasheet text, footprint value or None, verdict)]: every quantity the footprint measures
    or [land] maps, the footprint's value beside the mapped datasheet row's, for the engineer to read side by side.
    verdict is OK, DIFF or '-' (no row mapped: nothing to compare)."""
    part, params = data.get("part") or {}, data.get("param") or {}
    fp = Path(folder) / part.get("kicad_footprint", "")
    if not part.get("kicad_footprint") or not fp.is_file():
        return []
    tol = float((data.get("land") or {}).get("tol", DEFAULT_TOL_MM))
    dims, _ = measure(fp, tol)
    mapping = land_map(data) or smb_map(data, fp)
    out = []
    for q in QUANTITIES:
        got = dims.get(q)
        keys = mapping.get(q, []) or (mapping.get("pad_w", []) if q == "corner_leg" and got is not None else [])  # TI counts the legs in its pad width
        if q in SETS and isinstance(got, tuple):
            ok, want = _set_passes([params.get(k) or {} for k in keys], got, tol) if keys else (True, "-")
            out.append((q, keys, want, ", ".join(f"{v:g}" for v in got), ("OK" if ok else "DIFF") if keys else "-"))
            continue
        if not isinstance(got, (int, float)) or isinstance(got, bool):
            got = None
        if got is None and not keys:
            continue
        wants, ok = [], True
        for k in keys:
            t = params.get(k)
            if not isinstance(t, dict) or not ({"typ"} <= t.keys() or "min" in t or "max" in t):
                wants.append(f"{k}: no value")
                ok = False
                continue
            good, want = _passes(t, got, 0 if q in UNITLESS else tol) if got is not None else (False, None)
            if want is None:
                want = f"{t['min']:g} to {t['max']:g}" if "min" in t and "max" in t else f"{float(t['typ']):g}"
            wants.append(want)
            ok = ok and good
        off = max((abs(float(params[k]["typ"]) - got) for k in keys if isinstance(params.get(k), dict) and "typ" in params[k] and got is not None), default=0)
        verdict = ("DIFF" if not ok else f"OK, off by {off:.4g} (tolerance {tol:g})" if off > _EPS else "OK") if keys else "-"
        out.append((q, keys, "; ".join(wants) or "-", got, verdict))  # a difference inside the tolerance is shown, never hidden
    for q, key, want, got, verdict in finish_table(fp, data, tol):
        shown = got if isinstance(got, (int, float, str)) or got is None else ", ".join(f"{v:g}" for v in got)
        out.append((q, [key], want, shown, verdict))
    return out


def smb_map(data, path):
    """{quantity: [row]} of an SMB diode whose datasheet prints its solder pads as one-sided limits I, J and K (pad width and length at
    least, gap at most) and no [land] map; {} otherwise."""
    if land_map(data) or not {"land_i", "land_j", "land_k"} <= set(data.get("param") or {}) or not Path(path).is_file():
        return {}
    upright = "row_span" not in measure(path)[0]  # which side of the pad is its long one decides the quantity's name
    return {q: [k] for q, k in zip(("pad_l", "pad_w", "pad_gap") if upright else ("pad_w", "pad_l", "row_gap"), ("land_i", "land_j", "land_k"))}


def printed(data, path):
    """{quantity: letter or ""} of the dimensions the maker's land drawing prints: the [land] map, or an SMB diode's I, J and K. {} when no row names one."""
    params, out = data.get("param") or {}, {}
    mapping = {q: ks[0] for q, ks in land_map(data).items() if ks and q not in UNITLESS} or {q: ks[0] for q, ks in smb_map(data, path).items()}
    for q, k in mapping.items():
        letter = str((params.get(k) or {}).get("symbol", ""))
        out[q] = letter if len(letter) <= 3 and "ti.com" not in (data.get("part") or {}).get("datasheet_url", "") else ""  # TI's land drawings print no letters
    return out


def _fused_dims(pads, wanted, paste, add, edge):
    """land_dims of a fused-lead TDSON-8: the copper quantities on the pads, the stencil ones on paste [(x, y, w, h, r)]."""
    frame, g = _fused_frame(pads)
    g.pop("under")
    tab, gate, bar = g["tab"], g["gate"], g["bar"]
    A, C = ("v", "h") if abs(tab[1] - gate[1]) >= abs(tab[2] - gate[2]) else ("h", "v")
    i = 1 if C == "h" else 2
    s = 1 if tab[i] > bar[i] else -1                       # across: from the source toward the drain
    u = 1 if gate[3 - i] > bar[3 - i] else -1              # along: from pin 1 toward the gate
    line = lambda ps: sorted(ps, key=lambda p: u * p[3 - i])   # noqa: E731  along the row, from the pin-1 end
    fingers, teeth = line(g["fingers"]), line(g["teeth"])
    source, drain = [bar] + teeth, [tab] + fingers
    end = lambda ps, k, sg: (max if sg > 0 else min)(edge(p, k, sg) for p in ps)   # noqa: E731
    one = lambda ps, k, sg: (max if sg > 0 else min)(ps, key=lambda p: edge(p, k, sg))   # noqa: E731
    cu = [("tab_along", A, end(drain, A, -1), end(drain, A, 1), tab, tab), ("tab_across", C, edge(tab, C, -s), end(fingers, C, s), tab, fingers[0]),
          ("finger_w", A, edge(fingers[0], A, -1), edge(fingers[0], A, 1), fingers[0], fingers[0]),
          ("finger_gap", A, edge(fingers[0], A, u), edge(fingers[1], A, -u), fingers[0], fingers[1]),
          ("finger_len", C, edge(tab, C, s), edge(fingers[0], C, s), fingers[0], fingers[0]),
          ("tab_gap", C, edge(bar, C, s), edge(tab, C, -s), bar, tab), ("src_len", C, edge(teeth[0], C, -s), edge(bar, C, s), teeth[0], bar),
          ("gate_len", C, edge(gate, C, -1), edge(gate, C, 1), gate, gate), ("src_along", A, end(source, A, -1), end(source, A, 1), bar, bar),
          ("tooth_len", C, edge(teeth[0], C, -1), edge(teeth[0], C, 1), teeth[0], teeth[0]), ("tooth_w", A, edge(teeth[0], A, -1), edge(teeth[0], A, 1), teeth[0], teeth[0]),
          ("tooth_gap", A, edge(teeth[0], A, u), edge(teeth[1], A, -u), teeth[0], teeth[1]),
          ("src_over", A, end(source, A, -u), end(drain, A, -u), one(source, A, -u), one(drain, A, -u)),
          ("gate_w", A, edge(gate, A, -1), edge(gate, A, 1), gate, gate), ("gate_gap", A, end(source, A, u), edge(gate, A, -u), one(source, A, u), gate),
          ("gate_in", A, edge(gate, A, u), end(drain, A, u), gate, one(drain, A, u))]
    rows = [r for r in cu if r[0] in wanted]
    if paste:
        ap = {k: [("",) + a for a in v] for k, v in _fused_apertures(frame, g, paste).items()}
        if all(ap[k] for k in g):
            fa, ea, ba, ta, lo, ga = line(ap["fingers"]), ap["tab"], line(ap["bar"]), line(ap["teeth"]), line(ap["lower"]), ap["gate"][0]
            cols = line(ea)
            e0, e1 = cols[0], next(p for p in cols if abs(p[3 - i] - cols[0][3 - i]) > 1e-6)
            r0 = one(ea, C, -s)
            r1 = next(p for p in ea if abs(p[3 - i] - r0[3 - i]) < 1e-6 and p is not r0)
            up = ap["bar"] + ap["gate_up"]
            rows += [("fap_w", A, edge(fa[0], A, -1), edge(fa[0], A, 1), fa[0], fa[0]), ("fap_gap", A, edge(fa[0], A, u), edge(fa[1], A, -u), fa[0], fa[1]),
                     ("fap_l", C, edge(fa[0], C, -1), edge(fa[0], C, 1), fa[0], fa[0]), ("fap_pos", C, 0, edge(fa[-1], C, -s), fa[-1], fa[-1]),
                     ("fap_ep_gap", C, end(ea, C, s), edge(fa[0], C, -s), one(ea, C, s), fa[0]),
                     ("ep_ap_along", A, edge(e0, A, -1), edge(e0, A, 1), e0, e0), ("ep_ap_across", C, edge(r0, C, -1), edge(r0, C, 1), r0, r0),
                     ("ep_ap_gap_along", A, edge(e0, A, u), edge(e1, A, -u), e0, e1), ("ep_ap_gap_across", C, edge(r0, C, s), edge(r1, C, -s), r0, r1),
                     ("ep_ap_pos", C, 0, end(ea, C, -s), r0, r0), ("src_ap_gap", C, end(up, C, s), end(ea, C, -s), ba[0], r0),
                     ("bar_ap_w", A, edge(ba[0], A, -1), edge(ba[0], A, 1), ba[0], ba[0]), ("bar_ap_gap", A, edge(ba[0], A, u), edge(ba[1], A, -u), ba[0], ba[1]),
                     ("bar_ap_l", C, edge(ba[0], C, -1), edge(ba[0], C, 1), ba[0], ba[0]),
                     ("tooth_ap_sep", C, end(lo, C, s), end(up, C, -s), lo[-1], ga if ga in ap["gate_up"] else ba[-1]),
                     ("tooth_ap_l", C, edge(lo[-1], C, -1), edge(lo[-1], C, 1), lo[-1], lo[-1]),
                     ("tooth_ap_w", A, edge(ta[0], A, -1), edge(ta[0], A, 1), ta[0], ta[0]), ("tooth_ap_gap", A, edge(lo[0], A, u), edge(lo[1], A, -u), lo[0], lo[1]),
                     ("gate_ap_w", A, edge(lo[-1], A, -1), edge(lo[-1], A, 1), lo[-1], lo[-1])]
            rows = [r for r in rows if r[0] in wanted]
    for q, kind, a, b, p, r in rows:
        add(q, kind, a, b, p, r)


def land_dims(pads, wanted, outlines=None, paste=None):
    """[(kind, (x0, y0), (x1, y1), label, side)] of the wanted quantities {quantity: letter} on these pads: the same distances the
    maker's drawing shows, measured from the footprint. kind 'h' runs along x, 'v' along y; side is "near" (above, left) or "far". A
    quantity that cannot be placed on the pads is left out. outlines (pad_outlines, same order) gives the legs of L-shaped corner pads;
    paste (paste_pads) the stencil apertures a fused-lead TDSON-8's stencil quantities are measured on."""
    sig = [p for p in pads if p[3] * p[4] < EP_AREA_RATIO * statistics.median(w * h for *_, w, h in pads)]
    ep = next((p for p in pads if p not in sig), None)
    top, left = min(p[2] - p[4] / 2 for p in pads), min(p[1] - p[3] / 2 for p in pads)
    bottom, right = max(p[2] + p[4] / 2 for p in pads), max(p[1] + p[3] / 2 for p in pads)
    out = []

    def edge(p, kind, sign):
        i = 1 if kind == "h" else 2
        return p[i] + sign * p[i + 2] / 2

    def add(q, kind, a, b, p, r, count=0, side=None):
        """a to b along kind, with extension lines from pads p and r on the side of the copper they are nearer to."""
        lo, hi, cross = (top, bottom, "v") if kind == "h" else (left, right, "h")
        near = min(edge(p, cross, -1), edge(r, cross, -1)) - lo <= hi - max(edge(p, cross, 1), edge(r, cross, 1)) + _EPS
        side, sign = side or ("near" if near else "far"), None
        sign = -1 if side == "near" else 1
        if a > b:
            a, b, p, r = b, a, r, p
        ends = [((v, edge(o, cross, sign)) if kind == "h" else (edge(o, cross, sign), v)) for v, o in ((a, p), (b, r))]
        value = f"{round(b - a, 4):g}"
        out.append((kind, *ends, (f"{wanted[q]} = " if wanted[q] else f"{count}X " if count > 2 else "") + value, side))

    if _fused_frame(pads):
        _fused_dims(pads, wanted, paste, add, edge)
        return out
    kelvin = _kelvin(pads)
    if kelvin and not kelvin[1]:
        small, large = (sorted(g) for g in zip(*[(sorted(pads, key=lambda p: p[3] * p[4])[i], sorted(pads, key=lambda p: p[3] * p[4])[i + 2]) for i in range(2)]))
        i = 1 if abs(large[0][1] - large[1][1]) >= abs(large[0][2] - large[1][2]) else 2
        al, ac = ("h", "v") if i == 1 else ("v", "h")
        f0, f1 = sorted(large, key=lambda p: p[i])
        s0 = min(small, key=lambda p: p[i])
        lower, upper = sorted((f0, s0), key=lambda p: p[3 - i])
        for q, kind, a, b, p, r in (("force_len", al, edge(f0, al, -1), edge(f0, al, 1), f0, f0), ("force_gap", al, edge(f0, al, 1), edge(f1, al, -1), f0, f1),
                                    ("sense_len", al, edge(s0, al, -1), edge(s0, al, 1), s0, s0), ("sense_wid", ac, edge(s0, ac, -1), edge(s0, ac, 1), s0, s0),
                                    ("fs_gap", ac, edge(lower, ac, 1), edge(upper, ac, -1), lower, upper), ("end_span", ac, edge(lower, ac, -1), edge(upper, ac, 1), lower, upper)):
            if q in wanted:
                add(q, kind, a, b, p, r)
        return out
    if ep:
        for q, kind in (("ep_w", "h"), ("ep_l", "v")):
            if q in wanted:
                add(q, kind, edge(ep, kind, -1), edge(ep, kind, 1), ep, ep, side="far")
        for q, kind, i in (("ep_x", "h", 1), ("ep_y", "v", 2)):
            if q in wanted and abs(ep[i]) > _EPS:
                add(q, kind, 0, ep[i], ep, ep, side="far")
    corners = _corners(sig)
    if corners:
        c, sig = corners
        k = min(c, key=lambda m: (m[2], m[1]))               # the top left corner pad
        lx, ly, legs = _corner_lines([k], {id(p): o for p, o in zip(pads, outlines or []) if o}, None)[0]
        for q, kind, a, b in (("corner_w", "h", edge(k, "h", -1), edge(k, "h", 1)), ("corner_l", "v", edge(k, "v", -1), edge(k, "v", 1)),
                              ("corner_x", "h", 0, lx), ("corner_y", "v", 0, ly)):
            if q in wanted:
                add(q, kind, a, b, k, k, 4 if q in ("corner_w", "corner_l") else 0)
    rows = _rows(sig)
    if not rows:
        return out
    if corners:
        first = min((r for r in rows if r[0] == "h"), key=lambda r: r[1], default=None)    # pads placed from the origin, as TI prints them
        side = min((r for r in rows if r[0] == "v"), key=lambda r: r[1], default=None)
        if first and "row_y" in wanted:
            m = min(first[2], key=lambda m: m[1])
            add("row_y", "v", 0, m[2], m, m)
        if side and "col_x" in wanted:
            m = min(side[2], key=lambda m: m[2])
            add("col_x", "h", 0, m[1], m, m)
        for q, r, i in (("along_x", first, 1), ("along_y", side, 2)):
            if q not in wanted or not r:
                continue
            every = [m for d, _, ms in rows if d == r[0] for m in ms]
            for v in sorted({round(abs(m[i]), 4) for m in r[2]}):
                if v > _EPS:
                    m = min((m for m in r[2] if abs(abs(m[i]) - v) < _EPS), key=lambda m: m[i])
                    add(q, "h" if i == 1 else "v", 0, m[i], m, m, sum(abs(abs(e[i]) - v) < _EPS for e in every))
    one = next((r for r in rows if any(p[0] == "1" for p in r[2])), rows[0])
    al, ac = ("h", "v") if one[0] == "h" else ("v", "h")
    i, j = (1, 2) if al == "h" else (2, 1)
    beside = sorted((r for r in rows if r[0] == one[0]), key=lambda r: r[1])
    line = sorted(beside[0][2], key=lambda p: p[i])        # the row nearest the dimensions; every row has the same sizes
    narrow = min(p[i + 2] for p in line)
    p = next(m for m in line if m[i + 2] == narrow)
    steps = [(b[i] - a[i], a, b) for a, b in zip(line, line[1:])]
    _, a, b = min(steps, key=lambda s: round(s[0], 4)) if steps else (0, None, None)
    if "pad_w" in wanted:
        legs_too = corners and legs and all(abs(v - p[i + 2]) < _EPS for v in legs)   # TI counts the corner legs with the pads
        add("pad_w", al, edge(p, al, -1), edge(p, al, 1), p, p, len(sig) + (2 * len(corners[0]) if legs_too else 0))
    if "pad_w_wide" in wanted:
        wide = max(sig, key=lambda m: min(m[3], m[4]))
        add("pad_w_wide", al, edge(wide, al, -1), edge(wide, al, 1), wide, wide)
    if "pad_l" in wanted:
        add("pad_l", ac, edge(p, ac, -1), edge(p, ac, 1), p, p, len(sig))
    if a and "pitch" in wanted:
        add("pitch", al, a[i], b[i], a, b)
    if a and "pad_gap" in wanted:
        add("pad_gap", al, edge(a, al, 1), edge(b, al, -1), a, b)
    if "outer_len" in wanted:
        add("outer_len", al, edge(line[0], al, -1), edge(line[-1], al, 1), line[0], line[-1])
    if len(beside) > 1:
        far = min(beside[-1][2], key=lambda m: m[i])
        for q, sa, sb in (("row_span", 0, 0), ("row_gap", 1, -1), ("row_outer", -1, 1)):
            if q in wanted:
                add(q, ac, edge(line[0], ac, sa), edge(far, ac, sb), line[0], far)
    if "row1_pos" in wanted:
        q1 = min(one[2], key=lambda m: m[i])
        add("row1_pos", ac, one[1], 0, q1, q1)
    if ep and "ep_far" in wanted:
        add("ep_far", ac, 0, edge(ep, ac, 1 if one[1] < ep[j] else -1), ep, ep, side="far")
    return out


def land_check(folder, data):
    """(state, findings) for one part directory; data is the parsed component.toml.
    UNCHECKED: no [land] map (or it is incomplete, or v1 cannot measure); DIFF: a mapped row and the footprint differ (findings list each); VERIFIED: every mapped row passes."""
    folder = Path(folder)
    part, params = data.get("part") or {}, data.get("param") or {}
    fp = folder / part.get("kicad_footprint", "")
    if not part.get("kicad_footprint") or not fp.is_file():
        return UNCHECKED, ["no footprint file"]
    mapping = land_map(data) or smb_map(data, fp)
    if not mapping and hole_map(data):
        return hole_check(folder, data)
    if not mapping:
        return UNCHECKED, ["no [land] map to datasheet land rows"]
    bad = sorted((q, k) for q, ks in mapping.items() for k in ks if not isinstance(params.get(k), dict))
    if bad:
        return UNCHECKED, ["[land] names a missing row: " + ", ".join(f"{q} = {k}" for q, k in bad)]
    tol = float((data.get("land") or {}).get("tol", DEFAULT_TOL_MM))
    dims, problems = measure(fp, tol)
    if problems:
        return UNCHECKED, ["land check v1: " + p for p in problems]
    if "force_len" in dims:
        wrong = sorted(q for q in mapping if q not in KELVIN_QUANTITIES)
        if wrong:
            return UNCHECKED, ["[land] map error: not measured for a Kelvin footprint: "
                               + ", ".join(f"{q} = {', '.join(mapping[q])}" for q in wrong)]
        missing = [q for q in KELVIN_QUANTITIES if q not in mapping]
        if missing:
            return UNCHECKED, ["[land] map incomplete: " + ", ".join(missing)]
    elif "tab_along" in dims:
        missing = [q for q in FUSED_COPPER if q not in mapping]
        if missing:
            return UNCHECKED, ["[land] map incomplete: " + ", ".join(missing)]
    else:
        missing = None
    # DESIGN CHOICE: two pads fix pad_w from pad_gap + outer_len (outer_len = pitch + pad_w), so pad_w need not be printed.
    two = "force_len" not in dims and (dims["pad_count"] - ("ep_w" in dims) == 2 or "row_span" in dims) and "outer_len" in dims and "pad_gap" in mapping and "outer_len" in mapping
    need = [] if missing is not None else [("pad_l",), ("pitch", "pad_gap")]
    if "row_span" in dims and "row_gap" in mapping and "row_outer" in mapping and need:
        need.remove(("pad_l",))  # DESIGN CHOICE: the inner and outer spans fix pad_l (row_outer - row_gap = 2 pad_l)
    if not two and missing is None:
        need.insert(0, ("pad_w",))
    if "row_span" in dims and not (dims.get("far_row_in_ep") and "row1_pos" in mapping and "ep_far" in mapping):
        need.append(("row_span", "row_gap", "row_outer"))
    if "pad_w_wide" in dims:
        need.append(("pad_w_wide",))
    if "ep_w" in dims:
        need += [("ep_w",), ("ep_l",)]
    if "uneven" in dims or "corner_w" in dims:             # beside corner pads the drawing places each pad from the origin
        need = [n for n in need if n != ("pitch", "pad_gap")] + [(q,) for q in SETS if q in dims]
    if "corner_w" in dims:
        need += [(q,) for q in ("corner_w", "corner_l", "corner_x", "corner_y")]
    if "col_x" in dims:
        need += [("col_x",), ("row_y",)]
    missing = [" or ".join(n) for n in need if not any(q in mapping for q in n)]
    if missing:
        return UNCHECKED, ["[land] map incomplete: " + ", ".join(missing)]
    diffs = []
    for q, ks in sorted(mapping.items()):
        got = dims.get(q)
        if got is None:
            diffs.append(f"{q} ({', '.join(ks)}): the footprint has none")
            continue
        if q in SETS:
            ok, want = _set_passes([params[k] for k in ks], got, tol)
            if not ok:
                diffs.append(f"{q} ({', '.join(ks)}): datasheet {want}, footprint {', '.join(f'{v:g}' for v in got)}")
            continue
        for k in ks:
            ok, want = _passes(params[k], got, 0 if q in UNITLESS else tol)
            if not ok:
                diffs.append(f"{q} ({k}): datasheet {want}, footprint {got:g}")
    if "corner_leg" in dims and "corner_leg" not in mapping and "pad_w" in mapping:   # TI counts the legs in its pad width
        for k in mapping["pad_w"]:
            ok, want = _passes(params[k], dims["corner_leg"], tol)
            if not ok:
                diffs.append(f"corner_leg ({k}): datasheet {want}, footprint {dims['corner_leg']:g}")
    for q, key, want, got, verdict in finish_table(fp, data, tol):
        if verdict != "OK":
            shown = "none" if got is None else got if isinstance(got, str) else ", ".join(f"{v:g}" for v in got) if isinstance(got, tuple) else f"{got:g}"
            diffs.append(f"{q} ({key}): datasheet {want}, footprint {shown}")
    if diffs:
        return DIFF, diffs
    return VERIFIED, [f"note: position without a pad, {e}" for e in dims.get("empty", [])]


# Through-hole land patterns. A connector's land drawing places hole centres from each other (pitch, row to row, peg line to
# a row, spans across the part) and prints each drill diameter; its holes follow no row pattern that measure() knows. The
# [land.holes] table names, for each land row, in the order the maker's drawing prints them, what the row measures:
#   "drill <sel>"          every selected pad's drill is the row
#   "x <sel>"              the span of the selected centres along x (y for "y ...")
#   "x <sel> <sel>"        the distance along x between two selections, each standing on one line across x
#   "x pitch <sel>"        every step between neighbouring selected centres along x
# <sel> is comma-separated pad numbers, number ranges ("1-8", "9-12") and "hole" (the unnumbered, non-plated holes).
HOLE_FORMS = ("drill", "x", "y")


def holes(path):
    """[(number or "", x, y, drill)] of every pad with a drill, in file order (an oval drill: its larger size)."""
    out = []
    for pad in find_all(read(path), "pad"):
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        drill = next((c for c in pad if isinstance(c, list) and c and c[0] == "drill"), None)
        sizes = [float(v) for v in (drill or [])[1:] if re.fullmatch(r"\d*\.?\d+", str(v))]
        if at and len(at) >= 3 and sizes:
            out.append((pad[1] if len(pad) > 1 else "", float(at[1]), float(at[2]), max(sizes)))
    return out


def _hole_sel(hs, sel):
    """The holes a selector names, or a problem text."""
    got = []
    for item in sel.split(","):
        m = re.fullmatch(r"(\d+)-(\d+)", item)
        names = [str(n) for n in range(int(m[1]), int(m[2]) + 1)] if m else ["" if item == "hole" else item]
        for n in names:
            these = [h for h in hs if h[0] == n]
            if not these:
                return f"no {'unnumbered hole' if n == '' else 'pad ' + n}"
            got += these
    return got


def hole_value(hs, spec, tol=DEFAULT_TOL_MM):
    """(value in mm, None) that a [land.holes] spec measures on these holes, or (None, problem)."""
    words = str(spec).split()
    if not words or words[0] not in HOLE_FORMS or not 2 <= len(words) <= 3:
        return None, f'"{spec}": not "drill <sel>", "x|y <sel>", "x|y <sel> <sel>" or "x|y pitch <sel>"'
    if words[0] == "drill":
        sel = _hole_sel(hs, words[1]) if len(words) == 2 else "drill takes one selector"
        if isinstance(sel, str):
            return None, f'"{spec}": {sel}'
        drills = sorted({round(h[3], 4) for h in sel})
        return (drills[0], None) if len(drills) == 1 else (None, f'"{spec}": drills differ: {", ".join(f"{d:g}" for d in drills)}')
    i = 1 if words[0] == "x" else 2
    if words[1] == "pitch":
        sel = _hole_sel(hs, words[2]) if len(words) == 3 else "pitch takes one selector"
        if isinstance(sel, str):
            return None, f'"{spec}": {sel}'
        cs = sorted(h[i] for h in sel)
        steps = sorted({round(b - a, 4) for a, b in zip(cs, cs[1:])})
        if len(steps) != 1 or steps[-1] - steps[0] > tol:
            return None, f'"{spec}": steps not equal: {", ".join(f"{s:g}" for s in steps) or "one hole"}'
        return steps[0], None
    sels = [_hole_sel(hs, w) for w in words[1:]]
    bad = next((s for s in sels if isinstance(s, str)), None)
    if bad:
        return None, f'"{spec}": {bad}'
    if len(sels) == 1:
        cs = [h[i] for h in sels[0]]
        return (round(max(cs) - min(cs), 4), None) if len(cs) > 1 else (None, f'"{spec}": a span needs two holes')
    lines = []
    for w, s in zip(words[1:], sels):
        cs = [h[i] for h in s]
        if max(cs) - min(cs) > tol + _EPS:
            return None, f'"{spec}": {w} do not stand on one line across {words[0]}'
        lines.append(sum(cs) / len(cs))
    return round(abs(lines[1] - lines[0]), 4), None


def hole_map(data):
    """{row key: spec} of [land.holes], in the order written."""
    t = (data.get("land") or {}).get("holes")
    return dict(t) if isinstance(t, dict) else {}


def hole_table(folder, data):
    """[(row key, spec, datasheet text, ours or None, verdict, problem)] for every [land.holes] row: OK, DIFF, or
    UNCHECKED when the spec cannot be measured (problem says why)."""
    part, params = data.get("part") or {}, data.get("param") or {}
    fp = Path(folder) / part.get("kicad_footprint", "-")
    hs = holes(fp) if part.get("kicad_footprint") and fp.is_file() else []
    tol = float((data.get("land") or {}).get("tol", DEFAULT_TOL_MM))
    out = []
    for k, spec in hole_map(data).items():
        t = params.get(k)
        if not isinstance(t, dict) or not ("typ" in t or {"min", "max"} <= t.keys()):
            out.append((k, spec, "no value", None, UNCHECKED, f"[param.{k}] has no typ or min and max"))
            continue
        got, problem = hole_value(hs, spec, tol) if hs else (None, "no holes in the footprint")
        ok, want = _passes(t, got if got is not None else float("nan"), tol)
        out.append((k, spec, want, got, UNCHECKED if problem else "OK" if ok else DIFF, problem))
    return out


def hole_check(folder, data):
    """(state, findings) of a [land.holes] map: VERIFIED when every row matches the footprint and every hole's drill and its
    place along x and along y are named by some row; DIFF lists each difference; UNCHECKED names what cannot be measured or is
    left unnamed (a hole that no row places is a dimension the check cannot see)."""
    rows = hole_table(folder, data)
    bad = [f"{k}: {p}" for k, _, _, _, v, p in rows if v == UNCHECKED]
    if bad:
        return UNCHECKED, bad
    fp = Path(folder) / (data.get("part") or {}).get("kicad_footprint", "-")
    hs, named = holes(fp), {"drill": set(), "x": set(), "y": set()}
    for _, spec, *_ in rows:
        words = spec.split()
        for w in words[1:]:
            if w != "pitch":
                named[words[0]].update(id(h) for h in _hole_sel(hs, w))
    left = [f"{form}: {_ranges_of([h[0] or 'hole' for h in hs if id(h) not in ids])}" for form, ids in named.items()
            if any(id(h) not in ids for h in hs)]
    if left:
        return UNCHECKED, ["[land.holes] names no row for " + "; ".join(left)]
    diffs = [f"{k} ({spec}): datasheet {want}, footprint {got:g}" for k, spec, want, got, v, _ in rows if v == DIFF]
    return (DIFF, diffs) if diffs else (VERIFIED, [])


def hole_dims(hs, specs):
    """[(kind, (x0, y0), (x1, y1), label, side)] for footprint_image (as land_dims gives them): one dimension per [land.holes]
    spec, measured on these holes, between the hole centres the spec names (a drill across its hole, "12X Ø0.9"). DESIGN CHOICE,
    to sit where a connector drawing prints them: a y dimension on the left; an x dimension above the copper when its holes stand
    in the top third of the part (the pins' rows), else below it."""
    if not hs:
        return []
    ys = [h[2] for h in hs]
    third = min(ys) + (max(ys) - min(ys)) / 3
    out = []
    for spec in specs:
        value, problem = hole_value(hs, spec)
        if problem:
            continue
        words = spec.split()
        if words[0] == "drill":
            sel = _hole_sel(hs, words[1])
            h = min(sel, key=lambda h: (h[2], h[1]))
            side = "near" if h[2] <= third + _EPS else "far"
            out.append(("h", (h[1] - h[3] / 2, h[2]), (h[1] + h[3] / 2, h[2]), f"{len(sel)}X Ø{value:g}" if len(sel) > 2 else f"Ø{value:g}", side))
            continue
        kind, i = ("h", 1) if words[0] == "x" else ("v", 2)
        groups = [_hole_sel(hs, w) for w in words[1:] if w != "pitch"]
        every = [h for g in groups for h in g]
        side = "near" if kind == "v" or sum(h[2] for h in every) / len(every) <= third + _EPS else "far"
        # the end of an extension line: the hole of a group nearest the lane (top or bottom for x, left for y)
        pick = (lambda g: min(g, key=lambda h: h[1])) if kind == "v" else \
            (lambda g: min(g, key=lambda h: h[2])) if side == "near" else (lambda g: max(g, key=lambda h: h[2]))
        if words[1] == "pitch":
            g = sorted(groups[0], key=lambda h: (h[i], h[3 - i]))
            a, b = g[0], g[1]
        elif len(groups) == 1:
            a, b = min(groups[0], key=lambda h: h[i]), max(groups[0], key=lambda h: h[i])
        else:
            a, b = pick(groups[0]), pick(groups[1])
        out.append((kind, (a[1], a[2]), (b[1], b[2]), f"{value:g}", side))
    return out


def _ranges_of(names):
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return ", ".join(seen)


# ---------------------------------------------------------------- library build

LIB = "AgentEDA"  # the footprint library (and the 3D models); symbols are split into the AgentEDA_<Group> libraries
GROUPS = ("ICs", "MOSFETs", "Resistors", "Capacitors", "Inductors", "Connectors", "Diodes", "Misc")
_KEYWORDS = (  # first match wins; a category that matches nothing goes to Misc
    ("MOSFETs", ("mosfet", "fet")), ("Resistors", ("resistor", "shunt")), ("Capacitors", ("capacitor", "mlcc")),
    ("Inductors", ("inductor", "ferrite", "choke")), ("Connectors", ("connector", "header", "socket")),
    ("Diodes", ("diode", "tvs", "zener", "rectifier", "led")),
    ("ICs", ("amplifier", "controller", "driver", "microcontroller", "monitor", "stopper", "regulator", "converter",
             "adc", "dac", "reference", "sensor", "switch", "transceiver", "supervisor", "ic")))


def symlib(group):
    """The symbol library name of a group, e.g. AgentEDA_Resistors."""
    return f"{LIB}_{group}"


def known_group(category):
    """The library group a part's [part] category names, or None when it names none (misc_<kind> names Misc)."""
    text = str(category).lower().replace("-", "_")
    words = text.split("_")
    if words[0] == "misc":
        return "Misc"
    for group, keys in _KEYWORDS:
        if any(k in text if len(k) > 3 else k in words for k in keys):
            return group
    return "Misc" if "misc" in words else None


def group_of(category):
    """The library group of a part's category; Misc when it names none (eda.check rejects such a category)."""
    return known_group(category) or "Misc"
FIELDS = ("MPN", "Manufacturer", "Datasheet", "PartRev", "Lifecycle", "Footprint", "Role")
DROP = ("Manufacturer_Part_Number", "Manufacturer_Name")  # vendor fields MPN and Manufacturer replace


def _inductance_words(own):
    """Search aliases (6.8u 6.8uH ...) of a family variant that prints an inductance row `l`, else ''."""
    from . import ratings
    from .units import to_si
    row = own.get("param", {}).get("l", {})
    return ratings.keywords(to_si(row["typ"], row["unit"])[0], "H") if "typ" in row and row.get("unit", "").endswith("H") else ""


def _prop(name, value, hide=True):
    """A KiCad 10 symbol property node."""
    node = ["property", Q(name), Q(value), ["at", "0", "0", "0"], ["show_name", "no"], ["do_not_autoplace", "no"]]
    return node + ([["hide", "yes"]] if hide else []) + [["effects", ["font", ["size", "1.27", "1.27"]]]]


def set_props(sym, values):
    """Set properties on a symbol node in place: existing ones keep their placement, new ones are hidden."""
    sym[:] = [c for c in sym if not (isinstance(c, list) and c[:1] == ["property"] and c[1] in DROP)]
    have = {c[1]: c for c in sym if isinstance(c, list) and c[:1] == ["property"]}
    last = max((i for i, c in enumerate(sym) if isinstance(c, list) and c[:1] == ["property"]), default=len(sym) - 1)
    for name, value in values.items():
        if name in have:
            have[name][2] = Q(value)
        else:
            last += 1
            sym.insert(last, _prop(name, value))


def _prop_value(sym, name):
    hit = next((c for c in sym if isinstance(c, list) and c[:1] == ["property"] and c[1] == name), None)
    return hit[2] if hit else ""


def _set_ratings(sym, found, words, shown, orig=None):
    """The ratings fields (eda.ratings) on a symbol, a ratings line at the head of its Description, and its MPN and
    value aliases in its keywords, so the symbol chooser finds '10k 0603 1%'."""
    from . import ratings
    values = ratings.field_values(found)
    desc, keys = orig or (str(_prop_value(sym, "Description")), str(_prop_value(sym, "ki_keywords")))
    line = ratings.summary(found)
    if line:
        values["Description"] = f"{shown}: {line}. {desc}".strip() if desc else f"{shown}: {line}"
    keys = keys.split()
    compact = [t.replace(" ", "") for _, t, _, _ in found if " to " not in t and "," not in t and len(t) <= 12]
    compact += [t[1:] for t in compact if t.startswith("±")]
    extra = [w for w in words.split() + compact if w not in keys]
    if extra:
        values["ki_keywords"] = " ".join(dict.fromkeys(keys + extra))
    set_props(sym, values)


def _lifecycle(folder):
    """(PartRev, Lifecycle) of a part: the latest revision in its lifecycle.toml, ("", "") without one."""
    from .part import read_toml
    f = Path(folder) / "lifecycle.toml"
    revs = read_toml(f).get("rev", []) if f.exists() else []
    return (str(revs[-1]["n"]), revs[-1]["state"]) if revs else ("", "")


def pin_problems(folder, info, pins):
    """Symbol pin numbers, footprint pad numbers and [[pin]] numbers must be the same set."""
    want = {str(p["number"]) for p in pins}
    got = {"symbol": {n for n, _, _ in symbol_pins(folder / info["kicad_symbol"])},
           "footprint": footprint_pads(folder / info["kicad_footprint"])}
    return [f"{folder.name}: {k} numbers {sorted(v - want)} are not in [[pin]], [[pin]] numbers {sorted(want - v)} are "
            f"not in the {k}" for k, v in got.items() if v != want]


def _footprint_text(folder, info):
    """The .kicad_mod text with its 3D model pointed at AgentEDA.3dshapes (an embedded model is left alone)."""
    text = (folder / info["kicad_footprint"]).read_text(encoding="utf-8")
    step = info.get("step", "none")
    if step in ("none", "embedded"):
        return text
    path = f'"${{AGENTEDA_KICAD}}/{LIB}.3dshapes/{folder.name}.step"'
    if re.search(r'\(model "[^"]*"', text):
        return re.sub(r'\(model "[^"]*"', f"(model {path}", text, count=1)
    head = text.rstrip().rstrip(")").rstrip()
    return f"{head}\n  (model {path} (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))\n)\n"


def _standalone(base, value, name):
    """A copy of the series symbol under the orderable's name (units renamed to match), with no `extends`."""
    sym = copy.deepcopy(base)
    sym[1] = Q(name)
    for unit in sym:
        if isinstance(unit, list) and unit[:1] == ["symbol"] and str(unit[1]).startswith(value + "_"):
            unit[1] = Q(name + str(unit[1])[len(value):])
    return sym


def build(out=None, root=None):
    """Build the library into out (default out/kicad). Returns (problems, counts); writes nothing on a problem."""
    from . import ratings, series
    from .step import draw_text
    from .newpart import read_used
    from .part import ROOT, merge_variant, part_dirs, read_toml, variants_of
    from .units import eng
    root = Path(root) if root else ROOT
    out = Path(out) if out else root / "out" / "kicad"
    used, symbols, footprints, steps, problems, bare = read_used(root / "parts" / "series_used.toml"), [], {}, {}, [], []
    by_series = {}
    for pn, s in used.items():
        by_series.setdefault(s.split("/")[-1], []).append(pn)
    for folder in part_dirs(root):
        data = read_toml(folder / "component.toml")
        info, value = data["part"], folder.name
        found = pin_problems(folder, info, data.get("pin", []))
        problems += found
        if problems:
            continue  # keep collecting problems; nothing is written
        rev, state = _lifecycle(folder)
        base = next(c for c in read(folder / info["kicad_symbol"]) if isinstance(c, list) and c[:1] == ["symbol"])
        base[1] = Q(value)
        common = {"Manufacturer": info.get("manufacturer", ""), "Datasheet": info.get("datasheet_url", ""),
                  "PartRev": rev, "Lifecycle": state, "Footprint": f"{LIB}:{value}", "Role": ""}
        set_props(base, {"MPN": info.get("mpn", ""), **common})
        is_series = bool(info.get("series"))  # a series has no value of its own: only its orderables get symbols
        group = group_of(info.get("category", ""))
        if not is_series:
            symbols.append((group, base))
        package = " ".join(re.sub(r"[(),]", " ", info.get("package", "")).split())
        orig = (str(_prop_value(base, "Description")) or info.get("description", ""),
                " ".join(w for w in (str(_prop_value(base, "ki_keywords")), package) if w))
        if not is_series:
            _set_ratings(base, ratings.fields(folder), info.get("mpn", ""), value)
        derived = [(v, merge_variant(data, variants_of(folder), v)["part"].get("mpn", ""), v,
                    ratings.fields(folder, variant=v), _inductance_words(own)) for v, own in sorted(variants_of(folder).items())]
        for pn in sorted(by_series.get(value, [])):
            d = series.decode(pn, root)
            shown = eng(d.value, "ohm") if d.row is None else f"{d.row.capacitance} {d.row.dielectric}"
            alias = ratings.keywords(d.value, "ohm") if d.row is None else ratings.keywords(d.row.c, "F")
            derived.append((pn, pn, shown, ratings.fields(folder, d), alias))
        for name, mpn, shown, found, alias in derived:
            props = [c for c in base if isinstance(c, list) and c[:1] == ["property"]]
            if is_series:
                sym = _standalone(base, value, name)
            else:
                sym = ["symbol", Q(name), ["extends", Q(value)], *[list(p) for p in props]]
            set_props(sym, {"Value": shown, "MPN": mpn, **common})
            _set_ratings(sym, found, " ".join(w for w in (mpn, alias) if w), shown, orig)
            symbols.append((group, sym))
        footprints[value] = _footprint_text(folder, info)
        if (data.get("model") or {}).get("draw"):  # drawn here from the rows, so the export cannot lag behind them
            try:
                steps[value] = draw_text(folder, data)
                if info.get("step") in (None, "none"):
                    problems.append(f"{value}: [model] draw is set but step names no file")
            except (ValueError, KeyError) as e:
                problems.append(f"{value}: 3D model cannot be drawn: {e}")
        elif info.get("step", "none") not in ("none", "embedded"):
            steps[value] = folder / info["step"]
        elif info.get("step", "none") == "none":
            bare.append(value)
    if problems:
        return problems, {}
    if out.exists():
        shutil.rmtree(out)
    (out / f"{LIB}.pretty").mkdir(parents=True)
    (out / f"{LIB}.3dshapes").mkdir()
    per_lib = {}
    for group in GROUPS:  # every group gets a file, empty or not, so the installed library tables never change
        mine = [sym for g, sym in symbols if g == group]
        per_lib[group] = len(mine)
        lib = ["kicad_symbol_lib", ["version", "20251024"], ["generator", Q("agenteda")],
               ["generator_version", Q("10.0")], *mine]
        (out / f"{symlib(group)}.kicad_sym").write_text(dump(lib) + "\n", encoding="utf-8")
    for value, text in sorted(footprints.items()):
        (out / f"{LIB}.pretty" / f"{value}.kicad_mod").write_text(text, encoding="utf-8")
    for value, src in sorted(steps.items()):
        to = out / f"{LIB}.3dshapes" / f"{value}.step"
        if isinstance(src, str):
            to.write_text(src, encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(src, to)
    for kind, entries in (("sym", [(symlib(g), f"{symlib(g)}.kicad_sym") for g in GROUPS]), ("fp", [(LIB, f"{LIB}.pretty")])):
        rows = "".join(f'\t(lib (name "{n}") (type "KiCad") (uri "${{AGENTEDA_KICAD}}/{u}") (options "") '
                       f'(descr "AgentEDA parts library"))\n' for n, u in entries)
        (out / f"{kind}-lib-table").write_text(f"({kind}_lib_table\n\t(version 7)\n{rows})\n", encoding="utf-8")
    return [], {"symbols": len(symbols), "footprints": len(footprints), "3d models": len(steps), "libraries": per_lib, "no 3d model": bare}


VAR = "AGENTEDA_KICAD"
TABLES = {"sym-lib-table": ("sym_lib_table", [(symlib(g), f"${{{VAR}}}/{symlib(g)}.kicad_sym") for g in GROUPS]),
          "fp-lib-table": ("fp_lib_table", [(LIB, f"${{{VAR}}}/{LIB}.pretty")])}
# every entry this tool owns: AgentEDA (the footprints, and the symbols of an older install) and AgentEDA_<Group>
_ENTRY = re.compile(r'[ \t]*\(lib \(name "' + LIB + r'(?:_[A-Za-z]+)?"\)[^\n]*\n?')


def kicad_config_dir():
    """The user's KiCad 10 config directory that exists on this machine, else None."""
    home = Path.home()
    return next((d for d in (home / "Library/Preferences/kicad/10.0", home / ".config/kicad/10.0") if d.is_dir()), None)


def _table_with(text, header, entries):
    """Library table text with exactly this tool's entries (older AgentEDA entries replaced, others kept)."""
    text = _ENTRY.sub("", text) if text.strip() else f"({header}\n\t(version 7)\n)\n"
    end = text.rstrip().rfind(")")
    entry = "".join(f'\t(lib (name "{n}") (type "KiCad") (uri "{u}") (options "") (descr "AgentEDA parts library"))\n'
                    for n, u in entries)
    return text[:end].rstrip("\n") + "\n" + entry + text[end:].lstrip("\n")


def install(out=None, config=None, remove=False):
    """(exit code, lines): add AgentEDA to the user's KiCad config (both library tables and the path variable
    AGENTEDA_KICAD = the built directory); remove=True takes them out. Each file is backed up first
    (<name>.bak-<time>), and nothing is touched when the build or the config directory is missing."""
    import datetime
    import json
    from .part import ROOT
    out = (Path(out) if out else ROOT / "out" / "kicad").resolve()
    config = Path(config) if config else kicad_config_dir()
    lines = []
    if config is None or not Path(config).is_dir():
        return 1, ["FAIL: no KiCad 10 config directory found; pass --config <dir> (the one holding sym-lib-table)"]
    if not remove and not (all((out / f"{symlib(g)}.kicad_sym").is_file() for g in GROUPS)
                           and (out / f"{LIB}.pretty").is_dir()):
        return 1, [f"FAIL: {out} holds no built library; run `python -m eda.kicad build` first"]
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    common = config / "kicad_common.json"
    for name in (*TABLES, "kicad_common.json"):
        if (config / name).exists():
            shutil.copyfile(config / name, config / f"{name}.bak-{stamp}")
    for name, (header, entries) in TABLES.items():
        f = config / name
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        new = _ENTRY.sub("", text) if remove else _table_with(text, header, entries)
        if text.strip() or not remove:
            f.write_text(new, encoding="utf-8")
        lines.append(f"{name} | OK | {', '.join(n for n, _ in entries)} {'removed' if remove else 'added'}")
    data = json.loads(common.read_text(encoding="utf-8")) if common.exists() else {}
    variables = (data.setdefault("environment", {}).get("vars") or {})
    if remove:
        variables.pop(VAR, None)
    else:
        variables[VAR] = str(out)
    data["environment"]["vars"] = variables or None
    common.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    lines.append(f"kicad_common.json | OK | {VAR} " + ("removed" if remove else f"= {out}"))
    verb = "removed from" if remove else "installed in"
    return 0, lines + [f"PASS: {LIB} {verb} {config}; restart KiCad to load it (backups: *.bak-{stamp})"]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["install"], ["uninstall"]) and len(args) % 2 == 1:
        opts = dict(zip(args[1::2], args[2::2]))
        if set(opts) <= {"--out", "--config"}:
            rc, lines = install(opts.get("--out"), opts.get("--config"), remove=args[0] == "uninstall")
            print("\n".join(lines))
            return rc
    if args != ["build"]:
        print(__doc__)
        return 2
    problems, counts = build()
    for p in problems[:20]:
        print(p)
    if problems:
        print(f"FAIL: {len(problems)} problems (pin numbers that disagree, or a 3D model that cannot be drawn); nothing written")
        return 1
    libs, bare = counts.pop("libraries"), counts.pop("no 3d model")
    print("PASS: out/kicad/ " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    if bare:
        print(f"no 3D model: {', '.join(bare)}")
    print("symbols per library: " + ", ".join(f"{symlib(g)} {n}" for g, n in libs.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
