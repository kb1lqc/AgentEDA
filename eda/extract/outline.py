"""Body and lead dimensions from a datasheet's package outline: what the 3D model of a part is checked against and drawn from.

    python -m eda.extract.outline <Value>
        Prints the rows eda.intake would write and what it cannot settle. Writes nothing.

Two kinds of outline are read, for packages with bent leads (gullwing) and flat no-lead packages (qfn):
  drawing   Texas Instruments 'PACKAGE OUTLINE' pages. The way a number is printed says what it is: 'MAX' the height (it must equal
            the height in the title; a range whose upper number is that height does as well), the largest 'TYP' pair the span over the leads, 'NOTE 3' the body along the lead rows,
            'NOTE 4' across them, 'NX' in front of a pair one side of a lead.
  table     a table with the letters of the JEDEC outlines (A, A1, D, D1, E, E1, b, c, L, D2, E2) and columns min, typ or nom, max.
A quantity with more than one candidate is left out, never chosen; what a 3D model still needs becomes one question. Every number written
stands in the PDF text and on the page image (eda.extract.ink). Nothing is taken from the footprint but which way round it lies.
"""

import re
import sys

from . import ds_index as D
from . import ink as I
from . import land as L
from . import rows as R

NUM = re.compile(r"^\d*\.?\d+$")
NAMES = {"lead_span": "Overall width across the leads", "span_l": "Overall length across the leads", "body_l": "Body length, along the lead rows",
         "body_w": "Body width, across the lead rows", "height": "Height", "lead_w": "Lead width", "lead_l": "Lead length", "foot_l": "Lead foot length",
         "stand_off": "Gap under the body", "lead_t": "Lead thickness", "ep_w": "Exposed pad width", "ep_l": "Exposed pad length",
         "width": "Body width", "length": "Body length"}
SYMBOLS = ("A", "A1", "D", "D1", "D2", "E", "E1", "E2", "b", "c", "L")


def _mid(w):
    return (w[0] + w[2]) / 2, (w[1] + w[3]) / 2


def sizes(words):
    """[{lo, hi, count, tags, x, y, words}] of a drawing in mm: '5.05 over 4.75', '0.7 MAX' (lo None), '2.1 +/-0.1', '[5.80-6.19]'."""
    out, used = [], set()
    inches = any(re.fullmatch(r"\[\d*\.\d+-\d*\.\d+\]", w[4]) for w in words)
    if inches:                                             # inches first, millimetres in brackets under them
        for w in words:
            m = re.fullmatch(r"\[(\d*\.\d+)(?:-(\d*\.\d+))?\]", w[4])
            if m:
                out.append({"lo": float(m[1]), "hi": float(m[2] or m[1]), "words": [w]})
    else:
        nums = [w for w in words if NUM.match(w[4]) and not any(     # '0.1 C' is a flatness or position tolerance
            o[4] == "C" and 0 <= o[0] - w[2] < 12 and abs(_mid(o)[1] - _mid(w)[1]) < 3 for o in words)]
        near = []
        for a in nums:
            for b in nums:
                (ax, ay), (bx, by), high = _mid(a), _mid(b), a[3] - a[1]
                if a is not b and 0.5 * high < by - ay < min(1.3 * high, 12) and min(abs(ax - bx), abs(a[0] - b[0])) < 3 and float(a[4]) > float(b[4]):
                    near.append((by - ay + min(abs(ax - bx), abs(a[0] - b[0])), a, b))
        for _, a, b in sorted(near, key=lambda n: n[0]):
            if a not in used and b not in used:
                used |= {a, b}
                out.append({"lo": float(b[4]), "hi": float(a[4]), "words": [a, b]})
        for a in nums:
            b = next((b for b in nums if b not in used and 0 < b[0] - a[2] < 12 and abs(_mid(a)[1] - _mid(b)[1]) < 1.5 and float(b[4]) <= 0.2), None)
            if a not in used and b and float(a[4]) > float(b[4]):
                used |= {a, b}
                v, d = float(a[4]), float(b[4])
                out.append({"lo": round(v - d, 6), "hi": round(v + d, 6), "words": [a, b], "pm": True})
        out += [{"lo": float(a[4]), "hi": float(a[4]), "words": [a]} for a in nums if a not in used]
    for s in out:
        x0, x1 = min(w[0] for w in s["words"]), max(w[2] for w in s["words"])
        y0, y1 = min(w[1] for w in s["words"]), max(w[3] for w in s["words"])
        high = s["words"][0][3] - s["words"][0][1]
        top = y0 - 0.9 * high if inches else y0
        s.update(x=(x0 + x1) / 2, y=(y0 + y1) / 2, count=None, tags=set())
        for w in words:
            cx, cy = _mid(w)
            beside, under = top - 1 < cy < y1 + 1, y1 - 2 < cy < y1 + 1.4 * high and x0 - 15 < cx < x1 + 15
            if w[4] in ("TYP", "MAX") and (beside and 0 <= w[0] - x1 < 14 or beside and inches and x0 < w[0] < x1 + 25 or under and w[4] == "MAX"):
                s["tags"].add(w[4])
            m = re.fullmatch(r"(\d+)X", w[4])
            if m and beside and (0 <= x0 - w[2] < 9 or inches and cy < y0 and -9 < x0 - w[2] < 9):
                s["count"] = int(m[1])
            if w[4] == "NOTE" and under:
                n = next((o[4] for o in words if 0 < o[0] - w[2] < 8 and abs(_mid(o)[1] - cy) < 2), "")
                s["tags"].add(f"NOTE {n}")
        if "MAX" in s["tags"] and s["lo"] == s["hi"]:
            s["lo"] = None
    return out


def one(found):
    return found[0] if len(found) == 1 else None


def from_drawing(ss, shape, ep, title_height):
    """{quantity: size} that a drawing names without doubt."""
    got = {"height": one([s for s in ss if "MAX" in s["tags"] and s["lo"] is None and s["hi"] == title_height])}
    pairs = [s for s in ss if s["lo"] is not None and s["lo"] < s["hi"]]
    if not got["height"]:                                  # flat packages print it as a range: '0.8 over 0.7' under a title of 0.8 mm max height
        got["height"] = one([s for s in pairs if s["hi"] == title_height and not s["count"] and not s.get("pm") and s["lo"] >= 0.6 * s["hi"]])
    most = max((s["count"] for s in pairs if s["count"]), default=None)
    counted = [s for s in pairs if s["count"] == most and most]
    plain = [s for s in pairs if not s["count"]]
    if shape == "gullwing":
        typ = sorted((s for s in plain if "TYP" in s["tags"]), key=lambda s: -s["hi"])
        got["lead_span"] = typ[0] if typ and typ[0]["lo"] > 1 else None
        got["body_l"] = one([s for s in plain if "NOTE 3" in s["tags"]])
        got["lead_w"] = one(counted)
        rest = [s for s in plain if all(s is not g for g in got.values())]
        big = [s for s in rest if s["lo"] >= 1]
        got["body_w"] = one([s for s in big if "NOTE 4" in s["tags"]]) or (one(big) if not ep else None)
        got["foot_l"] = one([s for s in rest if 0.25 <= s["lo"] < 1 and 0.5 <= s["hi"] <= 1.3])
        thin = sorted((s for s in rest if s["hi"] <= 0.25), key=lambda s: s["x"])
        if len(thin) == 2 and thin[1]["x"] - thin[0]["x"] > 30:   # the lead's thickness left, the gap under the body right in detail A
            got["lead_t"], got["stand_off"] = thin
        pad = [s for s in big if s is not got["body_w"]]
        if ep and len(pad) == 2 and got["body_l"] and got["body_w"]:
            upright = [min(pad, key=lambda s: abs(s["x"] - got["body_l"]["x"])), min(pad, key=lambda s: abs(s["x"] - got["body_w"]["x"]))]
            if upright[0] is not upright[1]:
                got["ep_l"], got["ep_w"] = upright
        span, across = got["lead_span"], got["body_w"]
        if span and across and across["hi"] >= span["lo"]:
            got["lead_span"] = got["body_w"] = None
    else:
        big = sorted((s for s in plain if s is not got["height"] and not s.get("pm") and s["lo"] >= 0.8), key=lambda s: -s["hi"])
        if len(big) == 2:
            got["side_1"], got["side_2"] = big
        leads = sorted(counted, key=lambda s: s["hi"] + s["lo"])
        if len(leads) == 2 and leads[0]["hi"] < leads[1]["hi"]:
            got["lead_w"], got["lead_l"] = leads
        pad = sorted((s for s in plain if s.get("pm")), key=lambda s: -s["hi"])
        if ep and len(pad) == 2:
            got["pad_1"], got["pad_2"] = pad
    return {k: s for k, s in got.items() if s}


def from_table(rows, shape, quad):
    """The same from {symbol: size}, by the JEDEC meaning of the letters."""
    names = {"A": "height", "b": "lead_w"}
    if shape == "gullwing":
        names |= {"A1": "stand_off", "c": "lead_t", "L": "foot_l", "E": "lead_span", "E1": "body_w", "D": "body_l", "E2": "ep_w", "D2": "ep_l"}
        if quad:
            names |= {"D": "span_l", "D1": "body_l"}
        e, e1 = rows.get("E"), rows.get("E1")
        if e and e1 and mean(e) <= mean(e1):
            return {}                                      # this maker uses the letters another way
    else:
        names |= {"L": "lead_l", "D": "side_1", "E": "side_2", "D2": "pad_1", "E2": "pad_2"}
    return {names[k]: s for k, s in rows.items() if k in names}


def mean(s):
    known = [v for v in (s.get("lo"), s.get("typ"), s.get("hi")) if v is not None]
    return s["typ"] if s.get("typ") is not None else sum(known) / len(known)


def table(lines):
    """{symbol: {lo, typ, hi, words}} of an outline table: the first min, typ or nom, max columns (millimetres) of the page."""
    cols, out, twice = None, {}, set()
    for ln in lines:
        ws = sorted((w for w in ln["words"] if not re.fullmatch(r"(?:\(\d+\))+", w[4])), key=lambda w: w[0])   # no footnote marks
        said = [re.sub(r"\W", "", w[4]).lower() for w in ws]
        if "min" in said and "max" in said:
            lo, hi = said.index("min"), said.index("max")
            mid = next((i for i in range(lo, hi) if said[i] in ("typ", "nom")), None)
            if lo < hi:
                cols = {"lo": _mid(ws[lo])[0], "hi": _mid(ws[hi])[0], **({"typ": _mid(ws[mid])[0]} if mid else {})}
            continue
        if not cols:
            continue
        k = next((i for i, w in enumerate(ws) if NUM.match(w[4]) or w[4] in "-\u2013\u2014"), None)
        name = re.sub(r"\(.*", "", ws[k - 1][4]) if k else ""
        if name not in SYMBOLS or ws[k - 1][0] > cols["lo"]:
            continue
        got, step = {}, abs(cols["hi"] - cols["lo"]) / (2 if "typ" in cols else 1)
        for w in ws[k:]:
            c = min(cols, key=lambda c: abs(cols[c] - _mid(w)[0]))
            if NUM.match(w[4]) and abs(cols[c] - _mid(w)[0]) < 0.5 * step and c not in got:
                got[c] = w
        if any(w[4] == "BSC" for w in ws) and len(got) == 1:
            got = {"typ": next(iter(got.values()))}
        if name in out:
            twice.add(name)
        if got:
            out[name] = {**{c: float(w[4]) for c, w in got.items()}, "words": list(got.values())}
    return {k: v for k, v in out.items() if k not in twice}


def tokens(package):
    """Words that name a package closely: 'LQFP144', 'QFN32L', 'DGK0008A'."""
    return {t.upper().replace("-", "") for t in re.findall(r"[A-Za-z]+-?\d+[A-Za-z]*", package.split(",")[0])}


def outlines(pdf):
    """[{page, printed, code, title, height, sizes | table, named}] of every outline page of a datasheet."""
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    printed, _ = D.printed_pages(pgs)
    out = []
    for pn, pg in enumerate(pgs, 1):
        lines = R.page_lines(pg)
        text = "\n".join(ln["text"] for ln in lines)
        base = {"page": pn, "printed": printed.get(pn), "code": None}
        if re.search(r"PACKAGE OUTLINE", text) and re.search(r"max height", text):
            stop = next((ln["ymid"] for ln in lines if re.match(r"\s*NOTES:", ln["text"])), 1e9)
            words = [w for ln in lines if ln["ymid"] < stop for w in ln["words"]]
            code, high = L.CODE.search(text), re.search(r"(\d*\.?\d+) mm max height", text)
            out.append({**base, "code": code and code[1], "title": f"Package Outline {code[1] if code else ''}".strip(),
                        "height": high and float(high[1]), "sizes": sizes(words)})
        elif re.search(r"(?i)mechanical data|millimet|dimensions? in mm|package outline", text):
            rows = table(lines)
            if len(rows) >= 4 and {"A", "D", "E"} <= rows.keys():
                said = [re.sub(r"\s+", " ", ln["text"]).strip() for ln in lines if re.search(r"(?i)mechanical data|outline|dimensions|\[\w+\]", ln["text"])]
                title = next((c for c in said if re.match(r"(?i)table", c)), said[0] if said else "package dimensions")
                out.append({**base, "title": title[:90], "named": " ".join(said).upper(), "table": rows})
    return out


def choose(found, package):
    """(the outline of this package, "") or (None, why)."""
    mine = [o for o in found if o["code"] and o["code"] in package] \
        or [o for o in found if o["code"] and re.search(rf"\b{re.match('[A-Z]+', o['code'])[0]}\b", package)] \
        or [o for o in found if o.get("named") and any(k in re.sub(r"(?<=[A-Z])-(?=\d)", "", o["named"]) for k in tokens(package))] \
        or [o for o in found if o.get("named") and re.search(rf"\b{(re.findall('[A-Z]{3,}', package.upper()) or ['-'])[0]}", o["named"])] \
        or [o for o in found if o["code"] and len(found) == 1]
    if len(mine) == 1:
        return mine[0], ""
    return None, "no package outline with readable dimensions was found" if not found else \
        "which outline is this package? " + ", ".join(f"{o['code'] or o['title'][:40]} (PDF p.{o['page']})" for o in mine or found)


def misfit(rows, shape, reach):
    """Why the sizes cannot be this footprint's package, or "": the pads reach past the lead ends, by a little."""
    ends = ([mean(rows["lead_span"])] if "lead_span" in rows else []) if shape == "gullwing" else [mean(rows[k]) for k in ("width", "length") if k in rows]
    outer = [2 * max(reach)] if shape == "gullwing" and len(ends) == 1 else sorted(2 * v for v in reach)
    for size, out in zip(sorted(ends), outer):
        if not -0.3 < out - size < 2.2:
            return f"the outline's {size:g} mm does not fit a footprint {out:g} mm wide: another package?"
    return ""


def read(data, pdf, shape, pads, others=()):
    """({key: param row}, outline or None, [why]) for a package of a readable shape: from the datasheet, else, when it prints no outline of this
    package, from the one second sheet (others: paths) that does."""
    got = from_sheet(data, pdf, shape, pads)
    if got[1] or not others or shape not in ("gullwing", "qfn"):
        return got
    more = [g for o in others if (g := from_sheet(data, str(o), shape, pads, str(o).replace("\\", "/").rsplit("/", 1)[-1]))[1]]
    return more[0] if len(more) == 1 else got


def from_sheet(data, pdf, shape, pads, sheet=""):
    """read() for one PDF; sheet: its file name when it is not the datasheet, for the cites."""
    from ..intake import ORIGIN, plain
    from ..step_shapes import lead_sides, thermal_pad
    if shape not in ("gullwing", "qfn"):
        return {}, None, []
    o, why = choose(outlines(pdf), data["part"].get("package", ""))
    if not o:
        return {}, None, [why]
    ep, sides = thermal_pad(pads), lead_sides(pads)
    quad = len({axis for axis, *_ in sides.values()}) == 2
    got = from_table(o["table"], shape, quad) if "table" in o else from_drawing(o["sizes"], shape, ep, o["height"])
    if not ep:
        got = {k: s for k, s in got.items() if k not in ("ep_w", "ep_l", "pad_1", "pad_2")}
    reach = [max(abs(p[i]) + p[i + 2] / 2 for ps in pads.values() for p in ps) for i in (0, 1)]
    for a, b, keys in (("side_1", "side_2", ("width", "length")), ("pad_1", "pad_2", ("ep_w", "ep_l"))):
        one_, two = got.pop(a, None), got.pop(b, None)     # which of two sides is x: the footprint's longer way
        if one_ and two:
            mine = reach if a == "side_1" else [pads[ep][0][2], pads[ep][0][3]]
            if mean(one_) != mean(two) and abs(mine[0] - mine[1]) < 0.1:
                continue
            small, big = sorted((one_, two), key=mean)
            got[keys[0]], got[keys[1]] = (small, big) if mine[0] <= mine[1] else (big, small)
    across = reach
    if shape == "gullwing" and not quad and sides:         # two rows: only the way the leads point counts
        across = [reach[next(iter(sides.values()))[0]]] * 2
    bad = misfit(got, shape, across)
    if bad:
        return {}, o, [f"PDF p.{o['page']}: {bad}"]
    checks = [{"page": o["page"], "why": [], "boxes": {k: s["words"]}} for k, s in got.items()]
    I.confirm(pdf, checks)
    for c in checks:                                       # a dimension line that ends beside a number adds a '-' or a dot to its image
        c["why"] = [w for w in c["why"] if not (m := re.search(r"reads '([^']*)' where the text says '([^']*)'", w))
                    or re.sub(r"\.+", ".", m[1]).strip(".-") != m[2]]
    page = (f"p.{o['printed']}" if o["printed"] else f"PDF p.{o['page']}") + (f" ({sheet})" if sheet else "")
    rows, whys = {}, []
    for (k, s), seen in zip(got.items(), checks):
        if seen["why"]:
            whys.append(f"{k}: {seen['why'][0]}")
            continue
        shown = " / ".join(w[4] for w in s["words"]) if not s.get("pm") else "+/-".join(w[4] for w in s["words"])
        tags = " ".join(sorted(s.get("tags", ())))
        sym = next((n for n, t in o.get("table", {}).items() if t is s), "")
        rows[k] = {"name": NAMES[k], "kind": "mechanical", "scope": "na",
                   **{c: s[a] for c, a in (("min", "lo"), ("typ", "typ"), ("max", "hi")) if s.get(a) is not None},
                   "unit": "mm", "conditions": "",
                   "cite": f"DS {page}, {plain(o['title'])}, " + " ".join(
                       x for x in (sym, f"{s['count']}X" if s.get("count") else "", shown, tags) if x), "origin": ORIGIN}
    return rows, o, whys


def pads_of(folder, data):
    from .. import kicad
    out = {}
    for n, x, y, w, h in kicad.pads(folder / data["part"]["kicad_footprint"]):
        out.setdefault(n, []).append((x, -y, w, h))
    return out


def main(argv=None):
    from ..part import ROOT, find, read_toml
    from ..step_shapes import needs, pick
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    folder = find(args[0])[0]
    data = read_toml(folder / "component.toml")
    pads = pads_of(folder, data)
    shape = pick(data["part"].get("category"), data["part"].get("package"))
    rows, o, why = read(data, str(ROOT / data["part"]["datasheet_file"]), shape, pads)
    for k, r in rows.items():
        print(f"{k} | {r.get('min', '-')} / {r.get('typ', '-')} / {r.get('max', '-')} mm | {r['cite']}")
    left = [k for k in needs(shape, pads) if k not in rows]
    print(f"{shape} | {len(rows)} rows | " + ("; ".join(why + ([f"not read: {', '.join(left)}"] if left else [])) or "all there"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
