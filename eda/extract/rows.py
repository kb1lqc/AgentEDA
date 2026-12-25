"""Read a datasheet's parameter tables into rows, from the text layer and the ruling lines. No model, no guessing.

    python -m eda.extract.rows <datasheet.pdf> [--pages <a>-<b>] [--package <text>] [--out <file.json>]
        One line per table row found: `READY|ASK | p.<n> | <table> | <symbol> | <name> | <conditions> | <min / typ /
        max unit> | <why, for ASK>`, then a count. --out writes the rows as JSON. --package names the package whose
        column is read in a table with one column per package (thermal information).

How a row is read:
  1. A header line with two or more of MIN, TYP (NOM), MAX in order, or one VALUE column, starts a table; the next
     header, section title or footnote ends it.
  2. Columns are the white channels no word of the table crosses; value columns are the header words' positions. Each
     column gets its role (symbol, name, conditions, unit) from the header above it, else from what it holds.
  3. A row is a line with a number in a value column. Its label, condition and unit cells are bounded by the ruling lines
     that cross those columns (a cell merged over several rows belongs to each), else by the neighbouring rows.
  4. Two readers must agree on each number: the text layer's characters and eda.extract.ink, which reads the glyphs of the
     rendered page.

READY  every number parses, sits squarely under one column header and is confirmed by the ink reader; the unit is known;
       the row has a name or symbol; and no other row of the table has the same labels.
ASK    anything else, with the reason. An ASK row is a question for the model (eda.intake), never a value in a part.
"""

import argparse
import json
import re
import sys

from .. import audit as A
from . import ds_index as D
from . import grid as G

COLS = {"min": "min", "minimum": "min", "typ": "typ", "typical": "typ", "nom": "typ", "nominal": "typ", "max": "max",
        "maximum": "max"}
CHANNEL = 5.0   # pt: narrowest white channel that separates two columns
SQUARE = 0.42   # of the column spacing: a number further than this from its header is not squarely under it
FOOTNOTE = re.compile(r"^\d{1,2}\) [A-Z]|^\(?\d{1,2}\)\s*$|^\(\d{1,2}\)|^\*\d|^Note")
VALUEISH = re.compile(r"^[(±+\-–—−‑<>≤≥]*[\d.]|^[-–—−‑]{1,3}$|^\(?[+\-–−]?V[A-Za-z0-9+\-–−()]*\)?$|^N/A$|^to$|^[+\-–−±]$")


def mid(w):
    return (w[0] + w[2]) / 2


def ymid(w):
    return (w[1] + w[3]) / 2


def join(words):
    """Words of a cell as text: lines top to bottom, touching words (a symbol and its subscript) joined."""
    lines = []
    for w in sorted(words, key=ymid):
        if lines and ymid(w) - lines[-1][0] <= 5.0 and any(w[0] < v[2] + 3 and w[2] > v[0] - 3 and
                                                          abs(ymid(v) - ymid(w)) > 0.6 for v in lines[-1][1]):
            lines[-1][1].append(w)  # a subscript hangs a little below its line
        elif lines and ymid(w) - lines[-1][0] <= 2.5:
            lines[-1][1].append(w)
        else:
            lines.append([ymid(w), [w]])
    out = []
    for _, ws in lines:
        ws.sort(key=lambda w: w[0])
        text = ws[0][4]
        for a, b in zip(ws, ws[1:]):
            text += ("" if b[0] - a[2] < 0.9 else " ") + b[4]
        out.append(text)
    return clean(" ".join(out))


def clean(t):
    """One character per meaning: the ohm, micro and degree signs and the hyphens PDFs use for a minus or a blank."""
    for a, b in (("\u2126", "\u03a9"), ("\u03bc", "\u00b5"), ("\u00ba", "\u00b0"), ("\u2011", "-"), ("\u2010", "-"), ("\u2212", "-"),
                 ("\u2013", "-"), ("\u2014", "-")):
        t = t.replace(a, b)
    return " ".join(t.split())


def text_lines(words):
    """Number of text lines the words of a cell make (a subscript is part of its line)."""
    ys = sorted(ymid(w) for w in words)
    return 1 + sum(b - a > 4.0 for a, b in zip(ys, ys[1:]))


def headers(lines):
    """[{y0, y1, cols: {min|typ|max|value: x}}] of the table header lines of a page, top to bottom."""
    out = []
    for ln in lines:
        c = {}
        for w in ln["words"]:
            k = COLS.get(re.sub(r"\(\d\)", "", w[4]).lower().strip(".:"))
            if k and k not in c:
                c[k] = mid(w)
        order = [k for k in ("min", "typ", "max") if k in c]
        if len(c) >= 2 and order == sorted(c, key=c.get):
            pass
        elif any(w[4] in ("VALUE", "Value") for w in ln["words"]) and \
                any(re.fullmatch(r"(?i)units?", w[4]) for w in ln["words"]):
            c = {"value": mid(next(w for w in ln["words"] if w[4] in ("VALUE", "Value")))}
        elif any(w[4] in ("METRIC(1)", "METRIC") for w in ln["words"]):
            c = {"value": None}  # thermal information: one column per package, picked below
        else:
            continue
        out.append({"y0": min(w[1] for w in ln["words"]), "y1": max(w[3] for w in ln["words"]), "cols": c,
                    "words": list(ln["words"])})
    return out


def page_lines(page):
    out = D.y_rows(page["lines"])
    for ln in out:
        ln["text"] = join(ln["words"])
    return out


def page_note(lines):
    """The 'at Tj = 25 °C, unless otherwise specified' line printed once above several tables of a page."""
    said_so = lambda ln: re.search(r"(?i)unless otherwise (?:noted|specified)", ln["text"]) and len(ln["text"]) < 160 \
        and "parameters given in" not in ln["text"]  # noqa: E731  (that is the start of a paragraph: eda.intake.setups)
    at = next((i for i in range(len(lines) - 1, -1, -1) if said_so(lines[i])), None)
    if at is None:
        return ""
    first = at
    while first and said_so(lines[first - 1]):
        first -= 1
    return " ".join(ln["text"] for ln in lines[first:at + 1])


def said(cond):
    """The condition lines among the lines between a title and its header, top to bottom (column heads left out). A line
    between two condition lines belongs to the same paragraph and stays."""
    at = [i for i, c in enumerate(cond) if re.search(r"unless otherwise|=|temperature range|\u00b0C", c)]
    return " ".join(reversed(cond[at[0]:at[-1] + 1])) if at else ""


def title_above(lines, head, before=""):
    """(table title, table conditions) printed above a header line."""
    above = [ln for ln in lines if ln["ymid"] < head["y0"] - 1]
    cond = []
    for ln in reversed(above):
        t = " ".join(w[4] for w in ln["words"])
        if D.classify(t) or D.caption({"text": t, "words": ln["words"]}) or \
                re.match(r"^\d+(?:\.\d+)+\s+[A-Z]", t):
            return re.sub(r"\s*\(continued\)\s*$", "", t, flags=re.I), said(cond) or page_note(above)
        if head["y0"] - ln["ymid"] > 90 or len(cond) > 3:
            break
        cond.append(ln["text"])
    return before, said(cond)


def channels(words, x0, x1):
    """[(left, right)] of the columns between the white channels of the words between x0 and x1."""
    spans = sorted((w[0], w[2]) for w in words if w[0] >= x0 - 1 and w[2] <= x1 + 1)
    out = []
    for a, b in spans:
        if out and a - out[-1][1] < CHANNEL:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(c) for c in out]


def ruled_columns(vs, x0, x1, body):
    """x of the vertical ruling lines that run along at least 60 % of a table's height, from x0 to x1."""
    if not body:
        return []
    y0, y1, runs = body[0]["ymid"], body[-1]["ymid"], {}
    for x, a, b in vs:
        k = next((k for k in runs if abs(k - x) < 2), x)
        if x0 - 8 <= x <= x1 + 8 and min(b, y1) > max(a, y0):
            runs.setdefault(k, []).append((max(a, y0), min(b, y1)))
    out = []
    for x, spans in runs.items():
        n, end = 0.0, y0
        for a, b in sorted(spans):
            n, end = n + max(0.0, b - max(a, end)), max(end, b)
        if n >= 0.6 * (y1 - y0):
            out.append(x)
    if not any(x0 + 12 < x < x1 - 12 for x in out):
        return []  # only the frame of the table
    if min(out) > x0 + 4:
        out.append(x0 - 4)
    if max(out) < x1 - 12:
        out.append(x1)
    return sorted(out)


def aligned(a, b, words):
    """The column a..b cut where many lines start a word at the same x: a symbol column closer to its names than a
    white channel, or a channel one long word closes."""
    ws = [w for w in words if a - 1 <= mid(w) <= b + 1]
    lines = {}
    for w in ws:
        lines.setdefault(round(ymid(w) / 2), []).append(w)
    for ln in lines.values():
        ln.sort(key=lambda w: w[0])
    starts = [(w[0], v[2] if v else None) for ln in lines.values() for v, w in zip([None] + ln, ln)]
    best = None
    for x in sorted({round(s, 1) for s, _ in starts}):
        if x < a + 12:
            continue
        here = [g for s, g in starts if abs(s - x) <= 0.8 and (g is None or x - g > 2.0)]
        over = sum(w[0] < x - 1.5 and w[2] > x + 1.5 for w in ws)
        if len(here) >= max(4, 0.35 * len(lines)) and over <= 0.12 * len(here):
            if best is None or len(here) > best[0]:
                best = (len(here), x)
    if not best:
        return [(a, b)]
    x = best[1]
    return aligned(a, x - 1.0, [w for w in ws if mid(w) < x]) + aligned(x, b, [w for w in ws if mid(w) >= x])


def band(y, x0, x1, hs, top, bottom):
    """(above, below): the ruling lines nearest to y that cross most of x0..x1, else the table's edges."""
    need = max(0.6 * (x1 - x0), 1.0)
    cross = [r[0] for r in hs if min(r[2], x1) - max(r[1], x0) >= need]
    return max([r for r in cross if r <= y] + [top]), min([r for r in cross if r > y] + [bottom])


def read_table(head, lines, hs, bottom, package="", vs=()):
    """Rows of one table: [{symbol, name, conditions, cells, unit, why: [..], boxes}]."""
    top = head["y1"]
    body = [ln for ln in lines if top - 1 < ln["ymid"] < bottom]
    words = [w for ln in body for w in ln["words"]]
    if not words:
        return []
    near = [w for ln in lines for w in ln["words"] if head["y0"] - 26 < ymid(w) < top + 1]
    unit_x = [mid(w) for w in near if re.fullmatch(r"(?i)units?", w[4])]
    cols = dict(head["cols"])
    why_all = []
    if cols.get("value", 0) is None:  # one column per package
        if not unit_x:
            return []
        nums = [w for w in words if re.fullmatch(r"\d+(?:\.\d+)?|N/A", w[4]) and mid(w) < unit_x[0] - 8]
        xs = []
        for x in sorted(mid(w) for w in nums):
            if not xs or x - xs[-1][-1] > 18:
                xs.append([x])
            else:
                xs[-1].append(x)
        xs = [sum(g) / len(g) for g in xs if len(g) >= 3]
        if not xs:
            return []
        hd = [w for ln in lines for w in ln["words"] if head["y0"] - 26 < ymid(w) < min(ymid(n) for n in nums) - 4]
        named = [x for x in xs if package and any(abs(mid(w) - x) < 30 and G.squash(w[4]) in G.squash(package)
                                                  and len(w[4]) >= 2 and not w[4].isdigit() for w in hd)]
        if len(xs) > 1 and len(named) != 1:
            why_all.append("one column per package: which package?")
        cols = {"value": named[0] if len(named) == 1 else xs[0]}
        lone = re.compile(r"\d+(?:\.\d+)?|N/A")  # the other packages' numbers are not labels
        words = [w for w in words if not (lone.fullmatch(w[4]) and any(abs(mid(w) - x) < 18 for x in xs)
                                          and abs(mid(w) - cols["value"]) >= 18)]
        top = max(top, max((w[3] for w in hd), default=top))
        words = [w for w in words if ymid(w) > top - 1]
    xs = sorted(cols.values())
    sp = min((b - a for a, b in zip(xs, xs[1:])), default=60.0)
    left, right = xs[0] - 0.5 * sp, xs[-1] + 0.5 * sp
    # value cells may be wider than their column: a word belongs to the value area by its middle
    val = [w for w in words if left <= mid(w) <= right]
    lab = [w for w in words if mid(w) < left]
    aft = [w for w in words if mid(w) > right]
    ucol = None
    if unit_x:
        ucol = min(unit_x, key=lambda x: abs(x - right))
        chans = channels(aft, right - 5, 1e9)
        uc = [c for c in chans if c[0] - 4 <= ucol <= c[1] + 4]
        urange = uc[0] if uc else (ucol - 14, ucol + 14)
        if urange[1] - urange[0] > 75:
            urange = (ucol - 16, ucol + 16)
    tall = sorted(w[3] - w[1] for w in words)[len(words) // 2]
    heading = set()  # a line that is only capitals and has no number is a group heading: it may cross the columns
    for ln in body:
        t = " ".join(w[4] for w in ln["words"])
        if re.fullmatch(r"[A-Z][A-Z /(),&-]{3,}", t) and len(ln["words"][0][4]) > 1 and \
                ln["words"][0][0] < min(w[0] for w in lab or words) + 12 and \
                ln["words"][0][3] - ln["words"][0][1] > 0.9 * tall:
            heading |= set(ln["words"])
    lab = [w for w in lab if w not in heading]
    x0 = min((w[0] for w in lab), default=0)
    cuts = ruled_columns(vs, x0, left, body)
    if len(cuts) > 2:  # printed column lines beat white space
        lcols = [(a, b) for a, b in zip(cuts, cuts[1:]) if any(a < mid(w) < b for w in lab)]
        lcols = aligned(*lcols[0], lab) + lcols[1:]
    else:
        lcols = [c for a, b in channels(lab, 0, left) for c in aligned(a, b, lab)]
    lcols = [c for c in lcols if c[1] - c[0] > 3]
    roles = []
    for i, (a, b) in enumerate(lcols):
        hw = " ".join(w[4] for w in head["words"] if a - 4 <= mid(w) <= b + 4).lower()
        inside = [w for w in lab if a - 1 <= mid(w) <= b + 1]
        if "condition" in hw or "note" in hw.split():
            role = "conditions"
        elif "symbol" in hw and "parameter" not in hw:
            role = "symbol"
        elif i == 0 and len(lcols) > 1 and "parameter" not in hw and (b - a) < 90 and \
                sum(len(w[4]) for w in inside) / len(inside) < 7:
            role = "symbol"
        elif "name" in roles:
            role = "conditions"
        else:
            role = "name"
        roles.append(role)
    # value rows: words of the value area grouped by line
    vals = []
    for w in sorted(val, key=ymid):
        if vals and abs(ymid(w) - vals[-1][0]) <= 3.0:
            vals[-1][1].append(w)
        else:
            vals.append([ymid(w), [w]])
    vals = [v for v in vals if not any(w[4] == "PINS" for w in v[1])]
    vals = [v for v in vals if any(re.search(r"\d", w[4]) or re.match(r"\(?V", w[4]) for w in v[1])]
    out = []
    for i, (y, ws) in enumerate(vals):
        why, cells, boxes = list(why_all), {}, {}
        for w in sorted(ws, key=lambda w: w[0]):
            k = min(cols, key=lambda k: abs(cols[k] - mid(w)))
            cells.setdefault(k, []).append(w)
        for k, cw in cells.items():
            x = (cw[0][0] + cw[-1][2]) / 2
            if len(cols) > 1 and abs(x - cols[k]) > SQUARE * sp:
                why.append(f"a number sits between two columns ({k})")
            boxes[k] = [(w[0], w[1], w[2], w[3], w[4]) for w in cw]
            if text_lines(cw) > 1:
                why.append(f"several lines in the {k} cell")
        text = {k: join(cw) for k, cw in cells.items()}
        text = {k: t for k, t in text.items() if not re.fullmatch(r"[-–—−‑\s]+", t)}
        if not any(re.search(r"\d", t) for t in text.values()):
            if not text:
                continue
            why.append("no number in the value cells")
        prev = vals[i - 1][0] if i else top
        nxt = vals[i + 1][0] if i + 1 < len(vals) else bottom

        def cell(a, b, words):
            lo, hi = band(y, a, b, hs, top, bottom)
            if not hs or (lo <= top + 1 and hi >= bottom - 1 and len(vals) > 1):  # no rules here: between neighbours
                lo, hi = (prev + y) / 2 if i else top, (y + nxt) / 2 if i + 1 < len(vals) else y + 14
            got = [w for w in words if lo - 0.5 <= ymid(w) <= hi + 0.5 and a - 1 <= mid(w) <= b + 1]
            stack = [v for v, _ in vals if lo < v < hi and not any(  # value rows with no line between them
                min(v, y) < r[0] < max(v, y) and min(r[2], right) - max(r[1], left) > 0.6 * (right - left) for r in hs)]
            if len(stack) > 1 and text_lines(got) == len(stack) and \
                    all(any(abs(ymid(w) - v) < 4 for w in got) for v in stack):
                got = [w for w in got if min(stack, key=lambda v: abs(ymid(w) - v)) == y]  # one line per stacked row
            return got

        for k, x in cols.items():  # a limit merged over several rows: its cell's ruling lines enclose them
            for j, (y2, ws2) in enumerate(vals):
                here = [w for w in ws2 if min(cols, key=lambda c: abs(cols[c] - mid(w))) == k and re.search(r"\w", w[4])]
                lo, hi = band(y2, x - 8, x + 8, hs, top, bottom)
                if j != i and here and k not in cells and lo < y < hi and hi - lo < bottom - top - 2 and any(
                        min(y, y2) < r[0] < max(y, y2) and min(r[2], right) - max(r[1], left) > 6 for r in hs):
                    why.append(f"the {k} cell is merged over this row and others")
        got, labels = {"symbol": [], "name": [], "conditions": []}, []
        for (a, b), role in zip(lcols, roles):
            cw = cell(a, b, lab)
            labels += cw
            t = join(cw)
            if t:
                got[role].append(t)
        unit = ""
        if ucol is not None:
            uw = cell(urange[0], urange[1], aft)
            labels += uw
            unit = join(uw)
            got["conditions"] += [t for c in channels(aft, urange[1] + 2, 1e9) if (t := join(cell(*c, aft)))]
        elif aft:
            unit = join([w for w in aft if abs(ymid(w) - y) < 3][:1])
        row = {k: " ".join(v) for k, v in got.items()}
        row.update(cells=text, unit=unit, y=round(y, 1), why=why, boxes=boxes, labels=[tuple(w) for w in labels])
        out.append(row)
    return out


FOOTREF = re.compile(r"\s*\((?:\d{1,2})\)(?:\s*\(\d{1,2}\))*")


MARK = re.compile(r"(?:^|(?<=\s))\d{1,2}\)(?=\s|$)|(?<=[A-Za-z])\d\)$")  # Infineon footnote marks: 1)


def tidy(row):
    """Labels without footnote markers; a symbol printed at the end of the name ('Junction Temperature, TJ')."""
    row["marks"] = sorted({int(n) for t in (row["symbol"], row["name"], row["conditions"], *row["cells"].values())
                           for m in FOOTREF.findall(t) for n in re.findall(r"\d+", m)})
    for k in ("symbol", "name", "conditions"):
        row[k] = " ".join(MARK.sub("", FOOTREF.sub("", row[k])).split()).strip(" ,")
        if row[k] == "-":
            row[k] = ""
    m = re.match(r"^(.*\S),\s*([A-Z][A-Za-z]{0,4})$", row["name"])
    if m and not row["symbol"]:
        row["name"], row["symbol"] = m[1], m[2]
    row["symbol"] = re.sub(r"(?<![,/])\s+", "", row["symbol"]) if len(row["symbol"]) < 24 and \
        not re.search(r"[a-z]{3,} [a-z]{3,}|[A-Z][a-z]{3,}", row["symbol"]) else row["symbol"]
    if not row["unit"] and row["cells"]:  # no unit cell, but one unit printed with a limit: 4.2 ... 65 V
        inside = {k: re.fullmatch(r"(.*\d)\s*([A-Za-z\u00b5\u03a9\u00b0%][A-Za-z\u00b5\u03a9\u00b0/%]*)", c)
                  for k, c in row["cells"].items()}
        units = {m[2] for m in inside.values() if m}
        if len(units) == 1 and A.norm_unit(min(units)):
            row["unit"] = min(units)
            row["cells"] = {k: m[1] if m else row["cells"][k] for k, m in inside.items()}
    row["unit"] = FOOTREF.sub("", row["unit"]).strip()
    return row


def merged(rows):
    """Give a limit merged over several rows (one max for three conditions) to each of them."""
    out = {k: list(v) for k, v in rows.items()}
    for k, vs in rows.items():
        y0, y1, other = k
        inner = [j for j in rows if j != k and j[0] >= y0 - 1 and j[1] <= y1 + 1 and j[1] - j[0] < y1 - y0 - 2
                 and not {v["kind"] for v in rows[j]} & {v["kind"] for v in vs}
                 and set(j[2]) >= set(other)]
        if inner and sum(j[1] - j[0] for j in inner) >= 0.9 * (y1 - y0):
            for j in inner:
                out[j] += vs
            del out[k]
        elif inner:
            for j in inner:
                out[j] += [dict(v, partial=True) for v in vs]
    return out


def grid_table_rows(page, rules):
    """Rows of the fully ruled tables of a page (ST), through eda.extract.grid."""
    out, words = [], [w for ln in page["lines"] for w in ln["words"]]
    for t in G.tables(words, *rules):
        l, tp, r, b = t["bbox"]
        inside = [w for w in words if l - 1 <= mid(w) <= r + 1 and tp - 1 <= ymid(w) <= b + 1]
        cs = G.grid(G.cells(t, inside))
        for c in cs or []:  # the text with subscripts joined to their symbol
            x0, y0, x1, y1 = c["box"]
            c["read"] = join([w for w in inside if x0 <= mid(w) <= x1 and y0 <= ymid(w) <= y1])
        if not cs or sum(len(c["text"].split()) for c in cs) < 0.95 * len(inside):
            continue  # not ruled on every side: words lie outside the cells
        rows = {}
        # headings end where the cell that says Symbol or Parameter ends: a first row of formulas is not a heading
        ends = [c["box"][3] for c in cs if re.match(r"(?i)\W*(symbols?|parameters?|ratings?)\b", c["text"]) and c["header"]]
        floor = max(ends, default=1e9) - 2
        for v in cs:
            if v["header"] or v["kind"] is None or not re.search(r"\w", v["text"]):
                continue  # blank or a dash
            other = tuple(h["text"] for h in v["heads"] if h["box"][0] > l + 5 and h["box"][1] < floor and not re.search(r"(?i)\b(min|typ|max|value)", h["text"]))
            rows.setdefault((v["box"][1], v["box"][3], other), []).append(v)
        rows = merged(rows)
        for (y0, y1, other), vs in rows.items():
            why = [] if len({v["kind"] for v in vs}) == len(vs) else ["two cells of one kind on the row"]
            if any(v.get("partial") for v in vs):
                why.append("a limit is merged over this row and others")
            if not any(re.search(r"\d", v["text"]) for v in vs):
                why.append("no number in the value cells")
            _, labels = G.context(vs[0], cs)
            lw = [tuple(w) for c in labels if not c["kind"] for w in inside
                  if c["box"][0] <= mid(w) <= c["box"][2] and c["box"][1] <= ymid(w) <= c["box"][3]]
            row = {"symbol": "", "name": "", "conditions": ""}
            for c in labels:
                if c["kind"]:  # a limit of another row, merged across this one
                    continue
                h = " ".join(x["text"] for x in c["heads"]).lower()
                k = "unit" if c["unit_col"] else "symbol" if "symbol" in h else "conditions" if "condition" in h else \
                    "name" if ("parameter" in h or "rating" in h or "peripheral" in h) and not row["name"] else \
                    "conditions"
                if k != "unit":
                    row[k] = " ".join(x for x in (row[k], c["read"]) if x)
            row["conditions"] = " ".join(x for x in (row["conditions"], *other) if x)
            row.update(cells={v["kind"]: v["read"] for v in vs}, unit=G.unit_of(vs[0], labels) or "",
                       y=round((y0 + y1) / 2, 1), why=why,
                       boxes={v["kind"]: [tuple(w) for w in inside if v["box"][0] <= mid(w) <= v["box"][2]
                                          and v["box"][1] <= ymid(w) <= v["box"][3]] for v in vs}, labels=lw, top=tp)
            row["why"] += [f"several lines in the {k} cell" for k, ws in row["boxes"].items() if text_lines(ws) > 1]
            row["unit"] = clean(row["unit"])
            out.append(tidy(row))
    return out


def judge(rows):
    """Set status and why of the rows of one table (the ink check comes later)."""
    seen = {}
    for r in rows:
        seen.setdefault((G.squash(r["symbol"]), G.squash(r["name"]), G.squash(r["conditions"])), []).append(r)
    for r in rows:
        if not r["symbol"] and not r["name"]:
            r["why"].append("no name or symbol")
        if len(seen[G.squash(r["symbol"]), G.squash(r["name"]), G.squash(r["conditions"])]) > 1:
            r["why"].append("another row of the table has the same labels")
        try:
            canon = A.printed_canon({"cells": r["cells"], "unit": r["unit"]})[0]
            nums = {k: v[0] for k, v in canon.items() if v[1] is None}
            seq = [nums[k] for k in ("min", "typ", "max") if k in nums]
            if seq != sorted(seq) and not (max(seq) <= 0 and seq == sorted(seq, reverse=True)):  # printed by size
                r["why"].append("min, typ, max not in rising order")
            if len(seq) > 1 and min(seq) < 0 < max(seq) and "typ" in nums and "min" not in nums:
                r["why"].append("typ and max have opposite signs")
        except ValueError as e:
            r["why"].append(str(e))
        for c in r["cells"].values():
            if re.fullmatch(r"\(\d{1,2}\)(\s*\(\d{1,2}\))*", c.strip()):
                r["why"].append(f"the cell holds only a footnote mark: {c!r}")
            bare = re.sub(r"\bto\b|[\d.()+<>\s-]|\u00b1|\u2264|\u2265", " ", c).split()
            if len(bare) > 2 or any(len(b) == 1 and b.isalpha() and b != r["unit"] for b in bare):
                r["why"].append(f"a limit against a pin, not clearly printed: {c!r}")
        if any(re.search(r"\d\s+[\d.]", re.sub(r"\(\d+\)", "", c)) for c in r["cells"].values()):
            r["why"].append("two numbers in one cell")
        if not r["unit"].strip("- "):
            r["why"].append("no unit cell")
    return rows


def read_pdf(pdf, pages=None, package="", ink=True):
    """[row] of every parameter table of a PDF (1-based page numbers in `pages`, all by default). Raises ValueError for
    a file with no text layer."""
    err = D.check_file(pdf)
    if err:
        raise ValueError(err)
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    if sum(len(ln["words"]) for p in pgs for ln in p["lines"]) < 50:
        raise ValueError("no text layer (scanned PDF?)")
    printed, _ = D.printed_pages(pgs)
    rot = D.page_rotations(pdf, len(pgs))
    out, title, cond = [], "", ""
    for pn, pg in enumerate(pgs, 1):
        lines = page_lines(pg)
        heads = headers(lines)
        if pages and pn not in pages or rot.get(pn, 0) or not heads:
            continue
        rules = G.page_rules(pdf, pn)
        hs, vs = rules or ([], [])
        found = []
        whole = grid_table_rows(pg, rules) if rules and len(vs) > 3 else []
        if len(whole) >= 2:
            byt = {}
            for r in whole:
                byt.setdefault(r.pop("top"), []).append(r)
            for tp, rs in byt.items():
                title, cond = title_above(lines, {"y0": tp, "y1": tp}, title)
                found.append((title, cond, rs))
        else:
            for i, h in enumerate(heads):
                ends = [x["y0"] - 1 for x in heads[i + 1:i + 2]] + [pg["h"] * 0.93]
                for ln in lines:
                    t = " ".join(w[4] for w in ln["words"])
                    if ln["ymid"] > h["y1"] + 3 and (FOOTNOTE.match(t) or D.classify(t) or re.match(
                            r"^\d+(?:\.\d+)+\s+[A-Z][a-z]", t) or re.match(r"^(?:Table|Figure)\s+\d", t)):
                        ends.append(ln["ymid"] - 4)
                title, cond = title_above(lines, h, title)
                found.append((title, cond, [tidy(r) for r in read_table(h, lines, hs, min(ends), package, vs)]))
        for t, c, rs in found:
            for r in judge(rs):
                r.update(page=pn, printed=printed.get(pn), table=t, table_conditions=c)
                out.append(r)
    if ink:
        from . import ink as I
        I.confirm(pdf, out)
    for r in out:
        r["status"] = "ASK" if r["why"] else "READY"
    return out


def shown(r):
    c = r["cells"]
    vals = " / ".join(c.get(k, "-") for k in ("min", "typ", "max")) if "value" not in c else c["value"]
    return f"{vals} {r['unit']}".strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read a datasheet's parameter tables into rows (READY or ASK).")
    ap.add_argument("pdf")
    ap.add_argument("--pages")
    ap.add_argument("--package", default="")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    pages = None
    if a.pages:
        lo, _, hi = a.pages.partition("-")
        pages = set(range(int(lo), int(hi or lo) + 1))
    try:
        rows = read_pdf(a.pdf, pages, a.package)
    except ValueError as e:
        print(f"FAIL: {e}")
        return 1
    for r in rows:
        print(" | ".join([r["status"], f"p.{r['page']}", r["table"], r["symbol"], r["name"], r["conditions"], shown(r),
                          "; ".join(r["why"])]))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1, ensure_ascii=False)
    n = sum(r["status"] == "READY" for r in rows)
    print(f"{len(rows)} rows: {n} READY, {len(rows) - n} ASK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
