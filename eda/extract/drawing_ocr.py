"""Read the dimensions a land drawing prints when they are not in the PDF's text (drawn as outlines), by optical character
recognition of the rendered page, checked number by number.

    python -m eda.extract.drawing_ocr <pdf> <page> <x0> <y0> <x1> <y1>
        Prints every dimension read in that box (PDF points): `<value> | Ø or - | up or level | <x> <y> | reads`.

A connector drawing prints each dimension twice, in mm with the inch value in brackets under it or after it ("8.89 [.350]",
"Ø0.90 [Ø.035]"). A read counts only when the two agree (mm / 25.4 within the inch value's rounding): the inch figure is the
second reader, so a misread digit ("7.27 [.050]", "13.39 [.526]") is dropped, never kept. The box is rendered at several
resolutions, with and without a digit whitelist, level and turned a quarter turn for the text written upwards; the reads at one
place must agree or the dimension is UNSURE. A diameter is a number with a sign before it (read as a letter or a digit: "@0.90",
"21.70" where dropping that digit makes the inch check pass). Needs `tesseract` (docs/CLI.md section 11) and pdftoppm.
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DPIS = (200, 300, 400)
WHITELIST = "0123456789.[]\u00d8"
# DESIGN CHOICE: the inch value is printed to 3 decimals (+/-0.0005) and the mm value to 2 (+/-0.005 mm = 0.0002 in).
INCH_TOL = 0.0008
CALL = re.compile(r"(?P<pre>[^\d\s\[\]]*)(?P<mm>\d*\.\d+)\s*\[\s*(?P<ipre>[^\d.\s\]]*|\d(?=\.))(?P<inch>\.\d+)\s*\]")


def available():
    return bool(shutil.which("tesseract") and shutil.which("pdftoppm"))


def _pgm(path):
    """(width, height, bytes) of a binary PGM."""
    data = Path(path).read_bytes()
    parts, i = [], 0
    while len(parts) < 4:
        while data[i:i + 1].isspace():
            i += 1
        if data[i:i + 1] == b"#":
            i = data.index(b"\n", i)
            continue
        j = i
        while not data[j:j + 1].isspace():
            j += 1
        parts.append(data[i:j])
        i = j
    w, h = int(parts[1]), int(parts[2])
    return w, h, data[i + 1:i + 1 + w * h]


def _turn(w, h, px):
    """The image turned a quarter turn clockwise: text written upwards comes out level."""
    out = bytearray(w * h)
    for y in range(h):
        row = px[y * w:(y + 1) * w]
        for x in range(w):
            out[x * h + (h - 1 - y)] = row[x]
    return h, w, bytes(out)


def parse(text):
    """(mm, diameter, raw) of a line's dimension that passes the inch check, or None (and None for a line that is no dimension)."""
    m = CALL.search(text.replace(" ", " "))
    if not m:
        return None
    inch = float(m["inch"])
    dia = bool(m["pre"] or m["ipre"])
    for mm_text, d in ((m["mm"], dia), (m["mm"][1:], True)):    # a sign read as a digit: drop it, a diameter
        if not mm_text or not re.fullmatch(r"\d*\.\d+", mm_text):
            continue
        mm = float(mm_text)
        if abs(mm / 25.4 - inch) <= INCH_TOL:
            return mm, d, m[0]
    return None


def _lines(img, whitelist):
    """[(text, (x, y, w, h))] of the lines tesseract reads in an image (pixels)."""
    cmd = ["tesseract", str(img), "stdout", "--psm", "11"] + (["-c", f"tessedit_char_whitelist={WHITELIST}"] if whitelist else []) + ["tsv"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    lines = {}
    for row in r.stdout.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        key = tuple(c[1:5])
        x, y, w, h = map(int, c[6:10])
        t, (bx, by, bx1, by1) = lines.get(key, ("", (x, y, x + w, y + h)))
        lines[key] = ((t + " " + c[11]).strip(), (min(bx, x), min(by, y), max(bx1, x + w), max(by1, y + h)))
    return [(t, (b[0], b[1], b[2] - b[0], b[3] - b[1])) for t, b in lines.values()]


def read(pdf, pn, box):
    """[{value, dia, up, at (x, y) in points, reads, state}] of the dimensions printed in box (points) on page pn: state READ when
    every read at that place that passes the inch check gives the same value, UNSURE when they differ. Sorted as a drawing is
    read: text written upwards left to right, then level text top to bottom."""
    x0, y0, x1, y1 = box
    found = []                                              # (value, dia, up, centre in points, raw, box in points)
    with tempfile.TemporaryDirectory() as tmp:
        for dpi in DPIS:
            s = dpi / 72
            base = Path(tmp) / f"d{dpi}"
            subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-x", str(int(x0 * s)), "-y", str(int(y0 * s)),
                            "-W", str(int((x1 - x0) * s)), "-H", str(int((y1 - y0) * s)), "-gray", "-singlefile", str(pdf), str(base)],
                           capture_output=True, check=True)
            w, h, px = _pgm(base.with_suffix(".pgm"))
            tw, th, tpx = _turn(w, h, px)
            turned = Path(tmp) / f"t{dpi}.pgm"
            turned.write_bytes(b"P5\n%d %d\n255\n" % (tw, th) + tpx)
            for img, up in ((base.with_suffix(".pgm"), False), (turned, True)):
                for wl in (False, True):
                    for text, (lx, ly, lw, lh) in _lines(img, wl):
                        got = parse(text)
                        if not got:
                            continue
                        cx, cy = lx + lw / 2, ly + lh / 2
                        bw, bh = lw, lh
                        if up:                              # turned clockwise: level (cx, cy) was (cy, h - cx) in the page image
                            cx, cy, bw, bh = cy, h - cx, lh, lw
                        at = (x0 + cx / s, y0 + cy / s)
                        found.append((got[0], got[1], up, at, got[2], (at[0] - bw / s / 2, at[1] - bh / s / 2, at[0] + bw / s / 2, at[1] + bh / s / 2)))
    out = []
    # DESIGN CHOICE: reads within 5 pt across the text's lines and 20 pt along them are one printed dimension (a stray mark read
    # with it, "||| 11.43", moves a line's centre along it).
    along = lambda d, at: abs(d["at"][1] - at[1]) if d["up"] else abs(d["at"][0] - at[0])  # noqa: E731
    across = lambda d, at: abs(d["at"][0] - at[0]) if d["up"] else abs(d["at"][1] - at[1])  # noqa: E731
    for v, dia, up, at, raw, box in found:
        near = next((d for d in out if d["up"] == up and across(d, at) < 5 and along(d, at) < 20), None)
        if near is None:
            out.append({"value": v, "dia": dia, "up": up, "at": at, "box": box, "reads": [raw], "values": {v}, "dias": [dia]})
        else:
            near["reads"].append(raw)
            near["values"].add(v)
            near["dias"].append(dia)
    for d in out:
        d["state"] = "READ" if len(d["values"]) == 1 else "UNSURE"
        d["dia"] = any(d.pop("dias"))                      # a sign seen in any read: only the whitelist read drops it
        d["value"] = min(d["values"]) if d["state"] == "READ" else None
    return sorted(out, key=lambda d: (not d["up"], d["at"][0] if d["up"] else d["at"][1], d["at"][1] if d["up"] else d["at"][0]))


def main(argv):
    if len(argv) != 6:
        print(__doc__)
        return 2
    if not available():
        print("FAIL: tesseract or pdftoppm not installed (run /setup)")
        return 2
    for d in read(argv[0], int(argv[1]), tuple(map(float, argv[2:]))):
        value = "-" if d["value"] is None else f"{d['value']:g}"
        print(f"{value} | {'Ø' if d['dia'] else '-'} | {'up' if d['up'] else 'level'} | {d['at'][0]:.0f} {d['at'][1]:.0f} | {d['state']} "
              f"({len(d['reads'])} reads: {', '.join(sorted(set(d['reads'])))[:80]})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
