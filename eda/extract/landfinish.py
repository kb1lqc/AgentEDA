"""The finish of a land pattern from a Texas Instruments package drawing: pad corner radius, solder mask clearance and stencil.

    python -m eda.extract.landfinish <Value>
        Prints the rows eda.intake would write for the part, or why it cannot. Writes nothing.

eda.extract.land reads the copper of the 'Land pattern example'. The same drawing, and the 'Example stencil design' page after it,
print what a footprint needs beyond the copper. Each number is taken only when the drawing shows it at the drawing's own scale
(fixed by the pads eda.extract.land read), so every value has two readings, the printed text and the geometry:
  (R0.05) TYP              land_pad_radius: the corner radius of the lead pads, measured on their outlines; land_ep_radius when the
                           exposed pad is drawn with the same radius
  0.07 MAX ALL AROUND      land_mask_clear: the solder mask opening beyond the copper of a non solder mask defined pad (the detail TI
                           marks PREFERRED), under the drawing; a maximum (MAX) or a minimum (MIN), as printed
  4X (0.94), 2X (0.57)     land_paste_ep_n, land_paste_ep_w, land_paste_ep_l, land_paste_ep_x, land_paste_ep_y: the paste apertures over the
                           exposed pad (count, size, centre from the pad's centre), measured as the rectangles drawn in the paste colour
                           inside the pad's outline; the printed coverage ("80% PRINTED COVERAGE BY AREA") must agree with them;
                           land_paste_ep_radius when the apertures are drawn with the stencil page's (R..) TYP
The rows are read by their keys (eda.libdraw draws them, eda.kicad.land_check checks them); they need no [land] map entry.
Anything the drawing does not settle (a radius drawn on no pad, apertures that are not a grid, a coverage that does not agree) is a
question, never a guess.
"""

import re
import sys

from . import curves as C
from . import ds_index as D
from . import ink as I
from . import land as L
from . import rows as R

FIT = 0.01          # mm: a radius or an aperture measured at the drawing's scale against its printed number
SAME = 0.6          # points: two drawn edges at one place
STENCIL = re.compile(r"SOLDER PASTE EXAMPLE")
RADIUS = re.compile(r"^\(R(\d*\.\d+)\)$")
NAMES = {"pad_radius": "Land pad corner radius (lead pads)", "ep_radius": "Exposed pad corner radius",
         "mask_clear": "Solder mask opening beyond the pad copper, all around",
         "paste_ep_n": "Exposed pad paste apertures", "paste_ep_w": "Exposed pad paste aperture, along x",
         "paste_ep_l": "Exposed pad paste aperture, along y", "paste_ep_x": "Exposed pad paste aperture centre from the pad centre, along x",
         "paste_ep_y": "Exposed pad paste aperture centre from the pad centre, along y",
         "paste_ep_radius": "Exposed pad paste aperture corner radius"}
KEYS = tuple("land_" + q for q in NAMES)


def pages(pdf):
    """(bbox pages, {pdf page: printed page})."""
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    return pgs, D.printed_pages(pgs)[0]


def coloured(strokes, stop):
    """{colour: (upright [(x, y0, y1)], level [(y, x0, x1)])} of the saturated lines above y = stop."""
    out = {}
    for pts, _, _, colour in strokes:
        if not colour.startswith("#"):
            continue
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        if max(r, g, b) - min(r, g, b) < 60:
            continue
        upright, level = out.setdefault(colour, ([], []))
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if max(y0, y1) >= stop:
                continue
            if abs(x0 - x1) < 0.05 and abs(y0 - y1) > 1:
                upright.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
            elif abs(y0 - y1) < 0.05 and abs(x0 - x1) > 1:
                level.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
    return out


def frame(upright, level, got):
    """(k points per mm, cx, cy) of a drawing whose outermost edges are the lead pads' outer ends."""
    x0, x1 = min(u[0] for u in upright), max(u[0] for u in upright)
    y0, y1 = min(v[0] for v in level), max(v[0] for v in level)
    return (x1 - x0) / (got["row_span"][0] + got["pad_l"][0]), (x0 + x1) / 2, (y0 + y1) / 2


def corner(edges, at, span, k, whole=False):
    """The corner radius in mm of the pads whose straight edges lie at x = at (uprights): span is the side's full length in mm.
    whole: one pad, whose edge may be drawn in pieces (its straight length is from the first piece to the last).
    None when no edge stands there or the edges do not agree."""
    here = [u for u in edges if abs(u[0] - at) < SAME]
    if whole and here:
        here = [(at, min(u[1] for u in here), max(u[2] for u in here))]
    rs = [(span * k - (u[2] - u[1])) / 2 / k for u in here]
    if not rs or max(rs) - min(rs) > FIT:
        return None
    return sum(rs) / len(rs)


def clusters(values):
    """Sorted places of edges, nearer than SAME merged."""
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] < SAME:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def radius(d, got, lines, k, cx, cy):
    """({quantity: (value, shown, word box)}, [why]): the printed (R..) TYP and the pads drawn with it. In inches, "(R.002 ) TYP" with
    "[0.05]" under it gives the millimetres."""
    printed = []
    for j, ln in enumerate(d["lines"]):
        if ln["ymid"] > d["title_y"]:
            break
        ws = sorted(ln["words"], key=lambda w: w[0])
        for i, w in enumerate(ws):
            text = w[4] + (")" if i + 1 < len(ws) and ws[i + 1][4] == ")" and not w[4].endswith(")") else "")
            m = RADIUS.match(text)
            if not m:
                continue
            typ = "TYP" in [x[4] for x in ws[i + 1:i + 3]]
            shown, box, value = f"({text[1:-1]}){' TYP' if typ else ''}", w, float(m[1])
            if d.get("inch"):
                mm = [u for u in d["lines"][j + 1]["words"] if re.fullmatch(r"\[\d*\.?\d+\]", u[4])
                      and u[0] < w[2] + 20 and w[0] - 20 < u[2]] if j + 1 < len(d["lines"]) else []
                if not mm or abs(float(mm[0][4][1:-1]) - value * 25.4) > 0.03:
                    return {}, [f"{shown} is in inches and no millimetre value stands under it"]
                shown, box, value = f"{shown} {mm[0][4]}", mm[0], float(mm[0][4][1:-1])
            printed.append((value, box, shown))
    if not printed:
        return {}, []
    if len({v for v, _, _ in printed}) > 1:
        return {}, ["the drawing prints two corner radii: which pads has each?"]
    value, box, shown = printed[0]
    upright, _ = lines
    x0 = min(u[0] for u in upright)
    lead = corner(upright, x0, got["pad_w"][0], k)          # the outer ends of the left column
    if lead is None or abs(lead - value) > FIT:
        return {}, [f"{shown} is printed but the lead pads are drawn with {'no radius that can be measured' if lead is None else f'a {lead:.3f} mm radius'}"]
    out, why = {"pad_radius": (value, shown, box)}, []
    if "ep_w" in got:
        ep = corner([u for u in upright if abs((u[1] + u[2]) / 2 - cy) < got["ep_l"][0] * k / 2], cx - got["ep_w"][0] * k / 2,
                    got["ep_l"][0], k, whole=True)
        if ep is not None and abs(ep - value) <= FIT:
            out["ep_radius"] = (value, shown, box)
        elif ep is not None and ep > FIT:
            why.append(f"the exposed pad's corners measure {ep:.3f} mm, which is not {shown}: what are they?")
    return out, why


def mask(d, inch=False):
    """({"mask_clear": (value, shown, word box, "max" | "min")}, why) from the solder mask details under the drawing."""
    below = [ln for ln in d["lines"] if d["title_y"] < ln["ymid"] < d["title_y"] + 220]
    values, label = [], None
    for ln in below:
        ws = sorted(ln["words"], key=lambda w: w[0])
        for i, w in enumerate(ws):
            if re.fullmatch(r"\d*\.\d+", w[4]) and i + 1 < len(ws) and ws[i + 1][4] in ("MAX", "MIN"):
                mm = [u for ln2 in below for u in ln2["words"] if (m := re.fullmatch(r"\[(\d*\.?\d+)\]", u[4]))
                      and 0 < u[1] - w[1] < 2.5 * (w[3] - w[1]) and u[0] < ws[i + 1][2] and w[0] < u[2]]
                if inch and not mm:
                    return {}, f"{w[4]} {ws[i + 1][4]} is in inches and no millimetre value stands under it"
                if mm and abs(float(w[4]) * 25.4 - float(mm[0][4][1:-1])) > 0.0011 * 25.4:
                    return {}, f"{w[4]} {ws[i + 1][4]} and the {mm[0][4]} under it are not one length"
                shown = f"{w[4]} {ws[i + 1][4]}" + (f" {mm[0][4]}" if mm else "")
                values.append((float(mm[0][4][1:-1]) if mm else float(w[4]), mm[0] if mm else w, shown, ws[i + 1][4].lower()))
        if re.search(r"NON[- ]SOLDER MASK", ln["text"]):
            label = [w for w in ws if w[4].startswith("NON")][0]
    if not values:
        return {}, ""
    if label is None:
        return {}, "solder mask clearances are printed, but which is the non solder mask defined one?"
    mid = (label[0] + label[2]) / 2
    best = min(values, key=lambda v: abs((v[1][0] + v[1][2]) / 2 - mid))
    if sum(abs((v[1][0] + v[1][2]) / 2 - mid) < 1.5 * abs((best[1][0] + best[1][2]) / 2 - mid) + 20 for v in values) > 1:
        return {}, "two solder mask clearances stand as near the non solder mask defined detail"
    return {"mask_clear": best}, ""


def stencil(pdf, d, got, pgs):
    """({quantity: (value, shown, word box)}, page, why, coverage) of the paste apertures over the exposed pad."""
    found = [s for s in drawings(pdf, pgs, STENCIL) if s["code"] == d["code"]]
    if "ep_w" not in got or not found:
        return {}, None, "", None
    if len(found) > 1:
        return {}, None, f"{len(found)} stencil drawings of {d['code']}: which one?", None
    s = found[0]
    text = " ".join(ln["text"] for ln in s["lines"])
    cover = re.search(r"(\d+(?:\.\d+)?)\s*% PRINTED (?:SOLDER )?COVERAGE", text)
    by = coloured(C.strokes(pdf, s["page"]), s["title_y"])
    allu = [u for up, _ in by.values() for u in up]
    allv = [v for _, lv in by.values() for v in lv]
    if not allu or not allv:
        return {}, s, f"PDF p.{s['page']}: the stencil is not stored as coloured lines", None
    k, cx, cy = frame(allu, allv, got)
    ew, el = got["ep_w"][0] * k / 2, got["ep_l"][0] * k / 2
    inside = lambda x, y: abs(x - cx) <= ew + SAME and abs(y - cy) <= el + SAME  # noqa: E731
    outline = [c for c, (up, _) in by.items() if any(abs(abs(u[0] - cx) - ew) < SAME and u[2] - u[1] > el for u in up)]
    paste = [c for c in by if c not in outline]
    if len(outline) != 1 or len(paste) != 1:
        return {}, s, f"PDF p.{s['page']}: the apertures are not drawn in a colour of their own", None
    up, lv = by[paste[0]]
    xs = clusters(u[0] for u in up if inside(u[0], (u[1] + u[2]) / 2))
    ys = clusters(v[0] for v in lv if inside((v[1] + v[2]) / 2, v[0]))
    if not xs or len(xs) % 2 or len(ys) % 2:
        return {}, s, f"PDF p.{s['page']}: the apertures over the exposed pad are not a grid of rectangles", None
    cols, rows = list(zip(xs[::2], xs[1::2])), list(zip(ys[::2], ys[1::2]))
    widths, heights = {round((b - a) / k, 3) for a, b in cols}, {round((b - a) / k, 3) for a, b in rows}
    if max(widths) - min(widths) > FIT or max(heights) - min(heights) > FIT:
        return {}, s, f"PDF p.{s['page']}: the apertures over the exposed pad are not all one size", None
    n, w, h = len(cols) * len(rows), sum(widths) / len(widths), sum(heights) / len(heights)
    offx = {round(abs((a + b) / 2 - cx) / k, 3) for a, b in cols}
    offy = {round(abs((a + b) / 2 - cy) / k, 3) for a, b in rows}
    if max(offx) - min(offx) > FIT or max(offy) - min(offy) > FIT:
        return {}, s, f"PDF p.{s['page']}: the apertures stand at more than one distance from the pad's centre", None
    pads = {v for c, v, _ in s["dims"] if c == max(c2 or 0 for c2, _, _ in s["dims"])}
    size = [(c, v, b) for c, v, b in s["dims"] if c == n and v not in pads and abs(v - w) <= FIT]
    if not size or abs(w - h) > FIT:
        return {}, s, f"PDF p.{s['page']}: no printed {n}X dimension is the {w:.2f} x {h:.2f} mm aperture", None
    out = {"paste_ep_n": (n, f"{n}X multiplier", size[0][2]),
           "paste_ep_w": (size[0][1], f"{n}X ({size[0][1]:g})", size[0][2]), "paste_ep_l": (size[0][1], f"{n}X ({size[0][1]:g})", size[0][2])}
    ox, oy = sum(offx) / len(offx), sum(offy) / len(offy)
    if n > 1:
        for q, o in (("paste_ep_x", ox), ("paste_ep_y", oy)):
            # a distance along x is printed above or below the pad, one along y beside it
            hit = [(c, v, b) for c, v, b in s["dims"] if c in (None, 2) and abs(v - o) <= FIT
                   and (abs((b[1] + b[3]) / 2 - cy) > abs((b[0] + b[2]) / 2 - cx)) == (q == "paste_ep_x")]
            if not hit:
                return {}, s, f"PDF p.{s['page']}: no printed number is the apertures' {o:.2f} mm from the pad's centre", None
            c, v, b = hit[0]
            out[q] = (v, f"{c}X ({v:g})" if c else f"({v:g})", b)
    r = corner(up, cols[0][0], h, k)                         # the left edge of the first column of apertures
    printed = [(float(m[1]), w) for ln in s["lines"] if ln["ymid"] < s["title_y"] for w in ln["words"] if (m := RADIUS.match(w[4]))]
    if r is not None and r > FIT:
        hit = [(v, w) for v, w in printed if abs(v - r) <= FIT]
        if not hit:
            return {}, s, f"PDF p.{s['page']}: the apertures are drawn with a {r:.3f} mm corner radius that no printed number gives", None
        out["paste_ep_radius"] = (hit[0][0], f"(R{hit[0][1][4][2:-1]}) TYP", hit[0][1])
    share = n * out["paste_ep_w"][0] * out["paste_ep_l"][0] / (got["ep_w"][0] * got["ep_l"][0]) * 100
    if cover and abs(share - float(cover[1])) > 1.0:
        return {}, s, f"PDF p.{s['page']}: the apertures cover {share:.1f} % of the pad, the page prints {cover[1]} %", None
    return out, s, "", cover and cover[1]


def drawings(pdf, pgs, title):
    """[{page, code, dims, title_y, lines}] of every drawing titled so, with eda.extract.land's reading of its dimensions."""
    out = []
    for pn, pg in enumerate(pgs, 1):
        lines = R.page_lines(pg)
        y = next((ln["ymid"] for ln in lines if title.search(ln["text"])), None)
        if y is None:
            continue
        codes = {c for ln in lines for c in L.CODE.findall(ln["text"])}
        dims = L.dims_above(lines, y)
        mm = L.millimetres(dims, [w for ln in lines if ln["ymid"] <= y for w in ln["words"]])
        out.append({"page": pn, "code": min(codes) if len(codes) == 1 else None, "title_y": y, "lines": lines,
                    "dims": mm or dims, "inch": bool(mm)})
    return out


def read(data, pdf):
    """({quantity: (value, shown, box, page, where, extra)}, [why]) for one sheet; {} and [] when it has no TI land drawing."""
    pgs, printed = pages(pdf)
    found = drawings(pdf, pgs, re.compile(r"LAND PATTERN EXAMPLE"))
    package = data["part"].get("package", "")
    mine = [d for d in found if d["code"] and d["code"] in package] or (found if len(found) == 1 else [])
    if len(mine) != 1 or not mine[0]["dims"]:
        return {}, []
    d = mine[0]
    page = lambda p: f"p.{printed[p]}" if printed.get(p) else f"PDF p.{p}"  # noqa: E731
    title = f"Example Board Layout {d['code']}"
    out, asks = {}, []
    m, why = mask(d, d.get("inch", False))                  # text read twice (PDF text, page image): no geometry needed
    asks += [f"PDF p.{d['page']}: {why}"] if why else []
    for q, (v, box, shown, side) in m.items():
        out[q] = (v, shown, box, d["page"], f"{page(d['page'])}, {title}, Solder Mask Details",
                  {"side": side, "conditions": "Non solder mask defined (preferred), all around"})
    pins = len(data.get("pin", []))
    got, _ = L.solve(d["dims"], pins)
    lines = L.edges(C.strokes(pdf, d["page"]), d["title_y"])
    if not got or "pad_count" not in got:
        seen, _ = L.measure(d["dims"], lines, pins)
        got = seen or got
    if not got or not lines["copper"][0] or not lines["copper"][1]:
        if any(RADIUS.match(w[4] + ")") or RADIUS.match(w[4]) for ln in d["lines"] if ln["ymid"] < d["title_y"] for w in ln["words"]):
            asks.append(f"PDF p.{d['page']}: a corner radius is printed, but the pads are not drawn so that it can be measured")
        return out, asks
    k, cx, cy = frame(*lines["copper"], got)
    r, why = radius(d, got, lines["copper"], k, cx, cy)
    asks += [f"PDF p.{d['page']}: {w}" for w in why]
    for q, (v, shown, box) in r.items():
        out[q] = (v, shown, box, d["page"], f"{page(d['page'])}, {title}, Land Pattern Example",
                  {"conditions": "Example board layout, land pattern example, " + ("exposed pad" if q == "ep_radius" else "lead pads")})
    st, s, why, cover = stencil(pdf, d, got, pgs)
    asks += [why] if why else []
    for q, (v, shown, box) in st.items():
        note = f"Example stencil design, exposed pad{f', {cover}% printed coverage by area' if cover else ''}"
        out[q] = (v, shown, box, s["page"], f"{page(s['page'])}, Example Stencil Design {d['code']}, Solder Paste Example", {"conditions": note})
    return out, asks


def propose(data, pdf, others=()):
    """(toml text to append, [new keys], [question]): the finish rows the part does not have yet, from the first sheet with a TI land drawing."""
    from ..intake import ORIGIN, toml_table
    question = lambda why: {"about": "land", "page": "-", "table": "land pattern finish", "label": data["part"].get("package", ""),  # noqa: E731
                            "printed": "-", "why": why}
    have = set(data.get("param") or {})
    if have >= set(KEYS):
        return "", [], []
    for i, sheet in enumerate([pdf, *others]):
        got, asks = read(data, str(sheet))
        if got or asks:
            break
    else:
        return "", [], []
    rows = {q: {"page": p, "why": [], "boxes": {"typ": [box]}} for q, (_, _, box, p, _, _) in got.items()}
    I.confirm(str(sheet), list(rows.values()))
    for q, r in rows.items():                               # a number the page image does not show is a question, the others stand
        if r["why"]:
            asks.append(f"{q}: {r['why'][0]}")
            del got[q]
    asks = [question(w) for w in asks]
    name = "" if i == 0 else f" ({str(sheet).replace(chr(92), '/').rsplit('/', 1)[-1]})"
    out, keys = "", []
    for q, (v, shown, _, _, where, extra) in got.items():
        key = "land_" + q
        if key in have:
            continue
        row = {"name": NAMES[q], "kind": "mechanical", "scope": "na"}
        row[extra.get("side", "typ")] = v
        where = where.replace(",", name + ",", 1) if name else where
        row.update({"unit": "" if q == "paste_ep_n" else "mm", "conditions": extra["conditions"], "cite": f"DS {where}, {shown}", "origin": ORIGIN})
        out += "\n" + toml_table(f"param.{key}", row)
        keys.append(key)
    return out, keys, asks


def main(argv=None):
    from ..part import ROOT, find, read_toml
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    data = read_toml(find(args[0])[0] / "component.toml")
    others = [f for n in data.get("sources", {}) if (f := ROOT / "docs/datasheets" / n).is_file()]
    text, keys, ask = propose(dict(data, param={}), str(ROOT / data["part"]["datasheet_file"]), others)
    print(text.strip() or ("" if ask else "no TI land drawing"))
    for q in ask:
        print("QUESTION:", q["why"])
    print(f"{len(keys)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
