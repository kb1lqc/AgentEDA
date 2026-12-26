"""Second reader for numbers: reads the glyphs of the rendered page, not the PDF's text layer.

    python -m eda.extract.ink <datasheet.pdf> <page> <x0> <y0> <x1> <y1>
        Prints what the ink in that box (PDF points) reads as; ? for a shape it does not recognise.

A text layer can lie: a font can map a glyph to the wrong character, hide text under a picture or lose a minus sign. This
reader renders the page (pdftoppm), cuts the box into separate shapes and names each digit, point, minus, plus and
plus-minus sign by the nearest shape rendered from Helvetica, Helvetica-Bold, Times and Times-Bold. It never sees the
text layer's characters; `confirm` compares the two afterwards. A shape that is far from every known one, or nearly as
close to a different character, reads as ? and confirms nothing.
"""

import functools
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ..sheet import _raster

DPI = 400
GRID = (8, 12)
FAR = 0.17      # DESIGN CHOICE: mean cell difference above which a shape is unknown (tests/test_ink.py)
CLOSE = 1.12    # DESIGN CHOICE: the next character must be this much further than the best
KNOWN = "0123456789"
CONFUSED = {"-": "-\u2010\u2011\u2012\u2013\u2014\u2212", "\u00b1": "\u00b1", "+": "+", ".": "."}


def gray(pdf, pn, box=None, dpi=DPI):
    """(w, h, bytes 0..255 darkness) of a page region, box in PDF points."""
    s, args = dpi / 72, []
    if box:
        args = ["-x", str(int(box[0] * s)), "-y", str(int(box[1] * s)), "-W", str(int((box[2] - box[0]) * s) + 1),
                "-H", str(int((box[3] - box[1]) * s) + 1)]
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-f", str(pn), "-l", str(pn), *args, "-singlefile",
                            str(pdf), str(Path(tmp) / "p")], capture_output=True)
        f = Path(tmp) / "p.pgm"
        if r.returncode or not f.exists():
            return None
        data = f.read_bytes()
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
    return int(m[1]), int(m[2]), data[m.end():].translate(bytes(255 - i for i in range(256)))


def shapes(img, x0, y0, x1, y1, dark=110):
    """[(x0, y0, x1, y1)] of the shapes in a pixel box, left to right: runs of columns joined by touching ink. Shapes
    whose ink does not touch but whose columns overlap (the two parts of a plus-minus sign) are one shape."""
    w, h, px = img
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    seen, comps = set(), []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if px[y * w + x] < dark or (x, y) in seen:
                continue
            todo, box = [(x, y)], [x, y, x, y]
            seen.add((x, y))
            n = 0
            while todo:
                a, b = todo.pop()
                n += 1
                box = [min(box[0], a), min(box[1], b), max(box[2], a), max(box[3], b)]
                for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                    c = (a + da, b + db)
                    if c not in seen and x0 <= c[0] < x1 and y0 <= c[1] < y1 and px[c[1] * w + c[0]] >= dark:
                        seen.add(c)
                        todo.append(c)
            if n >= 4:
                comps.append(box)
    comps.sort()
    out = []
    for c in comps:
        if out and min(out[-1][2], c[2]) - max(out[-1][0], c[0]) > 0.5 * min(out[-1][2] - out[-1][0], c[2] - c[0]):
            o = out[-1]
            out[-1] = [min(o[0], c[0]), min(o[1], c[1]), max(o[2], c[2]), max(o[3], c[3])]
        else:
            out.append(c)
    return [(a, b, c + 1, d + 1) for a, b, c, d in out]


def feature(img, box):
    """Mean darkness of a GRID of cells over the shape's box, 0..1. A narrow shape is centred in a box 0.6 of its height
    wide, so a 1 keeps its thin look instead of being stretched."""
    w, _, px = img
    x0, y0, x1, y1 = box
    pad = max(0.0, 0.6 * (y1 - y0) - (x1 - x0)) / 2
    x0, x1 = x0 - pad, x1 + pad
    gx, gy = GRID
    out = []
    for j in range(gy):
        ya, yb = y0 + (y1 - y0) * j / gy, y0 + (y1 - y0) * (j + 1) / gy
        for i in range(gx):
            xa, xb = x0 + (x1 - x0) * i / gx, x0 + (x1 - x0) * (i + 1) / gx
            t = n = 0
            for y in range(int(ya), max(int(yb), int(ya) + 1)):
                for x in range(math.floor(xa), max(math.floor(xb), math.floor(xa) + 1)):
                    if box[0] <= x < box[2]:
                        t += px[y * w + x]
                    n += 1
            out.append(t / n / 255)
    return out


@functools.lru_cache(maxsize=1)
def templates():
    """[(character, feature, width / height)] of the digits in the base fonts."""
    out = []
    for font in ("Helvetica", "Helvetica-Bold", "Times-Roman", "Times-Bold"):
        for size in (8, 24):
            stream = f"BT /F1 {size} Tf 1 0 0 1 10 12 Tm {size * 0.3:.1f} Tc ({KNOWN}) Tj ET".encode()
            w, h, rgb = _raster(_page(stream, size * 14, size + 24, font), DPI if size == 8 else 200)
            img = (w, h, bytes(255 - v for v in rgb[::3]))
            boxes = shapes(img, 0, 0, w, h)
            if len(boxes) == len(KNOWN):
                out += [(c, feature(img, b), (b[2] - b[0]) / (b[3] - b[1])) for c, b in zip(KNOWN, boxes)]
    if not out:
        raise ValueError("pdftoppm cannot render the base fonts")
    return out


def _page(stream, w, h, font):
    from ..sheet import _pdf
    return _pdf_font(_pdf(w, h, stream), font)


def _pdf_font(pdf, font):
    """The one-page PDF of eda.sheet with its first font replaced; offsets are rebuilt by the reader."""
    return pdf.replace(b"/BaseFont /Helvetica /", b"/BaseFont /" + font.encode() + b" /", 1)


def plain_one(img, box):
    """True for a 1 without a foot (Arial): a straight stem on the right edge, a flag to its left near the top."""
    w, _, px = img
    x0, y0, x1, y1 = box
    if not 0.2 * (y1 - y0) < x1 - x0 < 0.6 * (y1 - y0):
        return False
    rows = [[x for x in range(x0, x1) if px[y * w + x] >= 110] for y in range(y0, y1)]
    if not all(rows):
        return False
    low = rows[int(0.45 * len(rows)):]
    stem = min(r[0] for r in low)
    return (max(r[0] for r in low) - stem <= 1 and all(r[-1] >= x1 - 2 for r in rows) and stem - x0 >= 0.3 * (x1 - x0)
            and min(range(len(rows)), key=lambda i: rows[i][0]) < 0.4 * len(rows))


def read_shape(img, box, tall):
    """The character of one shape: a digit, one of . - + and plus-minus, or ?. tall is the line's digit height."""
    w, h = box[2] - box[0], box[3] - box[1]
    if h < 0.3 * tall:
        if w > 1.8 * h:
            return "-"
        return "." if w < 0.3 * tall and h > 0.5 * w else "?"
    f = feature(img, box)
    gx, gy = GRID
    if h < 0.98 * tall or w > 0.85 * h:  # a plus or a plus-minus: a full-height middle bar and a full-width cross bar
        col = [sum(f[j * gx + i] for j in range(gy)) / gy for i in range(gx)]
        row = [sum(f[j * gx:(j + 1) * gx]) / gx for j in range(gy)]
        corners = [f[0], f[1], f[gx - 2], f[gx - 1]]
        if max(col[3:5]) > 0.45 and max(row[3:8]) > 0.75 and max(corners) < 0.1:
            return "\u00b1" if row[-1] > 0.6 else "+" if max(f[-gx], f[-1]) < 0.1 else "?"
    if h < 0.8 * tall:
        return "?"
    if plain_one(img, box):
        return "1"
    best = {}
    for c, t, ar in templates():
        d = sum(abs(a - b) for a, b in zip(f, t)) / len(f) + 0.25 * abs(ar - w / h)
        if d < best.get(c, 9):
            best[c] = d
    (c, d), (_, d2) = sorted(best.items(), key=lambda kv: kv[1])[:2]
    return c if d <= FAR and d2 >= CLOSE * d else "?"


def read_word(img, box, off=(0, 0), dpi=DPI):
    """What the ink in a box (PDF points) reads as, one character per shape: [reading, ...]. When a shape is not
    recognised the box is read again counting only darker ink, which parts characters that just touch."""
    s = dpi / 72
    px = [int((box[0] - off[0]) * s) - 2, int((box[1] - off[1]) * s), int((box[2] - off[0]) * s) + 3,
          int((box[3] - off[1]) * s) + 1]
    out = []
    for dark in (110, 170, 215, 245):
        bs = shapes(img, *px, dark=dark)
        hs = sorted(b[3] - b[1] for b in bs if b[3] - b[1] > 0.4 * (box[3] - box[1]) * s)
        for size in (hs[-1:], hs[(len(hs) - 1) // 2:][:1], hs[:1]):  # brackets are taller than digits: the middle height, in '(2)' the lowest
            tall = max(0.5 * (box[3] - box[1]) * s, *size, 0)
            seen = "".join(read_shape(img, b, tall) for b in bs)
            if seen and seen not in out:
                out.append(seen)
            if seen and "?" not in seen:
                return out
    return out


def agrees(printed, seen):
    """True when every digit, point and sign of the printed word is what the ink shows. Letters and brackets are not
    read, so they only have to be there."""
    printed = printed.replace("%", "%%%")  # a percent sign is three shapes
    if len(printed) != len(seen):
        return False
    for p, s in zip(printed, seen):
        if p in KNOWN + ".+\u00b1":
            if p != s:
                return False
        elif p in CONFUSED["-"] and s != "-":
            return False
    return True


UNITISH = re.compile(r"^[-+\u00b1\d.(]*(?:[AV]/)?(?:m(?:[AVWSFHJs\u03a9]|sec)?|[kM]?W)(?:[/),;][A-Za-z\u00b0/]*[),;]*)?$")


def unit_lies(img, w, off=(0, 0), dpi=DPI):
    """The letter the page shows in place of an m or W of a unit, or "". Datasheets set the micro and ohm signs in the
    Symbol font, whose text layer often says m and W: 10 mA printed as 10 microamperes. An m is wide and stands on the
    line; a micro sign is narrow and hangs below it. A W is dark at the top corners; an ohm sign at the bottom ones."""
    if not UNITISH.match(w[4]):
        return ""
    s = dpi / 72
    px = [int((w[0] - off[0]) * s) - 1, int((w[1] - off[1]) * s), int((w[2] - off[0]) * s) + 2, int((w[3] - off[1]) * s) + 1]
    for dark in (110, 170, 215):
        bs = shapes(img, *px, dark=dark)
        if len(bs) == len(w[4]):
            break
    else:
        return "?"
    for ch, b in zip(w[4], bs):
        wide = (b[2] - b[0]) / (b[3] - b[1])
        if ch == "m" and wide < 1.1:
            return "\u00b5"
        if ch == "W":
            f = feature(img, b)
            n = GRID[0]
            if not min(f[0], f[n - 1]) > 1.5 * max(f[-n], f[-1]):
                return "\u03a9"
    return ""


def confirm(pdf, rows):
    """Add a reason to `why` of every row with a number the ink does not confirm. Rows carry page and boxes
    ({column: [(x0, y0, x1, y1, printed word)]}). Each page is rendered once."""
    pages = {}
    for r in rows:
        pages.setdefault(r["page"], []).append(r)
    for pn, rs in pages.items():
        ws = [w for r in rs for b in r["boxes"].values() for w in b] + [w for r in rs for w in r.get("labels", ())]
        if not ws:
            continue
        box = (min(w[0] for w in ws) - 3, min(w[1] for w in ws) - 3, max(w[2] for w in ws) + 3, max(w[3] for w in ws) + 3)
        img = gray(pdf, pn, box)
        off = tuple(int(max(0, c) * DPI / 72) * 72 / DPI for c in box[:2])
        for r in rs:
            for w in r.get("labels", ()):
                got = unit_lies(img, w, off) if img else "?"
                if got:
                    r["why"].append(f"the page image shows {got} in the unit the text gives as {w[4]!r}")
            for k, b in r["boxes"].items():
                for w in b:
                    if not re.search(r"\d", w[4]) and not re.fullmatch(r"[-+\u2010-\u2014\u2212\u00b1]+", w[4]):
                        continue
                    seen = read_word(img, w, off) if img else []
                    if not any(agrees(w[4], x) for x in seen):
                        r["why"].append(f"the page image reads {(seen or ['nothing'])[-1]!r} where the text says {w[4]!r} ({k})")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 6:
        print(__doc__)
        return 2
    box = tuple(float(a) for a in args[2:])
    img = gray(args[0], int(args[1]), box)
    if not img:
        print("FAIL: page not rendered")
        return 1
    print((read_word(img, box, tuple(int(c * DPI / 72) * 72 / DPI for c in box[:2])) or ["nothing"])[-1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
