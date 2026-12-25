"""Draw a block's schematic figures for its README: the whole sheet, and one figure per circuit.

    python -m eda.figures <Block>     writes blocks/<Block>/figures/sheet.svg and <circuit>.svg (needs kicad-cli)
    python -m eda.figures --check     every block with figures/: were they drawn from the sheet as it is now? (no KiCad)

figures/figures.toml names the circuits and the group boxes each one covers: switch = ["POWER PATH", "CONTROLLER"].
Every box belongs to exactly one circuit. Without the file only the sheet is drawn and the boxes are listed. A group box
is a dashed rectangle whose title is the bold text just inside its top-left corner (the schematic-style skill); a box
inside another box is part of the outer one.

The pictures are KiCad's own plot of the sheet, so a figure cannot differ from the schematic. Each file carries the
sha256 of the sheet it was drawn from, which --check compares: after any change to a sheet, draw its figures again. The
plot date is dropped, so the same sheet always gives the same files.
"""

import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .part import ROOT, file_hash, read_toml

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


def circuits(sheet):
    """{circuit: [box, ...]} of a sheet's figures.toml ({} without one). ValueError unless each box is in one circuit."""
    f = sheet.parent / "figures" / "figures.toml"
    if not f.is_file():
        return {}
    out, have = read_toml(f), sorted(boxes(sheet.read_text(encoding="utf-8")))
    named = sorted(t for titles in out.values() for t in titles)
    if named != have:
        raise ValueError(f"figures.toml names the group boxes {named}; the sheet has {have}")
    return out


def symbols(sch):
    """{designator: (role, (x, y) in mm)} of the parts on a sheet, power symbols left out."""
    out = {}
    for m in re.finditer(r"\n\t\(symbol\n(.*?)\n\t\)", sch, re.S):
        ref = re.search(r'\(property "Reference" "([^"]+)"', m[1])[1]
        role = re.search(r'\(property "Role" "([^"]*)"', m[1])
        at = re.search(rf"\(at {NUM} {NUM}", m[1])
        if ref[0] != "#":
            out.setdefault(ref, (role[1] if role else "", (float(at[1]), float(at[2]))))
    return out


def nets(sch, circuits):
    """({port: [circuit, ...]}, {local label: [circuit, ...]}): the circuits each named net shows up in."""
    home = {b: c for c, titles in circuits.items() for b in titles}
    at = {home[t]: [] for t in home}
    for t, r in boxes(sch).items():
        if t in home:
            at[home[t]].append(r)
    out = {"hierarchical_label": {}, "label": {}}
    for m in re.finditer(rf'\n\t\((hierarchical_label|label) "([^"]+)"\s*(?:\(shape \w+\)\s*)?\(at {NUM} {NUM}', sch):
        x, y = float(m[3]), float(m[4])
        for c, rs in at.items():
            if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in rs) and c not in out[m[1]].setdefault(m[2], []):
                out[m[1]][m[2]].append(c)
    return out["hierarchical_label"], out["label"]


def parts_of(sch, circuits):
    """{circuit: [(designator, role), ...]} by the group box each part stands in, in designator order."""
    where, out = boxes(sch), {c: [] for c in circuits}
    for ref, (role, (x, y)) in sorted(symbols(sch).items(), key=lambda i: (i[0].rstrip("0123456789"), int(re.sub(r"\D", "", i[0]) or 0))):
        for c, titles in circuits.items():
            if any(where[t][0] <= x <= where[t][2] and where[t][1] <= y <= where[t][3] for t in titles):
                out[c].append((ref, role))
    return out


def _extent(el):
    """(x0, y0, x1, y1) of a drawn element, or None (KiCad plots in mm, absolute coordinates)."""
    tag = el.tag.split("}")[1]
    if tag == "path":
        xy = [float(n) for n in re.findall(r"-?\d+\.?\d*", re.sub(r"A\S+ \S+ \S+ \S+ \S+", "", el.get("d", "")))]
        return (min(xy[0::2]), min(xy[1::2]), max(xy[0::2]), max(xy[1::2])) if xy else None
    if tag == "circle":
        x, y, r = (float(el.get(k)) for k in ("cx", "cy", "r"))
        return x - r, y - r, x + r, y + r
    if tag == "rect":
        x, y, w, h = (float(el.get(k)) for k in ("x", "y", "width", "height"))
        return x, y, x + w, y + h
    if tag == "text":
        return (float(el.get("x")), float(el.get("y"))) * 2
    return None


def _drop(el, box, mine, others):
    """True when an element lies wholly outside the crop box, or touches another circuit's group box and none of `mine`."""
    e = _extent(el)
    if e is None:
        return False

    def touches(b):
        return e[2] >= b[0] and e[0] <= b[2] and e[3] >= b[1] and e[1] <= b[3]
    return not touches(box) or any(map(touches, others)) and not any(map(touches, mine))


def _prune(el, box, mine, others):
    for ch in list(el):
        _prune(ch, box, mine, others)
        empty = ch.tag == f"{{{SVG}}}g" and not any(c.tag != f"{{{SVG}}}desc" for c in ch)
        if empty or _drop(ch, box, mine, others):
            el.remove(ch)


def crop(svg, box, title, sha, pad=PAD, mine=(), others=()):
    """SVG text of one figure: the plot `svg` cut to `box` (mm), stamped with the sheet's hash.

    What touches one of the `others` group boxes and none of `mine` is left out."""
    ET.register_namespace("", SVG)
    root = ET.fromstring(svg)
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    for ch in list(root):
        if ch.tag in (f"{{{SVG}}}title", f"{{{SVG}}}desc"):
            root.remove(ch)
    _prune(root, (x0, y0, x1, y1), mine, others)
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
    every = boxes(text)
    for name, titles in circuits(sheet).items():
        mine = [every[t] for t in titles]
        box = tuple(f(b[k] for b in mine) for k, f in enumerate((min, min, max, max)))
        out[f"{name}.svg"] = crop(svg, box, f"{sheet.stem}: {name}", sha, mine=mine, others=[b for t, b in every.items() if t not in titles])
    return out


def stale(root=ROOT):
    """(figures checked, problems) over every block that has a figures/ directory."""
    n, problems = 0, []
    for d in sorted((Path(root) / "blocks").glob("*/figures")):
        sheet = d.parent / f"{d.parent.name}.kicad_sch"
        try:
            want = {"sheet.svg"} | {f"{c}.svg" for c in circuits(sheet)}
        except ValueError as e:
            problems.append(f"{d.parent.name}: {e}")
            continue
        have = {f.name for f in d.glob("*.svg")}
        problems += [f"{d.parent.name}: {f} is missing" for f in sorted(want - have)]
        problems += [f"{d.parent.name}: {f} is not in figures.toml" for f in sorted(have - want)]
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
    try:
        done = figures(sheet, plot(sheet))
    except ValueError as e:
        print(f"FAIL: {e}")
        return 1
    out = sheet.parent / "figures"
    out.mkdir(exist_ok=True)
    for name, text in done.items():
        (out / name).write_text(text, encoding="utf-8")
        print(f"{(out / name).relative_to(root)} | {len(text) // 1024} KiB")
    for f in sorted(set(out.glob("*.svg")) - {out / n for n in done}):
        print(f"NOTE: {f.relative_to(root)} is not in figures.toml: delete it")
    if len(done) == 1:
        print(f"NOTE: no figures.toml; the group boxes are {', '.join(boxes(sheet.read_text(encoding='utf-8')))}")
    print(f"PASS: {len(done)} figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
