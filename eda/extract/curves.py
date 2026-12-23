"""Read the curves of a datasheet graph from the drawing itself (vector graphics), not from a picture of it.

    python -m eda.extract.curves <pdf> <page>
        Lists the graphs of a page: number, caption, axes (range, linear or log), and each curve with its line style,
        its ends, and the text printed next to it or in the legend beside the same line style.
    python -m eda.extract.curves <pdf> <page> <graph number> --x 12,20,40
        Prints y of every curve at each x (or `none` outside the curve), to put in a [param] row with curve = true.

The axes are calibrated on the grid lines the tick labels stand at. A graph is not read, with the reason, unless every
label of an axis falls on one straight (linear or log) scale: pdftotext drops the minus of a small exponent, and the
scale is what restores it. Which curve is which is judgement: check it on the page image. Curves drawn as a bitmap are
not here.
"""

import argparse
import math
import re
import subprocess
import sys

from . import ds_index as D
from . import rows as R

NUM = re.compile(r"[-\u2013\u2011\u2212]?\d+(?:\.\d+)?[kMmun\u00b5]?")
TOKEN = re.compile(r"([MLCHVZ])|(-?\d+(?:\.\d+)?(?:e-?\d+)?)")
SI = {"k": 1e3, "M": 1e6, "m": 1e-3, "u": 1e-6, "\u00b5": 1e-6, "n": 1e-9}
SLACK = 0.35  # points a grid line may be off the scale


def flatten(d, m):
    """Subpaths of an SVG path as lists of page points (curves cut into 8 straight pieces), and whether one closes."""
    a, b, c, e, tx, ty = m
    put = lambda x, y: (a * x + c * y + tx, b * x + e * y + ty)  # noqa: E731
    subs, op, args, closed = [], None, [], False
    for o, n in TOKEN.findall(d):
        if o:
            op, args = o, []
            closed |= o == "Z"
            continue
        args.append(float(n))
        if op == "M" and len(args) == 2:
            subs.append([put(*args)])
            op, args = "L", []
        elif op == "L" and len(args) == 2:
            subs[-1].append(put(*args))
            args = []
        elif op == "C" and len(args) == 6:
            p0, p1, p2, p3 = subs[-1][-1], put(*args[:2]), put(*args[2:4]), put(*args[4:])
            for i in range(1, 9):
                t, u = i / 8, 1 - i / 8
                subs[-1].append(tuple(u**3 * p0[k] + 3 * u * u * t * p1[k] + 3 * u * t * t * p2[k] + t**3 * p3[k] for k in (0, 1)))
            args = []
    return [s for s in subs if len(s) > 1], closed


def strokes(pdf, page):
    """[(points, closed, dash, colour)] of every stroked line of a page, in page points from the top left."""
    p = subprocess.run(["pdftocairo", "-svg", "-f", str(page), "-l", str(page), pdf, "-"], capture_output=True, text=True, timeout=120)
    svg = p.stdout.rsplit("</defs>", 1)[-1]
    out = []
    for tag in re.findall(r"<path ([^>]*)/>", svg):
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        if at.get("stroke", "none") == "none":
            continue
        m = re.match(r"matrix\(([^)]*)\)", at.get("transform", ""))
        m = tuple(float(x) for x in m[1].split(",")) if m else (1, 0, 0, 1, 0, 0)
        subs, closed = flatten(at["d"], m)
        rgb = [float(x) for x in re.findall(r"([\d.]+)%", at["stroke"])]
        if len(rgb) == 3 and min(rgb) > 98:
            continue  # white: a box behind a label
        colour = "black" if len(rgb) != 3 or max(rgb) < 10 else "#" + "".join(f"{round(x * 2.55):02x}" for x in rgb)
        out += [(s, closed, at.get("stroke-dasharray", ""), colour) for s in subs]
    return out


def distinct(xs, gap=0.4):
    out = []
    for x in sorted(xs):
        if not out or x - out[-1] > gap:
            out.append(x)
    return out


def frames(lines):
    """[(x0, y0, x1, y1, [x of vertical lines], [y of horizontal lines])] of every grid: lines that share both ends."""
    hs, vs = {}, {}
    for s, _, _, _ in lines:
        if len(s) == 2:
            (xa, ya), (xb, yb) = s
            if abs(ya - yb) < 0.2 and abs(xa - xb) > 60:
                hs.setdefault((round(min(xa, xb)), round(max(xa, xb))), []).append((min(xa, xb), max(xa, xb), ya))
            elif abs(xa - xb) < 0.2 and abs(ya - yb) > 60:
                vs.setdefault((round(min(ya, yb)), round(max(ya, yb))), []).append((min(ya, yb), max(ya, yb), xa))
    out = []
    for h in hs.values():
        x0, x1 = h[0][0], h[0][1]
        for v in vs.values():
            y0, y1 = v[0][0], v[0][1]
            xs = distinct([x for _, _, x in v if x0 - 1.5 <= x <= x1 + 1.5] + [x0, x1])
            ys = distinct([y for _, _, y in h if y0 - 1.5 <= y <= y1 + 1.5] + [y0, y1])
            if len(xs) > 3 and len(ys) > 3 and not any(abs(o[0] - x0) < 3 and abs(o[1] - y0) < 3 for o in out):
                out.append((x0, y0, x1, y1, xs, ys))
    return sorted(out, key=lambda f: (round(f[1] / 40), f[0]))


def labels(words):
    """[(value, is a power of ten's exponent, x centre, y centre)] of the numbers among words; '10' followed by a small
    raised number is one label. The exponent's sign is not trusted."""
    out, used = [], set()
    for w in words:
        if w[4] != "10":
            continue
        for e in words:
            if e is not w and re.fullmatch(r"[-\u2013\u2011\u2212]?\d{1,2}", e[4]) and -1 < e[0] - w[2] < 7 and \
                    w[1] - 5 < e[1] and e[3] < w[3] - 1 and (e[3] - e[1]) < 0.85 * (w[3] - w[1]):
                out.append((abs(int(re.sub(r"\D", "", e[4]))), True, (w[0] + e[2]) / 2, (w[1] + w[3]) / 2))
                used |= {id(w), id(e)}
    for w in words:
        if id(w) not in used and NUM.fullmatch(w[4]):
            t = re.sub(r"[-\u2013\u2011\u2212]", "", w[4])
            out.append((float(t[:-1]) * SI[t[-1]] if t[-1] in SI else float(t), False, (w[0] + w[2]) / 2, (w[1] + w[3]) / 2))
    return out


def straight(pairs, tol):
    """(slope, intercept) of value against position when every pair lies within tol points of one line, else None."""
    n = len(pairs)
    mp, mv = sum(p for p, _ in pairs) / n, sum(v for _, v in pairs) / n
    var = sum((p - mp) ** 2 for p, _ in pairs)
    k = sum((p - mp) * (v - mv) for p, v in pairs) / var if var else 0
    if not k or any(abs((v - mv) / k - (p - mp)) > tol for p, v in pairs):
        return None
    return k, mv - k * mp


def scale(marks, grid, up):
    """((slope, intercept, log), "") of one axis from [(value, exponent?, position)], or (None, why). up: positions grow
    downward (a y axis), so the value must fall as the position grows."""
    marks = sorted(marks, key=lambda m: m[2])
    powers = [m for m in marks if m[1]]
    marks = powers if len(powers) >= 2 else [m for m in marks if not m[1]]
    if len(marks) < 3 and not (powers and len(marks) == 2):
        return None, f"{len(marks)} tick labels"
    good = []
    for log in ([True] if powers else [False, True]):
        if log and not powers and any(m[0] <= 0 for m in marks):
            continue
        shown = [m[0] if powers or not log else math.log10(m[0]) for m in marks]
        signs = [[1]] if log and not powers else [[1], [-1]]
        # pdftotext may lose a minus: the first k labels (from the low end) may be negative
        order = list(range(len(marks)))[::-1] if up else list(range(len(marks)))
        for k in range(len(marks) + 1) if len(signs) > 1 else [0]:
            vals = list(shown)
            for i in order[:k]:
                vals[i] = -vals[i]
            fit = straight([(m[2], v) for m, v in zip(marks, vals)], 1.6)
            if fit and (fit[0] < 0) == up:
                cand = (tuple(round(v, 9) + 0.0 for v in vals), log)
                if cand not in [g[0] for g in good]:
                    good.append((cand, fit))
    if len(good) != 1:
        return None, "the tick labels fit no scale" if not good else "the tick labels fit two scales"
    (vals, log), _ = good[0]
    best = None
    minor = [math.log10(k) for k in range(2, 10)]
    for g in grid:  # the shift from label centre to grid line is the same for every label of an axis
        d = g - marks[0][2]
        if abs(d) > 7:
            continue
        hit = [min(grid, key=lambda x: abs(x - m[2] - d)) for m in marks]
        if any(abs(h - m[2] - d) > 1.6 for h, m in zip(hit, marks)) or len(set(hit)) < len(hit):
            continue
        fit = straight(list(zip(hit, vals)), SLACK)
        if not fit:
            continue
        miss = 0
        if log:
            lo, hi = min(grid), max(grid)
            want = [(v + f - fit[1]) / fit[0] for v in vals for f in minor] if powers else []
            want = [p for p in want if lo <= p <= hi]
            miss = sum(min(abs(p - x) for x in grid) > SLACK for p in want)
            miss = 0 if miss == len(want) else miss  # a grid of decades only
            if len(marks) == 2 and (not want or miss):
                continue
        key = (miss, abs(d))
        if best is None or key < best[0]:
            best = (key, fit)
    if best is None:
        return None, "the tick labels do not stand at grid lines"
    if best[0][0]:
        return None, "the grid lines are not where a log scale has them"
    return (*best[1], log), ""


def value(sc, pos):
    v = sc[0] * pos + sc[1]
    return 10**v if sc[2] else v


def place(sc, val):
    return ((math.log10(val) if sc[2] else val) - sc[1]) / sc[0]


def words_text(ws):
    return R.join(sorted(ws, key=lambda w: (round(R.ymid(w) / 6), w[0]))) if ws else ""


def graphs(pdf, page):
    """[{caption, x, y (scales) or why, curves: [{points, dash, colour, near}]}] of one page."""
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", "-f", str(page), "-l", str(page), pdf, "-"])
    pg = D.parse_bbox(xhtml)[0]
    lines = R.page_lines(pg)
    words = [w for ln in lines for w in ln["words"]]
    drawn = strokes(pdf, page)
    out = []
    fs = frames(drawn)
    for x0, y0, x1, y1, xs, ys in fs:
        below = [w for w in words if y1 + 2.5 < R.ymid(w) < y1 + 22 and x0 - 14 < R.mid(w) < x1 + 14]
        if below:  # one line of labels: the first under the frame
            first = min(R.ymid(w) for w in below if NUM.fullmatch(w[4])) if any(NUM.fullmatch(w[4]) for w in below) else 0
            below = [w for w in below if R.ymid(w) < first + 7]
        left = [w for w in words if x0 - 45 < R.mid(w) and w[2] < x0 + 1 and y0 - 8 < R.ymid(w) < y1 + 4]
        edge = max((w[2] for w in left if NUM.fullmatch(w[4])), default=0)
        left = [w for w in left if w[2] > edge - 8]  # the tick labels end at one edge; an axis title stands left of it
        xl = [(v, e, x) for v, e, x, _ in labels(below)]
        yl = [(v, e, y) for v, e, x, y in labels(left)]
        sx, whyx = scale(xl, xs, False)
        sy, whyy = scale(yl, ys, True)
        near = []  # Infineon titles a diagram above it, the others below
        for ln in lines:
            ws = [w for w in ln["words"] if x0 - 50 < R.mid(w) < x1 + 20]
            up = bool(ws) and re.match(r"(?i)diagram", ws[0][4])
            if up and y0 - 60 < ln["ymid"] < y0 or ws and re.match(r"(?i)fig(?:ure|\.)", ws[0][4]) and y1 < ln["ymid"] < y1 + 60:
                near.append((min(abs(ln["ymid"] - y0), abs(ln["ymid"] - y1)), R.join(ws)))
        cap = min(near)[1] if near else ""
        curves, keys = [], []
        for s, closed, dash, colour in drawn:
            box = [f(p[i] for p in s) for f in (min, max) for i in (0, 1)]
            if box[2] < x0 or box[0] > x1 or box[3] < y0 or box[1] > y1 or \
                    min(box[2], x1) - max(box[0], x0) < 0.5 * (box[2] - box[0]):
                continue  # a curve may run on past the frame, where the drawing hides it
            w, h = box[2] - box[0], box[3] - box[1]
            if len(s) == 2 and (w < 0.2 or h < 0.2):
                if 8 < w and x0 <= box[0] and box[2] <= x1 and w < 0.3 * (x1 - x0):
                    keys.append((s, dash, colour))  # a legend line
                continue
            if closed or max(w / (x1 - x0), h / (y1 - y0)) < 0.15:
                continue
            curves.append({"points": s, "dash": dash, "colour": colour})
        inside = [w for w in words if x0 < R.mid(w) < x1 and y0 < R.ymid(w) < y1]
        for c in curves:
            same = [k for k in keys if (k[1], k[2]) == (c["dash"], c["colour"])]
            twin = [o for o in curves if (o["dash"], o["colour"]) == (c["dash"], c["colour"])]
            c["near"], c["by"] = "", ""
            if len(same) == 1 and len(twin) == 1:
                ex, ey = max(p[0] for p in same[0][0]), same[0][0][0][1]
                c["near"] = words_text([w for w in inside if abs(R.ymid(w) - ey) < 4 and ex - 1 < w[0] < ex + 60])
                c["by"] = "legend"
        out.append({"page": page, "caption": cap, "x": sx, "y": sy, "why": "; ".join(
            f"{a} axis: {w}" for a, w in (("x", whyx), ("y", whyy)) if w), "frame": (x0, y0, x1, y1), "curves": curves})
    return out


def at(graph, curve, x):
    """The y values of a curve at x (straight between drawn points on the page, so log on a log axis); [] outside it."""
    px, out = place(graph["x"], x), []
    pts = curve["points"]
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        lo, hi = min(xa, xb), max(xa, xb)
        if hi - lo < 1e-9 or not lo - 0.05 <= px <= hi + 0.05:
            continue
        py = ya + (yb - ya) * (px - xa) / (xb - xa)
        y = value(graph["y"], py)
        if not graph["frame"][1] - 0.5 <= py <= graph["frame"][3] + 0.5:
            continue
        if not any(math.isclose(y, o, rel_tol=0.004) for o in out):
            out.append(y)
    return out


def show(i, g):
    x0, y0, x1, y1 = g["frame"]
    if g["why"]:
        return [f"{i} | {g['caption'] or '-'} | NOT READ | {g['why']}"]
    ax = lambda sc, a, b: f"{value(sc, a):.4g} to {value(sc, b):.4g} {'log' if sc[2] else 'linear'}"  # noqa: E731
    out = [f"{i} | {g['caption'] or '-'} | x {ax(g['x'], x0, x1)} | y {ax(g['y'], y1, y0)}"]
    for n, c in enumerate(g["curves"], 1):
        a, b = c["points"][0], c["points"][-1]
        ends = " to ".join(f"({value(g['x'], p[0]):.4g}, {value(g['y'], p[1]):.4g})" for p in (a, b))
        out.append(f"    curve {n} | {c['colour']} {'dash ' + c['dash'] if c['dash'] else 'solid'} | {ends}"
                   + (f" | {c['by']}: {c['near']}" if c["near"] else ""))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m eda.extract.curves", description="Read datasheet graphs.")
    ap.add_argument("pdf")
    ap.add_argument("page", type=int)
    ap.add_argument("graph", type=int, nargs="?")
    ap.add_argument("--x", help="comma separated x values")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    gs = graphs(a.pdf, a.page)
    if not gs:
        print("no graph drawn as lines on this page")
        return 1
    if a.graph is None:
        for i, g in enumerate(gs, 1):
            print("\n".join(show(i, g)))
        return 0
    if not 1 <= a.graph <= len(gs) or not a.x:
        print("FAIL: name a graph number of the list, and --x")
        return 1
    g = gs[a.graph - 1]
    print(show(a.graph, g)[0])
    if g["why"]:
        return 1
    for n, c in enumerate(g["curves"], 1):
        vals = ["/".join(f"{y:.3g}" for y in at(g, c, float(x))) or "none" for x in a.x.split(",")]
        print(f"    curve {n} | " + " | ".join(f"{x}: {v}" for x, v in zip(a.x.split(","), vals)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
