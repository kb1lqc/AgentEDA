"""Rows of a new series part (chip resistors, capacitors) from the reviewed structure of its sister parts.

    python -m eda.extract.sibling <Value>
        Prints the rows eda.intake would add and the ones it must ask about. Writes nothing.

A maker prints the same sheet for every size, so a row a sister part already holds says where to look. Three ways, each
of which must first give the sister's own stored numbers back from the sister's own page:
  same block   the ruled block of the table the sister's row cites is printed word for word in the new sheet: same row
  same cell    the sister's cite quotes the printed cell, '(1.6+/-0.1)': the cell under the same heading of the new sheet
  same column  the sister's cite names its type code (row ERA3A) or, in a table by size, its row is that size's: the
               ruled cell under the same heading on the new part's own row (a merged cell counts for each row it spans)
A block that repeats under several titles ('ERJ 2RK, 3EK series: +/-1 %') counts only under the title that names the part.
Sister parts that disagree, a block that differs, or a size in the cite that is not the new part's size: a question.
"""

import re
import sys

from .. import audit as A
from . import ds_index as D
from . import grid as G
from . import rows as R

FILE = re.compile(r"^DS (PDF )?p\.(\d+)(?: \(([^()]+\.pdf)\))?, (.*)$")
FIELDS = ("min", "typ", "max")
_DOC = {}


def doc(pdf):
    """[{lines: [{text, cells, y}], rules}] per page of a PDF; read once."""
    if pdf not in _DOC:
        rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
        pgs = D.parse_bbox(xhtml) if rc == 0 else []
        printed, _ = D.printed_pages(pgs)
        out = []
        for n, pg in enumerate(pgs, 1):
            lines = []
            for ln in R.page_lines(pg):
                cells = []
                for w in sorted(ln["words"], key=lambda w: w[0]):
                    if cells and w[0] - cells[-1][-1][2] < 5:
                        cells[-1].append(w)
                    else:
                        cells.append([w])
                cells = [(ws[0][0], ws[-1][2], flat(" ".join(w[4] for w in ws))) for ws in cells]
                lines.append({"text": flat(" ".join(w[4] for w in ln["words"])), "cells": cells, "y": ln["ymid"]})
            out.append({"n": n, "printed": printed.get(n), "lines": lines, "w": pg["w"], "h": pg["h"]})
        _DOC[pdf] = out
    return _DOC[pdf]


def flat(t):
    from ..intake import plain
    t = plain(R.clean(t).replace("\u3000", " ").replace("\u2103", "\u00b0C").replace("\uff1a", ":"))
    return re.sub(r"\s+", " ", t).strip()


def tight(t):
    return re.sub(r"[^a-z0-9.%+/-]", "", flat(t).lower())


def find_page(pages, number, pdf_page):
    """The page a cite names: its PDF page, or its printed number (else that PDF page)."""
    if not pdf_page:
        for p in pages:
            if str(p["printed"]) == str(number):
                return p
    return pages[number - 1] if 0 < number <= len(pages) else None


def blocks(pdf, page):
    """[text] of the parts of a page between full-width horizontal rules, top to bottom."""
    if "blocks" not in page:
        hs = (G.page_rules(pdf, page["n"]) or ([], []))[0]
        wide = {}
        for y, x0, x1 in ((h[0], h[1], h[2]) for h in hs):
            wide.setdefault(round(y), []).append((x0, x1))
        full = 0.75 * max((max(b for _, b in v) - min(a for a, _ in v) for v in wide.values()), default=page["w"])
        cuts = sorted(y for y, v in wide.items() if sum(b - a for a, b in v) > full)
        cuts = [0] + [y for y in cuts] + [page["h"]]
        out, at = [], []
        for lo, hi in zip(cuts, cuts[1:]):
            t = " | ".join(ln["text"] for ln in page["lines"] if lo < ln["y"] <= hi)
            if t:
                out.append(t)
                at.append(lo)
        page["blocks"], page["block_y"] = out, at
    return page["blocks"]


def words_in(t):
    return set(re.findall(r"[a-z0-9]{2,}", flat(t).lower()))


def titled(pdf, page, value):
    """[(block, whether a series title names the part)] of a page: under titles, only the blocks whose title names it best."""
    bs = blocks(pdf, page)
    lines = [series_line(page, y) for y in page["block_y"]]
    best = max((named_in(t, value) for t in lines), default=0)
    if not any(lines):
        return [(b, False) for b in bs]
    return [(b, bool(t)) for b, t in zip(bs, lines) if not t or best and named_in(t, value) == best]


def block_of(pdf, page, cite, value):
    """The block a cite points into: the only one that holds the most words of the cite's text, and most of them."""
    want = words_in(re.sub(r"\([^()]*\)", " ", cite))
    m = re.search(r"No\.\s?(\d+)", cite)
    best = []
    for b, _ in titled(pdf, page, value):
        if m and not re.search(rf"(?:^|\| ){m[1]} ", b):
            continue
        n = len(want & words_in(b))
        best.append((n, b))
    best.sort(key=lambda x: -x[0])
    if not best or best[0][0] < 0.5 * len(want) or len(best) > 1 and best[1][0] == best[0][0]:
        return None
    return best[0][1]


NUMBER = r"[-+]?\d+(?:\.\d+)?"


def parse(t):
    """({min/typ/max: number}, unit text) of a printed cell of a passive's sheet, or None."""
    t = flat(t).replace(" ", "")
    t = re.sub(r"^DC(?=\d)", "", t)
    m = re.fullmatch(rf"({NUMBER})\+/-(\d+(?:\.\d+)?)([a-zA-Z%/]*)", t)
    if m:
        a, b = float(m[1]), float(m[2])
        return {"min": a - b, "typ": a, "max": a + b}, m[3]
    m = re.fullmatch(r"\+/-(\d+(?:\.\d+)?)([a-zA-Z%/]*)", t)
    if m:
        return {"min": -float(m[1]), "max": float(m[1])}, m[2]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\+(\d+(?:\.\d+)?)/-(\d+(?:\.\d+)?)([a-zA-Z%/]*)", t)
    if m:
        a = float(m[1])
        return {"min": a - float(m[3]), "typ": a, "max": a + float(m[2])}, m[4]
    t = re.sub(r"\*\d+(?=\(|$)|\(E\d+(?:,E\d+)*\)$", "", t)
    m = re.fullmatch(rf"({NUMBER})([kM]?)to({NUMBER})([kM]?)", t)
    if m and (m[2] or m[4]):  # a resistance range: 10 to 2.2 M
        scale = {"": 1, "k": 1e3, "M": 1e6}
        return {"min": float(m[1]) * scale[m[2]], "max": float(m[3]) * scale[m[4]]}, ""
    m = re.fullmatch(rf"({NUMBER})to({NUMBER})([a-zA-Z%/]*)", t)
    if m:
        return {"min": float(m[1]), "max": float(m[2])}, m[3]
    m = re.fullmatch(rf"({NUMBER})(min|max)\.?", t)
    if m:
        return {m[2]: float(m[1])}, ""
    m = re.fullmatch(rf"({NUMBER})([a-zA-Z%/]*)", t)
    if m:
        return {"any": float(m[1])}, m[2]
    return None


def same_unit(printed, stored):
    return A.norm_unit(printed) == A.norm_unit(stored)


def shape(cell, row):
    """How a stored row was made from its printed cell: a function cell text -> fields, checked on this very cell.
    None when the stored numbers do not come out of the cell."""
    if "text" in row and not any(k in row for k in FIELDS):
        return (lambda t: {"text": t, "unit": row.get("unit", "")} if t else None) if cell and cell == row["text"] else None
    got = parse(cell)
    if not got:
        return None
    vals, unit = got
    have = {k: row[k] for k in FIELDS if k in row}
    if "any" in vals:
        if len(have) != 1:
            return None
        (only, v), = have.items()
        if not A.close(v, vals["any"]):
            return None
        make = lambda x: {only: x["any"]} if "any" in x else None  # noqa: E731
    else:
        if not set(have) <= set(vals) or not have or not all(abs(vals[k] - v) < 1e-9 for k, v in have.items()):
            return None
        if set(vals) - set(have) - {"typ"}:
            return None
        make = lambda x: {k: x[k] for k in ("min", "typ", "max") if k in x and (k in have or k != "typ")}  # noqa: E731
    if unit and row.get("unit") and not same_unit(unit, row["unit"]):
        return None

    def apply(text):
        new = parse(text)
        fields = make(new[0]) if new else None
        if not fields:
            return None
        u = row.get("unit", "")
        if new[1] and unit:
            u = u if same_unit(new[1], u) else A.norm_unit(new[1])
        elif bool(new[1]) != bool(unit):
            return None
        return {**{k: tidy(v) for k, v in fields.items()}, "unit": u}
    return apply


def tidy(v):
    v = round(v, 9)
    return int(v) if v.is_integer() else v


def quoted_cell(src, page, row, cite, new_pages):
    """same cell: (fields, new page, new cell text) or a reason."""
    quotes = [q for q in re.findall(r"\(((?:[^()]|\([^()]*\))*)\)", cite) if re.search(r"\d", q)]
    for q in quotes:
        hits = [(i, j) for i, ln in enumerate(page["lines"]) for j, c in enumerate(ln["cells"]) if tight(c[2]) == tight(q)]
        good = []
        for i, j in hits:
            cell = page["lines"][i]["cells"][j]
            make = shape(cell[2], row)
            if not make:
                continue
            for up in (1, 2, 3):
                if i - up < 0 or len(page["lines"][i - up]["cells"]) < 2:
                    continue
                head = page["lines"][i - up]
                if re.search(r"\d\.\d", head["text"]):
                    continue
                under = [c for c in head["cells"] if min(c[1], cell[1]) - max(c[0], cell[0]) > 0
                         or abs((c[0] + c[1]) / 2 - (cell[0] + cell[1]) / 2) < 12]
                name = tight(under[0][2]) if len(under) == 1 else ""
                label = tight(re.split(r"\(", cite.split(", ", 1)[-1])[0])
                if not name or name not in label and not label.endswith(name) and label not in name:
                    continue
                for np in new_pages[:4]:
                    for k, ln in enumerate(np["lines"]):
                        if ln["text"] == head["text"] and k + up < len(np["lines"]):
                            row2 = np["lines"][k + up]["cells"]
                            near = [c for c in row2 if abs((c[0] + c[1]) / 2 - (cell[0] + cell[1]) / 2) < 14]
                            if len(row2) == len(page["lines"][i]["cells"]) and len(near) == 1:
                                f = make(near[0][2])
                                if f:
                                    good.append((f, np["n"], near[0][2], q))
        if good and all(g[0] == good[0][0] for g in good):
            return good[0]
    return None


def norm_name(value):
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def code(cell):
    """The type code a cell prints: 'ERJ3E (0603)' -> ERJ3E."""
    return norm_name(re.sub(r"\(.*?\)", "", cell))


def by_label(page, row, cite, old, new):
    """same column: [(fields, x centre, new label, new text)] candidates on the new part's line."""
    out = []
    for label in {t for t in re.findall(r"[A-Z0-9]{4,}", cite) if norm_name(old).startswith(t)}:
        for ln in page["lines"]:
            at = [c for c in ln["cells"] if code(c[2]) == label]
            if len(at) != 1:
                continue
            twin = [(m, c) for m in page["lines"] for c in m["cells"]
                    if len(code(c[2])) >= 4 and norm_name(new).startswith(code(c[2])) and abs(c[0] - at[0][0]) < 8]
            if len(twin) != 1 or len(twin[0][0]["cells"]) != len(ln["cells"]):
                continue
            other = twin[0][0]["cells"]
            for c, d in zip(ln["cells"], other):
                make = shape(c[2], row)
                if make and abs((c[0] + c[1]) - (d[0] + d[1])) < 24 and make(d[2]):
                    out.append((make(d[2]), round((c[0] + c[1]) / 2), code(twin[0][1][2]), label))
    return out


def ruled(pdf, page):
    if "ruled" not in page:
        page["ruled"] = G.page_rules(pdf, page["n"]) or ([], [])
    return page["ruled"]


def cell_at(pdf, page, x, y):
    """(x0, y0, x1, y1) of the ruled cell around a point; the page edge where no rule is."""
    hs, vs = ruled(pdf, page)
    ys = [h[0] for h in hs if h[1] - 2 <= x <= h[2] + 2]
    xs = [v[0] for v in vs if v[1] - 2 <= y <= v[2] + 2]
    return (max([a for a in xs if a < x], default=0), max([a for a in ys if a < y], default=0),
            min([a for a in xs if a > x], default=page["w"]), min([a for a in ys if a > y], default=page["h"]))


def cell_text(page, box):
    return " ".join(c[2] for ln in page["lines"] if box[1] < ln["y"] < box[3]
                    for c in ln["cells"] if box[0] < (c[0] + c[1]) / 2 < box[2])


def row_cells(pdf, page, x, y):
    """[(heading, cell text)] of the ruled table row through a label at (x, y), or [] when no heading cell is above it."""
    box = cell_at(pdf, page, x, y)
    for _ in range(40):
        if box[1] <= 0:
            return []
        box = cell_at(pdf, page, x, box[1] - 1)
        if re.search(r"(?i)part no|\(inch\)|inch size", cell_text(page, box)):
            break
    else:
        return []
    cuts = [0] + sorted({v[0] for v in ruled(pdf, page)[1] if v[1] - 2 <= y <= v[2] + 2}) + [page["w"]]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a > 6:
            out.append((cell_text(page, (a, box[1], b, box[3])), cell_text(page, cell_at(pdf, page, (a + b) / 2, y))))
    return out


def label_at(pages, wanted):
    """[(page, x, y, label text)] of the printed cells wanted(text) accepts."""
    return [(p, (c[0] + c[1]) / 2, ln["y"], c[2]) for p in pages for ln in p["lines"] for c in ln["cells"] if wanted(c[2])]


def type_code(text, value):
    """The type code of a part in a cell that may also print 'NRFND': 'NRFND ERJ8EN' -> ERJ8EN, or ''."""
    return next((t for t in re.findall(r"[A-Z0-9]{4,}", text) if norm_name(value).startswith(t)), "")


def inch(pdf, value):
    """The inch size code printed in the cell of a part's type code: ERJ3EK (0603), or None."""
    got = {m for p, x, y, _ in label_at(doc(pdf), lambda t: type_code(t, value))
           for m in re.findall(r"\((0\d{3,4}|[12]\d{3})\)", cell_text(p, cell_at(pdf, p, x, y)))}
    return got.pop() if len(got) == 1 else None


def by_ruling(src, page, row, cite, old, new, pdf, pages, sizes):
    """same column, in ruled cells: (fields, page number, heading, new label) or None."""
    column = re.search(r"\bcolumn (\w+)$", cite)
    names = [t for t in re.findall(r"[A-Z0-9]{4,}", cite) if norm_name(old).startswith(t)]
    if names:
        mine = lambda t: type_code(t, old) == names[0]  # noqa: E731
    elif all(sizes) and f"({sizes[0]})" in cite or all(sizes) and re.search(rf"\b{sizes[0]} \(", cite):
        mine = lambda t: re.fullmatch(rf"\d{{4}} \({sizes[0]}\)", t)  # noqa: E731
    else:
        return None

    def under(cells):
        if column:
            return [c for c in cells if column[1] in c[0].split()]
        score = [(len(words_in(c[0]) & words_in(cite)) / len(words_in(c[0])), c) for c in cells if words_in(c[0])]
        top = max((s for s, _ in score), default=0)
        return [c for s, c in score if s == top and s >= 0.8]

    at = label_at([page], mine)
    if len(at) != 1:
        return None
    cells = under(row_cells(src, *at[0][:3]))
    make = shape(cells[0][1], row) if len(cells) == 1 else None
    if not make:
        return None
    if names:
        twin = label_at(pages, lambda t: type_code(t, new))
    else:
        twin = label_at(pages, lambda t: re.fullmatch(rf"\d{{4}} \({sizes[1]}\)", t))
    good = []
    for p, x, y, text in twin:
        other = [c for c in row_cells(pdf, p, x, y) if c[0] == cells[0][0]]
        if len(other) == 1:
            good.append((make(other[0][1]), p["n"], other[0][0], type_code(text, new) if names else text))
    if not good or not good[0][0] or any(g[0] != good[0][0] for g in good):
        return None  # the heading is under two tables, or the new cell is not of the same form
    return good[0]


def series_line(page, y):
    """The nearest 'ERJ 2RK, 3EK series: ...' line above y, or ''."""
    return next((ln["text"] for ln in reversed(page["lines"]) if ln["y"] < y and re.search(r"\bseries ?:", ln["text"])), "")


def named_in(line, value):
    """How long a code of the line names this part: 'ERJ 2R' 2, 'ERJ ... 2RK' 3 for ERJ-2RKF; 0 when none does."""
    v = norm_name(value)
    return max((len(t) for t in re.findall(r"\b\d+[A-Z]+\b", line.split("series")[0]) if t in v), default=0)


def for_type(text, value):
    """False when the text is printed for other type codes: 'ERA1A, 2A : +125 degC' for ERA-6AEB."""
    v = norm_name(value)
    codes = []
    for m in re.finditer(rf"\b{v[:3]}(\d?[A-Z]*\d*[A-Z]*(?:, ?\d+[A-Z]+)*)(?= ?:)", text):
        codes += [v[:3] + c.strip() for c in m[1].split(",")]
    return not codes or any(v.startswith(c) for c in codes)


def amounts(text):
    """The numbers of a conditions text with their units, without page remarks and size codes."""
    text = re.sub(r"\d{4} \(\d{4,5}\)", "", PAGE_REMARK.sub("", text))
    return {(m[1], m[2]) for m in re.finditer(r"(\d+(?:\.\d+)?)\s*([A-Za-z%]*)", text)}


def part_bound(rows, value):
    """True when the sister parts' conditions hold numbers that depend on the part: they differ, or say so."""
    texts = [r["conditions"] for r in rows if for_type(r["conditions"], value)]
    sets = sorted((amounts(t) for t in texts), key=len)
    return any(re.search(r"\bthis (?:size|part)\b", t) for t in texts) or any(not a <= b for a, b in zip(sets, sets[1:]))


PAGE_REMARK = re.compile(r"\s*\((?:DS|catalog) (?:PDF )?p\.(?:[^()]|\([^()]*\))*\)")


def base(key, row=None):
    """A key without what told two sheets of one part apart: _c0g, or the capacitance code of the sheet's part (_682)."""
    key = re.sub(r"_(c0g|x7r)$", "", key)
    m = re.search(r"_(\d{3})$", key)
    if m and any(m[1] in p for p in (row or {}).get("parts", [])):
        key = key[:-4]
    return key


def facts_of(row):
    return {**{k: row[k] for k in (*FIELDS, "text", "min_ref", "max_ref") if k in row}, "unit": row.get("unit", "")}


def sources(maker, value, category, root):
    """[(value, data, {pdf name: path})] of the maker's other series parts of a category whose sheets are here."""
    from ..part import read_toml
    out = []
    for f in sorted((root / "parts").glob("*/*/component.toml")):
        d = read_toml(f)
        p = d.get("part", {})
        if f.parent.name == value or f.parent.parent.name != maker or p.get("category") != category or not p.get("series"):
            continue
        pdfs = {"": root / p.get("datasheet_file", "-"), **{n: root / "docs/datasheets" / n for n in d.get("sources", {})}}
        out.append((f.parent.name, d, {n: str(x) for n, x in pdfs.items() if x.is_file()}))
    return out


def pins(sis, pdf):
    """{(number, name): (function, cite)} every sister part gives alike, where the text the cite names is on the same
    page of the new sheet."""
    got, pages = {}, doc(pdf)
    for _, d, _ in sis:
        for p in d.get("pin", []):
            got.setdefault((str(p["number"]), p["name"]), set()).add((p.get("function", ""), p.get("cite", "")))
    out = {}
    for k, v in got.items():
        funcs = {f for f, _ in v}
        for cite in sorted(c for _, c in v):
            m = FILE.match(cite)
            page = find_page(pages, int(m[2]), bool(m[1])) if m and not m[3] else None
            if len(funcs) == 1 and page and tight(m[4].split(",")[0]) in tight(" ".join(ln["text"] for ln in page["lines"])):
                out[k] = (funcs.pop(), cite)
                break
    return out


def propose(value, data, pdfs, maker, root):
    """({key: row}, [question]) for the sheets pdfs = {"" (the datasheet) or second sheet name: path} of a new part."""
    from ..intake import ORIGIN, plain
    sis = sources(maker, value, data["part"].get("category"), root)
    new, ask = {}, []
    for name, pdf in pdfs.items():
        pages = doc(pdf)
        front = " ".join(ln["text"] for p in pages[:2] for ln in p["lines"])
        groups = {}
        for old, d, theirs in sis:
            for key, row in d.get("param", {}).items():
                m = FILE.match(row.get("cite", ""))
                if not m or (m[3] or "") not in theirs or row.get("curve"):
                    continue
                if m[3] and m[3] != name and m[3] in pdfs:
                    continue  # the new part has that very sheet: read it there
                if name and m[3] != name and any(name in t for _, _, t in sis) and not row.get("dielectric"):
                    continue  # a sheet the sisters use too, and this row of theirs is not from it
                if row.get("dielectric") and row["dielectric"] not in front:
                    continue
                src = theirs[m[3] or ""]
                page = find_page(doc(src), int(m[2]), bool(m[1]))
                if page:
                    groups.setdefault(base(key, row), []).append((old, key, row, src, page, m[4]))
        size, rare = None, []
        inches = {old: inch(theirs.get("", ""), old) if theirs.get("") else None for old, _, theirs in sis}
        mine = inch(pdfs[""], value) if pdfs.get("") else None
        ranges = {old: d.get("param", {}).get("res_range", {}) for old, d, _ in sis}
        for key in sorted(groups, key=lambda k: (not re.match(r"length|width|res_range", k))):
            found, by_x = [], []
            for old, okey, row, src, page, cite in groups[key]:
                sized = re.search(r"(\d\.\d+)x(\d\.\d+)", cite)
                if sized and (size is None or (float(sized[1]), float(sized[2])) != size):
                    continue
                got = quoted_cell(src, page, row, cite, pages)
                if got:
                    f, n, text, q = got
                    found.append((f, n, row, okey, cite.replace(q, plain(text)), old))
                    continue
                got = by_ruling(src, page, row, cite, old, value, pdf, pages, (inches[old], mine))
                if got:
                    f, n, head, lab = got
                    r = ranges[old]
                    if re.search(r"ohm to [\d.]+ ?[kM]?ohm", row["name"] + row["conditions"]) and \
                            any(r.get(x) != new.get("res_range", {}).get(x) for x in ("min", "max")):
                        continue  # its words name the sister's resistance range
                    swap = lambda t: re.sub(rf"\b\d{{4}} \({inches[old]}\)|\b{inches[old]} \(\d{{4}}\)|\({inches[old]}\)",  # noqa: E731, B023
                                            lab if "(" in lab else f"({mine})", t) if inches[old] and mine else t
                    where = re.split(r"; DS |, (?=[^,]*\b(?:row|column)\b)", swap(cite))[0]
                    if words_in(head) - words_in(where):
                        where += ", " + head
                    found.append((f, n, dict(row, conditions=swap(row["conditions"])), okey, f"{where}, {lab} row", old))
                    continue
                if any(x in row for x in FIELDS) and re.search(r"\(\s*[-+\d][^()]*\)\s*$", cite) and not sized:
                    continue  # the cite quotes a printed cell that was not found again: not a case for the block rule
                if src == pdf:
                    label = [t for t in re.findall(r"[A-Z0-9]{4,}", cite) if norm_name(old).startswith(t)]
                    if label:
                        by_x += [(x, f, n2, lab, row, okey, cite, old) for f, x, n2, lab in by_label(page, row, cite, old, value)]
                        continue
                    if re.search(r"\brow\b", cite):
                        continue
                    b = block_of(src, page, cite, old)
                    if b and (b, True) in titled(src, page, old) and (b, True) in titled(src, page, value):
                        found.append((facts_of(row), page["n"], row, okey, cite, old))
                        continue
                    users = [v for v, _, t in sis if t.get("") == src]
                    if len(users) < 2 or {g[0] for g in groups[key]} < set(users):
                        continue  # one sheet for several parts: only what every one of them holds is general
                b = block_of(src, page, cite, old)
                if not b:
                    continue
                near = [p for p in pages if (b, True) in titled(pdf, p, value) and (b, True) in titled(src, page, old)
                        or abs(p["n"] - page["n"]) <= 3 and (b, False) in titled(pdf, p, value)]
                if len(near) == 1:
                    found.append((facts_of(row), near[0]["n"], row, okey, cite, old))
            if by_x and not found:
                olds = {b[7] for b in by_x}
                xs = [x for x in {b[0] for b in by_x} if {b[7] for b in by_x if abs(b[0] - x) < 6} == olds]
                xs = [x for i, x in enumerate(sorted(xs)) if i == 0 or x - sorted(xs)[i - 1] > 6]
                if len(xs) == 1:
                    for x, f, n2, lab, row, okey, cite, old in by_x:
                        if abs(x - xs[0]) < 6:
                            found.append((f, None, row, okey, cite.replace(lab, n2), old))
            told = found
            found = [x for x in found if for_type(x[2]["conditions"], value)]
            label = groups[key][0][2]["name"]
            why = ""
            facts = {repr(sorted((k, str(v)) for k, v in f[0].items())) for f in found}
            if told and not found:
                why = "the sister parts' conditions name other types than this one"
            elif found and part_bound([g[2] for g in groups[key] if g[2].get("dielectric") == found[0][2].get("dielectric")], value):
                why = "the sister parts' conditions differ in a number: which holds for this part?"
            elif not found:
                why = "printed differently from the sister parts"
            elif len(facts) > 1:
                why = "the sister parts disagree on this row"
            f = found[0] if found else None
            if f and not why:
                kinds = {(x[2]["kind"], x[2]["scope"], x[2].get("dielectric")) for x in found}
                conds = {x[2]["conditions"] for x in found}
                if len(kinds) > 1 or len(conds) > 1:
                    # the row itself is settled, its words are not: take the sister that agrees with most
                    best = max(found, key=lambda x: -100 * len(amounts(x[2]["conditions"])) + sum((x[2]["kind"], x[2]["scope"]) == (y[2]["kind"], y[2]["scope"]) for y in found))
                    if len({(k, s) for k, s, _ in kinds}) > 1:
                        why = "the sister parts disagree on its kind or scope"
                    f = best
                if PAGE_REMARK.search(f[2]["conditions"]):
                    same = [x for x in found if not PAGE_REMARK.search(x[2]["conditions"])]
                    if same:
                        f = same[0]
            if why == "printed differently from the sister parts" and len({g[0] for g in groups[key]}) < 0.5 * len(sis):
                rare.append(key)
            elif why:
                ask.append({"about": "sibling", "page": "-", "table": f"sister parts {maker}", "label": f"{key} {label}",
                            "printed": plain(groups[key][0][5])[:80], "why": why})
            if why:
                continue
            fields, n, row, okey, cite, old = f
            cite = re.sub(r"\s*= [\d.]+$", "", cite)  # the sister's own number
            out = {"name": row["name"]}
            if row.get("symbol"):
                out["symbol"] = row["symbol"]
            if row.get("parts"):
                m = re.search(r"\b(GCM[A-Z0-9]{10,}?)(?=[_ -]|\b)", pages[0]["lines"][0]["text"] + " " + (name or pdf.rsplit("/", 1)[-1]))
                if m:
                    out["parts"] = [m[1]]
            if row.get("dielectric"):
                out["dielectric"] = row["dielectric"]
            page = next((p for p in pages if p["n"] == n), None) if n else find_page(pages, int(FILE.match(row["cite"])[2]), "PDF" in row["cite"][:7])
            num = f"p.{page['printed']}" if page["printed"] and "PDF" not in row["cite"][:7] else f"PDF p.{page['n']}"
            out.update(kind=row["kind"], scope=row["scope"], **{k: v for k, v in fields.items() if k != "unit"}, unit=fields["unit"],
                       conditions=PAGE_REMARK.sub("", row["conditions"]),
                       cite=f"DS {num}{f' ({name})' if name else ''}, {cite}", origin=ORIGIN)
            k = key if not name or not re.search(r"_(c0g|x7r)$", okey) else okey
            if k in new or k in (data.get("param") or {}):
                pf = re.findall(r"\d{3}(?=[A-Z])", (out.get("parts") or [""])[0])
                k = key + "_" + (row.get("dielectric") or (pf or ["x2"])[-1]).lower() if name else k
            if k in (data.get("param") or {}) or k in new:
                continue
            new[k] = out
            if size is None and {"length", "width"} <= new.keys():
                size = (new["length"].get("typ"), new["width"].get("typ"))
        if rare:
            ask.append({"about": "sibling", "page": "-", "table": f"sister parts {maker}", "label": f"{len(rare)} rows only some hold",
                        "printed": ", ".join(rare)[:200], "why": "does this sheet print any of them?"})
    return new, ask


def main(argv=None):
    from ..part import ROOT, find, read_toml
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    folder = find(args[0])[0]
    data = read_toml(folder / "component.toml")
    pdfs = {"": ROOT / data["part"]["datasheet_file"], **{n: ROOT / "docs/datasheets" / n for n in data.get("sources", {})}}
    new, ask = propose(args[0], dict(data, param={}), {n: str(p) for n, p in pdfs.items() if p.is_file()}, folder.parent.name, ROOT)
    for k, r in new.items():
        print(f"{k} | {' / '.join(str(r.get(f, '-')) for f in FIELDS)} {r['unit']} | {r['cite']}")
    for q in ask:
        print(f"ASK | {q['label']} | {q['why']}")
    print(f"{len(new)} rows, {len(ask)} questions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
