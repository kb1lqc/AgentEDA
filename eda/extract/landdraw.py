"""Land pattern dimensions measured off a footprint drawn as shapes (ST, Infineon, onsemi, Microchip and others).

    python -m eda.extract.landdraw <pdf> <page>
        Prints each footprint found on the page: its scale and what each printed dimension measures. Writes nothing.

A drawing does not say in words which number is the pitch and which the pad length. This reader measures: equal
rectangles in evenly spaced rows are the pads, and the scale is the one at which the printed numbers fit what is
measured. A number is taken only when it is the single printed number within FIT of the measured length, and a drawing
only when the pitch, both pad sides and (with several rows) a row distance all fit at one scale and agree with each other. So every value has two
readings, the printed text and the geometry; the footprint in the library is never looked at.
A rectangle in the middle, inside the rows, is offered as an exposed pad ("ep"), its sides matched the same way; eda.extract.land takes it only when
the part has exactly one pin more than the drawing has pads in rows, since a drawn package body looks the same.
Not read: a drawing stored as a picture, pads broken into fragments, a drawing that is not to scale.
"""

import re
import subprocess
import sys

from . import curves as C
from . import ds_index as D
from . import rows as R

FIT = 0.03  # a drawn length against its printed number: line widths and a drawing's rounding stay below this
TITLE = re.compile(r"(?i)(?:recommended|suggested|solder(?:ing)?|example|pcb)\s+(?:pcb\s+)?(?:footprint|land pattern|pad layout)|"
                   r"footprint (?:example|recommendation)|land pattern|board ?pads")
NUMBER = re.compile(r"^\(?(\d*\.\d+|\d+)\)?$")


def boxes(pdf, page):
    """[(x0, y0, x1, y1)] of the closed or filled shapes of a page that are rectangles, or two halves of one."""
    p = subprocess.run(["pdftocairo", "-svg", "-f", str(page), "-l", str(page), str(pdf), "-"], capture_output=True, text=True,
                       timeout=120)
    out = set()
    for tag in re.findall(r"<path ([^>]*)/>", p.stdout.rsplit("</defs>", 1)[-1]):
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        m = re.match(r"matrix\(([^)]*)\)", at.get("transform", ""))
        subs, closed = C.flatten(at.get("d", ""), tuple(float(x) for x in m[1].split(",")) if m else (1, 0, 0, 1, 0, 0))
        for s in subs:
            xs, ys = [q[0] for q in s], [q[1] for q in s]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            if x1 - x0 < 1 or y1 - y0 < 1 or len(s) < 3 or not (closed or at.get("fill", "none") != "none" or
                                                                 abs(s[0][0] - s[-1][0]) + abs(s[0][1] - s[-1][1]) < 0.3):
                continue
            corner = all(min(abs(x - x0), abs(x - x1)) < 0.3 and min(abs(y - y0), abs(y - y1)) < 0.3 for x, y in s)
            if corner:
                out.add(tuple(round(v, 1) for v in (x0, y0, x1, y1)))
    return sorted(out)


def near(a, b, tol=0.5):
    return abs(a - b) <= tol


def rows_of(bs):
    """[{axis, w, l, pitch, at, first, n}]: evenly spaced rows of three or more equal boxes. axis: 0 along x, 1 along y;
    w is the pad side along the row, l across it, at the row's centre line."""
    out = []
    for axis in (0, 1):
        left = [(b, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0], b[3] - b[1]) for b in bs]
        left = [(m[1 + axis], m[2 - axis], m[3 + axis], m[4 - axis]) for m in left]  # along, across, w, l
        left.sort(key=lambda m: (round(m[1]), m[0]))
        used = set()
        for i, m in enumerate(left):
            if i in used:
                continue
            same = [j for j, k in enumerate(left) if near(k[1], m[1]) and near(k[2], m[2]) and near(k[3], m[3]) and j not in used]
            same.sort(key=lambda j: left[j][0])
            keep = []
            for j in same:  # one drawn twice (outline and fill) is one pad
                if not keep or left[j][0] - left[keep[-1]][0] > 0.5:
                    keep.append(j)
            steps = [left[b][0] - left[a][0] for a, b in zip(keep, keep[1:])]
            if len(keep) >= 3 and max(steps) - min(steps) < 0.8 and min(steps) > m[2] - 0.5:
                used |= set(same)
                out.append({"axis": axis, "w": m[2], "l": m[3], "pitch": sum(steps) / len(steps), "at": m[1],
                            "first": left[keep[0]][0], "n": len(keep)})
    return out


def groups(rows):
    """Rows of one footprint: the same pad size and pitch, centred on each other (or a ring of four)."""
    out = []
    for r in rows:
        for g in out:
            o = g[0]
            mid = lambda q: q["first"] + q["pitch"] * (q["n"] - 1) / 2  # noqa: E731
            if near(r["w"], o["w"], 0.8) and near(r["l"], o["l"], 0.8) and near(r["pitch"], o["pitch"], 0.3) and (
                    near(mid(r), mid(o), 1) if r["axis"] == o["axis"] else True):
                g.append(r)
                break
        else:
            out.append([r])
    return out


def lengths(g):
    """{quantity: drawn length} of one footprint's rows."""
    o = g[0]
    out = {"pitch": o["pitch"], "pad_w": o["w"], "pad_l": o["l"], "pad_gap": o["pitch"] - o["w"]}
    across = [r["at"] for r in g if r["axis"] == o["axis"]]
    if len(across) == 2:
        span = abs(across[1] - across[0])
        out.update(row_span=span, row_gap=span - o["l"], row_outer=span + o["l"])
    return out


def fit(drawn, numbers):
    """({quantity: printed number}, points per mm) at the scale that fits most, or ({}, why)."""
    best = []
    for p in numbers:  # the pitch is one of the printed numbers
        k = drawn["pitch"] / p
        got, twice = {}, False
        for q, d in drawn.items():
            hit = [n for n in numbers if abs(n * k - d) <= max(FIT * d, 0.02 * k)]
            if len(hit) > 1:
                twice = True  # two printed numbers fit: neither is taken
            elif hit:
                got[q] = hit[0]
        spans = {"row_span", "row_gap", "row_outer"}
        sides = {"pad_w", "pad_l"} <= got.keys() or {"pad_l", "pad_gap"} <= got.keys()
        if "pitch" in got and got["pitch"] == p and sides and (not spans & drawn.keys() or spans & got.keys()):
            best.append((len(got), not twice, p, got, k))
    best.sort(key=lambda b: (b[0], b[1]), reverse=True)
    if not best:
        return {}, "no scale at which the printed numbers fit the drawn pads"
    if len(best) > 1 and best[0][0] == best[1][0]:
        return {}, "two scales fit the printed numbers"
    got = best[0][3]
    for whole, part, rest in (("pitch", "pad_w", "pad_gap"), ("row_span", "pad_l", "row_gap"), ("row_outer", "pad_l", "row_span")):
        if {whole, part, rest} <= got.keys() and abs(got[whole] - got[part] - got[rest]) > 0.011:
            return {}, f"{whole} {got[whole]:g} - {part} {got[part]:g} is not {rest} {got[rest]:g}"
    if {"row_outer", "row_gap", "pad_l"} <= got.keys() and abs(got["row_outer"] - got["row_gap"] - 2 * got["pad_l"]) > 0.021:
        return {}, "the row distances and the pad length do not agree"
    return got, best[0][4]


def middle(g, bs, mx, my, k, nums):
    """{"ep_w", "ep_l": printed number} of the largest box in the middle, inside the rows of a footprint, along and across a row turned upright (as
    eda.kicad wants it: leads along x); {} when there is none or a side fits no single number."""
    o, span = g[0], [abs(r["at"] - (my if r["axis"] == 0 else mx)) for r in g]
    inner = min(span) - o["l"] / 2
    if len(g) not in (2, 4) or inner <= 0:
        return {}
    room = (inner, inner) if len(g) == 4 else (inner, 1e9) if o["axis"] else (1e9, inner)
    mid = [b for b in bs if abs((b[0] + b[2]) / 2 - mx) < 1 and abs((b[1] + b[3]) / 2 - my) < 1
           and b[2] - b[0] <= 2 * room[0] and b[3] - b[1] <= 2 * room[1] and (b[2] - b[0]) * (b[3] - b[1]) > 1.5 * o["w"] * o["l"]]
    if not mid:
        return {}
    b = max(mid, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    sides = (b[2] - b[0], b[3] - b[1]) if len(g) == 4 or o["axis"] else (b[3] - b[1], b[2] - b[0])
    hits = [[n for n in nums if abs(n * k - d) <= max(FIT * d, 0.02 * k)] for d in sides]
    return {"ep_w": hits[0][0], "ep_l": hits[1][0]} if all(len(h) == 1 for h in hits) else {}


def read(pdf, page, words=None, bs=None):
    """([{sizes, count, pages, words}], why) of the footprints drawn on a page."""
    if words is None:
        rc, xhtml, _ = D.run(["pdftotext", "-f", str(page), "-l", str(page), "-bbox-layout", str(pdf), "-"])
        words = [w for pg in (D.parse_bbox(xhtml) if rc == 0 else []) for ln in R.page_lines(pg) for w in ln["words"]]
    found, why = [], "no evenly spaced rows of equal pads are drawn as shapes on the page"
    bs = boxes(pdf, page) if bs is None else bs
    for g in groups(rows_of(bs)):
        o = g[0]
        reach = max(r["n"] * r["pitch"] for r in g) * 1.2 + 60
        cx = [r["at"] if r["axis"] else r["first"] + r["pitch"] * (r["n"] - 1) / 2 for r in g]
        cy = [r["first"] + r["pitch"] * (r["n"] - 1) / 2 if r["axis"] else r["at"] for r in g]
        mx, my = (min(cx) + max(cx)) / 2, (min(cy) + max(cy)) / 2
        reach = max(reach, (max(cx) - min(cx)) / 2 + 80, (max(cy) - min(cy)) / 2 + 80)
        near_by = [w for w in words if abs((w[0] + w[2]) / 2 - mx) < reach and abs((w[1] + w[3]) / 2 - my) < reach]
        prose = {id(a) for a in near_by for b in near_by if re.fullmatch(r"mm|x|Body", b[4]) and abs(a[1] - b[1]) < 2
                 and 0 < b[0] - a[2] < 6}  # '3.90 mm Body' in a title is no dimension of the drawing
        nums = {float(m[1]): w for w in near_by if id(w) not in prose and (m := NUMBER.match(w[4])) and 0.1 <= float(m[1]) < 100}
        got, k = fit(lengths(g), sorted(nums))
        if not got:
            why = k
            continue
        ep = middle(g, bs, mx, my, k, sorted(nums))
        found.append({"sizes": got, "ep": {q: (v, nums[v]) for q, v in ep.items()}, "count": sum(r["n"] for r in g), "rows": len(g), "scale": k,
                      "words": {q: nums[v] for q, v in got.items()}, "pad": (o["w"] / k, o["l"] / k)})
    return found, "" if found else why


def pages(pdf):
    """[(PDF page, printed page, title line, page text)] of the pages with a footprint title."""
    from ..intake import plain
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(pdf), "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    printed, _ = D.printed_pages(pgs)
    out = []
    for n, pg in enumerate(pgs, 1):
        lines = [" ".join(ln["text"].split()) for ln in R.page_lines(pg)]
        title = next((t for t in lines if TITLE.search(t) and len(t) < 140 and not re.search(r"(?:\. ?){5}", t)), None)
        if title:
            out.append((n, printed.get(n), plain(title), "\n".join(lines)))
    return out


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or not args[1].isdigit():
        print(__doc__)
        return 2
    found, why = read(args[0], int(args[1]))
    for f in found:
        print(f"{f['count']} pads in {f['rows']} rows | {f['scale']:.2f} pt/mm | " + ", ".join(f"{q} {v:g}" for q, v in f["sizes"].items()))
    print(f"{len(found)} footprints" + (f": {why}" if why else ""))
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
