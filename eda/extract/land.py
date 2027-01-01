"""Land pattern dimensions from a package drawing's 'Land pattern example', for the [land] map of a part.

    python -m eda.extract.land <Value>
        Prints the land rows eda.intake would write, or why it cannot. Writes nothing.

Reads Texas Instruments drawings (DGK0008A and the like): two rows of leads, dimensions in mm in brackets, a count in
front of the repeated ones. The count says what a dimension is, so the footprint is never looked at and
eda.kicad.land_check stays an independent check:
  NX (a), NX (b)   one pad: the side shorter than the pitch lies along the row (pad_w), the other across it (pad_l)
  (N-2)X (p)       the pitch: N positions in two rows have N-2 steps
  (s)              the only plain dimension longer than a pad: centre to centre of the rows (row_span)
A drawing that prints more (an exposed pad, vias, leads on four sides) is measured: TI draws copper in one colour and openings in the solder
mask in another. The scale comes from the pads, every pad edge must stand where the printed numbers put it, and the exposed pad and its mask
opening take the one printed number that fits their drawn length. Anything left over (inches, an exposed pad that is no plain rectangle, a
drawing stored as a picture, two candidates) is a question.
The drawing may be in a second sheet of the part's [sources] table, such as the maker's own package document (eda.pkgdoc).
Other makers' footprints (ST, Microchip) print no counts: eda.extract.landdraw measures the drawn pads instead, and its
sizes are taken only for two or four rows with as many pads as the part has pins, on the one page naming the package.
"""

import re
import sys

from . import curves as C
from . import ds_index as D
from . import ink as I
from . import rows as R

CODE = re.compile(r"\b([A-Z]{1,4}\d{4}[A-Z])\b")
DIM = re.compile(r"^(?:(\d+)X\s*)?\((\d*\.\d+|\d)\s*\)$")
FIT = 0.02  # a drawn length against its printed number


def drawings(pdf):
    """[{page, printed, code, dims: [(count or None, value, word box)]}] of every land pattern example."""
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    printed, _ = D.printed_pages(pgs)
    out = []
    for pn, pg in enumerate(pgs, 1):
        lines = R.page_lines(pg)
        y = next((ln["ymid"] for ln in lines if re.search(r"LAND PATTERN EXAMPLE", ln["text"])), None)
        if y is None:
            continue
        codes = {c for ln in lines for c in CODE.findall(ln["text"])}
        dims = dims_above(lines, y)
        dims = millimetres(dims, [w for ln in lines if ln["ymid"] <= y for w in ln["words"]]) or dims
        out.append({"page": pn, "printed": printed.get(pn), "code": min(codes) if len(codes) == 1 else None, "dims": dims, "title_y": y})
    return out


def dims_above(lines, y):
    """[(count or None, value, word box)] of the dimensions printed above y: "NX (a)", "(a)", "( a)" with a sign between."""
    dims = []
    for ln in lines:
        if ln["ymid"] > y:
            break
        ws = sorted(ln["words"], key=lambda w: w[0])
        for i, w in enumerate(ws):
            text, box = w[4], w
            if text == "(" and i + 1 < len(ws) and ws[i + 1][0] - w[2] < 12:
                continue                               # '( 2.1)', with a square sign between
            if i and ws[i - 1][4] == "(" and w[0] - ws[i - 1][2] < 12:
                text = "(" + text
                if i > 1 and re.fullmatch(r"\d+X", ws[i - 2][4]) and ws[i - 1][0] - ws[i - 2][2] < 12:
                    text = ws[i - 2][4] + " " + text           # '4X ( 0.94)'
            if re.fullmatch(r"\d+X", text) and i + 1 < len(ws) and ws[i + 1][0] - w[2] < 8:
                continue
            if i and re.fullmatch(r"\d+X", ws[i - 1][4]) and w[0] - ws[i - 1][2] < 8:
                text = ws[i - 1][4] + " " + text
            if re.fullmatch(r"\(\d*\.\d+", w[4]) and i + 1 < len(ws) and ws[i + 1][4] == ")" and ws[i + 1][0] - w[2] < 8:
                text += ")"                            # '(.061 )'
            m = DIM.match(text)
            if m:
                dims.append((int(m[1]) if m[1] else None, float(m[2]), box))
    return dims


def millimetres(dims, words):
    """The dimensions of a drawing in inches with millimetres in brackets under them, '8X (.024)' over '[0.6]', in mm; [] for any other."""
    out = []
    for w in words:
        m = re.fullmatch(r"\[(\d*\.?\d+)\]", w[4])
        over = m and [d for d in dims if 0 < w[1] - d[2][1] < 1.5 * (w[3] - w[1]) and d[2][0] - 3 < (w[0] + w[2]) / 2 < d[2][2] + 3]
        if not over:
            continue                                       # '(R.002 )' over '[0.05]' is no dimension of a pad
        if len(over) != 1 or abs(float(m[1]) / 25.4 - over[0][1]) > 0.0011:
            return []                                      # the two readings of one dimension must agree
        out.append((over[0][0], float(m[1]), w))
    return out


def solve(dims, pins):
    """({quantity: (value, printed text)}, "") or ({}, why)."""
    counts = {c for c, _, _ in dims if c}
    n = max(counts, default=0)
    pad = sorted({v for c, v, _ in dims if c == n})
    pitch = {v for c, v, _ in dims if c == n - 2}
    rest = {v for c, v, _ in dims if c is None}
    if n < 4 or n % 2 or len(pad) != 2 or len(pitch) != 1 or counts - {n, n - 2}:
        return {}, "the drawing does not print two pad sides and one pitch by count"
    p = min(pitch)
    if not pad[0] < p < pad[1]:
        return {}, "which pad side lies along the row?"
    span = {v for v in rest if v > pad[1]}
    if len(span) != 1 or rest - span:
        return {}, "which plain dimension is the row span (or is there an exposed pad)?"
    s = min(span)
    return {("pad_count" if n == pins else "positions"): (n, f"{n}X on the pads"), "pad_w": (pad[0], f"{n}X ({pad[0]:g})"),
            "pad_l": (pad[1], f"{n}X ({pad[1]:g})"), "pitch": (p, f"{n - 2}X ({p:g})"), "row_span": (s, f"({s:g})")}, ""


def edges(strokes, stop):
    """{"copper" | "mask": (upright [(x, y0, y1)], level [(y, x0, x1)])} of the coloured lines above the drawing's title.

    Mask openings are green, copper is the other colour (blue in most drawings, red in a few), dashed or not."""
    out = {"copper": ([], []), "mask": ([], [])}
    for pts, _, _, colour in strokes:
        if colour == "black" or not colour.startswith("#"):
            continue
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        if max(r, g, b) - min(r, g, b) < 60:
            continue
        upright, level = out["mask" if g > max(r, b) else "copper"]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if max(y0, y1) >= stop:
                continue
            if abs(x0 - x1) < 0.05 and abs(y0 - y1) > 1:
                upright.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
            elif abs(y0 - y1) < 0.05 and abs(x0 - x1) > 1:
                level.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
    return out


def rectangle(lines, cx, cy, room):
    """((width, height) in points, "") of the outermost rectangle around (cx, cy) inside +/- room; (None, "") when nothing is drawn."""
    upright = [u for u in lines[0] if abs(u[0] - cx) < room[0] and max(abs(u[1] - cy), abs(u[2] - cy)) < room[1]]
    level = [v for v in lines[1] if max(abs(v[1] - cx), abs(v[2] - cx)) < room[0] and abs(v[0] - cy) < room[1]]
    if not upright and not level:
        return None, ""
    if not upright or not level:
        return None, "the exposed pad is not drawn closed"
    size = []
    for ends, others, mid in ((upright, level, cx), (level, upright, cy)):
        lo, hi = min(e[0] for e in ends), max(e[0] for e in ends)
        if abs((lo + hi) / 2 - mid) > 0.02 * (hi - lo) + 0.3:
            return None, "the exposed pad is not in the middle"
        size.append(hi - lo)
        for at in (lo, hi):                                # each outer edge runs along the whole side, not only along a tab
            side = [e for e in ends if abs(e[0] - at) < 0.4]
            whole = max(o[0] for o in others) - min(o[0] for o in others)
            if max(e[2] for e in side) - min(e[1] for e in side) < 0.8 * whole:
                return None, "the exposed pad is not a plain rectangle"
    return tuple(size), ""


def measure(dims, lines, pins):
    """({quantity: (value, printed text)}, "") or ({}, why): the numbers of a drawing that fit what it draws (edges())."""
    upright, level = lines["copper"]
    if not upright or not level:
        return {}, "the drawing is not stored as coloured lines, so its exposed pad cannot be measured"
    n = max((c for c, _, _ in dims if c), default=0)
    x0, x1 = min(u[0] for u in upright), max(u[0] for u in upright)
    y0, y1 = min(v[0] for v in level), max(v[0] for v in level)
    cx, cy, sides = (x0 + x1) / 2, (y0 + y1) / 2, {v for c, v, _ in dims if c == n}
    if n < 4 or n % 2:
        return {}, "the drawing does not print how many pads it has"
    fits = {}
    for four in (False, True):
        m = n // (4 if four else 2)
        if four and n % 4:
            continue
        for w in sides:
            for long in sides:
                for p in {v for c, v, _ in dims if c in (n, n - 2 * (2 if four else 1))}:
                    for s in {v for c, v, _ in dims if c is None}:
                        if not w < p or not s > long or len(sides) > 1 and w == long:
                            continue
                        k = (x1 - x0) / (s + long)
                        if four and abs((y1 - y0) / (s + long) - k) > FIT * k:
                            continue
                        tol = max(0.5, 0.01 * k)
                        near = lambda have, want: any(abs(h - want) < tol for h in have)  # noqa: E731
                        steps = [((i - (m - 1) / 2) * p + e * w / 2) * k for i in range(m) for e in (-1, 1)]
                        good = False
                        for sign in (-1, 1):
                            col = [v[0] for v in level if abs((v[1] + v[2]) / 2 - cx - sign * s / 2 * k) < long / 2 * k]
                            good |= all(near(col, cy + d) for d in steps)
                        good &= all(near([u[0] for u in upright], cx + a * (s + b * long) / 2 * k) for a in (-1, 1) for b in (-1, 1))
                        if good and four:
                            row = [u[0] for u in upright if abs((u[1] + u[2]) / 2 - cy + s / 2 * k) < long / 2 * k]
                            good = all(near(row, cx + d) for d in steps)
                        if good:
                            fits[(w, long, p, s, four)] = k
    if len(fits) != 1:
        return {}, f"{len(fits)} readings of the printed numbers fit the drawn pads"
    (w, long, p, s, four), k = next(iter(fits.items()))
    inner = (s - long) / 2 * k - 0.5
    room = (inner, inner if four else 1e9)
    got = {"pad_w": (w, f"{n}X ({w:g})"), "pad_l": (long, f"{n}X ({long:g})"), "pitch": (p, next((f"{c}X " for c, v, _ in dims if c in (n - 2, n - 4) and v == p), "") + f"({p:g})"), "row_span": (s, f"({s:g})")}
    ep, why = rectangle(lines["copper"], cx, cy, room)
    if why:
        return {}, why
    opening, why = rectangle(lines["mask"], cx, cy, room)
    if why:
        return {}, why.replace("exposed pad", "opening in the solder mask")
    if opening and not ep:
        return {}, "a solder mask opening without copper under it"
    used = {w, long, p, s}
    for what, size in (("ep", ep), ("ep_mask", opening)):
        for side, length in zip("wl", size or ()):
            hit = {v for _, v, _ in dims if abs(v * k - length) <= max(FIT * length, 0.5)}
            if len(hit) > 1:
                hit = {v for v in hit if abs(v * k - length) == min(abs(h * k - length) for h in hit)} if len(hit - used) != 1 else hit - used
            if len(hit) != 1:
                return {}, f"no single printed number is the {side == 'w' and 'width' or 'length'} of the {'exposed pad' if what == 'ep' else 'mask opening'}, " \
                           f"drawn {length / k:.2f} mm"
            v = min(hit)
            got[f"{what}_{side}"] = (v, f"({v:g})")
    if opening and got["ep_mask_w"] == got["ep_w"] and got["ep_mask_l"] == got["ep_l"]:
        del got["ep_mask_w"], got["ep_mask_l"]
    count = n + bool(ep)
    first = {"pad_count": (count, f"{n}X on the pads" + (" and the exposed pad" if ep else ""))} if count == pins else \
        {"positions": (n, f"{n}X on the pads")}
    return {**first, **got}, ""


NAMES = {"ep_w": "Exposed pad copper, along x", "ep_l": "Exposed pad copper, along y", "ep_mask_w": "Exposed pad solder mask opening, along x",
         "ep_mask_l": "Exposed pad solder mask opening, along y", "pad_count": "Land pattern pad count", "positions": "Land pattern pad positions",
         "pad_w": "Land pad width (side along the row)", "pad_l": "Land pad length (side across the row)",
         "pitch": "Land pad pitch", "pad_gap": "Land pad gap (edge to edge in a row)",
         "row_gap": "Land row gap (inner edges of opposite rows)", "row_outer": "Land row span (outer edges of opposite rows)",
         "row_span": "Land row span (centre to centre of opposite rows)"}


def propose(data, pdf, others=()):
    """(toml text to append, [new keys], [question]) for a part without a [land] map: from the datasheet, else from the one second sheet
    (others: paths) that gives all of it."""
    if data.get("land") or data["part"].get("kelvin"):
        return "", [], []
    got = from_sheet(data, str(pdf))
    if got[1]:
        return got
    more = {str(o): from_sheet(data, str(o), str(o).replace("\\", "/").rsplit("/", 1)[-1]) for o in others}
    whole = [g for g in more.values() if g[1]]
    if len(whole) == 1:
        return whole[0]
    for path, (_, _, ask) in more.items():
        got[2][0]["why"] += f"; {path.rsplit('/', 1)[-1]}: " + ("read, but another sheet gives a land pattern too" if len(whole) > 1 else ask[0]["why"])
    return got


def from_sheet(data, pdf, sheet=""):
    """propose() for one PDF; sheet: its file name when it is not the datasheet, for the cites."""
    ask = lambda why: ("", [], [{"about": "land", "page": "-", "table": "land pattern", "label": data["part"].get("package", ""),  # noqa: E731
                                 "printed": "-", "why": why}])
    found = drawings(pdf)
    package = data["part"].get("package", "")
    if not any(d["dims"] for d in found):
        d, why = drawn(pdf, package, len(data.get("pin", [])))
        if not d:
            return ask(why)
        got = {"pad_count": (d["count"], "pads counted on the drawing"), **{q: (v, f"{v:g}") for q, v in d["sizes"].items()}}
        return write(data, pdf, d, got, d["title"], "Footprint drawing", list(d["words"].values()), ask, sheet)
    mine = [d for d in found if d["code"] and d["code"] in package] or \
        [d for d in found if d["code"] and re.search(rf"\b{re.match('[A-Z]+', d['code'])[0]}\b", package)] or \
        (found if len(found) == 1 else [])
    if len(mine) != 1:
        return ask("which land pattern drawing is this package? " + ", ".join(f"{d['code']} (PDF p.{d['page']})" for d in found))
    d = mine[0]
    pins = len(data.get("pin", []))
    got, why = solve(d["dims"], pins)
    if not got or "pad_count" not in got:                  # an exposed pad may print nothing the counts can tell
        lines = edges(C.strokes(pdf, d["page"]), d["title_y"])
        seen, not_seen = measure(d["dims"], lines, pins)
        got, why = (seen, "") if seen else (got, why) if got and rectangle_free(lines, got) else ({}, not_seen if any(lines["copper"]) else why)
    if not got:
        return ask(f"PDF p.{d['page']}: {why}")
    return write(data, pdf, d, got, f"Example Board Layout {d['code'] or ''}, Land Pattern Example",
                 "Example board layout, land pattern example", [w for _, v, w in d["dims"] if any(v == g[0] for g in got.values())], ask, sheet)


def rectangle_free(lines, got):
    """True when nothing is drawn between two rows of pads: solve() may stand without measure()."""
    upright, level = lines["copper"]
    if not upright or not level:
        return True
    x0, x1 = min(u[0] for u in upright), max(u[0] for u in upright)
    k = (x1 - x0) / (got["row_span"][0] + got["pad_l"][0])
    room = (got["row_span"][0] - got["pad_l"][0]) / 2 * k - 0.5
    return not any(abs(u[0] - (x0 + x1) / 2) < room for u in upright)


def drawn(pdf, package, pins):
    """({page, printed, title, count, sizes, words}, "") of the footprint drawn as shapes for a package, or (None, why)."""
    from . import landdraw
    m = re.match(r"[A-Z]{3,}", package.upper())
    titles = landdraw.pages(pdf)
    if not titles:
        return None, "no land pattern example with printed dimensions was found"
    if not m or pins < 6:
        return None, "footprint drawings are on PDF p." + ", ".join(str(t[0]) for t in titles)
    mine = [t for t in titles if re.search(rf"\b{m[0]}(?![A-Z])", t[3].upper())]
    good, seen = [], []
    for page, printed, title, _ in mine:
        found, why = landdraw.read(pdf, page)
        fits = [f for f in found if f["count"] == pins and f["rows"] in (2, 4)]
        for f in found if not fits else ():                # one pin more than pads in rows: the rectangle in the middle is its pad
            if f["count"] + 1 == pins and f["rows"] in (2, 4) and f.get("ep"):
                fits.append({**f, "count": pins, "sizes": {**f["sizes"], **{q: v for q, (v, _) in f["ep"].items()}},
                             "words": {**f["words"], **{q: w for q, (_, w) in f["ep"].items()}}})
        if len(fits) == 1:
            good.append(dict(fits[0], page=page, printed=printed, title=title))
        seen.append(f"PDF p.{page}: " + (why or "; ".join(f"{f['count']} pads, " + ", ".join(
            f"{q} {v:g}" for q, v in f["sizes"].items()) for f in found)))
    if len(good) == 1:
        return good[0], ""
    return None, f"{len(good)} drawings fit this package and its {pins} pins. " + ("; ".join(seen)[:300] or
                                                                                   "None of the footprint pages names it")


def write(data, pdf, d, got, title, conditions, words, ask, sheet=""):
    """propose()'s answer for the quantities got from drawing d, when the page image shows every number."""
    from ..intake import ORIGIN, toml_table
    row = [{"page": d["page"], "why": [], "boxes": {"typ": words}}]
    I.confirm(pdf, row)
    # an arrow that ends beside a number adds a dot to its image: '1..35', '.22.60'; digits and point must still agree
    why = [w for w in row[0]["why"] if not (m := re.search(r"reads '([^']*)' where the text says '([^']*)'", w))
           or re.sub(r"\.+", ".", m[1]).strip(".") != m[2]]
    if why:
        return ask(f"PDF p.{d['page']}: {why[0]}")
    page = (f"p.{d['printed']}" if d["printed"] else f"PDF p.{d['page']}") + (f" ({sheet})" if sheet else "")
    taken, out, land = set(data.get("param") or {}), "", {}
    for q, (v, shown) in got.items():
        key = "land_" + q
        if key in taken:
            return ask(f"[param.{key}] exists but no [land] map names it")
        if not q.startswith("ep_mask"):                    # eda.libdraw reads those two by their key
            land[q] = key
        out += "\n" + toml_table(f"param.{key}", {
            "name": NAMES[q], "kind": "mechanical", "scope": "na", "typ": v, "unit": "" if q in ("pad_count", "positions") else "mm",
            "conditions": conditions,
            "cite": f"DS {page}, {title}, {shown}".replace("  ", " ").replace(" ,", ","),
            "origin": ORIGIN})
    return out + "\n" + toml_table("land", land), ["land_" + q for q in got], []


def main(argv=None):
    from ..part import ROOT, find, read_toml
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    data = read_toml(find(args[0])[0] / "component.toml")
    others = [f for n in data.get("sources", {}) if (f := ROOT / "docs/datasheets" / n).is_file()]
    text, keys, ask = propose(dict(data, land=None, param={}), str(ROOT / data["part"]["datasheet_file"]), others)
    print(text.strip() or "; ".join(q["why"] for q in ask))
    print(f"{len(keys)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
