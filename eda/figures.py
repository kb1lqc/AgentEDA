"""Draw a block's schematic figures for its README: the whole sheet, and one cropped figure per titled group box.

    python -m eda.figures <Block>     writes blocks/<Block>/figures/sheet.svg and <box-title>.svg (needs kicad-cli)
    python -m eda.figures --check     every block with figures/: were they drawn from the sheet as it is now? (no KiCad)

The pictures are KiCad's own plot of the sheet, so a figure cannot differ from the schematic. A group box is a dashed
rectangle whose title is the bold text just inside its top-left corner (the schematic-style skill); a box inside another box stays part of the
outer figure. Each file carries the sha256 of the sheet it was drawn from, which --check compares: after any change to a
sheet, draw its figures again. What lies wholly outside a box is left out of its file, and the plot date is dropped, so
the same sheet always gives the same files.
"""

import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .part import ROOT, file_hash

SVG = "http://www.w3.org/2000/svg"
PAD = 1.5  # mm around a group box
NUM = r"(-?[\d.]+)"
STAMP = re.compile(r"sheet sha256 ([0-9a-f]{64})")


def boxes(sch):
    """{title: (x0, y0, x1, y1)} in mm of the outermost titled group boxes of a .kicad_sch text."""
    rects = [tuple(map(float, m)) for m in re.findall(
        rf"\(rectangle\s+\(start {NUM} {NUM}\)\s+\(end {NUM} {NUM}\)\s+\(stroke\s+\(width [\d.]+\)\s+\(type dash\)", sch)]
    rects = [(min(a, c), min(b, d), max(a, c), max(b, d)) for a, b, c, d in rects]
    titles = []
    for m in re.finditer(rf'\n\t\(text "((?:[^"\\]|\\.)*)"(.*?)\n\t\)', sch, re.S):
        at = re.search(rf"\(at {NUM} {NUM}", m[2])
        if "(bold yes)" in m[2]:
            titles.append((m[1], float(at[1]), float(at[2])))
    out = {}
    for r in rects:
        if any(o != r and o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3] for o in rects):
            continue
        near = [t for t, x, y in titles if 0 <= x - r[0] <= 3 and 0 <= y - r[1] <= 3]
        if len(near) != 1:
            raise ValueError(f"group box at {r[0]:g}, {r[1]:g}: {len(near)} titles at its top-left corner")
        if near[0] in out:
            raise ValueError(f"two group boxes are titled {near[0]}")
        out[near[0]] = r
    return out


def slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _outside(el, box):
    """True when a drawn element lies wholly outside the box (KiCad plots in mm, absolute coordinates)."""
    tag = el.tag.split("}")[1]
    if tag == "path":
        xy = [float(n) for n in re.findall(r"-?\d+\.?\d*", re.sub(r"A\S+ \S+ \S+ \S+ \S+", "", el.get("d", "")))]
        xs, ys = xy[0::2], xy[1::2]
    elif tag == "circle":
        r = float(el.get("r"))
        xs, ys = [float(el.get("cx")) + s * r for s in (-1, 1)], [float(el.get("cy")) + s * r for s in (-1, 1)]
    elif tag == "text":
        xs, ys = [float(el.get("x"))], [float(el.get("y"))]
    else:
        return False
    return bool(xs) and (max(xs) < box[0] or min(xs) > box[2] or max(ys) < box[1] or min(ys) > box[3])


def _prune(el, box):
    for ch in list(el):
        _prune(ch, box)
        empty = ch.tag == f"{{{SVG}}}g" and not any(c.tag != f"{{{SVG}}}desc" for c in ch)
        if empty or _outside(ch, box):
            el.remove(ch)


def crop(svg, box, title, sha, pad=PAD):
    """SVG text of one figure: the plot `svg` cut to `box` (mm) on a white ground, stamped with the sheet's hash."""
    ET.register_namespace("", SVG)
    root = ET.fromstring(svg)
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    for ch in list(root):
        if ch.tag in (f"{{{SVG}}}title", f"{{{SVG}}}desc"):
            root.remove(ch)
    _prune(root, (x0, y0, x1, y1))
    w, h = x1 - x0, y1 - y0
    root.set("viewBox", f"{x0:.4f} {y0:.4f} {w:.4f} {h:.4f}")
    root.set("width", f"{w:.4f}mm")
    root.set("height", f"{h:.4f}mm")
    head = [ET.Element(f"{{{SVG}}}title"), ET.Element(f"{{{SVG}}}desc"),
            ET.Element(f"{{{SVG}}}rect", x=f"{x0:.4f}", y=f"{y0:.4f}", width=f"{w:.4f}", height=f"{h:.4f}", fill="#FFFFFF")]
    head[0].text, head[1].text = title, f"python -m eda.figures, sheet sha256 {sha}"
    for k, el in enumerate(head):
        root.insert(k, el)
    return ET.tostring(root, encoding="unicode") + "\n"


def plot(sheet):
    """KiCad's SVG plot of a sheet, as text."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["kicad-cli", "sch", "export", "svg", "--no-background-color", "-o", tmp, str(sheet)], check=True,
                       capture_output=True, text=True)
        return (Path(tmp) / f"{sheet.stem}.svg").read_text(encoding="utf-8")


def figures(sheet, svg):
    """{file name: SVG text} of a sheet, from its plot."""
    sha, text = file_hash(sheet), sheet.read_text(encoding="utf-8")
    page = [float(n) for n in re.search(r'viewBox="([^"]+)"', svg)[1].split()]
    out = {"sheet.svg": crop(svg, page, sheet.stem, sha, pad=0)}
    for title, box in boxes(text).items():
        out[f"{slug(title)}.svg"] = crop(svg, box, f"{sheet.stem}: {title}", sha)
    return out


def stale(root=ROOT):
    """(figures checked, problems) over every block that has a figures/ directory."""
    n, problems = 0, []
    for d in sorted((Path(root) / "blocks").glob("*/figures")):
        sheet = d.parent / f"{d.parent.name}.kicad_sch"
        want = {"sheet.svg"} | {f"{slug(t)}.svg" for t in boxes(sheet.read_text(encoding="utf-8"))}
        have = {f.name for f in d.glob("*.svg")}
        problems += [f"{d.parent.name}: {f} is missing" for f in sorted(want - have)]
        problems += [f"{d.parent.name}: {f} belongs to no group box" for f in sorted(have - want)]
        for f in sorted(want & have):
            n += 1
            m = STAMP.search((d / f).read_text(encoding="utf-8"))
            if not m or m[1] != file_hash(sheet):
                problems.append(f"{d.parent.name}: {f} was drawn from an older sheet")
    return n, problems


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if args == ["--check"]:
        n, problems = stale(root)
        print("\n".join([*problems, f"{'FAIL' if problems else 'PASS'}: {n} figures, {len(problems)} problems"]))
        return int(bool(problems))
    sheet = Path(root) / "blocks" / args[0] / f"{args[0]}.kicad_sch" if len(args) == 1 else None
    if sheet is None or not sheet.is_file():
        print(__doc__)
        return 2
    done = figures(sheet, plot(sheet))
    out = sheet.parent / "figures"
    out.mkdir(exist_ok=True)
    for name, text in done.items():
        (out / name).write_text(text, encoding="utf-8")
        print(f"{(out / name).relative_to(root)} | {len(text) // 1024} KiB")
    for f in sorted(set(out.glob("*.svg")) - {out / n for n in done}):
        print(f"NOTE: {f.relative_to(root)} belongs to no group box of the sheet now")
    print(f"PASS: {len(done)} figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
