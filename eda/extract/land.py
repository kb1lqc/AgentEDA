"""Land pattern dimensions from a package drawing's 'Land pattern example', for the [land] map of a part.

    python -m eda.extract.land <Value>
        Prints the land rows eda.intake would write, or why it cannot. Writes nothing.

Reads Texas Instruments drawings (DGK0008A and the like): two rows of leads, dimensions in mm in brackets, a count in
front of the repeated ones. The count says what a dimension is, so the footprint is never looked at and
eda.kicad.land_check stays an independent check:
  NX (a), NX (b)   one pad: the side shorter than the pitch lies along the row (pad_w), the other across it (pad_l)
  (N-2)X (p)       the pitch: N positions in two rows have N-2 steps
  (s)              the only plain dimension longer than a pad: centre to centre of the rows (row_span)
A drawing that prints anything else (an exposed pad, inches, two candidates) is a question.
"""

import re
import sys

from . import ds_index as D
from . import ink as I
from . import rows as R

CODE = re.compile(r"\b([A-Z]{1,4}\d{4}[A-Z])\b")
DIM = re.compile(r"^(?:(\d+)X\s*)?\((\d*\.\d+)\s*\)$")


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
        dims = []
        for ln in lines:
            if ln["ymid"] > y:
                break
            ws = sorted(ln["words"], key=lambda w: w[0])
            for i, w in enumerate(ws):
                text, box = w[4], w
                if re.fullmatch(r"\d+X", text) and i + 1 < len(ws) and ws[i + 1][0] - w[2] < 8:
                    continue
                if i and re.fullmatch(r"\d+X", ws[i - 1][4]) and w[0] - ws[i - 1][2] < 8:
                    text = ws[i - 1][4] + " " + text
                m = DIM.match(text)
                if m:
                    dims.append((int(m[1]) if m[1] else None, float(m[2]), box))
        out.append({"page": pn, "printed": printed.get(pn), "code": min(codes) if len(codes) == 1 else None, "dims": dims})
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


NAMES = {"pad_count": "Land pattern pad count", "positions": "Land pattern pad positions",
         "pad_w": "Land pad width (side along the row)", "pad_l": "Land pad length (side across the row)",
         "pitch": "Land pad pitch", "row_span": "Land row span (centre to centre of opposite rows)"}


def propose(data, pdf):
    """(toml text to append, [new keys], [question]) for a part without a [land] map."""
    from ..intake import ORIGIN, toml_table
    if data.get("land") or data["part"].get("kelvin"):
        return "", [], []
    ask = lambda why: ("", [], [{"about": "land", "page": "-", "table": "land pattern", "label": data["part"].get("package", ""),  # noqa: E731
                                 "printed": "-", "why": why}])
    found = drawings(pdf)
    if not found:
        return ask("no land pattern example with printed dimensions was found")
    package = data["part"].get("package", "")
    mine = [d for d in found if d["code"] and d["code"] in package] or \
        [d for d in found if d["code"] and re.search(rf"\b{re.match('[A-Z]+', d['code'])[0]}\b", package)] or \
        (found if len(found) == 1 else [])
    if len(mine) != 1:
        return ask("which land pattern drawing is this package? " + ", ".join(f"{d['code']} (PDF p.{d['page']})" for d in found))
    d = mine[0]
    got, why = solve(d["dims"], len(data.get("pin", [])))
    if not got:
        return ask(f"PDF p.{d['page']}: {why}")
    row = [{"page": d["page"], "why": [], "boxes": {"typ": [w for _, _, w in d["dims"]]}}]
    I.confirm(pdf, row)
    if row[0]["why"]:
        return ask(f"PDF p.{d['page']}: {row[0]['why'][0]}")
    page = f"p.{d['printed']}" if d["printed"] else f"PDF p.{d['page']}"
    taken, out, land = set(data.get("param") or {}), "", {}
    for q, (v, shown) in got.items():
        key = "land_" + q
        if key in taken:
            return ask(f"[param.{key}] exists but no [land] map names it")
        land[q] = key
        out += "\n" + toml_table(f"param.{key}", {
            "name": NAMES[q], "kind": "mechanical", "scope": "na", "typ": v, "unit": "" if q in ("pad_count", "positions") else "mm",
            "conditions": "Example board layout, land pattern example",
            "cite": f"DS {page}, Example Board Layout {d['code'] or ''}, Land Pattern Example, {shown}".replace("  ", " "),
            "origin": ORIGIN})
    return out + "\n" + toml_table("land", land), list(land.values()), []


def main(argv=None):
    from ..part import ROOT, find, read_toml
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    data = read_toml(find(args[0])[0] / "component.toml")
    text, keys, ask = propose(dict(data, land=None, param={}), str(ROOT / data["part"]["datasheet_file"]))
    print(text.strip() or "; ".join(q["why"] for q in ask))
    print(f"{len(keys)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
